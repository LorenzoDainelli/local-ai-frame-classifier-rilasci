from __future__ import annotations

import time

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import RedirectResponse

from officina import avvisi, registro
from officina.archivio import accesso
from officina.web import blocco, coda_ritocco, in_disparte, proposte_a_parte, prova_sul_video, sosta
from officina.web import miglioramento as miglioramento_web
from officina.web import sincronia as sincronia_web
from officina.web import telefono as telefono_web
from officina.web.strade import base, comune, importazione

strada = APIRouter()


@strada.post("/ambito/{zona}")
def scegli_l_ambito(zona: str, gruppo: str = Form(""), dove: str = Form("")):
    from officina.importazione import gruppi

    if zona not in gruppi.ZONE:
        return RedirectResponse("/", status_code=303)
    gruppo_id = int(gruppo) if gruppo.isdecimal() else None
    with accesso.aperto().scrittura() as connessione:
        gruppi.ricorda(connessione, zona, gruppo_id)
    return RedirectResponse(base.torna_a(dove, "/"), status_code=303)


def _tutti_i_lavori() -> list:
    fuori = [comune.lavoro_impronte_passata, comune.lavoro_modelli, comune.lavoro_volti,
             comune.lavoro_corpi, comune.lavoro_chi_e,
             comune.lavoro_parole, comune.lavoro_riferimento, comune.lavoro_raccolta,
             comune.lavoro_copia_video, comune.lavoro_doppioni, comune.lavoro_raddrizza,
             comune.lavoro_date, comune.lavoro_macchine, comune.lavoro_fps,
             telefono_web.in_corso.lavoro, sincronia_web.in_corso.lavoro,
             comune.lavoro_qualita, comune.lavoro_copie_piccole, comune.lavoro_ia]
    ritocchi = coda_ritocco.il_lavoro()
    if ritocchi is not None:
        fuori.append(ritocchi)
    return fuori


_DOVE_SI_GUARDA = {
    "le impronte": "/intelligenza", "i modelli": "/impostazioni#salute", "i volti": "/intelligenza",
    "i corpi": "/intelligenza", "chi è senza volto": "/intelligenza", "l'intelligenza artificiale": "/intelligenza",
    "i doppioni": "/doppioni", "il travaso": "/telefono", "la sincronizzazione": "/sincronia",
    "le scritte nelle foto": "/intelligenza", "le facce insegnate": "/persone",
    "le foto raccolte in un posto solo": "/importazione", "la copia del video": "/miglioramento",
    "il controllo degli scatti": "/miglioramento#qualita", "ritocchi": "/ritocco",
    "le copie piccole dei video": "/stato",
}


_NOMI_BELLI = {"ritocchi": "Ritocco", "importazione": "L'aggiunta delle foto", "ritocco": "Ritocca", "miglioramento": "Miglioramento",
               "gara_video": "La gara di «Togli»",
               "modelli_togli": "I modelli per «Togli»", "stampa_veloce": "Le foto a parte",
               "le copie piccole dei video": "Anteprime dei video"}


def _nome_bello(cosa: str) -> str:
    if cosa in _NOMI_BELLI:
        return _NOMI_BELLI[cosa]
    return (cosa[0].upper() + cosa[1:]) if cosa else cosa


IN_ATTESA = "in attesa della scheda"


@strada.post("/api/sei-qui")
def sei_qui(richiesta: Request):
    blocco.guardia.usato_adesso(blocco.chi_e(richiesta))
    return Response(status_code=204)


@strada.get("/api/avvisi")
def api_avvisi(dopo: int = 0):
    ultimo, nuovi = avvisi.dopo(dopo)
    return {"ultimo": ultimo, "giro": avvisi.GIRO,
            "avvisi": [{"numero": uno["numero"], "titolo": _nome_bello(uno["cosa"]),
                        "testo": (f"Si è fermato: {uno['guasto']}" if uno["guasto"]
                                  else f"Ha finito, dopo {uno['minuti']} minuti.")}
                       for uno in nuovi]}


def _a_parole(un_lavoro, numeri: dict) -> str:
    if numeri.get("in_attesa_della_scheda"):
        return IN_ATTESA
    if un_lavoro is comune.lavoro_copie_piccole and numeri.get("da_scaricare"):
        return f"{numeri['scaricati']} di {numeri['da_scaricare']}"
    return ""


@strada.get("/api/in-corso")
def api_in_corso():
    fuori: list[dict] = []
    if comune.lavoro is not None and comune.lavoro.sta_lavorando:
        stato = importazione.motore_attuale().stato()
        fuori.append({"nome": "Aggiungo le foto", "dove": "/importazione",
                      "percento": int(stato.percentuale or 0),
                      "detto": f"{stato.fatti} di {stato.totale}" if stato.totale else ""})
    for un_lavoro in _tutti_i_lavori():
        if not un_lavoro.sta_lavorando or un_lavoro is comune.lavoro_ia:
            continue
        numeri = un_lavoro.numeri
        fuori.append({"nome": _nome_bello(un_lavoro.cosa),
                      "dove": _DOVE_SI_GUARDA.get(un_lavoro.cosa, "/impostazioni#dettagli"),
                      "percento": numeri.get("percento"),
                      "detto": _a_parole(un_lavoro, numeri)})
    miglioratore = getattr(miglioramento_web, "_miglioratore", None)
    if miglioratore is not None and miglioratore.lavoro.sta_lavorando:
        aspetta = miglioratore.lavoro.numeri.get("in_attesa_della_scheda")
        fuori.append({"nome": "Miglioramento", "dove": "/miglioramento",
                      "percento": None, "detto": IN_ATTESA if aspetta else ""})
    return {"lavori": fuori}


def lavori_in_corso() -> list[str]:
    nomi = [un_lavoro.cosa for un_lavoro in _tutti_i_lavori()
            if un_lavoro.sta_lavorando
            and un_lavoro not in (comune.lavoro_ia, comune.lavoro_copie_piccole)]
    if comune.lavoro is not None and comune.lavoro.sta_lavorando:
        nomi.insert(0, "l'importazione")
    return nomi


def si_spostano_i_file() -> bool:
    return any(un_lavoro.sta_lavorando for un_lavoro in (
        comune.lavoro_raccolta, comune.lavoro_copia_video, comune.lavoro_raddrizza,
        telefono_web.in_corso.lavoro, sincronia_web.in_corso.lavoro))


def disco_occupato() -> bool:
    if lavori_in_corso():
        return True
    if comune.lavoro_ia is not None and comune.lavoro_ia.sta_lavorando:
        return True
    miglioratore = getattr(miglioramento_web, "_miglioratore", None)
    return miglioratore is not None and miglioratore.lavoro.sta_lavorando


def ferma_tutto(entro: float = 5.0) -> None:
    from officina.impronte import rifacimento

    rifacimento.del_programma.smetti()
    proposte_a_parte.ferma()
    sosta.per_la_copia.smetti(entro)
    try:
        prova_sul_video.ferma_alla_chiusura(entro)
    except Exception as guasto:
        registro.errore("chiusura.prova_non_fermata", **registro.dove_si_e_rotto(guasto))
    comune.raddrizza_basta.set()
    comune.date_basta.set()
    comune.macchine_basta.set()
    comune.fps_basta.set()
    comune.ferma_la_qualita.set()
    try:
        if base.la_porta().chiusura is None:
            base.la_porta().chiudi()
    except Exception as guasto:
        registro.errore("chiusura.porta_non_chiusa", **registro.dove_si_e_rotto(guasto))
    comune.fila_ia["fermata"] = True
    try:
        coda_ritocco.ferma()
    except Exception as guasto:
        registro.errore("chiusura.ritocco_non_fermato", **registro.dove_si_e_rotto(guasto))
    in_disparte.ferma_tutti()
    for passata in (comune.coda_impronte, comune.passata_volti, comune.passata_corpi,
                    comune.passata_parole,
                    comune.passata_doppioni):
        if passata is None:
            continue
        try:
            passata.ferma()
        except Exception as guasto:
            registro.errore("chiusura.passata_non_fermata", **registro.dove_si_e_rotto(guasto))
    try:
        telefono_web.in_corso.ferma()
    except Exception as guasto:
        registro.errore("chiusura.travaso_non_fermato", **registro.dove_si_e_rotto(guasto))
    scadenza = time.monotonic() + entro
    if comune.lavoro is not None:
        try:
            comune.lavoro.ferma(0)
        except Exception as guasto:
            registro.errore("chiusura.importazione_non_fermata",
                            **registro.dove_si_e_rotto(guasto))
        if comune.lavoro._filo is not None:
            comune.lavoro._filo.join(timeout=max(0.0, scadenza - time.monotonic()))
    for un_lavoro in _tutti_i_lavori():
        if un_lavoro is not None:
            un_lavoro.aspetta_che_finisca(max(0.0, scadenza - time.monotonic()))
    in_disparte.chiudi(max(0.0, scadenza - time.monotonic()))
