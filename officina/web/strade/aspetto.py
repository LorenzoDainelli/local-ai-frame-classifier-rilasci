from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse

from officina.programma import aspetto, novita

from officina.web.strade import base

strada = APIRouter()


@strada.post("/api/aspetto")
def api_aspetto(chiave: str = Form(...), valore: str = Form(...)):
    return JSONResponse(aspetto.imposta(chiave, valore))


@strada.post("/api/novita/lette")
def api_novita_lette():
    novita.segna_lette()
    return {"fatto": True}


@strada.get("/novita", response_class=HTMLResponse)
def pagina_novita(richiesta: Request):
    return base.pagine.TemplateResponse(richiesta, "novita.html", {
        **base.comune(richiesta, "novita"),
        "tutte_le_novita": novita.per_la_pagina(novita.tutte()),
    })
