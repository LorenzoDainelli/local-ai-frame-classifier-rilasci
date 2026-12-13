from __future__ import annotations

import threading

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from officina.archivio import accesso
from officina.errori import ErroreOfficina
from officina.immagini import consegna
from officina.web.strade import base

strada = APIRouter()

SENZA_CACHE = {"Cache-Control": "no-store"}
ORIGINALE = "originale"
MASSIMO_SCATTI = 200

_confronto = None
_serratura = threading.Lock()


def il_confronto(archivio):
    global _confronto
    from officina.miglioria import confronto_pezzi

    with _serratura:
        if _confronto is not None and _confronto.archivio is archivio:
            return _confronto
        _confronto = confronto_pezzi.ConfrontoPezzi(archivio)
        return _confronto


def _errore(errore: ErroreOfficina) -> JSONResponse:
    return JSONResponse({"messaggio": errore.messaggio}, status_code=409)


@strada.get("/confronto-pezzi", response_class=HTMLResponse)
def pagina(richiesta: Request):
    return base.pagine.TemplateResponse(
        richiesta, "gara_motori.html",
        {**base.comune(richiesta, "miglioramento"), "confronto": True})


def _stato() -> dict:
    return il_confronto(accesso.aperto()).come_va()


@strada.get("/api/confronto-pezzi")
async def api_stato():
    return await consegna.subito(_stato)


def _domande() -> list[dict]:
    return il_confronto(accesso.aperto()).domande()


@strada.get("/api/confronto-pezzi/domande")
async def api_domande():
    return {"domande": await consegna.subito(_domande)}


def _conto() -> dict:
    return il_confronto(accesso.aperto()).conto()


@strada.get("/api/confronto-pezzi/conto")
async def api_conto():
    return await consegna.subito(_conto)


def _resoconto() -> dict:
    return {"testo": il_confronto(accesso.aperto()).resoconto()}


@strada.get("/api/confronto-pezzi/resoconto")
async def api_resoconto():
    return JSONResponse(await consegna.subito(_resoconto), headers=SENZA_CACHE)


def _fai(nome: str, *argomenti):
    confronto = il_confronto(accesso.aperto())
    getattr(confronto, nome)(*argomenti)
    return confronto.come_va()


async def _dati(richiesta: Request):
    try:
        return await richiesta.json()
    except (ValueError, TypeError, AttributeError):
        return None


def _testo(dati, chiave: str) -> str:
    valore = dati.get(chiave) if isinstance(dati, dict) else None
    return valore if isinstance(valore, str) else ""


@strada.post("/api/confronto-pezzi/svuota")
async def api_svuota():
    try:
        return await consegna.subito(_fai, "svuota")
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.post("/api/confronto-pezzi/{foto_id}/togli")
async def api_togli(foto_id: int):
    try:
        return await consegna.subito(_fai, "togli", foto_id)
    except ErroreOfficina as errore:
        return _errore(errore)


def _aggiungi(scatti: list[int]) -> dict:
    confronto = il_confronto(accesso.aperto())
    return {**confronto.aggiungi_scatti(scatti), **confronto.come_va()}


@strada.post("/api/confronto-pezzi/scatti")
async def api_scatti(richiesta: Request):
    dati = await _dati(richiesta)
    scatti = dati.get("scatti") if isinstance(dati, dict) else None
    if (not isinstance(scatti, list) or not scatti or len(scatti) > MASSIMO_SCATTI
            or not all(isinstance(s, int) and not isinstance(s, bool) for s in scatti)):
        return _errore(ErroreOfficina("Scegli almeno uno scatto."))
    try:
        return await consegna.subito(_aggiungi, scatti)
    except ErroreOfficina as errore:
        return _errore(errore)


def _avvia() -> dict:
    from officina.web.strade import miglioramento

    archivio = accesso.aperto()
    confronto = il_confronto(archivio)
    confronto.riprova()
    if not confronto.da_fare():
        raise ErroreOfficina("Non c'è niente da fare: aggiungi una foto dalla Galleria.")
    miglioramento.avvia_il_miglioramento(archivio)
    return confronto.come_va()


@strada.post("/api/confronto-pezzi/avvia")
async def api_avvia():
    try:
        return await consegna.subito(_avvia)
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.post("/api/confronto-pezzi/{foto_id}/segna")
async def api_segna(foto_id: int, richiesta: Request):
    from officina.miglioria import gara_motori

    dati = await _dati(richiesta)
    domanda, lettera, livello = (_testo(dati, "domanda"), _testo(dati, "lettera"),
                                 _testo(dati, "livello") or None)
    if (domanda != gara_motori.INTERA
            or lettera not in (*gara_motori.LETTERE, gara_motori.ORIGINALE)
            or (livello is not None and livello not in gara_motori.LIVELLI)):
        return _errore(ErroreOfficina("Scelta sconosciuta.", codice="gara_motori_lettera"))
    try:
        return await consegna.subito(il_confronto(accesso.aperto()).segna, foto_id,
                                      domanda, lettera, livello)
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.post("/api/confronto-pezzi/{foto_id}/finita")
async def api_finita(foto_id: int, richiesta: Request):
    from officina.miglioria import gara_motori

    dati = await _dati(richiesta)
    domanda = _testo(dati, "domanda")
    fatta = dati.get("fatta", True) if isinstance(dati, dict) else None
    if domanda != gara_motori.INTERA or not isinstance(fatta, bool):
        return _errore(ErroreOfficina("Scelta sconosciuta.", codice="gara_motori_lettera"))
    try:
        return await consegna.subito(il_confronto(accesso.aperto()).finisci, foto_id,
                                      domanda, fatta)
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.get("/api/confronto-pezzi/{foto_id}/{domanda}/{lettera}.jpg")
async def api_vista(foto_id: int, domanda: str, lettera: str):
    from officina.miglioria import gara_motori

    if domanda != gara_motori.INTERA or lettera not in (*gara_motori.LETTERE, ORIGINALE):
        return JSONResponse({"messaggio": "Non c'è."}, status_code=404)
    posto = await consegna.subito(il_confronto(accesso.aperto()).immagine, foto_id,
                                  domanda, lettera)
    if posto is None:
        return JSONResponse({"messaggio": "Non c'è ancora."}, status_code=404)
    return FileResponse(posto, media_type="image/jpeg", headers=SENZA_CACHE)
