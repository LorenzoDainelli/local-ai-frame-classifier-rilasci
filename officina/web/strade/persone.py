from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from officina import registro
from officina.archivio import accesso
from officina.archivio.database import uno
from officina.corpi import aiuti_persona, fascicolo
from officina.errori import ErroreOfficina
from officina.corpi import rilevatore as corpi_rilevatore
from officina.immagini import consegna, lettura, ritagli
from officina.modello import aiuti, file_media, foto_profilo, non_volti, persone, scatti
from officina.volti import gruppi as volti_gruppi
from officina.volti import motore as volti_motore
from officina.volti import rilevatore as volti_rilevatore
from officina.volti import riferimento as volti_riferimento

from officina.web import in_disparte, lavori, sosta, vista
from officina.web import passi as passi_mod
from officina.web.strade import base, comune
from officina.web.strade import scatto as strade_scatto

strada = APIRouter()

SENZA_CARTELLA = Path("")

qui_o_portatile = [Depends(base.solo_qui_o_dal_portatile)]


@strada.get("/persone", response_class=HTMLResponse)
def pagina_persone(richiesta: Request):
    insieme = base.comune(richiesta, "persone")
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        elenco = persone.elenco(connessione)
        for voce in elenco:
            voce["copertina"] = persone.copertina(connessione, voce["id"])
        resta = persone.quanti_da_guardare(connessione)
        ignorate = persone.elenco(connessione, "ignora")
        for voce in ignorate:
            voce["copertina"] = persone.copertina(connessione, voce["id"])
        tolti = non_volti.elenco(connessione)
    return base.pagine.TemplateResponse(richiesta, "persone.html", {
        **insieme,
        "persone": elenco,
        "ignorate": ignorate,
        "non_volti": tolti,
        "resta": resta,
        "manca_onnxruntime": not volti_rilevatore.c_e_onnxruntime(),
        "mancano_i_modelli": (volti_rilevatore.c_e_onnxruntime()
                              and not volti_rilevatore.ci_sono_i_modelli(
                                  archivio.dove.modelli)),
        "manca_il_modello": volti_rilevatore.cosa_manca(archivio.dove.modelli),
        "passata": comune.lavoro_volti.come_va(),
    })


@strada.get("/persone/mazzo", response_class=HTMLResponse)
def pagina_mazzo(richiesta: Request):
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        fila = persone.mazzo(connessione)
        primo = None
        if fila:
            primo = dict(fila[0])
            primo["volti"] = persone.volti_di(connessione, primo["id"])
        resta = persone.quanti_da_guardare(connessione)
        con_nome = uno(connessione,
                       "SELECT count(*) AS q FROM persone "
                       "WHERE stato = 'attiva' AND nome IS NOT NULL")["q"]
    return base.pagine.TemplateResponse(richiesta, "mazzo.html", {
        **base.comune(richiesta, "persone"),
        "gruppo": primo,
        "quanti_nel_mazzo": len(fila),
        "con_nome": con_nome,
        "resta": resta,
    })


@strada.get("/persone/cassetto", response_class=HTMLResponse)
def pagina_cassetto(richiesta: Request):
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        coppie = persone.cassetto(connessione)
        prima = None
        if coppie:
            prima = dict(coppie[0])
            prima["volti_una"] = persone.volti_di(connessione, prima["una_id"], 6)
            prima["volti_altra"] = persone.volti_di(connessione, prima["altra_id"], 6)
        resta = persone.quanti_da_guardare(connessione)
    return base.pagine.TemplateResponse(richiesta, "cassetto.html", {
        **base.comune(richiesta, "persone"),
        "coppia": prima,
        "quante": len(coppie),
        "resta": resta,
    })


DOVE_STA = {
    "volti": "SELECT v.*, f.id AS file, f.genere AS genere, f.impronta AS madre "
             "FROM volti v LEFT JOIN file_media f ON f.id = v.file_id WHERE v.id = ?",
    "corpi": "SELECT v.*, f.id AS file, f.genere AS genere, f.impronta AS madre "
             "FROM corpi v LEFT JOIN file_media f ON f.id = v.file_id WHERE v.id = ?",
    "non_volti": "SELECT v.*, f.id AS file, f.genere AS genere, f.impronta AS madre "
                 "FROM non_volti v LEFT JOIN file_media f ON f.id = v.file_id WHERE v.id = ?",
}


def _dove_sta_il_volto(volto_id: int, tabella: str = "volti") -> tuple:
    with accesso.aperto().lettura() as connessione:
        riga = uno(connessione, DOVE_STA[tabella], volto_id)
        if riga is None or riga["file"] is None:
            raise ErroreOfficina("Questa persona non c'è più nello scatto." if tabella == "corpi"
                                 else "Questo volto non c'è più.")
        percorso, mostrata = file_media.da_mostrare(connessione, riga["file"])
        riga = {**dict(riga), "impronta": mostrata or riga["madre"]}
        istante = None
        if riga["genere"] == "video":
            trovato = uno(connessione,
                          "SELECT istante_ms FROM impronte WHERE scatto_id = ? "
                          "AND fotogramma = ? AND istante_ms IS NOT NULL LIMIT 1",
                          riga["scatto_id"], riga["fotogramma"] or 0)
            istante = trovato["istante_ms"] if trovato else None
    if percorso is None:
        raise ErroreOfficina("Il file di questo volto non è sul disco.")
    return riga, percorso, istante


APERTE_TENUTE = 3

_aperte: dict[tuple, list] = {}
_lucchetto_delle_aperte = threading.Lock()

ARIA_DEL_VOLTO = 0.18
ARIA_DEL_CORPO = 0.06


def _chiave_del_ritaglio(riga, lato: int, aria: float) -> str:
    return (f"volto#{riga['impronta']}#{riga['fotogramma'] or 0}#{riga['riquadro']}#{lato}"
            f"#{aria}")


def _segno_del_ritaglio(riga, lato: int, aria: float) -> str:
    return strade_scatto.segno_di_passaggio(_chiave_del_ritaglio(riga, lato, aria))


def _apri(riga, percorso: Path, istante: int | None):
    if riga["genere"] == "video":
        from officina.immagini import fotogrammi as estrattore

        immagine = estrattore.uno(percorso, riga["fotogramma"] or 0, istante, 1600)
    else:
        immagine = lettura.copia_di_lavoro(percorso, 1600)
    if immagine is None:
        raise ErroreOfficina("Questo scatto non si è lasciato aprire.")
    immagine.load()
    return immagine


def _aperta(riga, percorso: Path, istante: int | None):
    chiave = (riga["impronta"], riga["genere"], riga["fotogramma"] or 0, istante)
    with _lucchetto_delle_aperte:
        tenuta = _aperte.pop(chiave, None)
        if tenuta is None:
            tenuta = [None, threading.Lock()]
        _aperte[chiave] = tenuta
        while len(_aperte) > APERTE_TENUTE:
            _aperte.pop(next(iter(_aperte)))
    with tenuta[1]:
        if tenuta[0] is None:
            try:
                tenuta[0] = _apri(riga, percorso, istante)
            except BaseException:
                with _lucchetto_delle_aperte:
                    if _aperte.get(chiave) is tenuta:
                        del _aperte[chiave]
                raise
        return tenuta[0], tenuta[1]


def _ritaglia_il_volto(riga, percorso: Path, istante: int | None,
                       lato: int, aria: float = ARIA_DEL_VOLTO) -> tuple[bytes, str]:
    chiave = _chiave_del_ritaglio(riga, lato, aria)
    return consegna.preparata(consegna.gia_pronte, chiave, _ritaglio_pronto, chiave, riga,
                              percorso, istante, lato, aria)


def _ritaglio_pronto(chiave: str, riga, percorso: Path, istante: int | None, lato: int,
                     aria: float) -> tuple[bytes, str]:
    archivio = accesso.aperto()
    salvato = ritagli.leggi(archivio, riga["madre"], chiave, lato)
    if salvato is not None:
        return salvato

    immagine, suo_lucchetto = _aperta(riga, percorso, istante)

    x, y, larga, alta = json.loads(riga["riquadro"])
    larghezza, altezza = immagine.size
    riquadro = (
        max(0, int((x - larga * aria) * larghezza)),
        max(0, int((y - alta * aria) * altezza)),
        min(larghezza, int((x + larga * (1 + aria)) * larghezza)),
        min(altezza, int((y + alta * (1 + aria)) * altezza)),
    )
    with suo_lucchetto:
        ritaglio = immagine.crop(riquadro)
    ritaglio.thumbnail((lato, lato))
    dati, tipo = consegna.da_immagine(ritaglio)
    ritagli.scrivi(archivio, riga["madre"], chiave, lato, dati)
    return dati, tipo


@strada.get("/volto/{volto_id}")
async def un_volto(richiesta: Request, volto_id: int, lato: int = 220):
    return await _una_faccia(richiesta, volto_id, lato, "volti")


@strada.get("/non-volto/{volto_id}")
async def un_non_volto(richiesta: Request, volto_id: int, lato: int = 220):
    return await _una_faccia(richiesta, volto_id, lato, "non_volti")


def _la_foto_intera(riga, percorso: Path, istante: int | None) -> tuple[bytes, str]:
    immagine, suo_lucchetto = _aperta(riga, percorso, istante)
    with suo_lucchetto:
        return consegna.da_immagine(immagine)


@strada.get("/volto/{volto_id}/intera")
async def la_foto_del_volto(richiesta: Request, volto_id: int):
    riga, percorso, istante = await consegna.subito(_dove_sta_il_volto, volto_id)
    fatto = await consegna.a_parte(richiesta, _la_foto_intera, riga, percorso, istante,
                                   filmato=riga["genere"] == "video")
    if fatto is None:
        return Response(status_code=404)
    dati, tipo = fatto
    return Response(content=dati, media_type=tipo, headers={"Cache-Control": "no-store"})


async def _una_faccia(richiesta: Request, volto_id: int, lato: int, tabella: str) -> Response:
    trovato = await consegna.subito(_dove_sta_il_volto, volto_id, tabella)
    if trovato is None:
        return Response(status_code=404)
    riga, percorso, istante = trovato
    misura = min(max(lato, 16), 1600)
    atteso = _segno_del_ritaglio(riga, misura, ARIA_DEL_VOLTO)
    if strade_scatto.gia_ce_l_ha(richiesta, atteso):
        return Response(status_code=304, headers={"ETag": atteso, "Cache-Control": "no-store"})
    fatto = await consegna.a_parte(richiesta, _ritaglia_il_volto, riga, percorso,
                                   istante, misura, filmato=riga["genere"] == "video",
                                   piccola=True)
    if fatto is None:
        return Response(status_code=404)
    dati, tipo = fatto
    return Response(content=dati, media_type=tipo,
                    headers={"Cache-Control": "no-store", "ETag": atteso})


@strada.get("/corpo/{corpo_id}")
async def un_corpo(richiesta: Request, corpo_id: int, lato: int = 240):
    trovato = await consegna.subito(_dove_sta_il_volto, corpo_id, "corpi")
    if trovato is None:
        return Response(status_code=404)
    riga, percorso, istante = trovato
    misura = min(max(lato, 16), 1600)
    atteso = _segno_del_ritaglio(riga, misura, ARIA_DEL_CORPO)
    if strade_scatto.gia_ce_l_ha(richiesta, atteso):
        return Response(status_code=304, headers={"ETag": atteso, "Cache-Control": "no-store"})
    fatto = await consegna.a_parte(richiesta, _ritaglia_il_volto, riga, percorso,
                                   istante, misura, ARIA_DEL_CORPO,
                                   filmato=riga["genere"] == "video", piccola=True)
    if fatto is None:
        return Response(status_code=404)
    dati, tipo = fatto
    return Response(content=dati, media_type=tipo,
                    headers={"Cache-Control": "no-store", "ETag": atteso})


@strada.post("/persone/unisci")
def unisci_gruppi_di_persone(gruppi: list[str] = Form([]), verso: str = Form("")):
    if not verso.isdecimal():
        raise ErroreOfficina("Scegli a quale persona vanno i gruppi.")
    meta = int(verso)
    da_unire = {int(g) for g in gruppi if g.isdecimal()} - {meta}
    if not da_unire:
        raise ErroreOfficina("Spunta almeno un gruppo diverso da quello in cui vanno.")
    with accesso.aperto().scrittura() as connessione:
        for persona_id in sorted(da_unire):
            persone.unisci(connessione, persona_id, meta)
    return RedirectResponse("/persone", status_code=303)


@strada.post("/persone/ignora")
def ignora_gruppi_di_persone(gruppi: Annotated[list[str] | None, Form()] = None):
    scelti = {int(g) for g in gruppi or [] if g.isdecimal()}
    if not scelti:
        raise ErroreOfficina("Spunta almeno un gruppo.")
    with accesso.aperto().scrittura() as connessione:
        persone.ignora_insieme(connessione, scelti)
    return RedirectResponse("/persone", status_code=303)


@strada.post("/api/persone/{persona_id}/nome")
def api_chiama(persona_id: int, nome: str = Form(...), unisci_a: str = Form(""),
               accetta_omonimo: str = Form("")):
    with accesso.aperto().scrittura() as connessione:
        if unisci_a.strip().isdecimal():
            fatto = persone.unisci(connessione, persona_id, int(unisci_a))
            return {"unito": True, **fatto}
        gia = persone.omonimi(connessione, nome, tranne=persona_id)
        if gia and not accetta_omonimo:
            return {"unito": False, "chiede": [
                {"persona_id": voce["id"], "nome": voce["nome"],
                 "scatti": voce["scatti"]} for voce in gia]}
        persone.chiama(connessione, persona_id, nome)
    return {"unito": False, "chiede": []}


@strada.post("/api/persone/{persona_id}/rimanda")
def api_rimanda(persona_id: int):
    with accesso.aperto().scrittura() as connessione:
        persone.rimanda(connessione, persona_id)
    return {"fatto": True}


@strada.post("/api/persone/{persona_id}/ignora")
def api_ignora(persona_id: int):
    with accesso.aperto().scrittura() as connessione:
        persone.ignora(connessione, persona_id)
    return {"fatto": True}


@strada.post("/api/persone/{persona_id}/riprendi")
def api_riprendi(persona_id: int):
    with accesso.aperto().scrittura() as connessione:
        connessione.execute("UPDATE persone SET stato = 'attiva' "
                            "WHERE id = ? AND stato <> 'congelata'", (persona_id,))
    return {"fatto": True}


@strada.post("/api/persone/non-e-lui")
def api_non_e_lui(volti: str = Form(...)):
    numeri = [int(x) for x in volti.split(",") if x.strip().isdecimal()]
    with accesso.aperto().scrittura() as connessione:
        nuova = persone.non_e_lui(connessione, numeri)
    return {"persona_id": nuova}


@strada.post("/api/persone/non-e-un-volto")
def api_non_e_un_volto(volti: str = Form(...), persona: str = Form("")):
    numeri = [int(x) for x in volti.split(",") if x.strip().isdecimal()]
    with accesso.aperto().scrittura() as connessione:
        quanti = non_volti.segna(connessione, numeri)
        vuota = (persona.isdecimal()
                 and persone.per_id(connessione, int(persona)) is None)
    foto_profilo.ripulisci(accesso.aperto())
    return {"tolti": quanti, "persona_vuota": vuota}


@strada.post("/api/persone/non-volti/{quale}/rimetti")
def api_rimetti_il_volto(quale: int):
    with accesso.aperto().scrittura() as connessione:
        volto = non_volti.rimetti(connessione, quale)
    return {"volto_id": volto}


@strada.post("/api/persone/forse/{coppia_id}")
def api_forse(coppia_id: int, risposta: str = Form(...)):
    with accesso.aperto().scrittura() as connessione:
        fatto = persone.rispondi_al_forse(connessione, coppia_id, risposta)
    return fatto


@strada.post("/api/persone/{persona_id}/dimentica")
def api_dimentica(persona_id: int):
    with accesso.aperto().scrittura() as connessione:
        fatto = persone.dimentica(connessione, persona_id)
    foto_profilo.ripulisci(accesso.aperto())
    registro.evento("persone.dimenticata")
    return fatto


@strada.post("/api/persone/raggruppa")
def api_raggruppa():
    fatto = volti_gruppi.raggruppa_nell_archivio(accesso.aperto())
    return {"detto": fatto.a_parole()}


@strada.post("/persone/trova")
def trova_i_volti():
    trova_i_volti_in(accesso.aperto())
    return RedirectResponse("/intelligenza", status_code=303)


def trova_i_volti_in(archivio) -> bool:
    manca = volti_rilevatore.cosa_manca(archivio.dove.modelli)
    if manca:
        raise ErroreOfficina(manca)
    if comune.lavoro_volti.sta_lavorando:
        return False
    if sosta.per_la_copia.aspetta(sosta.VOLTI):
        return False
    if not in_disparte.A_PARTE:
        parti_i_volti(archivio)
        return True
    if not in_disparte.lancia(comune.lavoro_volti, "volti", archivio.dove.nome,
                              "officina.web.strade.persone:volti_di_la",
                              ferma_con="officina.web.strade.persone:ferma_i_volti_di_la"):
        return False
    comune.passata_volti = in_disparte.PassataRiflessa("volti", a="volti")
    return True


def volti_di_la(archivio):
    parti_i_volti(archivio)
    return comune.lavoro_volti


def ferma_i_volti_di_la() -> None:
    if comune.passata_volti is not None:
        comune.passata_volti.ferma()


def parti_i_volti(archivio) -> None:

    manca = volti_rilevatore.cosa_manca(archivio.dove.modelli)
    if manca:
        raise ErroreOfficina(manca)
    if comune.lavoro_volti.sta_lavorando:
        return
    comune.passata_volti = volti_motore.Passata(archivio)
    passata = comune.passata_volti
    quanti = passata.quanti_mancano()
    comune.lavoro_volti.parti(lambda: _guarda_le_facce(archivio, passata), "volti")
    comune.lavoro_volti.numeri.setdefault("totale", quanti)
    comune.lavoro_volti.numeri.setdefault("fatti", 0)
    comune.lavoro_volti.numeri.setdefault("quanto_manca", "sto ancora misurando")


PASSI_DEI_VOLTI = {"volti": "Volti", "gruppi": "Gruppi delle persone"}


def _guarda_le_facce(archivio, passata) -> None:
    import time

    from officina.parole.motore import Avanzamento as Misuratore

    partito = time.monotonic()

    def al_passo(avanzamento) -> None:
        fatti = avanzamento.fatti + avanzamento.saltati
        misura = Misuratore(totale=avanzamento.totale)
        misura.letti = fatti
        if fatti >= 3:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / fatti
        passi.segna("volti", fatti, avanzamento.totale, misura.quanto_manca(),
                    volti=avanzamento.volti)

    passi = passi_mod.Passi(comune.lavoro_volti, PASSI_DEI_VOLTI,
                            lambda: {"volti": passata.quanti_mancano(), "gruppi": 1})

    def i_volti() -> None:
        passata.esegui(al_passo=al_passo)
        comune.lavoro_volti.di(passata.avanzamento.a_parole())

    def i_gruppi() -> None:
        fatto = volti_gruppi.raggruppa_nell_archivio(archivio)
        passi.segna("gruppi", 1, 1)
        comune.lavoro_volti.di(fatto.a_parole())

    passi.fai("volti", i_volti, lambda: False)
    passi.fai("gruppi", i_gruppi, lambda: False)

    if passata.avanzamento.volti == 0 and passata.avanzamento.fatti:
        from officina.volti import spiegazione

        for riga in spiegazione.perche_nessun_volto(passata, archivio.dove.nome == "finto"):
            comune.lavoro_volti.di(riga)


def _in_galleria(persona_id: int, con: int | None = None, anno: str | None = None,
                luogo: int | None = None, nodo: int | None = None,
                fuori_archivio: bool = False, evidenziati: bool = False) -> str:
    return vista.indirizzo(scatti.Filtro(
        persone=[persona_id] + ([con] if con else []),
        dal=f"{anno}-01-01" if anno else None,
        al=f"{anno}-12-31" if anno else None,
        luogo=luogo,
        nodi_e=[nodo] if nodo else [],
        fuori_archivio=fuori_archivio,
        evidenziati=evidenziati))


@strada.get("/persone/{persona_id}/in-galleria")
def vai_agli_scatti_della_persona(persona_id: int):
    with accesso.aperto().lettura() as connessione:
        if persone.per_id(connessione, persona_id) is None:
            raise ErroreOfficina("Questa persona non c'è più.")
        dove = fascicolo.dove_stanno(connessione, persona_id)["dove_guardare"]
    return RedirectResponse(_in_galleria(persona_id, **dove), status_code=303)


@strada.get("/api/persone/{persona_id}/scatti")
def api_scatti_della_persona(persona_id: int):
    with accesso.aperto().lettura() as connessione:
        voce = persone.per_id(connessione, persona_id)
        if voce is None:
            raise ErroreOfficina("Questa persona non c'è più.")
        return {"persona": voce["nome"] or "Senza nome",
                "scatti": fascicolo.scatti_uno_per_uno(connessione, persona_id)}


@strada.get("/persone/{persona_id}", response_class=HTMLResponse)
def pagina_persona(richiesta: Request, persona_id: int):
    archivio = accesso.aperto()
    foto_profilo.sistema(archivio, persona_id)
    with archivio.lettura() as connessione:
        voce = persone.per_id(connessione, persona_id)
        if voce is None:
            raise ErroreOfficina("Questa persona non c'è più.")
        chi = dict(voce)
        chi["copertina"] = persone.copertina(connessione, persona_id)
        chi["profilo"] = foto_profilo.per_la_pagina(connessione, persona_id)
        chi["volti"] = persone.volti_di(connessione, persona_id, 12)
        suo = fascicolo.di(connessione, persona_id, chi.get("nome"))
        chi["scatti"] = suo["scatti"]
        dove = fascicolo.dove_stanno(connessione, persona_id)
        numeri = fascicolo.riassunto(connessione, persona_id)
        coppie = suo["compagni"][:fascicolo.COPPIE_DA_MOSTRARE]
        insegnate = [r for r in volti_riferimento.elenco(connessione, persona_id)
                     if not str(r["da_file"]).startswith(aiuti_persona.PREFISSO)]
        imparati = aiuti.lotti(connessione, persona_id)
    return base.pagine.TemplateResponse(richiesta, "persona.html", {
        **base.comune(richiesta, "persone"),
        "chi": chi,
        "fascicolo": suo,
        "numeri": numeri,
        "coppie": coppie,
        "in_galleria": lambda **cosa: _in_galleria(persona_id, **cosa),
        "dove": dove,
        "dove_vederli": _in_galleria(persona_id, **dove["dove_guardare"]),
        "insegnate": insegnate,
        "imparati": imparati,
        "manca_il_modello": _manca_per_imparare(archivio),
        "lavoro": comune.lavoro_riferimento.come_va(),
    })


@strada.post("/persone/{persona_id}/insegna", dependencies=qui_o_portatile)
def insegna_altre_facce(persona_id: int, cartella: str = Form("")):
    base.niente_rete_scritta_a_mano(cartella)
    scritto = base.cartella_per_intero(cartella)
    if not scritto:
        raise ErroreOfficina(
            "Manca la cartella da leggere: scrivi il percorso della cartella "
            "con i suoi ritratti.")
    insegna_le_facce(accesso.aperto(), persona_id, scritto)
    return RedirectResponse(f"/persone/{persona_id}#insegna", status_code=303)


def _manca_per_imparare(archivio) -> str:
    modelli = archivio.dove.modelli
    return volti_rilevatore.cosa_manca(modelli) or corpi_rilevatore.cosa_manca(modelli)


def insegna_le_facce(archivio, persona_id: int, cartella: str) -> bool:
    manca = volti_rilevatore.cosa_manca(archivio.dove.modelli)
    if manca:
        raise ErroreOfficina(manca)
    if comune.lavoro_riferimento.sta_lavorando:
        return False
    dove = Path(cartella)
    if sosta.per_la_copia.aspetta(
            sosta.FACCE, persona_id=persona_id, cartella=str(dove)):
        return False
    comune.facce_chieste = {"persona_id": persona_id, "cartella": str(dove)}
    comune.facce_basta.clear()
    if in_disparte.A_PARTE:
        return in_disparte.lancia(
            comune.lavoro_riferimento, "riferimento", archivio.dove.nome,
            "officina.web.strade.persone:facce_di_la", (persona_id, str(dove)),
            ferma_con="officina.web.strade.persone:ferma_le_facce_di_la")
    return comune.lavoro_riferimento.parti(
        lambda: _impara_le_facce(archivio, persona_id, dove), "riferimento")


def facce_chieste() -> dict:
    return dict(comune.facce_chieste)


def ferma_le_facce(aspetta: float = lavori.ATTESA_DOPO_FERMA) -> None:
    comune.facce_basta.set()
    in_disparte.ferma("riferimento")
    comune.lavoro_riferimento.aspetta_che_finisca(aspetta)


def facce_di_la(archivio, persona_id: int, cartella: str):
    comune.facce_basta.clear()
    comune.lavoro_riferimento.parti(
        lambda: _impara_le_facce(archivio, persona_id, Path(cartella)), "riferimento")
    return comune.lavoro_riferimento


def ferma_le_facce_di_la() -> None:
    comune.facce_basta.set()


def _guarda_le_foto_date(archivio) -> None:
    lavoro = comune.lavoro_riferimento
    passata = aiuti_persona.Passata(archivio, fermato=comune.facce_basta.is_set, solo_nuove=True)

    def al_passo(avanzamento) -> None:
        lavoro.numeri = {"fatti": avanzamento.fatti + avanzamento.saltati, "totale": avanzamento.totale}

    if passata.esegui(al_passo=al_passo).totale:
        lavoro.di(passata.avanzamento.a_parole())


def _impara_le_facce(archivio, persona_id: int, cartella: Path) -> None:
    if cartella == SENZA_CARTELLA:
        _guarda_le_foto_date(archivio)
        return
    raccolto = volti_riferimento.insegna(archivio, persona_id, cartella,
                                         fermato=comune.facce_basta.is_set)
    comune.lavoro_riferimento.di(raccolto.a_parole())
    for nome in raccolto.con_piu_facce:
        comune.lavoro_riferimento.di(f"saltata «{nome}»: dentro c'è più di una faccia, "
                              "e quale sia lei lo sai solo tu")
    for nome in raccolto.senza_faccia:
        comune.lavoro_riferimento.di(f"saltata «{nome}»: non ci ho trovato nessuna faccia")
    for nome in raccolto.non_leggibili:
        comune.lavoro_riferimento.di(f"saltata «{nome}»: non si apre")


@strada.post("/api/persone/{persona_id}/aiuti")
async def api_aggiungi_aiuti_della_persona(richiesta: Request, persona_id: int):
    from officina.web.strade.luoghi import _carica

    return JSONResponse(await _carica(richiesta, a_lotti=True, persona_id=persona_id))


@strada.post("/api/persone/{persona_id}/aiuti/guarda")
def api_guarda_gli_aiuti(persona_id: int):
    return {"partito": insegna_le_facce(accesso.aperto(), persona_id, "")}


@strada.post("/api/persone/{persona_id}/aiuti/ferma")
def api_ferma_gli_aiuti(persona_id: int):
    sosta.per_la_copia.fermato_da_te(sosta.FACCE)
    ferma_le_facce()
    return {"tolte": aiuti.rinuncia(accesso.aperto(), persona_id)}


@strada.post("/api/persone/{persona_id}/imparato/togli")
def api_togli_imparato(persona_id: int, quale: Annotated[str, Body(embed=True)]):
    if not aiuti.togli_lotto(accesso.aperto(), persona_id, quale):
        raise ErroreOfficina("Questo l'avevi già tolto.")
    return {"tolto": True}


@strada.post("/persone/insegnata/{riferimento_id}/togli")
def togli_faccia_insegnata(riferimento_id: int, persona_id: int = Form(0)):
    archivio = accesso.aperto()
    with archivio.scrittura() as connessione:
        volti_riferimento.dimentica(connessione, riferimento_id)
    return RedirectResponse(f"/persone/{persona_id}#insegna", status_code=303)


@strada.get("/api/riferimento")
def api_riferimento():
    aspetta = sosta.per_la_copia.aspetta_la_copia(sosta.FACCE)
    return JSONResponse({**comune.lavoro_riferimento.come_va(), "aspetta_la_copia": aspetta})


@strada.post("/persone/trova/ferma")
def ferma_i_volti():
    sosta.per_la_copia.fermato_da_te(sosta.VOLTI)
    ferma_la_ricerca_dei_volti()
    return RedirectResponse("/intelligenza", status_code=303)


def ferma_la_ricerca_dei_volti(aspetta: float = lavori.ATTESA_DOPO_FERMA) -> None:
    if comune.passata_volti is not None:
        comune.passata_volti.ferma()
    comune.lavoro_volti.aspetta_che_finisca(aspetta)


@strada.get("/api/volti")
def api_volti():
    aspetta = sosta.per_la_copia.aspetta_la_copia(sosta.VOLTI)
    return JSONResponse({**comune.lavoro_volti.come_va(), "aspetta_la_copia": aspetta})
