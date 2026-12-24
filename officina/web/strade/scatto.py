from __future__ import annotations

import json
import re
import secrets
import threading
from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import (FileResponse, HTMLResponse, RedirectResponse, Response,
                               StreamingResponse)
from starlette.background import BackgroundTask

from officina.archivio import accesso
from officina.archivio.database import tutti, uno
from officina.errori import ErroreOfficina, perche_saltato
from officina.immagini import compatibile, consegna, copie_galleria
from officina.importazione import miniature, quicktime
from officina.modello import file_media, scatti, segnalazioni
from officina.miglioria import misura as miglioria_misura
from officina.ritocco import elenco as elenco_ritocchi, tagli, taglio
from officina.sicuro import blocchi, cache_cifrata, dall_archivio
from officina.sicuro.dall_archivio import DallArchivio, si_apre_a_parte
from officina.web import miglioramento as miglioramento_web
from officina.web import fotogrammi_in_ram
from officina.web import vista
from officina import istruzioni

from officina.web.strade import base, comune
from officina.archivio import motore

strada = APIRouter()


COLORI_CORPI = ("#E8613C", "#2F9E8F", "#E0A526", "#5B7BE0", "#C2549E", "#6BAA3A",
                "#8A63D2", "#D2545E")


def _corpi_da_mostrare(connessione, scatto_id: int) -> list[dict]:
    import base64

    from officina import registro
    from officina.corpi import maschere
    from officina.modello import corpi as corpi_mod

    try:
        trovati = [c for c in corpi_mod.di_scatto(connessione, scatto_id) if c["fotogramma"] == 0]
    except Exception as guasto:
        registro.avviso("scatto.corpi_non_letti", **registro.dove_si_e_rotto(guasto))
        return []
    fuori = []
    for numero, corpo in enumerate(trovati):
        colore = COLORI_CORPI[numero % len(COLORI_CORPI)]
        rgb = tuple(int(colore[i:i + 2], 16) for i in (1, 3, 5))
        try:
            png = maschere.in_png(corpo["maschera"], rgb)
        except Exception:
            png = b""
        fuori.append({
            "riquadro": [round(v, 4) for v in corpo["riquadro"]],
            "colore": colore,
            "maschera": ("data:image/png;base64," + base64.b64encode(png).decode("ascii")
                         if png else ""),
            "punti": [[round(x, 4), round(y, 4), round(c, 2)] for x, y, c in corpo["punti"]],
            "volto": corpo["riquadro_volto"],
            "nome": corpo["persona"],
        })
    return fuori


def _c_e_in3d(connessione, scatto_id: int) -> bool:

    from officina import registro
    from officina.stanza import in3d

    try:
        return in3d.c_e(connessione, scatto_id)
    except motore.Error as guasto:
        registro.avviso("scatto.in3d_non_letto", **registro.dove_si_e_rotto(guasto))
        return False


BISCOTTO_DELLO_SCHERMO = "lato_schermo"
PEZZO_DA_RILEGGERE = 4 * 1024 * 1024


def _lato_dal_biscotto(richiesta: Request) -> int | None:
    scritto = richiesta.cookies.get(BISCOTTO_DELLO_SCHERMO, "")
    if not scritto.isdigit():
        return None
    return consegna.lato_dello_schermo(int(scritto))


QUANTE_IN_ANTICIPO = 3


def _foto_vicine(connessione, intorno: dict, lato: int | None) -> list[str]:
    return _foto_di(connessione, (intorno.get("dopo"), intorno.get("prima")), lato)


def _foto_di(connessione, quali, lato: int | None) -> list[str]:
    vicine = []
    for quale in quali:
        if quale is None:
            continue
        vicino = scatti.per_id(connessione, quale)
        if vicino is None:
            continue
        principale = next((f["id"] for f in file_media.di_scatto(connessione, quale)
                           if f["ruolo"] == "principale"), None)
        if principale is None:
            continue
        if vicino["genere"] == "video":
            vicine.append(f"/immagine/{principale}")
        elif lato:
            vicine.append(f"/immagine/{principale}?lato={lato}&luce=1")
    return vicine


@strada.get("/api/scatto/{scatto_id}/in-anticipo")
def foto_in_anticipo(richiesta: Request, scatto_id: int, verso: int = 1):
    filtro = vista.filtro_da_parametri(richiesta.query_params)
    with accesso.aperto().lettura() as connessione:
        filtro = scatti.risolvi_simili(connessione, filtro)
        quali = scatti.prossimi(connessione, filtro, scatto_id, verso > 0, QUANTE_IN_ANTICIPO)
        return {"foto": _foto_di(connessione, quali[1:], _lato_dal_biscotto(richiesta))}


def _da_persona(connessione, scritto) -> dict | None:
    testo = str(scritto or "")
    if not (testo.isascii() and testo.isdecimal() and len(testo) <= 18):
        return None
    riga = uno(connessione, "SELECT id, nome FROM persone WHERE id = ?", int(testo))
    if riga is None:
        return None
    return {"id": riga["id"], "nome": riga["nome"] or "Senza nome",
            "torna": f"/persone/{riga['id']}"}


@strada.get("/scatto/{scatto_id}", response_class=HTMLResponse)
def uno_scatto(richiesta: Request, scatto_id: int):
    filtro = vista.filtro_da_parametri(richiesta.query_params)
    coda = vista.indirizzo(filtro, "")
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        filtro = scatti.risolvi_simili(connessione, filtro)
        scatto = scatti.per_id(connessione, scatto_id)
        if scatto is None:
            raise ErroreOfficina("Questo scatto non c'è più.")
        da_persona = _da_persona(connessione, richiesta.query_params.get("da_persona"))
        if da_persona:
            coda += ("&" if coda else "?") + f"da_persona={da_persona['id']}"

        file_righe = file_media.di_scatto(connessione, scatto_id)
        principale = next((f for f in file_righe if f["ruolo"] == "principale"), None)
        movimento = next((f for f in file_righe if f["ruolo"] == "movimento"), None)

        elenco_file = []
        percorsi_in_piu = 0
        principale_sul_disco = False
        for riga in file_righe:
            percorsi = file_media.percorsi_di(connessione, riga["id"])
            percorsi_in_piu += max(len(percorsi) - 1, 0)
            letto = file_media.percorso_migliore(connessione, riga["id"],
                                                 anche_dall_archivio=True)
            if riga is principale and isinstance(letto, Path):
                principale_sul_disco = True
            elenco_file.append({
                "nome": percorsi[0]["nome"] if percorsi else "?",
                "formato": riga["formato"],
                "peso": vista.peso_a_parole(riga["dimensione"]),
                "presente": any(p["presente"] for p in percorsi),
                "dall_archivio": isinstance(letto, DallArchivio),
            })

        intorno = scatti.vicini(connessione, filtro, scatto_id)
        da_preparare = _foto_vicine(connessione, intorno, _lato_dal_biscotto(richiesta))
        cuore = scatti.ha_cuore(connessione, scatto_id)

        messo_da_parte = uno(
            connessione,
            "SELECT dettaglio FROM segnalazioni WHERE tipo = ? "
            "AND scatto_id = ? AND risolta = 0",
            segnalazioni.NON_SI_APRE, scatto_id)
        non_si_apre = (perche_saltato(messo_da_parte["dettaglio"] or "")
                       if messo_da_parte else None)

        da_leggere = None
        percorso_video = None
        if movimento is not None or (scatto["genere"] == "video" and principale):
            da_leggere = movimento or principale
            percorso_video = file_media.percorso_da_mostrare(connessione, da_leggere["id"],
                                                             anche_dall_archivio=True)
        nell_archivio = (None if principale_sul_disco
                         else _come_sta_nell_archivio(connessione, principale,
                                                      sul_disco_non_c_e=True))

        miglioria = miglioramento_web.dello_scatto(connessione, scatto_id)
        ritocchi = elenco_ritocchi.quanti_fatti(
            connessione, principale["id"] if principale else None)
        tagliato_da = tagli.da_dove(connessione, scatto_id)
        tagliati = tagli.vivi(connessione, scatto_id)

        volti_visti = []
        if scatto["genere"] != "video" and principale is not None:
            for riga in tutti(
                    connessione,
                    "SELECT v.riquadro, p.nome FROM volti v "
                    "LEFT JOIN persone p ON p.id = v.persona_id AND p.stato = 'attiva' "
                    "WHERE v.scatto_id = ? AND v.fotogramma = 0 "
                    "AND (v.file_id IS NULL OR v.file_id = ?) "
                    "AND NOT EXISTS (SELECT 1 FROM persone_tolte t WHERE t.dove = 'volto' AND t.riga_id = v.id) "
                    "ORDER BY v.id",
                    scatto_id, principale["id"]):
                try:
                    volti_visti.append({"riquadro": json.loads(riga["riquadro"]), "nome": riga["nome"]})
                except (TypeError, ValueError):
                    pass

        corpi_visti = (_corpi_da_mostrare(connessione, scatto_id)
                       if scatto["genere"] != "video" and principale is not None else [])
        in3d = (_c_e_in3d(connessione, scatto_id)
                if scatto["genere"] != "video" and principale is not None else False)

        striscia = []
        if scatto["genere"] == "video" and principale is not None:
            striscia = [
                {"numero": riga["fotogramma"], "istante": riga["istante_ms"] or 0,
                 "quando": scatti.durata_a_parole(riga["istante_ms"] or 0)}
                for riga in tutti(
                    connessione,
                    "SELECT DISTINCT fotogramma, istante_ms FROM impronte "
                    "WHERE scatto_id = ? AND inquadratura = 'intera' "
                    "ORDER BY fotogramma", scatto_id)
            ]

    base.ricorda(accesso.aperto(), "ultimo_scatto", scatto_id)
    codec = _codec_di(percorso_video)
    video_dall_archivio = isinstance(percorso_video, DallArchivio)

    return base.pagine.TemplateResponse(richiesta, "scatto.html", {
        **base.comune(richiesta, "scatto"),
        "scatto": scatto,
        "cuore": cuore,
        "principale": principale,
        "movimento": movimento,
        "file_dello_scatto": elenco_file,
        "percorsi_in_piu": percorsi_in_piu,
        "vicini": intorno,
        "coda": coda,
        "lato_schermo": _lato_dal_biscotto(richiesta),
        "da_preparare": da_preparare,
        "ritorno": da_persona["torna"] if da_persona else vista.indirizzo(filtro),
        "torna_a": da_persona["nome"] if da_persona else "Galleria",
        "torna_titolo": f"Scatti di {da_persona['nome']}" if da_persona else "Galleria",
        "quando": scatti.giorno_a_parole(scatto["giorno"]) + (
            f" · {scatto['data_locale'][11:16]}" if scatto["data_locale"] else ""),
        "fuso": vista.fuso_a_parole(scatto["fuso_minuti"]),
        "durata": scatti.durata_a_parole(scatto["durata_ms"]),
        "tipo_a_parole": vista.TIPI.get(scatto["genere"], scatto["genere"]),
        "codec": codec,
        "si_riproduce": quicktime.il_browser_lo_apre(codec),
        "copia_pronta": bool(
            da_leggere is not None
            and (compatibile.pronta(archivio, _della_copia(da_leggere, percorso_video))
                 or (video_dall_archivio and compatibile.pronta(
                     archivio, _della_copia(da_leggere, percorso_video), passaggio=True)))),
        "copia_si_puo_fare": compatibile.si_puo_fare(),
        "copia_di_passaggio": video_dall_archivio,
        "nell_archivio": nell_archivio,
        "striscia": striscia,
        "non_si_apre": non_si_apre,
        "miglioria": miglioria,
        "volti_visti": volti_visti,
        "corpi_visti": corpi_visti,
        "in3d": in3d,
        "ritocchi": ritocchi,
        "tagliato_da": tagliato_da,
        "tagliati": tagliati,
        "si_taglia": bool(scatto["genere"] == "video" and principale is not None
                          and not non_si_apre and taglio.si_puo_tagliare(principale)),
        "si_puo_migliorare": bool(
            miglioria is None and scatto["larghezza"] and scatto["altezza"]
            and (not miglioria_misura.e_gia_grande(
                scatto["larghezza"], scatto["altezza"],
                miglioria_misura.dall_archivio(archivio, scatto["genere"]))
                 or _solo_a_120(archivio, scatto, principale))),
    })


def _solo_a_120(archivio, scatto, principale) -> bool:
    from officina.miglioria import centoventi

    if scatto["genere"] != "video" or principale is None:
        return False
    if centoventi.arrivo(principale["fps"]) is None:
        return False
    return centoventi.motore_da_usare(archivio) is not None


def _impronta_di(riga, percorso) -> str:
    return percorso.blake2b if isinstance(percorso, DallArchivio) else riga["impronta"]


CODEC_TENUTI = 4096
VERSI_TENUTI = 4096
_codec_tenuti: dict[tuple, str | None] = {}
_lucchetto_dei_codec = threading.Lock()


def _chiave_del_codec(percorso) -> tuple | None:
    if isinstance(percorso, DallArchivio):
        return ("archivio", percorso.blake2b, percorso.dimensione)
    try:
        dati = Path(percorso).stat() if isinstance(percorso, str) else percorso.stat()
    except (OSError, AttributeError, TypeError, ValueError):
        return None
    return ("disco", str(percorso), dati.st_size, dati.st_mtime_ns)


def _codec_di(percorso) -> str | None:
    if percorso is None:
        return None
    chiave = _chiave_del_codec(percorso)
    if chiave is not None:
        with _lucchetto_dei_codec:
            if chiave in _codec_tenuti:
                return _codec_tenuti[chiave]
    try:
        codec = quicktime.codec_video(percorso)
    except ErroreOfficina:
        if isinstance(percorso, DallArchivio):
            return None
        raise
    if chiave is not None:
        with _lucchetto_dei_codec:
            _codec_tenuti[chiave] = codec
            while len(_codec_tenuti) > CODEC_TENUTI:
                _codec_tenuti.pop(next(iter(_codec_tenuti)))
    return codec


def _come_sta_nell_archivio(connessione, riga, sul_disco_non_c_e: bool = False) -> dict | None:
    if riga is None:
        return None
    if not sul_disco_non_c_e and file_media.percorso_migliore(connessione, riga["id"]) is not None:
        return None
    percorso, _ = file_media.da_mostrare(connessione, riga["id"], anche_dall_archivio=True)
    if isinstance(percorso, DallArchivio):
        ricerca = dall_archivio.Ricerca(dall_archivio.TROVATA, percorso)
    elif percorso is None:
        ricerca = file_media.cerca_nell_archivio(connessione, riga["id"])
        if ricerca.perche == dall_archivio.TROVATA:
            return None
    else:
        return None
    return {"perche": ricerca.perche, "diversa": ricerca.diversa,
            "persa": _e_persa(ricerca.trovata)}


def _e_persa(trovata: DallArchivio | None) -> bool:
    from officina.sicuro import servizio

    attuale = servizio.attuale()
    return bool(trovata is not None and attuale is not None
                and attuale.persa(trovata.numero))


@strada.get("/api/dall-archivio/{file_id}")
def com_e_nell_archivio(file_id: int):
    with accesso.aperto().lettura() as connessione:
        stato = _come_sta_nell_archivio(connessione, file_media.per_id(connessione, file_id))
    return stato or {"perche": None, "diversa": False, "persa": False}


@strada.get("/una-foto")
def una_foto():
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        salvato = archivio.stato("ultimo_scatto")
        quello = scatti.per_id(connessione, int(salvato)) if salvato else None
        if quello is None:
            primo = uno(connessione, "SELECT min(id) AS id FROM scatti "
                                     "WHERE fuori_archivio = 0")
            quello = scatti.per_id(connessione, primo["id"]) if primo and primo["id"] else None
    if quello is None:
        return RedirectResponse("/", status_code=303)
    return RedirectResponse(f"/scatto/{quello['id']}", status_code=303)


@strada.post("/scatto/{scatto_id}/rimetti-in-coda")
def rimetti_in_coda_uno_scatto(scatto_id: int):
    with accesso.aperto().scrittura() as connessione:
        connessione.execute(
            "UPDATE segnalazioni SET risolta = 1 WHERE tipo = ? "
            "AND scatto_id = ? AND risolta = 0",
            (segnalazioni.NON_SI_APRE, scatto_id))
    return RedirectResponse(f"/scatto/{scatto_id}", status_code=303)


@strada.post("/scatto/{scatto_id}/nota")
def salva_nota(richiesta: Request, scatto_id: int, nota: str = Form("")):
    with accesso.aperto().scrittura() as connessione:
        scatti.scrivi_nota(connessione, scatto_id, nota.strip())
    if "application/json" in richiesta.headers.get("accept", ""):
        return {"salvata": True}
    return RedirectResponse(f"/scatto/{scatto_id}", status_code=303)


@strada.post("/elenchi/togli-messo-da-parte/{scatto_id}")
def togli_il_messo_da_parte(scatto_id: int):
    with accesso.aperto().scrittura() as connessione:
        scatti.fuori_archivio(connessione, scatto_id, True)
        connessione.execute(
            "UPDATE segnalazioni SET risolta = 1 WHERE scatto_id = ? AND tipo = ?",
            (scatto_id, segnalazioni.NON_SI_APRE))
    return RedirectResponse("/sistemare#messi-da-parte", status_code=303)


@strada.post("/scatto/{scatto_id}/fuori-archivio")
def metti_fuori(scatto_id: int, fuori: int = Form(1)):
    with accesso.aperto().scrittura() as connessione:
        scatti.fuori_archivio(connessione, scatto_id, bool(fuori))
    return RedirectResponse(f"/scatto/{scatto_id}", status_code=303)


DA_RICONTROLLARE = "private, no-cache"
NON_SI_TIENE = "no-store"
PEZZO = 256 * 1024
PEZZO_CHIESTO = re.compile(r"bytes=(\d{0,20})-(\d{0,20})", re.ASCII | re.IGNORECASE)


def segno(*pezzi) -> str:
    import hashlib

    from officina import VERSIONE

    testo = "#".join(str(pezzo) for pezzo in (VERSIONE, *pezzi))
    return 'W/"' + hashlib.sha256(testo.encode("utf-8")).hexdigest()[:32] + '"'


_SEGRETO_DI_PASSAGGIO = secrets.token_bytes(32)


def segno_di_passaggio(*pezzi) -> str:
    import hashlib
    import hmac

    from officina import VERSIONE

    testo = "#".join(str(pezzo) for pezzo in (VERSIONE, *pezzi))
    firma = hmac.new(_SEGRETO_DI_PASSAGGIO, testo.encode("utf-8"), hashlib.sha256).hexdigest()
    return 'W/"p' + firma[:32] + '"'


def segno_della_miniatura(nome: str, cifrata: bool) -> str:
    return segno_di_passaggio("miniatura", nome) if cifrata else segno("miniatura", nome)


def combacia(chiesto: str | None, atteso: str) -> bool:
    return any(pezzo.strip() in (atteso, atteso[2:], "*") for pezzo in (chiesto or "").split(","))


def gia_ce_l_ha(richiesta: Request, atteso: str) -> bool:
    return combacia(richiesta.headers.get("if-none-match"), atteso)


def non_e_cambiata(atteso: str, da_non_tenere_: bool = False) -> Response:
    return Response(status_code=304, headers={
        "ETag": atteso, "Cache-Control": NON_SI_TIENE if da_non_tenere_ else DA_RICONTROLLARE})


def da_ricontrollare(dati: bytes, tipo: str, atteso: str) -> Response:
    return Response(dati, media_type=tipo,
                    headers={"ETag": atteso, "Cache-Control": DA_RICONTROLLARE})


def da_non_tenere(dati: bytes, tipo: str, atteso: str | None = None) -> Response:
    intestazioni = {"Cache-Control": NON_SI_TIENE}
    if atteso is not None:
        intestazioni["ETag"] = atteso
    return Response(dati, media_type=tipo, headers=intestazioni)


def _cosa_mostrare(file_id: int, sotto: bool = False) -> tuple | None:
    with accesso.aperto().lettura() as connessione:
        riga = file_media.per_id(connessione, file_id)
        if riga is None:
            return None
        quale = file_media.da_mostrare_sotto if sotto else file_media.da_mostrare
        percorso, migliorata = quale(connessione, riga["id"], anche_dall_archivio=True)
    if percorso is None:
        return None
    impronta = migliorata or _impronta_di(riga, percorso)
    return riga, percorso, (_col_verso(str(percorso), percorso, impronta)
                            if riga["genere"] == "video" and impronta else impronta)


_versi: dict[tuple[str, str], str] = {}


def _della_copia(riga, percorso, migliorata: str | None = None) -> str:
    impronta = migliorata or _impronta_di(riga, percorso)
    if riga["genere"] != "video" or not impronta:
        return impronta
    return _col_verso(str(percorso), percorso, impronta)


def _col_verso(dove: str, percorso, impronta: str) -> str:
    chiave = (dove, impronta)
    if chiave not in _versi:
        if len(_versi) >= VERSI_TENUTI:
            _versi.clear()
        _versi[chiave] = quicktime.col_verso(percorso, impronta)
    return _versi[chiave]


def _miniatura_pronta(file_id: int, chiesto: str | None = None) -> tuple | None:
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        riga = file_media.per_id(connessione, file_id)
    if riga is None:
        return None
    visto = archivio.cache_delle_miniature()
    cifrata = visto[0] != cache_cifrata.SPENTA
    nome = riga["miniatura"]
    if not nome:
        return riga, nome, None, cifrata
    if combacia(chiesto, segno_della_miniatura(nome, cifrata)):
        return riga, nome, None, cifrata
    return riga, nome, archivio.leggi_miniatura(nome, visto), cifrata


def _miniatura_nuova(riga) -> tuple | None:
    archivio = accesso.aperto()
    try:
        nome = miniature.per_file(archivio, riga, anche_dall_archivio=True)
    except ErroreOfficina as errore:
        if errore.codice in NON_SI_LEGGE_DALL_ARCHIVIO:
            return None
        raise
    return (nome, archivio.leggi_miniatura(nome)) if nome else None


NON_SI_LEGGE_DALL_ARCHIVIO = frozenset({"archivio_chiuso", "persa_nell_archivio"})


def _tipo_della_cache(nome: str) -> str:
    return "image/avif" if nome.endswith(".avif") else "image/jpeg"


@strada.get("/miniatura/{file_id}")
async def una_miniatura(richiesta: Request, file_id: int):
    pronta = await consegna.subito(_miniatura_pronta, file_id,
                                   richiesta.headers.get("if-none-match"))
    if pronta is None:
        return Response(status_code=404)
    riga, nome, dati, cifrata = pronta
    if nome and gia_ce_l_ha(richiesta, segno_della_miniatura(nome, cifrata)):
        return non_e_cambiata(segno_della_miniatura(nome, cifrata), cifrata)
    if dati is None:
        fatta = await consegna.a_parte(richiesta, _miniatura_nuova, riga,
                                       filmato=riga["genere"] == "video",
                                       piccola=True)
        if fatta is None:
            return Response(status_code=404, headers={"Cache-Control": NON_SI_TIENE})
        nome, dati = fatta
    if dati is None:
        return Response(status_code=404, headers={"Cache-Control": NON_SI_TIENE})
    if cifrata:
        return da_non_tenere(dati, _tipo_della_cache(nome), segno_della_miniatura(nome, True))
    return da_ricontrollare(dati, _tipo_della_cache(nome), segno("miniatura", nome))


def _foto_per_browser(percorso: Path, lato: int | None, luce: bool = False,
                      intera: bool = False) -> tuple[bytes, str]:
    if intera:
        return consegna.con_la_luce(percorso, None)
    if luce and lato:
        return consegna.con_la_luce(percorso, consegna.lato_dello_schermo(lato))
    if not lato:
        return consegna.con_la_luce(percorso, consegna.lato_per_guardare(None))
    return consegna.per_browser(percorso, consegna.lato_per_guardare(lato))


def _chiave_della_foto(impronta: str, lato: int | None, luce: bool, intera: bool) -> str:
    if intera:
        return f"foto#{impronta}#intera#luce"
    if luce and lato:
        return f"foto#{impronta}#{consegna.lato_dello_schermo(lato)}#luce"
    if not lato:
        return f"foto#{impronta}#0#luce"
    return f"foto#{impronta}#{consegna.lato_per_guardare(lato)}"


def _ancora_intera(trovata: DallArchivio) -> None:
    with dall_archivio.attento(trovata):
        lettore = trovata.apri()
        try:
            while lettore.read(PEZZO_DA_RILEGGERE):
                pass
        finally:
            lettore.close()


def _foto_pronta(percorso, impronta: str, lato: int | None, luce: bool,
                 intera: bool) -> tuple[bytes, str] | None:
    if isinstance(percorso, DallArchivio):
        if not _archivio_ancora_aperto():
            consegna.foto_dall_archivio.svuota()
            return None
        deposito = consegna.foto_dall_archivio
        chiave = _chiave_della_foto(impronta, lato, luce, intera)
        if deposito.prendi(chiave) is not None:
            _ancora_intera(percorso)
    else:
        deposito = consegna.foto_pronte
    return consegna.preparata(deposito, _chiave_della_foto(impronta, lato, luce, intera),
                              _foto_per_browser, percorso, lato, luce, intera)


@strada.get("/immagine/{file_id}")
async def una_immagine(richiesta: Request, file_id: int, lato: int | None = None,
                       sotto: int = 0, luce: int = 0, intera: int = 0):
    trovato = await consegna.subito(_cosa_mostrare, file_id, bool(sotto))
    if trovato is None:
        return Response(status_code=404)
    riga, percorso, impronta = trovato

    if riga["genere"] == "video":
        return await _manda_un_fotogramma(richiesta, percorso, impronta, 0, None, lato)
    luce, intera = bool(luce), bool(intera)
    dall_archivio_sicuro = isinstance(percorso, DallArchivio)
    chiave = _chiave_della_foto(impronta, lato, luce, intera)
    atteso = segno_di_passaggio("immagine", chiave) if dall_archivio_sicuro else segno("immagine", chiave)
    if gia_ce_l_ha(richiesta, atteso):
        return non_e_cambiata(atteso, dall_archivio_sicuro)
    if dall_archivio_sicuro:
        fatta = await consegna.a_parte(richiesta, _foto_pronta, percorso, impronta,
                                       lato, luce, intera)
        return Response(status_code=404) if fatta is None else da_non_tenere(*fatta, atteso)

    fatta = await consegna.a_parte(richiesta, _foto_pronta, percorso, impronta,
                                   lato, luce, intera)
    if fatta is None:
        return Response(status_code=404)
    dati, tipo = fatta
    return da_ricontrollare(dati, tipo, atteso)


@strada.get("/fotogramma/{file_id}")
async def un_fotogramma(richiesta: Request, file_id: int, numero: int = 0,
                        istante: int | None = None, lato: int | None = None, sotto: int = 0):
    trovato = await consegna.subito(_cosa_mostrare, file_id, bool(sotto))
    if trovato is None:
        return Response(status_code=404)
    _, percorso, impronta = trovato
    return await _manda_un_fotogramma(richiesta, percorso, impronta, numero, istante, lato)


def _fotogramma_in_cache(percorso: Path, impronta: str, numero: int,
                         istante: int | None, lato: int | None) -> tuple | None:
    from officina.immagini import fotogrammi as estrattore

    misura = consegna.lato_per_guardare(lato)
    tenuto = fotogrammi_in_ram.magazzino.prendi(impronta, misura, numero, istante)
    if tenuto is not None:
        return tenuto
    if numero == 0 and not istante and misura == consegna.LATO_PER_GUARDARE:
        tenuta = miniature.copertina_grande(accesso.aperto(), impronta, percorso)
        if tenuta is not None:
            return tenuta
    chiave = f"fotogramma#{impronta}#{numero}#{istante or 0}#{misura}#finestra"
    si_tiene = not isinstance(percorso, DallArchivio)
    pronto = consegna.gia_pronte.prendi(chiave) if si_tiene else None
    if pronto is not None:
        return pronto
    if si_tiene:
        tenuto = miniature.fotogramma_tenuto(accesso.aperto(), impronta, percorso, numero,
                                             istante or 0, misura)
        if tenuto is not None:
            consegna.gia_pronte.metti(chiave, *tenuto)
            return tenuto
    from officina.immagini import colori_video

    immagine = estrattore.uno(percorso, numero, istante, misura, colori_video.FINESTRA)
    if immagine is None:
        return None
    dati, tipo = consegna.da_immagine(immagine)
    if si_tiene:
        consegna.gia_pronte.metti(chiave, dati, tipo)
    return dati, tipo


async def _manda_un_fotogramma(richiesta: Request, percorso: Path, impronta: str,
                               numero: int, istante: int | None,
                               lato: int | None) -> Response:
    atteso = segno("fotogramma", impronta, numero, istante or 0,
                   consegna.lato_per_guardare(lato), "finestra")
    dall_archivio = isinstance(percorso, DallArchivio)
    if not dall_archivio and gia_ce_l_ha(richiesta, atteso):
        return non_e_cambiata(atteso)
    fatto = await consegna.a_parte(richiesta, _fotogramma_in_cache, percorso, impronta,
                                   numero, istante, lato, filmato=True)
    if fatto is None:
        return Response(status_code=404)
    dati, tipo = fatto
    if dall_archivio:
        return da_non_tenere(dati, tipo)
    return da_ricontrollare(dati, tipo, atteso)


@strada.get("/originale/{file_id}")
def un_originale(richiesta: Request, file_id: int, sotto: int = 0, vero: int = 0,
                 sfiora: int = 0):
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        riga = file_media.per_id(connessione, file_id)
        if riga is None:
            return Response(status_code=404)
        quale = file_media.da_mostrare_sotto if sotto else file_media.da_mostrare
        percorso, migliorata = quale(connessione, riga["id"], anche_dall_archivio=True)
    if percorso is None:
        return Response(status_code=404)

    if sfiora and not vero and not sotto and riga["genere"] == "video":
        piccola = copie_galleria.pronta(
            archivio, copie_galleria.chiave(riga, percorso, migliorata))
        if piccola is not None:
            return _a_pezzi_che_si_fermano(richiesta, piccola, "video/mp4")
    impronta = _della_copia(riga, percorso, migliorata)
    senza_copia = bool(vero) or bool(sfiora) and _da_riscrivere(archivio, impronta)
    copia = None if senza_copia else compatibile.gia_fatta(archivio, impronta)
    tipi = {"mov": "video/mp4", "mp4": "video/mp4", "m4v": "video/mp4"}
    if isinstance(percorso, DallArchivio) and not senza_copia:
        copia = copia or compatibile.gia_fatta(archivio, impronta, passaggio=True)
    tipo = ("video/mp4" if copia is not None
            else tipi.get((riga["formato"] or "").lower(), "application/octet-stream"))
    if sfiora:
        return _a_pezzi_che_si_fermano(richiesta, copia or percorso, tipo)
    if isinstance(percorso, DallArchivio):
        if copia is not None:
            return manda(richiesta, copia, "video/mp4", {"Cache-Control": NON_SI_TIENE})
        return _dall_archivio_a_pezzi(richiesta, percorso, tipo)
    if copia is not None and archivio.cache_delle_miniature()[0] != cache_cifrata.SPENTA:
        return manda(richiesta, copia, "video/mp4", {"Cache-Control": NON_SI_TIENE})
    da_mandare = copia or percorso
    try:
        stato = da_mandare.stat()
    except OSError:
        return Response(status_code=404)
    atteso = segno("originale", impronta, copia is not None, stato.st_size, stato.st_mtime_ns)
    if gia_ce_l_ha(richiesta, atteso):
        return non_e_cambiata(atteso)
    return manda(richiesta, da_mandare, tipo,
                 {"ETag": atteso, "Cache-Control": DA_RICONTROLLARE})


def _da_riscrivere(archivio, impronta: str) -> bool:
    if not cache_cifrata.copie_cifrate(archivio.dove):
        return False
    copia = archivio.percorso_copia_video(archivio.nome_copia_video(impronta))
    return not blocchi.e_a_blocchi(cache_cifrata.cifrato(copia))


class _DaLeggere:
    def __init__(self, file):
        self.file = file
        self.dimensione = file.stat().st_size

    def apri(self):
        return self.file.apri() if si_apre_a_parte(self.file) else open(self.file, "rb")


def _a_pezzi_che_si_fermano(richiesta: Request, file, tipo: str) -> Response:
    try:
        return _dall_archivio_a_pezzi(richiesta, _DaLeggere(file), tipo)
    except OSError:
        return Response(status_code=404)


def il_pezzo_chiesto(chiesto: str | None, quanto: int) -> tuple[int, int] | bool | None:
    trovato = PEZZO_CHIESTO.fullmatch((chiesto or "").strip())
    if trovato is None:
        return None
    da, a = trovato.groups()
    if not da and not a:
        return None
    if not da:
        coda = int(a)
        if not coda or not quanto:
            return False
        return max(0, quanto - coda), quanto - 1
    inizio = int(da)
    fine = int(a) if a else quanto - 1
    if a and fine < inizio:
        return None
    if inizio >= quanto:
        return False
    return inizio, min(fine, quanto - 1)


def _a_pezzi(lettore, inizio: int, quanti: int):
    try:
        lettore.seek(inizio)
        while quanti > 0:
            pezzo = lettore.read(min(PEZZO, quanti))
            if not pezzo:
                return
            quanti -= len(pezzo)
            yield pezzo
    except (ErroreOfficina, OSError, ValueError):
        return
    finally:
        lettore.close()


def manda(richiesta: Request, file, tipo: str, intestazioni: dict) -> Response:
    if si_apre_a_parte(file):
        try:
            return _dall_archivio_a_pezzi(richiesta, file, tipo, intestazioni)
        except FileNotFoundError:
            return Response(status_code=404)
    return FileResponse(file, media_type=tipo, headers=intestazioni)


def _dall_archivio_a_pezzi(richiesta: Request, trovata, tipo: str,
                           intestazioni: dict | None = None) -> Response:
    quanto = trovata.dimensione
    chiesto = richiesta.headers.get("range")
    intestazioni = {"Cache-Control": NON_SI_TIENE, **(intestazioni or {}),
                    "Accept-Ranges": "bytes"}
    se_e_lui = richiesta.headers.get("if-range")
    if se_e_lui is not None and se_e_lui != intestazioni.get("ETag"):
        chiesto = None
    pezzo = il_pezzo_chiesto(chiesto, quanto)
    if pezzo is False:
        return Response(status_code=416,
                        headers={**intestazioni, "Content-Range": f"bytes */{quanto}"})
    inizio, fine = pezzo or (0, quanto - 1)
    lettore = trovata.apri()
    intestazioni["Content-Length"] = str(fine - inizio + 1)
    if pezzo:
        intestazioni["Content-Range"] = f"bytes {inizio}-{fine}/{quanto}"
    return StreamingResponse(_a_pezzi(lettore, inizio, fine - inizio + 1),
                             status_code=206 if pezzo else 200, media_type=tipo,
                             headers=intestazioni, background=BackgroundTask(lettore.close))


@strada.get("/live/{scatto_id}")
def la_live(richiesta: Request, scatto_id: int, sotto: int = 0, sfiora: int = 0):
    with accesso.aperto().lettura() as connessione:
        movimento = next((f for f in file_media.di_scatto(connessione, scatto_id)
                          if f["ruolo"] == "movimento"), None)
    if movimento is None:
        return Response(status_code=404)
    return un_originale(richiesta, movimento["id"], sotto, sfiora=sfiora)


@strada.post("/scatto/copia-video/{file_id}")
def prepara_la_copia_del_video(file_id: int):
    scatto_id, _ = _parti_la_copia(file_id, False)
    return RedirectResponse(f"/scatto/{scatto_id}", status_code=303)


@strada.post("/api/copia-video/{file_id}")
def parti_la_copia_del_video(file_id: int, sotto: int = 0):
    try:
        _, partita = _parti_la_copia(file_id, bool(sotto))
    except ErroreOfficina as errore:
        return {"partita": False, "occupato": False, "guasto": str(errore)}
    return {"partita": partita, "occupato": not partita, "guasto": ""}


def _parti_la_copia(file_id: int, sotto: bool) -> tuple[int, bool]:
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        riga = file_media.per_id(connessione, file_id)
        if riga is None:
            raise ErroreOfficina("Questo file non c'è.")
        quale = file_media.da_mostrare_sotto if sotto else file_media.da_mostrare
        percorso, migliorata = quale(connessione, riga["id"], anche_dall_archivio=True)
        scatto_id = riga["scatto_id"]
    if percorso is None:
        raise ErroreOfficina(
            "Il file non si trova più dov'era: la copia non si può fare.")
    if not compatibile.si_puo_fare():
        raise ErroreOfficina(
            "Manca il decodificatore che sa scrivere questo formato. Si "
            f"installa {istruzioni.motori_in_una_riga()}.")
    if comune.lavoro_copia_video.sta_lavorando:
        return scatto_id, False

    durata = riga["durata_ms"] or 0
    comune.lavoro_copia_video.numeri = {"fatti": 0, "totale": durata}
    comune.lavoro_copia_video.parti(
        lambda: _fai_la_copia(archivio, _della_copia(riga, percorso, migliorata), percorso,
                              durata, isinstance(percorso, DallArchivio)),
        "copia-video")
    return scatto_id, True


def _fai_la_copia(archivio, impronta: str, percorso, durata: int,
                  passaggio: bool = False) -> None:
    def al_passo(millisecondi: int) -> None:
        comune.lavoro_copia_video.numeri = {"fatti": millisecondi, "totale": durata}

    fatta = compatibile.fai(archivio, impronta, percorso, al_passo=al_passo,
                            passaggio=passaggio)
    if passaggio and fatta is not None and not _archivio_ancora_aperto():
        from officina.programma import archivio_sicuro

        archivio_sicuro.butta_le_copie_di_passaggio(archivio.dove)
        raise ErroreOfficina(
            "L'Archivio sicuro si è chiuso mentre preparavo la copia del video, e la "
            "copia l'ho buttata. Apri l'archivio e riprova.")
    if fatta is None and archivio.cache_delle_miniature()[0] == cache_cifrata.CHIUSA:
        raise ErroreOfficina(
            "L'Archivio sicuro è chiuso: la copia del video si salva solo cifrata. "
            "Apri l'archivio e riprova.")
    if fatta is None:
        raise ErroreOfficina(
            "Questo video non si è riuscito a ricodificare. L'originale non "
            "è stato toccato, e i momenti della striscia restano quelli.")
    comune.lavoro_copia_video.numeri = {"fatti": durata, "totale": durata}


def _archivio_ancora_aperto() -> bool:
    from officina.programma import archivio_sicuro

    return archivio_sicuro.per_le_foto()[0] == dall_archivio.TROVATA


@strada.get("/api/copia-video")
def come_va_la_copia_del_video():
    return comune.lavoro_copia_video.come_va()
