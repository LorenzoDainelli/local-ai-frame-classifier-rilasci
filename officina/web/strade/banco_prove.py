from __future__ import annotations

import time

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from officina.archivio import accesso
from officina.miglioria import centoventi, fluido, gara_motori
from officina import VERSIONE
from officina.web import miglioramento as miglioramento_web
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
        "motore_120_gara": _a_pezzi("gara dei 120", lambda: centoventi.dalla_gara(archivio)),
        "nomi_120": fluido.NOMI,
        "sfida": _a_pezzi("sfida", lambda: miglioramento_web.la_sfida(archivio, False)),
        "gara_motori_c_e": (archivio.dove.modelli / gara_motori.CARTELLA).is_dir(),
    })


@strada.get("/api/tempi")
def api_tempi():
    return {"testo": tempi.resoconto(VERSIONE)}


@strada.post("/api/tempi/azzera")
def api_tempi_azzera():
    tempi.azzera()
    return {"fatto": True}
