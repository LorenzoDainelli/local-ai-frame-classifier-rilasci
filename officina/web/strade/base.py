from __future__ import annotations

import ipaddress
import json
import re
import threading
import time
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from officina import forziere, registro
from officina.errori import ErroreOfficina
from officina.archivio import accesso, chiusura, memoria
from officina.archivio.database import ora_a_parole, uno
from officina.doppioni import decisioni as doppioni_decisioni
from officina.modello import etichette, scatti, segnalazioni
from officina.web import giro, sfoglia
from officina.modello.scatti import Filtro
from officina.web import in_prova, statici_timbrati, vista
from officina import istruzioni
from officina.programma import aspetto, novita


CARTELLA = Path(__file__).parent.parent
pagine = Jinja2Templates(directory=str(CARTELLA / "templates"))

pagine.env.filters["numero"] = vista.numero_a_parole
pagine.env.filters["ora_di_qui"] = ora_a_parole
pagine.env.filters["senza_regole"] = vista.senza_regole
pagine.env.filters["maiuscola"] = lambda testo: (testo[:1].upper() + testo[1:]) if testo else testo
pagine.env.filters["righe_del_pannello"] = lambda dentro: Markup(
    re.sub(r"<p(?:\s[^>]*)?>", '<span class="pannello-riga">', str(dentro)).replace("</p>", "</span>"))
FOGLI_DELLE_SCHERMATE = (
    "comune",
    "benvenuto",
    "miglioramento",
    "galleria",
    "scatto",
    "importazione",
    "telefono",
    "misura",
    "stato",
    "etichetta",
    "taglio",
    "impostazioni",
    "albero",
    "persone",
    "luoghi",
    "schermo",
    "doppioni",
    "aspetto",
    "lavoro",
    "sistemare",
    "senza_data",
    "intelligenza",
    "in3d",
    "tempo",
    "ritocca",
    "gara120",
)
pagine.env.globals["fogli_delle_schermate"] = FOGLI_DELLE_SCHERMATE
pagine.env.globals["istruzioni_motori"] = istruzioni.motori_in_una_riga
pagine.env.globals["statico"] = statici_timbrati.statico
pagine.env.globals["mappa_dei_moduli"] = statici_timbrati.mappa_dei_moduli
_novita_aperte = threading.Event()


def laboratorio_visibile() -> bool:
    from officina.programma import aggiornamenti

    return aggiornamenti.canale_attuale() != aggiornamenti.FINALE


def comune(richiesta: Request, qui: str = "") -> dict:
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        conti_barra = conti_della_barra(connessione)
    quanti_scatti = conti_barra["totale"]
    prova = in_prova.adesso() if archivio.di_prova else None
    vere = aspetto.leggi()
    scelte = {**vere, **prova.scelte} if prova else vere
    da_leggere = novita.da_leggere()
    apri_le_novita = bool(da_leggere) and not prova and not _novita_aperte.is_set()
    if apri_le_novita:
        _novita_aperte.set()
    return {
        "request": richiesta,
        "qui": qui,
        "laboratorio": laboratorio_visibile(),
        "aspetto": scelte,
        "aspetto_vero": vere,
        "sto_provando": prova,
        "attributi_aspetto": aspetto.attributi_html(scelte),
        "novita_da_leggere": len(da_leggere),
        "novita_voci": novita.per_la_pagina(da_leggere),
        "novita_apri": apri_le_novita,
        "impostazioni": archivio.tutte_le_impostazioni(),
        "archivio_nome": archivio.dove.nome,
        "dopo_la_chiusura": None if archivio.di_prova else chiusura.da_dire(archivio.dove),
        "totale_scatti": quanti_scatti,
        "barra": barra_di_navigazione(qui, quanti_scatti, conti_barra),
        "voce_attiva": _DOVE_STA.get(qui, ""),
        "da_guardare": conti_barra["da_guardare"],
        "giro": giro.stato,
        "giro_passo": giro.stato.passo_adesso(),
        "giro_quanti": len(giro.PASSI),
        "giro_tasti": giro.TASTI_DA_RICORDARE,
        "forziere_acceso": forziere.per(archivio.dove).acceso,
        "da_questo_computer": e_questo_computer(richiesta),
        "comanda": qui_o_dal_portatile(richiesta),
        "sfoglia_nella_pagina": dal_portatile(),
        "si_puo_sfogliare": (
            bool(richiesta.client)
            and ipaddress.ip_address(richiesta.client.host).is_loopback
            and not dal_portatile()
            and sfoglia.si_puo()),
        "aspetta_il_portatile": (
            bool(richiesta.client)
            and ipaddress.ip_address(richiesta.client.host).is_loopback
            and not dal_portatile()
            and la_porta().aperta),
    }


_DOVE_STA = {
    "galleria": "foto",
    "persone": "foto",
    "luoghi": "foto",
    "tempo": "foto",
    "scatto": "foto",
    "lavoro": "officina",
    "officina": "officina",
    "importazione": "officina",
    "intelligenza": "officina",
    "sistemare": "officina",
    "elenchi": "officina",
    "doppioni": "officina",
    "miglioramento": "officina",
    "ritocco": "officina",
    "senza-data": "officina",
    "albero": "archivio",
    "stato": "archivio",
    "banco": "archivio",
    "impostazioni": "impostazioni",
    "banco-prove": "archivio",
    "telefono": "collegamenti",
    "sincronia": "collegamenti",
    "fuori": "collegamenti",
}


_conti_tenuti = memoria.Ricordo("i conti della barra")


def conti_della_barra(connessione) -> dict:
    return _conti_tenuti.prendi(connessione, lambda: _conta_la_barra(connessione))


def _conta_la_barra(connessione) -> dict:
    def quanti(sql: str) -> int:
        riga = uno(connessione, sql)
        return riga["q"] if riga else 0

    non_importati = quanti("SELECT count(*) AS q FROM non_importati")
    coppie = quanti("SELECT count(*) AS q FROM segnalazioni "
                    "WHERE tipo = 'coppia_incerta' AND risolta = 0")
    spariti = quanti(
        "SELECT count(DISTINCT p.file_id) AS q FROM percorsi p "
        "WHERE p.presente = 0 AND NOT EXISTS (SELECT 1 FROM percorsi q "
        "WHERE q.file_id = p.file_id AND q.presente = 1)")

    messi_da_parte = segnalazioni.quante(connessione, segnalazioni.NON_SI_APRE)

    return {
        "totale": quanti("SELECT count(*) AS q FROM scatti "
                          "WHERE fuori_archivio = 0 AND evidenziato = 0"),
        "persone": quanti("SELECT count(*) AS q FROM persone WHERE stato = 'attiva'"),
        "luoghi": quanti("SELECT count(*) AS q FROM posti WHERE stato = 'attivo'"),
        "senza_etichetta": etichette.quanti_senza_etichetta(connessione),
        "da_rivedere": quanti("SELECT count(*) AS q FROM migliorie "
                              "WHERE stato = 'da_rivedere'"),
        "ritocchi_da_rivedere": quanti("SELECT count(*) AS q FROM ritocchi_lavori "
                                       "WHERE stato = 'da_rivedere'"),
        "da_guardare": (non_importati + coppie + spariti + messi_da_parte
                        + scatti.conta(connessione, Filtro(senza_data=True))),
        "doppioni": doppioni_decisioni.il_conto(connessione)["restano"],
    }


def barra_di_navigazione(qui: str, totale_scatti: int, conti: dict) -> list[dict]:
    voce_attiva = _DOVE_STA.get(qui, "")

    def stanza(dove: str, nome: str, icona: str, conto: int | None = None,
               chiama: bool = False, tasto: str = "") -> dict:
        return {"dove": dove, "nome": nome, "icona": icona, "conto": conto,
                "chiama": bool(chiama and conto), "tasto": tasto,
                "qui": (dove == qui or dove.lstrip("/") == qui
                        or (dove == "/" and qui == "galleria")
                        or (dove == "/sistemare" and qui in ("doppioni", "elenchi", "senza-data")))}

    def sezione(chiave: str, nome: str, icona: str, dove: str, stanze: list[dict]) -> dict:
        return {"chiave": chiave, "nome": nome, "icona": icona, "dove": dove,
                "qui": voce_attiva == chiave, "stanze": stanze,
                "chiama": any(s["chiama"] for s in stanze)}

    foto = [
        stanza("/", "Galleria", "foto", totale_scatti),
        stanza("/persone", "Persone", "persone", conti["persone"]),
        stanza("/luoghi", "Luoghi", "luoghi", conti["luoghi"]),
        stanza("/tempo", "Tempo e mappa", "calendario"),
    ]
    da_sistemare = conti["da_guardare"] + conti.get("doppioni", 0)
    lavoro_stanze = [
        stanza("/importazione", "Aggiungi scatti", "aggiungi"),
        stanza("/intelligenza", "Intelligenza artificiale", "chip"),
        stanza("/sistemare", "Da sistemare", "controlla", da_sistemare or None,
               chiama=True),
        stanza("/officina", "Etichetta", "etichetta", conti["senza_etichetta"]),
        stanza("/miglioramento", "Miglioramento", "migliora", conti["da_rivedere"] or None,
               chiama=True),
        stanza("/ritocco", "Ritocco", "quadretti", conti.get("ritocchi_da_rivedere") or None,
               chiama=True),
    ]
    archivio_stanze = [
        stanza("/albero", "Albero dei nodi", "albero", tasto="A"),
        stanza("/stato", "Stato", "stato"),
    ]
    if laboratorio_visibile():
        archivio_stanze.append(stanza("/banco-prove", "Banco prove", "sfida"))
    collegamenti = [
        stanza("/fuori", "Dispositivi", "telefono"),
    ]
    return [
        sezione("foto", "Foto", "foto", "/", foto),
        sezione("officina", "Lavoro", "etichetta", "/lavoro", lavoro_stanze),
        sezione("archivio", "Archivio", "albero", "/stato", archivio_stanze),
        sezione("collegamenti", "Collegamenti", "collega", "/fuori", collegamenti),
        sezione("impostazioni", "Impostazioni", "impostazioni", "/impostazioni", []),
    ]


_da_ricordare: dict[str, object] = {}
_da_ricordare_lucchetto = threading.Lock()


def ricorda(archivio, chiave: str, valore) -> None:
    if archivio.di_prova:
        archivio.salva_stato(chiave, valore)
        return
    with _da_ricordare_lucchetto:
        _da_ricordare[chiave] = valore

    def salva() -> None:
        try:
            with archivio.scrittura():
                with _da_ricordare_lucchetto:
                    if chiave not in _da_ricordare:
                        return
                    ultimo = _da_ricordare.pop(chiave)
                archivio.salva_stato(chiave, ultimo)
        except Exception as guasto:
            registro.errore("pagine.ricordo_non_scritto", chiave=chiave,
                            **registro.dove_si_e_rotto(guasto))

    threading.Thread(target=salva, daemon=True).start()


def ricorda_il_filtro(archivio, parametri) -> None:
    ricorda(archivio, "ultimo_filtro", parametri)


DOVE_SI_PUO_TORNARE = (
    "/officina",
    "/benvenuto", "/benvenuto/chiave", "/benvenuto/modelli", "/benvenuto/cartella",
    "/benvenuto/lavoro", "/benvenuto/pronto",
    "/impostazioni", "/impostazioni#c6", "/impostazioni#tasti",
    "/persone", "/stato", "/stato#salute", "/stato#misura", "/banco-prove",
    "/banco-prove#misura",
    "/sistemare", "/sistemare#doppioni", "/intelligenza", "/miglioramento", "/ritocco",
    "/lavoro",
)


def torna_a(dove_torno: str, altrimenti: str) -> str:
    return dove_torno if dove_torno in DOVE_SI_PUO_TORNARE else altrimenti


def dove_torna(richiesta: Request, altrimenti: str) -> str:
    da = urlsplit(richiesta.headers.get("referer", ""))
    if not da.path or da.path.startswith("/prova/"):
        return altrimenti
    return percorso_interno(da.path + (f"?{da.query}" if da.query else ""), altrimenti)


def percorso_interno(scritto: str, altrimenti: str = "/") -> str:
    if (not scritto.startswith("/") or scritto.startswith("//") or "\\" in scritto
            or any(ord(segno) < 32 or ord(segno) == 127 for segno in scritto)):
        return altrimenti
    return scritto


def dal_portatile() -> bool:
    from officina import schermo

    return schermo.dal_portatile()


NON_DA_QUI = "Questa scelta si fa dal computer dove gira il programma."


def e_questo_computer(richiesta: Request) -> bool:
    if not richiesta.client:
        return False
    try:
        e_locale = ipaddress.ip_address(richiesta.client.host).is_loopback
    except ValueError:
        return False
    return e_locale and not dal_portatile()


def solo_da_questo_computer(richiesta: Request) -> None:
    if not e_questo_computer(richiesta):
        registro.avviso("web.scelta_non_da_questo_computer")
        raise HTTPException(status_code=403, detail=NON_DA_QUI)


def qui_o_dal_portatile(richiesta: Request) -> bool:
    return e_questo_computer(richiesta) or dal_portatile()


def solo_qui_o_dal_portatile(richiesta: Request) -> None:
    if not qui_o_dal_portatile(richiesta):
        registro.avviso("web.scelta_non_da_questo_computer")
        raise HTTPException(status_code=403, detail=NON_DA_QUI)


NO_AL_PERCORSO_DI_RETE = (
    "Un percorso di rete come «\\\\server\\cartella» non si scrive a mano: "
    "chi lo legge può farsi consegnare le credenziali di Windows. "
    "Collega la cartella come un disco (per esempio Z:) e scrivi quello.")

_scelte_col_selettore: set[str] = set()


def ricorda_la_scelta_del_selettore(percorso: str) -> None:
    _scelte_col_selettore.add(percorso)


def e_un_percorso_di_rete(percorso: str) -> bool:
    return percorso.strip().strip('"')[:2] in ("\\\\", "//", "\\/", "/\\")


def e_di_rete_e_non_scelto(percorso: str) -> bool:
    return e_un_percorso_di_rete(percorso) and percorso.strip() not in _scelte_col_selettore


def la_porta():
    from officina.schermo.porta import porta

    return porta


def dati_dello_spazio(archivio) -> dict:
    from officina.archivio import spazio

    contato = spazio.ricordato(archivio.dove.miniature, archivio.dove.database)
    if contato is None:
        return {"pronto": False, "sta_contando": True}
    minuti = int((time.time() - contato.contato_il) // 60)
    tutti = max(1, contato.byte_tutti)
    return {
        "pronto": True,
        "sta_contando": spazio.sta_contando(archivio.dove.miniature),
        "quante": contato.quante,
        "miniature": vista.peso_a_parole(contato.byte_miniature),
        "video": vista.peso_a_parole(contato.byte_video),
        "archivio": vista.peso_a_parole(contato.byte_archivio),
        "tutti": vista.peso_a_parole(contato.byte_tutti),
        "quota_miniature": round(contato.byte_miniature * 100 / tutti, 1),
        "quota_video": round(contato.byte_video * 100 / tutti, 1),
        "quota_archivio": round(contato.byte_archivio * 100 / tutti, 1),
        "quando": ("adesso" if minuti < 1 else
                   "un minuto fa" if minuti == 1 else f"{minuti} minuti fa"),
    }


def ambito_della_pagina(archivio, zona: str) -> dict:
    from officina.importazione import gruppi

    with archivio.lettura() as connessione:
        return {"gruppi_ambito": [dict(g) for g in gruppi.elenco(connessione)],
                "gruppo_ambito": gruppi.scelto(connessione, zona)}


def coppie_da_rimettere(coppie: str) -> list[tuple[int, int | None]]:
    elenco = json.loads(coppie)
    if not isinstance(elenco, list):
        raise ValueError(coppie)
    fuori = []
    for voce in elenco:
        padre = voce.get("genitore_id")
        fuori.append((int(voce["nodo_id"]), None if padre is None else int(padre)))
    return fuori


DA_DIRE_PER_INTERO = ("La cartella va scritta per intero, dalla lettera del disco in poi "
                      "(per esempio D:\\Foto), oppure scelta con «Sfoglia».")


def cartella_per_intero(scritto: str) -> str:
    testo = (scritto or "").strip().strip('"')
    if testo and not (Path(testo).expanduser().is_absolute()
                      or PureWindowsPath(testo).is_absolute()):
        raise ErroreOfficina(DA_DIRE_PER_INTERO)
    return testo
