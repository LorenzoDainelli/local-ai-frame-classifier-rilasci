from __future__ import annotations

import threading

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from officina.archivio import accesso
from officina.errori import ErroreOfficina
from officina.immagini import consegna
from officina.web.strade import base

strada = APIRouter()

SENZA_CACHE = {"Cache-Control": "no-store"}
BASE = "/api/prova-oggetti-imparati"

_prova = None
_serratura = threading.Lock()


def la_prova(archivio):
    global _prova
    from officina.corpi import prova_oggetti_imparati

    with _serratura:
        if _prova is not None and _prova.archivio is archivio:
            return _prova
        if _prova is not None:
            _prova.ferma()
        _prova = prova_oggetti_imparati.ProvaOggettiImparati(archivio)
        return _prova


@strada.get("/prova-oggetti-imparati", response_class=HTMLResponse)
def pagina(richiesta: Request):
    return base.pagine.TemplateResponse(richiesta, "prova_oggetti_imparati.html",
                                        base.comune(richiesta, "banco-prove"))


def _stato() -> dict:
    return la_prova(accesso.aperto()).come_va()


def _avvia() -> dict:
    prova = la_prova(accesso.aperto())
    prova.parti()
    return prova.come_va()


def _ferma() -> dict:
    prova = la_prova(accesso.aperto())
    prova.ferma(2.0)
    return prova.come_va()


def _dettagli() -> dict:
    return {"testo": la_prova(accesso.aperto()).dettagli()}


async def _risposta(fai) -> JSONResponse:
    try:
        return JSONResponse(await consegna.subito(fai), headers=SENZA_CACHE)
    except ErroreOfficina as errore:
        return JSONResponse({"messaggio": errore.messaggio}, status_code=409)


@strada.get(BASE)
async def api_stato():
    return await _risposta(_stato)


@strada.post(f"{BASE}/avvia")
async def api_avvia():
    return await _risposta(_avvia)


@strada.post(f"{BASE}/ferma")
async def api_ferma():
    return await _risposta(_ferma)


@strada.get(f"{BASE}/dettagli")
async def api_dettagli():
    return await _risposta(_dettagli)
