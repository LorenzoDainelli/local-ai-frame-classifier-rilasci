from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from jinja2 import BaseLoader, ChoiceLoader, FileSystemLoader
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware

from officina.errori import ErroreOfficina
from officina.finto import prova_regole

PAGINE = Path(__file__).with_name("pagine")
PRIMA_DI = "</body>"
PAROLA_PER_BUTTARE = "butta"
SEMPRE_APERTE = ("/prova", "/api/prova", "/statici/", "/entra", "/api/aspetto", "/api/tempi",
                 "/api/novita", "/novita", "/api/sei-qui")

strada = APIRouter()


class _Stato:
    preparazione = None
    vere: tuple = ()
    chiudi = None


stato = _Stato()


class ConIlSegno(BaseLoader):

    def __init__(self, sotto):
        self.sotto = sotto

    def get_source(self, ambiente, nome):
        testo, dove, fresco = self.sotto.get_source(ambiente, nome)
        if nome == "base.html":
            if testo.count(PRIMA_DI) != 1:
                raise RuntimeError("base.html non è più come lo conosco")
            testo = testo.replace(PRIMA_DI, '{% include "prova_segno.html" %}\n' + PRIMA_DI)
        return testo, dove, fresco

    def list_templates(self):
        return self.sotto.list_templates()


class Guardiano(BaseHTTPMiddleware):

    async def dispatch(self, richiesta: Request, prosegui):
        percorso = richiesta.url.path
        if not stato.preparazione.pronto and not percorso.startswith(SEMPRE_APERTE):
            if _vuole_una_pagina(richiesta):
                return RedirectResponse("/prova", status_code=303)
            return JSONResponse({"messaggio": "Prima prepara l'archivio di prova."},
                                status_code=409)
        perche = prova_regole.perche_no(richiesta.method, percorso)
        if perche:
            return await _spiega(richiesta, perche)
        return await prosegui(richiesta)


def _vuole_una_pagina(richiesta: Request) -> bool:
    dove = richiesta.headers.get("sec-fetch-dest")
    if dove:
        return dove == "document"
    return "text/html" in richiesta.headers.get("accept", "")


async def _spiega(richiesta: Request, perche: str):
    from officina.web.strade import base

    if not _vuole_una_pagina(richiesta):
        return JSONResponse({"messaggio": perche, "errore": perche}, status_code=400)
    return await run_in_threadpool(lambda: base.pagine.TemplateResponse(
        richiesta, "errore.html",
        {**base.comune(richiesta), "titolo": "Nell'archivio di prova no", "messaggio": perche,
         "indietro": base.dove_torna(richiesta, "/")}, status_code=400))


def monta(app, preparazione, vere, chiudi) -> None:
    from officina.web.strade import base

    stato.preparazione, stato.vere, stato.chiudi = preparazione, vere, chiudi
    ambiente = base.pagine.env
    if not isinstance(ambiente.loader, ChoiceLoader):
        ambiente.loader = ChoiceLoader([ConIlSegno(ambiente.loader), FileSystemLoader(PAGINE)])
        ambiente.cache.clear()
        app.include_router(strada)
        app.user_middleware.append(Middleware(Guardiano))


def _pagina(richiesta: Request, nome: str, **dati):
    from officina.web.strade import base

    return base.pagine.TemplateResponse(richiesta, nome, {
        **base.comune(richiesta, "prova"), "pieno": not stato.preparazione.pronto, **dati})


@strada.get("/prova")
def la_prova(richiesta: Request):
    from officina.programma import recinto

    preparazione = stato.preparazione
    return _pagina(richiesta, "prova.html", prova=preparazione.carta(),
                   da_aggiungere=str(preparazione.prova / "da-aggiungere"),
                   non_si_butta=recinto.perche_non_si_butta(preparazione.prova, stato.vere),
                   parola=PAROLA_PER_BUTTARE)


@strada.get("/api/prova")
def come_va():
    return stato.preparazione.stato()


@strada.post("/prova/prepara")
def prepara():
    stato.preparazione.parti()
    return RedirectResponse("/prova", status_code=303)


@strada.post("/prova/ferma")
def ferma():
    stato.preparazione.ferma()
    return RedirectResponse("/prova", status_code=303)


@strada.post("/prova/salta")
def salta():
    stato.preparazione.salta()
    return RedirectResponse("/prova", status_code=303)


@strada.post("/prova/butta")
def butta(richiesta: Request, parola: str = Form("")):
    from officina.programma import recinto

    if parola.strip().lower() != PAROLA_PER_BUTTARE:
        raise ErroreOfficina(f"Per buttare l'archivio di prova scrivi «{PAROLA_PER_BUTTARE}» "
                             "nella casella. Non ho cancellato niente.")
    perche = recinto.perche_non_si_butta(stato.preparazione.prova, stato.vere)
    if perche:
        raise ErroreOfficina(perche)
    stato.preparazione.ferma()
    (stato.preparazione.prova / recinto.DA_BUTTARE).write_text("si", encoding="utf-8")
    risposta = _pagina(richiesta, "prova_ciao.html")
    stato.chiudi()
    return risposta


@strada.get("/prova/autori")
def autori(richiesta: Request, mostra: str = "foto"):
    elenco = stato.preparazione.elenco
    mostra = "video" if mostra == "video" else "foto"
    return _pagina(richiesta, "prova_autori.html", voci=elenco[mostra], mostra=mostra,
                   quanti={"foto": len(elenco["foto"]), "video": len(elenco["video"])},
                   file=str(stato.preparazione.prova / "autori.txt"))


@strada.get("/prova/autori.txt")
def autori_in_un_file():
    from officina.finto import prova_autori

    foglio = prova_autori.scrivi(stato.preparazione.prova, stato.preparazione.elenco)
    return FileResponse(foglio, media_type="text/plain; charset=utf-8",
                        filename="autori-archivio-di-prova.txt")
