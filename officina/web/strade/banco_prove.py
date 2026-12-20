from __future__ import annotations

import sqlite3
import threading
import time

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from officina.archivio import accesso
from officina.errori import ArchivioChiuso
from officina.miglioria import gara_motori
from officina.programma import peso_archivio
from officina import VERSIONE
from officina.web import tempi
from officina.web.strade import base, misura

strada = APIRouter()


@strada.get("/banco-prove", response_class=HTMLResponse)
def pagina_banco_prove(richiesta: Request):
    from officina.web import coda_ritocco

    archivio = accesso.aperto()

    def _a_pezzi(nome, fai):
        partita = time.perf_counter()
        fatto = fai()
        tempi.segna("dentro", f"banco prove: {nome}", time.perf_counter() - partita, 200)
        return fatto

    return base.pagine.TemplateResponse(richiesta, "banco-prove.html", {
        **_a_pezzi("parti comuni", lambda: base.comune(richiesta, "banco-prove")),
        **_a_pezzi("misura", misura.dati_della_misura),
        "gara_video_pronta": _a_pezzi("gara dei video", lambda: coda_ritocco.la_gara(archivio).pronta()),
        "gara_motori_c_e": (archivio.dove.modelli / gara_motori.CARTELLA).is_dir(),
    })


_peso = {"stato": "mai", "testo": ""}
_lucchetto_del_peso = threading.Lock()


def _pesa() -> None:
    testo = "Pesatura non riuscita: errore inatteso, scritto nel registro"
    try:
        testo = peso_archivio.pesa_tutto(accesso.aperto())
    except ArchivioChiuso:
        testo = "Pesatura non riuscita: il programma si è chiuso mentre pesava"
    except (sqlite3.Error, OSError) as errore:
        testo = f"Pesatura non riuscita: {type(errore).__name__}"
    finally:
        with _lucchetto_del_peso:
            _peso.update(stato="fatto", testo=testo)


def _stato_del_peso() -> dict:
    with _lucchetto_del_peso:
        return dict(_peso)


@strada.post("/api/peso-database")
def api_pesa_il_database():
    with _lucchetto_del_peso:
        if _peso["stato"] != "in corso":
            _peso.update(stato="in corso", testo="")
            threading.Thread(target=_pesa, name="peso_database", daemon=True).start()
    return _stato_del_peso()


@strada.get("/api/peso-database")
def api_peso_del_database():
    return _stato_del_peso()


@strada.get("/api/tempi")
def api_tempi():
    return {"testo": tempi.resoconto(VERSIONE)}


@strada.post("/api/tempi/azzera")
def api_tempi_azzera():
    tempi.azzera()
    return {"fatto": True}
