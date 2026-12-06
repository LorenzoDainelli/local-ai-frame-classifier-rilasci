from __future__ import annotations

import threading

from fastapi import APIRouter, Body, File, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from officina.archivio import accesso
from officina.errori import ErroreOfficina
from officina.immagini import consegna
from officina.web.strade import base

strada = APIRouter()

SENZA_CACHE = {"Cache-Control": "no-store"}
ORIGINALE = "originale"

_gara = None
_serratura = threading.Lock()


def la_gara(archivio):
    global _gara
    from officina.miglioria import gara_motori

    with _serratura:
        if _gara is not None and _gara.archivio is archivio:
            return _gara
        if _gara is not None:
            _gara.ferma()
        _gara = gara_motori.GaraMotori(archivio)
        return _gara


def in_corso() -> bool:
    return _gara is not None and _gara.lavoro.sta_lavorando


def _errore(errore: ErroreOfficina) -> JSONResponse:
    return JSONResponse({"messaggio": errore.messaggio}, status_code=409)


@strada.get("/gara-motori", response_class=HTMLResponse)
def pagina(richiesta: Request):
    from officina.miglioria import gara_motori

    return base.pagine.TemplateResponse(richiesta, "gara_motori.html", {
        **base.comune(richiesta, "miglioramento"), "massimo": gara_motori.MASSIMO})


def _stato() -> dict:
    return la_gara(accesso.aperto()).come_va()


@strada.get("/api/gara-motori")
async def api_stato():
    return await consegna.subito(_stato)


def _domande() -> list[dict]:
    return la_gara(accesso.aperto()).domande()


@strada.get("/api/gara-motori/domande")
async def api_domande():
    return {"domande": await consegna.subito(_domande)}


def _conto() -> dict:
    return la_gara(accesso.aperto()).conto()


@strada.get("/api/gara-motori/conto")
async def api_conto():
    return await consegna.subito(_conto)


def _resoconto() -> dict:
    return {"testo": la_gara(accesso.aperto()).resoconto()}


@strada.get("/api/gara-motori/resoconto")
async def api_resoconto():
    return JSONResponse(await consegna.subito(_resoconto), headers=SENZA_CACHE)


@strada.post("/api/gara-motori/aggiungi")
async def api_aggiungi(foto: list[UploadFile] = File(...)):
    gara = la_gara(accesso.aperto())
    aggiunte, sbagliate = [], []
    for uno in foto:
        try:
            aggiunte.append(await consegna.subito(gara.aggiungi, uno.filename or "foto",
                                                  uno.file))
        except ErroreOfficina as errore:
            sbagliate.append(errore.messaggio)
        finally:
            await uno.close()
    return {"aggiunte": len(aggiunte), "sbagliate": sbagliate}


@strada.post("/api/gara-motori/scatti")
async def api_scatti(corpo: dict = Body(...)):
    scatti = corpo.get("scatti") if isinstance(corpo, dict) else None
    if not isinstance(scatti, list) or not scatti or not all(
            isinstance(s, int) and not isinstance(s, bool) for s in scatti):
        return _errore(ErroreOfficina("Scegli almeno una foto.", codice="gara_motori_scelta"))
    gara = la_gara(accesso.aperto())
    try:
        return await consegna.subito(gara.aggiungi_scatti, scatti)
    except ErroreOfficina as errore:
        return _errore(errore)


def _fai(nome: str, *argomenti):
    gara = la_gara(accesso.aperto())
    getattr(gara, nome)(*argomenti)
    return gara.come_va()


@strada.post("/api/gara-motori/avvia")
async def api_avvia():
    try:
        return await consegna.subito(_fai, "parti")
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.post("/api/gara-motori/ferma")
async def api_ferma():
    return await consegna.subito(_fai, "ferma", 2.0)


@strada.post("/api/gara-motori/svuota")
async def api_svuota():
    try:
        return await consegna.subito(_fai, "svuota")
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.post("/api/gara-motori/{foto_id}/togli")
async def api_togli(foto_id: int):
    try:
        return await consegna.subito(_fai, "togli", foto_id)
    except ErroreOfficina as errore:
        return _errore(errore)


def _testo(dati, chiave: str) -> str:
    valore = dati.get(chiave) if isinstance(dati, dict) else None
    return valore if isinstance(valore, str) else ""


async def _dati(richiesta: Request):
    try:
        return await richiesta.json()
    except (ValueError, TypeError, AttributeError):
        return None


@strada.post("/api/gara-motori/{foto_id}/segna")
async def api_segna(foto_id: int, richiesta: Request):
    from officina.miglioria import gara_motori

    dati = await _dati(richiesta)
    domanda, lettera, livello = (_testo(dati, "domanda"), _testo(dati, "lettera"),
                                 _testo(dati, "livello") or None)
    if (domanda not in gara_motori.DOMANDE
            or lettera not in (*gara_motori.LETTERE, gara_motori.ORIGINALE)
            or (livello is not None and livello not in gara_motori.LIVELLI)):
        return _errore(ErroreOfficina("Scelta sconosciuta.", codice="gara_motori_lettera"))
    try:
        return await consegna.subito(la_gara(accesso.aperto()).segna, foto_id, domanda,
                                      lettera, livello)
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.post("/api/gara-motori/{foto_id}/finita")
async def api_finita(foto_id: int, richiesta: Request):
    from officina.miglioria import gara_motori

    dati = await _dati(richiesta)
    domanda = _testo(dati, "domanda")
    fatta = dati.get("fatta", True) if isinstance(dati, dict) else None
    if domanda not in gara_motori.DOMANDE or not isinstance(fatta, bool):
        return _errore(ErroreOfficina("Scelta sconosciuta.", codice="gara_motori_lettera"))
    try:
        return await consegna.subito(la_gara(accesso.aperto()).finisci, foto_id, domanda,
                                      fatta)
    except ErroreOfficina as errore:
        return _errore(errore)


@strada.get("/api/gara-motori/{foto_id}/{domanda}/{lettera}.jpg")
async def api_vista(foto_id: int, domanda: str, lettera: str, tutta: bool = False):
    from officina.miglioria import gara_motori

    if domanda not in gara_motori.DOMANDE or lettera not in (*gara_motori.LETTERE, ORIGINALE):
        return JSONResponse({"messaggio": "Non c'è."}, status_code=404)
    posto = await consegna.subito(la_gara(accesso.aperto()).immagine, foto_id, domanda,
                                  lettera, tutta)
    if posto is None:
        return JSONResponse({"messaggio": "Non c'è ancora."}, status_code=404)
    return FileResponse(posto, media_type="image/jpeg", headers=SENZA_CACHE)
