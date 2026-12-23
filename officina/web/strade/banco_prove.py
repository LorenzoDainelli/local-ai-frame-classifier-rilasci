from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from officina.archivio import accesso, copie_piccole
from officina.descrittori import sgombero
from officina.errori import ArchivioChiuso, ErroreOfficina
from officina.miglioria import gara_motori
from officina.programma import peso_archivio
from officina import VERSIONE
from officina.web import lavori, tempi
from officina.web.strade import base, misura
from officina.archivio import motore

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
    except (*motore.Error, OSError) as errore:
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


_compatta = {"stato": "mai", "testo": "", "si_puo": False}
_lucchetto_della_compattazione = threading.Lock()


def _stato_della_compattazione() -> dict:
    with _lucchetto_della_compattazione:
        return dict(_compatta)


def _compatta_in_sottofondo() -> None:
    testo = "Compattazione non riuscita: errore inatteso, scritto nel registro. Il database è com'era."
    try:
        esito = sgombero.compatta_adesso(accesso.aperto())
        testo = sgombero.compattazione_a_parole(esito)
    except ErroreOfficina as errore:
        testo = str(errore)
    except (*motore.Error, OSError) as errore:
        testo = (f"Compattazione non riuscita: {type(errore).__name__}. "
                 "SQLite non perde niente: il database è com'era.")
    finally:
        with _lucchetto_della_compattazione:
            _compatta.update(stato="fatto", testo=testo, si_puo=False)


@strada.get("/api/compatta")
def api_stato_della_compattazione():
    return _stato_della_compattazione()


@strada.post("/api/compatta/stima")
def api_stima_della_compattazione():
    with _lucchetto_della_compattazione:
        if _compatta["stato"] == "in corso":
            return dict(_compatta)
    conti = sgombero.stima(accesso.aperto())
    with _lucchetto_della_compattazione:
        _compatta.update(stato="stimato", testo=sgombero.compattazione_a_parole(conti),
                         si_puo=not conti["manca"])
        return dict(_compatta)


@strada.post("/api/compatta")
def api_compatta():
    with _lucchetto_della_compattazione:
        if _compatta["stato"] == "in corso":
            return dict(_compatta)
        if _compatta["stato"] != "stimato" or not _compatta["si_puo"]:
            return {**_compatta, "testo": "Premi prima «Quanto si libera»."}
        _compatta.update(stato="in corso", testo="Faccio la copia di riserva e compatto…",
                         si_puo=False)
        threading.Thread(target=_compatta_in_sottofondo, name="compatta_database",
                         daemon=True).start()
        return dict(_compatta)


lavoro_copie = lavori.Lavoro("le copie di riserva da rimpicciolire", avvisa=True)
_copie = {"stato": "mai", "testo": "", "si_puo": False}
_lucchetto_delle_copie = threading.Lock()


def _segna_le_copie(**cosa) -> dict:
    with _lucchetto_delle_copie:
        _copie.update(cosa)
        return dict(_copie)


def _conta_le_copie() -> None:
    testo, si_puo = "Il conto non è riuscito: le copie sono com'erano.", False
    try:
        testo, si_puo = copie_piccole.stima_a_parole(copie_piccole.stima(accesso.aperto()))
    except ErroreOfficina as errore:
        testo = str(errore)
    finally:
        _segna_le_copie(stato="stimato", testo=testo, si_puo=si_puo)


def _rimpicciolisci_le_copie() -> None:
    testo = "Non sono riuscito a finire: ogni copia è rimasta intera, grande o piccola."
    try:
        testo = copie_piccole.esito_a_parole(copie_piccole.rimpicciolisci(
            accesso.aperto(), lambda cosa: _segna_le_copie(testo=cosa)))
    except ErroreOfficina as errore:
        testo = str(errore)
    finally:
        _segna_le_copie(stato="fatto", testo=testo, si_puo=False)


@strada.get("/api/copie-piccole")
def api_stato_delle_copie():
    return _segna_le_copie()


@strada.post("/api/copie-piccole/stima")
def api_stima_delle_copie():
    with _lucchetto_delle_copie:
        if _copie["stato"] not in ("conto", "in corso"):
            _copie.update(stato="conto", testo="Guardo le copie una per una…", si_puo=False)
            threading.Thread(target=_conta_le_copie, name="conta_le_copie", daemon=True).start()
        return dict(_copie)


@strada.post("/api/copie-piccole")
def api_rimpicciolisci_le_copie():
    altri = [cosa for cosa in lavori.lunghi_in_corso() if cosa != lavoro_copie.cosa]
    with _lucchetto_delle_copie:
        if _copie["stato"] in ("conto", "in corso"):
            return dict(_copie)
        if _copie["stato"] != "stimato" or not _copie["si_puo"]:
            return {**_copie, "testo": "Premi prima «Quanto si libera»."}
        if altri:
            return {**_copie, "testo": copie_piccole.ASPETTA.format(cosa=", ".join(altri))}
        _copie.update(stato="in corso", testo="Comincio dalla prima copia…", si_puo=False)
        lavoro_copie.parti(_rimpicciolisci_le_copie, "copie_piccole")
        return dict(_copie)


@strada.get("/api/tempi")
def api_tempi():
    return {"testo": tempi.resoconto(VERSIONE)}


PAGINE_MISURATE = {"sistemare": "da sistemare"}


class MisuraDellaPagina(BaseModel):
    pagina: str
    caricata_ms: float = Field(ge=0, le=3_600_000)
    blocchi_ms: float = Field(ge=0, le=3_600_000)
    blocchi: int = Field(ge=0, le=1_000_000)
    blocco_piu_lungo_ms: float = Field(ge=0, le=3_600_000)
    immagini: int = Field(ge=0, le=1_000_000)


@strada.post("/api/tempi/pagina")
def api_tempi_della_pagina(misura: MisuraDellaPagina):
    nome = PAGINE_MISURATE.get(misura.pagina)
    if nome is None:
        return {"fatto": False}
    tempi.segna("schermo", f"{nome}: caricata con {misura.immagini} immagini",
                misura.caricata_ms / 1000, 200)
    tempi.segna("schermo", f"{nome}: disegno bloccato, {misura.blocchi} volte",
                misura.blocchi_ms / 1000, 200)
    tempi.segna("schermo", f"{nome}: il blocco più lungo",
                misura.blocco_piu_lungo_ms / 1000, 200)
    return {"fatto": True}


@strada.post("/api/tempi/azzera")
def api_tempi_azzera():
    tempi.azzera()
    return {"fatto": True}
