from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from officina.archivio import accesso
from officina.miglioria import centoventi, fluido
from officina import VERSIONE
from officina.web import miglioramento as miglioramento_web
from officina.web import tempi
from officina.web.strade import base, misura

strada = APIRouter()


@strada.get("/banco-prove", response_class=HTMLResponse)
def pagina_banco_prove(richiesta: Request):
    from officina.miglioria import preparazione
    from officina.web import coda_ritocco

    archivio = accesso.aperto()
    pronti = (preparazione.e_pronto(archivio.dove.modelli)
              and preparazione.e_pronto(archivio.dove.modelli, "lucidflux"))
    return base.pagine.TemplateResponse(richiesta, "banco-prove.html", {
        **base.comune(richiesta, "banco-prove"),
        **misura.dati_della_misura(),
        "gara_video_pronta": coda_ritocco.la_gara(archivio).pronta(),
        "motore_120_gara": centoventi.dalla_gara(archivio),
        "nomi_120": fluido.NOMI,
        "sfida": miglioramento_web.la_sfida(archivio, pronti),
    })


@strada.get("/api/tempi")
def api_tempi():
    return {"testo": tempi.resoconto(VERSIONE)}


@strada.post("/api/tempi/azzera")
def api_tempi_azzera():
    tempi.azzera()
    return {"fatto": True}
