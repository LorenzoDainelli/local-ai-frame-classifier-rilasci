from __future__ import annotations

import gc
import ipaddress
import sqlite3
import time
from html import escape

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as ErroreDellaStrada

from officina import VERSIONE, forziere, registro
from officina.archivio import accesso, in_memoria, motore
from officina.errori import ArchivioChiuso, ErroreOfficina
from officina.programma import sonno
from officina.schermo import STRADA as STRADA_AL_PORTATILE
from officina.schermo import dal_portatile
from officina.sicuro import avanzamento
from officina.web import blocco, origine
from officina.web import passaggio, statici_timbrati, tempi

from officina.web.strade import (albero, aspetto, banco_prove, base, benvenuto, chiavi,
                                 copia_esterna,
                                 doppioni,
                                 etichetta, galleria, generale, impostazioni, importazione, in3d, intelligenza, lavoro,
                                 luoghi, miglioramento, misura, modelli, persone, ritocco,
                                 ritocco_pagina, ritocco_video, scatto, schermo,
                                 senza_data, sincronia, sistemare, stato, taglio, telefono,
                                 tempo, gara_motori, stampa)
from officina.web.strade import confronto_pezzi
from officina.web.strade import gara_oggetti as gara_oggetti_strade
from officina.web.strade import oggetti_imparati as oggetti_imparati_strade
from officina.web.strade import prova_sul_video as prova_sul_video_strade
from officina.web.strade import sagome as sagome_strade
from officina.web.strade import foto_profilo as foto_profilo_strade

app = FastAPI(title="LocBox", version=VERSIONE, openapi_url=None,
              docs_url=None, redoc_url=None)

LIMITE_DEL_CORPO = 2 ** 20
LIMITE_DAL_CAVO = 256 * 2 ** 20
STRADA_DEL_CAVO = "/api/telefono/cavo/rispondi"
SPAZIO_DA_LASCIARE = 2 * 2 ** 30
SEMPRE_AMMESSI = 64 * 2 ** 20

POLITICA_DEI_CONTENUTI = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "media-src 'self' blob:; connect-src 'self'; font-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")

TROPPO_GRANDE = ("Questa richiesta è troppo grande: il programma accetta al massimo "
                 "1 MB alla volta. Se stavi scegliendo tante foto insieme, usa "
                 "«tutti i risultati» invece di selezionarle una per una.")

SENZA_POSTO = ("Sul disco non c'è posto per questi file: devono restare liberi almeno 2 GB. "
               "Non ho aggiunto niente.")
DAL_CAVO_TROPPO = "La risposta del portatile è troppo grande."

SOLO_DALLA_FINESTRA = (
    "Questo programma si apre solo dalla sua finestra. Se l'hai chiusa, riaprilo "
    "dall'icona sul desktop: un browser aperto a mano qui non può entrare.")

NON_RISPONDE_DA_QUI = "Questo programma non risponde da qui."

COLORI = (":root{--fondo:#1B1C1D;--testo:#F1F2F2;--tenue:rgba(241,242,242,.65);"
          "--riga:rgba(241,242,242,.14);--accento:#FF8A66}"
          "@media (prefers-color-scheme: light){:root{--fondo:#F5F6F6;--testo:#17191A;"
          "--tenue:rgba(23,25,26,.65);--riga:rgba(23,25,26,.12)}}"
          "body{margin:0;min-height:100vh;display:grid;place-items:center;"
          "background:var(--fondo);color:var(--testo);font:16px/1.5 system-ui,sans-serif}"
          "main{display:grid;gap:16px;width:min(460px,calc(100% - 40px));text-align:center}"
          "h1{font:650 26px/1.2 system-ui,sans-serif;margin:0}p{margin:0;color:var(--tenue)}"
          ".codice{font:600 44px/1 ui-monospace,Consolas,monospace;letter-spacing:.12em;"
          "color:var(--testo);padding:18px 0;border:1px solid var(--riga);border-radius:14px}")


def _pagina(titolo: str, dentro: str) -> str:
    return ("<!doctype html><html lang=\"it\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>{escape(titolo)}</title><style>{COLORI}</style></head><body><main>"
            f"<h1>{escape(titolo)}</h1>{dentro}</main></body></html>")


def _no(richiesta: Request, messaggio: str, stato: int = 403):
    if "text/html" in (richiesta.headers.get("accept") or ""):
        return HTMLResponse(_pagina("Da qui non si entra", f"<p>{escape(messaggio)}</p>"),
                            status_code=stato)
    return JSONResponse({"messaggio": messaggio}, status_code=stato)


class StaticiDaRichiedereSempre(StaticFiles):

    def file_response(self, *argomenti, **parole):
        risposta = super().file_response(*argomenti, **parole)
        domanda = parole.get("scope") or (argomenti[2] if len(argomenti) > 2 else {})
        risposta.headers["cache-control"] = (
            statici_timbrati.PER_SEMPRE
            if statici_timbrati.e_timbrato(domanda.get("query_string", b""))
            else "no-cache")
        return risposta


app.mount("/statici", StaticiDaRichiedereSempre(directory=str(base.CARTELLA / "statici")),
          name="statici")


def _intestazione(scope, nome: bytes) -> str | None:
    for chiave, valore in scope.get("headers", []):
        if chiave.lower() == nome:
            return valore.decode("latin-1")
    return None


def _limite_dei_file(scope) -> tuple[int, str]:
    if scope.get("path") == STRADA_DEL_CAVO:
        return LIMITE_DAL_CAVO, DAL_CAVO_TROPPO
    try:
        dove = accesso.aperto().dove
    except ErroreOfficina:
        dove = None
    return max(SEMPRE_AMMESSI, passaggio.spazio_libero(dove) - SPAZIO_DA_LASCIARE), SENZA_POSTO


class CorpoLimitato:

    def __init__(self, app_dentro):
        self.app_dentro = app_dentro

    async def __call__(self, scope, receive, send):
        tipo = (_intestazione(scope, b"content-type") or "").lower()
        if scope["type"] != "http":
            await self.app_dentro(scope, receive, send)
            return
        limite, detto = LIMITE_DEL_CORPO, TROPPO_GRANDE
        if tipo.startswith("multipart/form-data"):
            limite, detto = _limite_dei_file(scope)
        dichiarata = (_intestazione(scope, b"content-length") or "").strip()
        if dichiarata.isdecimal() and int(dichiarata) > limite:
            await JSONResponse({"messaggio": detto}, status_code=413)(
                scope, receive, send)
            return
        letti = 0

        async def ricevi():
            nonlocal letti
            messaggio = await receive()
            if messaggio["type"] == "http.request":
                letti += len(messaggio.get("body", b""))
                if letti > limite:
                    raise HTTPException(status_code=413, detail=detto)
            return messaggio

        await self.app_dentro(scope, ricevi, send)


app.add_middleware(CorpoLimitato)


def _con_le_intestazioni_di_sicurezza(richiesta: Request, risposta) -> None:
    intestazioni = risposta.headers
    intestazioni["x-frame-options"] = "DENY"
    intestazioni["content-security-policy"] = POLITICA_DEI_CONTENUTI
    intestazioni["x-content-type-options"] = "nosniff"
    intestazioni["referrer-policy"] = "same-origin"
    tipo = (intestazioni.get("content-type") or "").lower()
    if (tipo.startswith(("text/html", "application/json"))
            or (not richiesta.url.path.startswith("/statici/") and _c_e_un_forziere())):
        intestazioni["cache-control"] = "no-store"
    elif (not base.e_questo_computer(richiesta)
          and not richiesta.url.path.startswith("/statici/")):
        intestazioni["cache-control"] = "no-store"


def _c_e_un_forziere() -> bool:
    if sonno.dorme():
        return True
    try:
        return forziere.per(accesso.aperto().dove).protetto
    except ErroreOfficina:
        return False


async def _chi_puo_entrare(richiesta: Request, prosegui):
    no = origine.perche_no(richiesta.method, richiesta.headers)
    if no is not None:
        registro.avviso("web.origine_rifiutata")
        return _no(richiesta, no)

    da_fuori = richiesta.client.host if richiesta.client else "?"
    try:
        e_locale = ipaddress.ip_address(da_fuori).is_loopback
    except ValueError:
        e_locale = False
    if not e_locale:
        registro.avviso("web.rifiutata")
        return _no(richiesta, NON_RISPONDE_DA_QUI)

    percorso = richiesta.url.path
    if not base.dal_portatile():
        if percorso == origine.STRADA_PER_ENTRARE:
            return await prosegui(richiesta)
        if not origine.e_la_finestra(richiesta.cookies.get(origine.BISCOTTO_DELLA_FINESTRA)):
            registro.avviso("web.senza_la_chiave_della_finestra")
            return _no(richiesta, SOLO_DALLA_FINESTRA)

    if sonno.dorme():
        if blocco.passa_comunque(percorso):
            return await prosegui(richiesta)
        if richiesta.headers.get("accept", "").startswith("application/json"):
            return JSONResponse({"messaggio": sonno.messaggio()}, status_code=403)
        return RedirectResponse("/blocco", status_code=303)

    archivio = accesso.aperto()

    if (not base.dal_portatile() and richiesta.method == "GET"
            and not percorso.startswith("/schermo/")
            and "text/html" in (richiesta.headers.get("accept") or "")
            and base.la_porta().collegato() is not None):
        return RedirectResponse("/schermo/coperta", status_code=303)
    if (percorso in blocco.DALLA_COPERTA and not base.dal_portatile()
            and base.la_porta().collegato() is not None):
        return await prosegui(richiesta)
    if not blocco.passa_comunque(percorso):
        quanti = archivio.impostazione("blocco_dopo_minuti") or 0
        c_e_un_forziere = forziere.per(archivio.dove).protetto
        chi = blocco.chi_e(richiesta)
        if blocco.guardia.controlla(chi, int(quanti), c_e_un_forziere):
            if richiesta.headers.get("accept", "").startswith("application/json"):
                return JSONResponse(
                    {"messaggio": "Il programma si è bloccato da solo. Ricarica "
                                  "la pagina e rimetti la password."},
                    status_code=403)
            return RedirectResponse("/blocco", status_code=303)
        if blocco.e_attivita(percorso):
            blocco.guardia.visto_qualcuno(chi)

    return await prosegui(richiesta)


ARCHIVIO_CHIUSO = ("L'archivio in questo momento è chiuso. Questa pagina riprova da sola. Se resta "
                   "così per qualche minuto, chiudi e riapri il programma.")
METTE_LA_PASSWORD = ("Sto cifrando l'archivio con la tua password. Non chiudere il programma: "
                     "quando ho finito, questa pagina va avanti da sola.")


def _archivio_occupato(richiesta: Request):
    come = avanzamento.come_va()
    testo = METTE_LA_PASSWORD if come["in_corso"] else ARCHIVIO_CHIUSO
    if "text/html" not in (richiesta.headers.get("accept") or ""):
        return JSONResponse({"messaggio": testo}, status_code=503)
    a_che_punto = ""
    if come["in_corso"]:
        percento = f" · {come['percento']}%" if come["percento"] is not None else ""
        a_che_punto = f"<p>{escape(come['cosa'])}{percento}</p>"
    dove = "/"
    if richiesta.method == "GET":
        dove = richiesta.url.path + (f"?{richiesta.url.query}" if richiesta.url.query else "")
    risposta = HTMLResponse(_pagina("Un momento", f"<p>{escape(testo)}</p>{a_che_punto}"),
                            status_code=503)
    risposta.headers["refresh"] = f"3;url={base.percorso_interno(dove, '/')}"
    return risposta


@app.middleware("http")
async def solo_chi_e_autorizzato(richiesta: Request, prosegui):
    try:
        risposta = await _chi_puo_entrare(richiesta, prosegui)
    except ArchivioChiuso:
        risposta = _archivio_occupato(richiesta)
    _con_le_intestazioni_di_sicurezza(richiesta, risposta)
    return risposta


@app.middleware("http")
async def misura_il_tempo(richiesta: Request, prosegui):
    partita = time.perf_counter()
    risposta = await prosegui(richiesta)
    strada = getattr(richiesta.scope.get("route"), "path", "altro")
    tempi.segna(richiesta.method, strada, time.perf_counter() - partita, risposta.status_code)
    if dal_portatile():
        risposta.headers[STRADA_AL_PORTATILE] = strada
    return risposta


class LePagineVengonoPrima:

    def __init__(self, app_dentro):
        self.app_dentro = app_dentro

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not in_memoria.pagine.attento:
            await self.app_dentro(scope, receive, send)
            return
        numero = in_memoria.pagine.comincia()
        try:
            await self.app_dentro(scope, receive, send)
        finally:
            in_memoria.pagine.finisce(numero)


app.add_middleware(LePagineVengonoPrima)


@app.exception_handler(ErroreOfficina)
async def errore_previsto(richiesta: Request, errore: ErroreOfficina):
    registro.errore("web.errore", codice_noto=False)
    if richiesta.headers.get("accept", "").startswith("application/json"):
        return JSONResponse({"messaggio": errore.messaggio}, status_code=400)
    return base.pagine.TemplateResponse(
        richiesta, "errore.html",
        {**base.comune(richiesta), "messaggio": errore.messaggio,
         "indietro": base.dove_torna(richiesta, "/")},
        status_code=400,
    )


@app.exception_handler(ErroreDellaStrada)
async def strada_sbagliata(richiesta: Request, errore: ErroreDellaStrada):
    if errore.status_code != 404 or "text/html" not in richiesta.headers.get("accept", ""):
        return JSONResponse({"messaggio": str(errore.detail)}, status_code=errore.status_code)
    return base.pagine.TemplateResponse(
        richiesta, "errore.html",
        {**base.comune(richiesta), "titolo": "Questa pagina non c'è",
         "messaggio": "Il collegamento porta a una pagina che non esiste più.",
         "indietro": base.dove_torna(richiesta, "/")},
        status_code=404,
    )


@app.exception_handler(OverflowError)
async def numero_troppo_grande(richiesta: Request, errore: OverflowError):
    registro.avviso("web.numero_troppo_grande")
    return await strada_sbagliata(richiesta, ErroreDellaStrada(status_code=404,
                                                               detail="Non c'è."))


@app.exception_handler(sqlite3.IntegrityError)
async def roba_che_non_ce_piu(richiesta: Request, errore: sqlite3.IntegrityError):
    if "FOREIGN KEY" not in str(errore):
        registro.errore("web.vincolo_rotto")
        return JSONResponse({"messaggio": "Qualcosa non ha funzionato."}, status_code=500)
    registro.avviso("web.roba_sparita")
    return await errore_previsto(richiesta, ErroreOfficina(
        "Quello su cui stavi lavorando non c'è più: ricarica la pagina."))


for _vincolo in motore.IntegrityError:
    if _vincolo is not sqlite3.IntegrityError:
        app.add_exception_handler(_vincolo, roba_che_non_ce_piu)


entrate = APIRouter()


@entrate.get(origine.STRADA_PER_ENTRARE)
def entra_dalla_finestra(richiesta: Request, t: str = "", vai: str = "/"):
    if not base.e_questo_computer(richiesta) or not origine.e_la_finestra(t):
        registro.avviso("web.entrata_sbagliata")
        return _no(richiesta, SOLO_DALLA_FINESTRA)
    risposta = RedirectResponse(base.percorso_interno(vai, "/"), status_code=303)
    risposta.set_cookie(origine.BISCOTTO_DELLA_FINESTRA, origine.chiave_della_finestra(),
                        path="/", httponly=True, samesite="strict")
    return risposta


ZONE = (importazione, galleria, scatto, etichetta, sistemare, doppioni, albero, persone,
        luoghi, stato, lavoro, aspetto, misura, schermo, impostazioni, modelli,
        intelligenza, generale, senza_data, telefono, miglioramento, sincronia, benvenuto, in3d,
        tempo, copia_esterna, ritocco, ritocco_video, ritocco_pagina,
        stampa, gara_motori, chiavi, taglio,
        sagome_strade, banco_prove, confronto_pezzi, gara_oggetti_strade,
        foto_profilo_strade, oggetti_imparati_strade, prova_sul_video_strade)

app.include_router(entrate)
for zona in ZONE:
    app.include_router(zona.strada)


def tutte_le_strade() -> list:
    return [*entrate.routes, *(strada for zona in ZONE for strada in zona.strada.routes)]


gc.collect()
gc.freeze()
