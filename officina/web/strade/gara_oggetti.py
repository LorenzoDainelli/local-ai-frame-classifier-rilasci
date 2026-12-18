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
MASSIMO_SCATTI = 500

_gara = None
_serratura = threading.Lock()


def la_gara(archivio):
    global _gara
    from officina.corpi import gara_oggetti

    with _serratura:
        if _gara is not None and _gara.archivio is archivio:
            return _gara
        if _gara is not None:
            _gara.ferma()
        _gara = gara_oggetti.GaraOggetti(archivio)
        return _gara


def _errore(errore: ErroreOfficina) -> JSONResponse:
    return JSONResponse({"messaggio": errore.messaggio}, status_code=409)


def _sbagliata() -> JSONResponse:
    return _errore(ErroreOfficina("Scelta sconosciuta.", codice="gara_oggetti_scelta"))


async def _dati(richiesta: Request) -> dict:
    try:
        dati = await richiesta.json()
    except (ValueError, TypeError, AttributeError):
        return {}
    return dati if isinstance(dati, dict) else {}


def _intero(valore) -> int | None:
    return valore if isinstance(valore, int) and not isinstance(valore, bool) else None


def _interi(valore, massimo: int) -> list[int] | None:
    if not isinstance(valore, list) or len(valore) > massimo:
        return None
    fuori = [_intero(v) for v in valore]
    return None if any(v is None for v in fuori) else fuori


@strada.get("/gara-oggetti", response_class=HTMLResponse)
def pagina(richiesta: Request):
    return base.pagine.TemplateResponse(richiesta, "gara_oggetti.html",
                                        base.comune(richiesta, "banco-prove"))


def _fai(nome: str, *argomenti):
    gara = la_gara(accesso.aperto())
    esito = getattr(gara, nome)(*argomenti)
    return esito if isinstance(esito, dict) else gara.come_va()


async def _risposta(nome: str, *argomenti):
    try:
        return JSONResponse(await consegna.subito(_fai, nome, *argomenti), headers=SENZA_CACHE)
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.get("/api/gara-oggetti")
async def api_stato():
    return await _risposta("come_va")


@strada.post("/api/gara-oggetti/scegli")
async def api_scegli(richiesta: Request):
    oggetti = _interi((await _dati(richiesta)).get("oggetti"), 1000)
    if oggetti is None:
        return _sbagliata()
    return await _risposta("scegli", oggetti)


@strada.post("/api/gara-oggetti/classe")
async def api_classe(richiesta: Request):
    dati = await _dati(richiesta)
    oggetto = _intero(dati.get("oggetto"))
    etichetta = dati.get("etichetta")
    if oggetto is None or not (etichetta is None or isinstance(etichetta, str)):
        return _sbagliata()
    return await _risposta("metti_classe", oggetto, etichetta)


def _classi(cerca: str) -> dict:
    return {"classi": la_gara(accesso.aperto()).pubbliche.cerca(cerca)}


def _oggetti() -> dict:
    return {"oggetti": [{"id": r["id"], "nome": r["nome"]}
                        for r in la_gara(accesso.aperto()).cercati()]}


@strada.get("/api/gara-oggetti/oggetti")
async def api_oggetti():
    return JSONResponse(await consegna.subito(_oggetti), headers=SENZA_CACHE)


@strada.get("/api/gara-oggetti/classi")
async def api_classi(cerca: str = ""):
    return await consegna.subito(_classi, cerca[:80])


@strada.post("/api/gara-oggetti/galleria")
async def api_galleria(richiesta: Request):
    dati = await _dati(richiesta)
    oggetto = _intero(dati.get("oggetto"))
    scatti = _interi(dati.get("scatti"), MASSIMO_SCATTI)
    c_e = dati.get("c_e")
    if oggetto is None or not scatti or not isinstance(c_e, bool):
        return _sbagliata()
    return await _risposta("metti_dalla_galleria", oggetto, scatti, c_e)


@strada.post("/api/gara-oggetti/galleria/togli")
async def api_galleria_togli(richiesta: Request):
    oggetto = _intero((await _dati(richiesta)).get("oggetto"))
    if oggetto is None:
        return _sbagliata()
    return await _risposta("togli_dalla_galleria", oggetto)


def _parti(come: str) -> dict:
    gara = la_gara(accesso.aperto())
    getattr(gara, come)()
    return gara.come_va()


@strada.post("/api/gara-oggetti/prepara")
async def api_prepara():
    try:
        return await consegna.subito(_parti, "prepara")
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.post("/api/gara-oggetti/avvia")
async def api_avvia():
    try:
        return await consegna.subito(_parti, "parti")
    except ErroreOfficina as errore:
        return _errore(errore)


def _ferma() -> dict:
    gara = la_gara(accesso.aperto())
    gara.ferma(2.0)
    return gara.come_va()


@strada.post("/api/gara-oggetti/ferma")
async def api_ferma():
    return await consegna.subito(_ferma)


def _dettagli() -> dict:
    return {"testo": la_gara(accesso.aperto()).dettagli()}


@strada.get("/api/gara-oggetti/dettagli")
async def api_dettagli():
    return JSONResponse(await consegna.subito(_dettagli), headers=SENZA_CACHE)


def _autori() -> dict:
    autori = la_gara(accesso.aperto()).pubbliche.autori()
    return {"autori": [[numero, *voce] for numero, voce in sorted(autori.items())]}


@strada.get("/api/gara-oggetti/autori")
async def api_autori():
    return await consegna.subito(_autori)
