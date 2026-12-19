from __future__ import annotations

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


def _avvia(dati: dict) -> dict:
    from officina.web.strade import sagome as sagome_strade

    file_id = _intero(dati.get("file_id"))
    chiave = _intero(dati.get("chiave"))
    if file_id < 1 or chiave == 0:
        raise ValueError
    prova = _la_prova()
    try:
        video = sagome_strade._video_pronto(file_id)
    except ErroreOfficina as errore:
        raise ErroreOfficina(prova_sul_video.VIDEO_NON_PRONTO,
                             codice="prova_sul_video_non_pronto") from errore
    prova.parti(file_id, chiave, video)
    return prova.come_va()


def _ferma() -> dict:
    prova = _la_prova()
    prova.ferma(2.0)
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


@strada.post(f"{BASE}/avvia")
async def api_avvia(richiesta: Request):
    try:
        dati = await richiesta.json()
    except ValueError:
        dati = None
    if not isinstance(dati, dict):
        return JSONResponse({"messaggio": "Richiesta non valida."}, status_code=400)
    return await _risposta(_avvia, dati)


@strada.post(f"{BASE}/ferma")
async def api_ferma():
    return await _risposta(_ferma)


@strada.get(f"{BASE}/dettagli")
async def api_dettagli():
    return await _risposta(_dettagli)
