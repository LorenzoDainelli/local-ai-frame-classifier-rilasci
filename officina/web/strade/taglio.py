from __future__ import annotations

import math

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from officina.archivio import accesso
from officina.errori import ErroreOfficina
from officina.immagini import consegna
from officina.modello import scatti
from officina.ritocco import tagli, taglio
from officina.web.strade import base
from officina.web.strade import scatto as scatto_web

strada = APIRouter()

PEZZI_SBAGLIATI = "I pezzi scelti non si leggono: chiudi e riprova."
PEZZI_AL_MASSIMO = 200
ONDA_AL_MASSIMO = 20000
NON_SI_TAGLIA = "Questo scatto non è un video che si può tagliare."
SCELTI_SBAGLIATI = "I video scelti non si leggono: chiudi e riprova."
SCELTI_AL_MASSIMO = 100
ANTEPRIMA_SPARITA = "L'anteprima non c'è più: torna ai tagli e riaprila."


def _leggi_i_pezzi(dati) -> list[tuple[float, float]]:
    pezzi = dati.get("pezzi") if isinstance(dati, dict) else None
    if not isinstance(pezzi, list) or len(pezzi) > PEZZI_AL_MASSIMO:
        raise ValueError
    fuori = []
    for pezzo in pezzi:
        if not isinstance(pezzo, list) or len(pezzo) != 2:
            raise ValueError
        da, a = float(pezzo[0]), float(pezzo[1])
        if not (math.isfinite(da) and math.isfinite(a)) or da < 0 or a < 0:
            raise ValueError
        fuori.append((da, a))
    return fuori


def _leggi_le_giunte(dati) -> list[dict] | None:
    giunte = dati.get("giunte") if isinstance(dati, dict) else None
    if giunte is None:
        return None
    if not isinstance(giunte, list) or len(giunte) > PEZZI_AL_MASSIMO:
        raise ValueError
    fuori = []
    for giunta in giunte:
        if not isinstance(giunta, dict) or not isinstance(giunta.get("dissolvenza"), bool):
            raise ValueError
        fine, inizio = float(giunta["fine"]), float(giunta["inizio"])
        if not (math.isfinite(fine) and math.isfinite(inizio)) or fine < 0 or inizio < 0:
            raise ValueError
        fuori.append({"fine": fine, "inizio": inizio, "dissolvenza": giunta["dissolvenza"]})
    return fuori


def _leggi_come(dati) -> str:
    come = dati.get("come", "unico") if isinstance(dati, dict) else None
    if come not in tagli.COME:
        raise ValueError
    return come


def _leggi_sostituisci(dati) -> bool | None:
    valore = dati.get("sostituisci") if isinstance(dati, dict) else None
    if valore is None or isinstance(valore, bool):
        return valore
    raise ValueError


def _leggi_gli_scelti(dati) -> list[int]:
    scelti = dati.get("scatti") if isinstance(dati, dict) else None
    if not isinstance(scelti, list) or len(scelti) > SCELTI_AL_MASSIMO:
        raise ValueError
    fuori = []
    for scelto in scelti:
        if isinstance(scelto, bool) or not isinstance(scelto, int) or scelto <= 0:
            raise ValueError
        fuori.append(scelto)
    if len(set(fuori)) != len(fuori):
        raise ValueError
    return fuori


def _prova(scelti: list[int]) -> dict:
    return tagli.prova_l_unione(accesso.aperto(), scelti)


def _unisci(scelti: list[int], giunte: list[dict] | None = None) -> dict:
    esito = tagli.unisci(accesso.aperto(), scelti, giunte)
    esito["indirizzo"] = f"/scatto/{esito['scatto']}"
    return esito


def _anteprima(scelti: list[int]) -> dict:
    return tagli.anteprima(accesso.aperto(), scelti)


def _onda_dell_anteprima(chiave: str, quante: int) -> dict:
    percorso = tagli.percorso_anteprima(accesso.aperto(), chiave)
    if percorso is None:
        raise ErroreOfficina(ANTEPRIMA_SPARITA, codice="anteprima_sparita")
    try:
        info = percorso.stat()
    except OSError:
        return {"picchi": taglio.onda(percorso, quante)}
    segno = f"onda-anteprima#{chiave}#{info.st_size}#{info.st_mtime_ns}#{quante}"
    pronta = consegna.gia_pronte.prendi(segno)
    if pronta is not None:
        return {"picchi": [float(x) for x in pronta[0].decode().split(",") if x]}
    picchi = taglio.onda(percorso, quante)
    consegna.gia_pronte.metti(segno, ",".join(str(p) for p in picchi).encode(), "text/plain")
    return {"picchi": picchi}


def _salva_dall_anteprima(scelti: list[int], pezzi, giunte: list[dict] | None = None) -> dict:
    esito = tagli.salva_dall_anteprima(accesso.aperto(), scelti, pezzi, giunte)
    esito["indirizzo"] = f"/scatto/{esito['scatto']}"
    return esito


def _mappa(scatto_id: int) -> dict:
    return tagli.mappa(accesso.aperto(), scatto_id)


def _fai(scatto_id: int, pezzi, come: str, sostituisci: bool | None,
         giunte: list[dict] | None = None) -> dict:
    esito = tagli.fai(accesso.aperto(), scatto_id, pezzi, come, sostituisci, giunte)
    if "scatto" in esito:
        esito["indirizzo"] = f"/scatto/{esito['scatto']}"
    return esito


def _onda(scatto_id: int, quante: int) -> dict:
    archivio = accesso.aperto()
    fonte = tagli.sorgente(archivio, scatto_id)
    chiave = f"onda#{fonte.impronta}#{quante}"
    pronta = consegna.gia_pronte.prendi(chiave)
    if pronta is not None:
        return {"picchi": [float(x) for x in pronta[0].decode().split(",") if x]}
    picchi = taglio.onda(fonte.percorso, quante)
    consegna.gia_pronte.metti(chiave, ",".join(str(p) for p in picchi).encode(), "text/plain")
    return {"picchi": picchi}


def _annulla(salvataggio_id: int) -> dict:
    return tagli.annulla(accesso.aperto(), salvataggio_id)


def _rivisto(scatto_id: int) -> dict:
    with accesso.aperto().scrittura() as connessione:
        tagli.segna_rivisto(connessione, scatto_id)
    return {"fatto": True}


@strada.get("/taglio/{scatto_id}", response_class=HTMLResponse)
def pagina_taglio(richiesta: Request, scatto_id: int):
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        scatto = scatti.per_id(connessione, scatto_id)
        if scatto is None or scatto["genere"] != "video":
            raise ErroreOfficina(NON_SI_TAGLIA)
    return base.pagine.TemplateResponse(richiesta, "taglio.html", {
        **base.comune(richiesta, "ritocco"),
        "pieno": True,
        "scatto_id": scatto_id,
    })


@strada.get("/ritocco/tagli", response_class=HTMLResponse)
def pagina_tagli(richiesta: Request):
    with accesso.aperto().lettura() as connessione:
        gruppi = tagli.galleria(connessione)
    return base.pagine.TemplateResponse(richiesta, "ritocco-tagli.html", {
        **base.comune(richiesta, "ritocco"),
        "gruppi": gruppi,
    })


@strada.get("/ritocco/tagli/anteprima", response_class=HTMLResponse)
def pagina_anteprima(richiesta: Request, scatti: str = ""):
    try:
        scelti = _leggi_gli_scelti({"scatti": [int(x) for x in scatti.split(",") if x]})
    except ValueError:
        raise ErroreOfficina(SCELTI_SBAGLIATI, codice="tagli_scelti_sbagliati") from None
    return base.pagine.TemplateResponse(richiesta, "taglio.html", {
        **base.comune(richiesta, "ritocco"),
        "pieno": True,
        "scatto_id": 0,
        "unione": ",".join(str(s) for s in scelti),
    })


@strada.get("/anteprima-tagli/{chiave}")
def video_dell_anteprima(richiesta: Request, chiave: str):
    percorso = tagli.percorso_anteprima(accesso.aperto(), chiave)
    if percorso is None:
        return Response(status_code=404)
    return scatto_web.manda(richiesta, percorso, "video/mp4", {"Cache-Control": "no-store"})


@strada.get("/api/taglio/{scatto_id}")
async def api_mappa(scatto_id: int):
    return await consegna.subito(_mappa, scatto_id)


@strada.get("/api/taglio/{scatto_id}/onda")
async def api_onda(scatto_id: int, quante: int = 1000):
    return await consegna.subito(_onda, scatto_id, max(1, min(ONDA_AL_MASSIMO, quante)))


@strada.post("/api/taglio/{scatto_id}")
async def api_taglia(scatto_id: int, richiesta: Request):
    try:
        dati = await richiesta.json()
        pezzi = _leggi_i_pezzi(dati)
        come = _leggi_come(dati)
        sostituisci = _leggi_sostituisci(dati)
        giunte = _leggi_le_giunte(dati)
    except (ValueError, TypeError, KeyError):
        raise ErroreOfficina(PEZZI_SBAGLIATI, codice="taglio_pezzi_sbagliati") from None
    return await consegna.subito(_fai, scatto_id, pezzi, come, sostituisci, giunte)


@strada.post("/api/taglio/salvataggi/{salvataggio_id}/annulla")
async def api_annulla(salvataggio_id: int):
    return await consegna.subito(_annulla, salvataggio_id)


@strada.post("/api/tagli/{scatto_id}/rivisto")
async def api_rivisto(scatto_id: int):
    return await consegna.subito(_rivisto, scatto_id)


async def _scelti(richiesta: Request) -> list[int]:
    try:
        return _leggi_gli_scelti(await richiesta.json())
    except (ValueError, TypeError):
        raise ErroreOfficina(SCELTI_SBAGLIATI, codice="tagli_scelti_sbagliati") from None


@strada.post("/api/tagli/prova-l-unione")
async def api_prova_l_unione(richiesta: Request):
    return await consegna.subito(_prova, await _scelti(richiesta))


@strada.post("/api/tagli/unisci")
async def api_unisci(richiesta: Request):
    try:
        dati = await richiesta.json()
        scelti = _leggi_gli_scelti(dati)
        giunte = _leggi_le_giunte(dati)
    except (ValueError, TypeError, KeyError):
        raise ErroreOfficina(SCELTI_SBAGLIATI, codice="tagli_scelti_sbagliati") from None
    return await consegna.subito(_unisci, scelti, giunte)


@strada.post("/api/tagli/anteprima")
async def api_anteprima(richiesta: Request):
    return await consegna.subito(_anteprima, await _scelti(richiesta))


@strada.get("/api/tagli/anteprima/{chiave}/onda")
async def api_onda_dell_anteprima(chiave: str, quante: int = 1000):
    return await consegna.subito(_onda_dell_anteprima, chiave,
                                 max(1, min(ONDA_AL_MASSIMO, quante)))


@strada.post("/api/tagli/anteprima/salva")
async def api_salva_dall_anteprima(richiesta: Request):
    try:
        dati = await richiesta.json()
        scelti = _leggi_gli_scelti(dati)
        pezzi = _leggi_i_pezzi(dati)
        giunte = _leggi_le_giunte(dati)
    except (ValueError, TypeError, KeyError):
        raise ErroreOfficina(PEZZI_SBAGLIATI, codice="taglio_pezzi_sbagliati") from None
    return await consegna.subito(_salva_dall_anteprima, scelti, pezzi, giunte)
