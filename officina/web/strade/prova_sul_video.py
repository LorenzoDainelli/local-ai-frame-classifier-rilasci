from __future__ import annotations

import time

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from officina.archivio import accesso
from officina.errori import ErroreOfficina
from officina.immagini import consegna
from officina.web import prova_sul_video
from officina.web.strade import base

strada = APIRouter()

SENZA_CACHE = {"Cache-Control": "no-store"}
BASE = "/api/prova-sul-video"
ASPETTA_IL_VIDEO = 0.5
MASSIMO_IN_CODA = 500


def _la_prova():
    return prova_sul_video.la_prova(accesso.aperto())


@strada.get("/prova-sul-video", response_class=HTMLResponse)
def pagina(richiesta: Request):
    return base.pagine.TemplateResponse(richiesta, "prova_sul_video.html",
                                        base.comune(richiesta, "banco-prove"))


def _stato() -> dict:
    return _la_prova().come_va()


def _intero(valore) -> int:
    if isinstance(valore, bool) or not isinstance(valore, int):
        raise TypeError
    return valore


def _la_voce(dati) -> tuple[int, int]:
    if not isinstance(dati, dict):
        raise TypeError
    file_id = _intero(dati.get("file_id"))
    chiave = _intero(dati.get("chiave"))
    if file_id < 1 or chiave == 0:
        raise ValueError
    return file_id, chiave


def _avvia(dati: dict) -> dict:
    voci = dati.get("voci", [dati])
    if not isinstance(voci, list) or not 1 <= len(voci) <= MASSIMO_IN_CODA:
        raise ValueError
    scelte = [_la_voce(voce) for voce in voci]
    prova = _la_prova()
    if len(scelte) == 1:
        file_id, chiave = scelte[0]
        prove = [(file_id, chiave, _trova_il_video(file_id))]
    else:
        prove = [(file_id, chiave, _quando_tocca(file_id)) for file_id, chiave in scelte]
    prova.metti_in_coda(prove)
    return prova.come_va()


def _togli(dati: dict) -> dict:
    prova = _la_prova()
    prova.togli_dalla_coda(*_la_voce(dati))
    return prova.come_va()


def _trova_il_video(file_id: int):
    from officina.web.strade import sagome as sagome_strade

    try:
        return sagome_strade._video_pronto(file_id)
    except ErroreOfficina:
        return _da_preparare(file_id)


def _quando_tocca(file_id: int):

    def trova(controlla) -> tuple:
        video = _trova_il_video(file_id)
        return video(controlla) if callable(video) else video

    return trova


def _da_preparare(file_id: int):
    from officina.web import seguire
    from officina.web.strade import ritocco as ritocco_strade
    from officina.web.strade import ritocco_video

    try:
        cartella = ritocco_strade._cartella_di_sam3()
        _, percorso, chiave = ritocco_video._il_video(file_id)
        seguire.inseguitore.prepara(file_id, cartella, chiave, percorso)
    except ErroreOfficina as errore:
        raise ErroreOfficina(f"{prova_sul_video.VIDEO_NON_PRONTO} {errore.messaggio}",
                             codice="prova_sul_video_non_pronto") from errore

    def aspetta(controlla) -> tuple:
        while True:
            controlla()
            stato = seguire.inseguitore.video(file_id)
            if stato.get("chiave") == chiave and stato.get("stato") == seguire.PRONTO:
                return cartella, percorso, chiave, stato
            if stato.get("stato") != seguire.IN_PREPARAZIONE or stato.get("chiave") != chiave:
                raise ErroreOfficina(
                    f"{prova_sul_video.VIDEO_NON_PRONTO} {stato.get('guasto') or ''}".strip(),
                    codice="prova_sul_video_non_pronto")
            time.sleep(ASPETTA_IL_VIDEO)

    return aspetta


def _ferma() -> dict:
    prova = _la_prova()
    prova.ferma(2.0)
    return prova.come_va()


def _svuota() -> dict:
    prova = _la_prova()
    prova.svuota()
    return prova.come_va()


def _dettagli() -> dict:
    return {"testo": _la_prova().dettagli()}


async def _risposta(fai, *argomenti) -> JSONResponse:
    try:
        return JSONResponse(await consegna.subito(fai, *argomenti), headers=SENZA_CACHE)
    except ErroreOfficina as errore:
        return JSONResponse({"messaggio": errore.messaggio}, status_code=409)
    except (TypeError, ValueError):
        return JSONResponse({"messaggio": "Richiesta non valida."}, status_code=400)


@strada.get(BASE)
async def api_stato():
    return await _risposta(_stato)


async def _con_i_dati(fai, richiesta: Request) -> JSONResponse:
    try:
        dati = await richiesta.json()
    except ValueError:
        dati = None
    if not isinstance(dati, dict):
        return JSONResponse({"messaggio": "Richiesta non valida."}, status_code=400)
    return await _risposta(fai, dati)


@strada.post(f"{BASE}/avvia")
async def api_avvia(richiesta: Request):
    return await _con_i_dati(_avvia, richiesta)


@strada.post(f"{BASE}/togli")
async def api_togli(richiesta: Request):
    return await _con_i_dati(_togli, richiesta)


@strada.post(f"{BASE}/ferma")
async def api_ferma():
    return await _risposta(_ferma)


@strada.post(f"{BASE}/svuota")
async def api_svuota():
    return await _risposta(_svuota)


@strada.get(f"{BASE}/dettagli")
async def api_dettagli():
    return await _risposta(_dettagli)
