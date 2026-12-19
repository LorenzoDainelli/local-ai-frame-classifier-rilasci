from __future__ import annotations

import io

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from officina.archivio import accesso
from officina.errori import OperazioneNonPermessa
from officina.immagini import consegna
from officina.modello import foto_profilo, persone

strada = APIRouter()

SENZA_CACHE = {"Cache-Control": "no-store"}


def _stato(persona_id: int) -> dict:
    archivio = accesso.aperto()
    foto_profilo.sistema(archivio, persona_id)
    with archivio.lettura() as connessione:
        if persone.per_id(connessione, persona_id) is None:
            raise OperazioneNonPermessa("Questa persona non c'è più.")
        return {**foto_profilo.per_la_pagina(connessione, persona_id),
                **foto_profilo.da_scegliere(connessione, persona_id),
                "lato": foto_profilo.LATO}


@strada.get("/api/persone/{persona_id}/profilo")
async def api_profilo(persona_id: int):
    return JSONResponse(await consegna.subito(_stato, persona_id), headers=SENZA_CACHE)


def _immagine(dati: bytes) -> Response:
    return Response(dati, media_type="image/jpeg", headers=SENZA_CACHE)


@strada.get("/api/persone/{persona_id}/profilo/volto/{volto_id}")
async def api_foto_del_volto(persona_id: int, volto_id: int):
    return _immagine(await consegna.subito(foto_profilo.foto_del_volto, accesso.aperto(),
                                           persona_id, volto_id))


@strada.get("/api/persone/{persona_id}/profilo/importata/{nome}")
async def api_foto_importata(persona_id: int, nome: str):
    return _immagine(await consegna.subito(foto_profilo.foto_importata, accesso.aperto(),
                                           persona_id, nome))


async def _corpo(richiesta: Request) -> bytes:
    detto = richiesta.headers.get("content-length", "")
    if detto.isdecimal() and int(detto) > foto_profilo.PESO_MASSIMO:
        raise OperazioneNonPermessa("Il file è troppo grande: al massimo 64 MB.")
    pezzi = io.BytesIO()
    async for pezzo in richiesta.stream():
        pezzi.write(pezzo)
        if pezzi.tell() > foto_profilo.PESO_MASSIMO:
            raise OperazioneNonPermessa("Il file è troppo grande: al massimo 64 MB.")
    return pezzi.getvalue()


@strada.post("/api/persone/{persona_id}/profilo/importa")
async def api_importa(richiesta: Request, persona_id: int):
    dati = await _corpo(richiesta)
    return JSONResponse(await consegna.subito(foto_profilo.importa, accesso.aperto(),
                                              persona_id, dati))


def _numero(valore) -> int | None:
    if isinstance(valore, bool):
        return None
    if isinstance(valore, int):
        return valore
    if isinstance(valore, str) and valore.isdecimal():
        return int(valore)
    return None


@strada.post("/api/persone/{persona_id}/profilo")
async def api_scegli(richiesta: Request, persona_id: int):
    try:
        dati = await richiesta.json()
    except ValueError:
        dati = None
    if not isinstance(dati, dict):
        raise OperazioneNonPermessa("La scelta non si capisce.")
    sorgente = dati.get("sorgente")
    return JSONResponse(await consegna.subito(
        lambda: foto_profilo.scegli(
            accesso.aperto(), persona_id, str(dati.get("come") or ""), dati.get("ritaglio"),
            volto_id=_numero(dati.get("volto_id")),
            sorgente=sorgente if isinstance(sorgente, str) else None)))


@strada.post("/api/persone/{persona_id}/profilo/automatica")
async def api_automatica(persona_id: int):
    fatto = await consegna.subito(foto_profilo.torna_automatica, accesso.aperto(), persona_id)
    return {"tornata": fatto}


@strada.post("/api/persone/{persona_id}/profilo/va-bene")
async def api_va_bene(persona_id: int):
    fatto = await consegna.subito(lambda: foto_profilo.torna_automatica(
        accesso.aperto(), persona_id, solo_se_persa=True))
    return {"tornata": fatto}


@strada.post("/api/persone/{persona_id}/profilo/annulla")
async def api_annulla(persona_id: int):
    tolte = await consegna.subito(foto_profilo.lascia_le_provvisorie, accesso.aperto(),
                                  persona_id)
    return {"tolte": tolte}


def _ridotta(dati: bytes, lato: int) -> tuple[bytes, str]:
    from PIL import Image

    immagine = Image.open(io.BytesIO(dati), formats=("JPEG",))
    immagine.load()
    if immagine.width > lato:
        immagine = immagine.resize((lato, lato), Image.Resampling.LANCZOS)
    return consegna.da_immagine(immagine)


def _profilo(persona_id: int, segno: str, lato: int):
    archivio = accesso.aperto()
    dati = foto_profilo.leggi(archivio, persona_id, segno)
    if dati is None:
        return None
    return _ridotta(dati, lato)


def _automatica(persona_id: int) -> int | None:
    with accesso.aperto().lettura() as connessione:
        riga = persone.copertina_automatica(connessione, persona_id)
    return riga["id"] if riga else None


def _indirizzo_del_tondo(persona_id: int) -> str | None:
    with accesso.aperto().lettura() as connessione:
        volto = persone.copertina(connessione, persona_id)
    return volto.get("indirizzo") if volto else None


@strada.get("/tondo/{persona_id}")
async def un_tondo(persona_id: int, lato: int = 48):
    misura = min(max(lato, 16), foto_profilo.LATO)
    indirizzo = await consegna.subito(_indirizzo_del_tondo, persona_id)
    if not indirizzo:
        return Response(status_code=404, headers=SENZA_CACHE)
    return RedirectResponse(f"{indirizzo}?lato={misura}", status_code=307, headers=SENZA_CACHE)


@strada.get("/profilo/{persona_id}/{segno}")
async def un_profilo(richiesta: Request, persona_id: int, segno: str, lato: int = 220):
    misura = min(max(lato, 16), foto_profilo.LATO)
    fatto = await consegna.a_parte(richiesta, _profilo, persona_id, segno, misura, piccola=True)
    if fatto is None:
        volto = await consegna.subito(_automatica, persona_id)
        if volto is None:
            return Response(status_code=404, headers=SENZA_CACHE)
        return RedirectResponse(f"/volto/{volto}?lato={misura}", status_code=307,
                                headers=SENZA_CACHE)
    dati, tipo = fatto
    return Response(content=dati, media_type=tipo, headers=SENZA_CACHE)
