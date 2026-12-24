from __future__ import annotations

import asyncio
import contextvars
import io
import os
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from PIL import Image, features

from officina.immagini import lettura

QUALITA_AVIF = 82
VELOCITA_AVIF = 8
QUALITA_JPEG = 92
QUALITA_PIENA = 95

LATO_PER_GUARDARE = 2560
INSIEME_AL_MASSIMO = 3
IN_ATTESA_DI_SAM = 4

FILMATI_INSIEME = 2
FILMATI_INSIEME_AL_MASSIMO = 4
FILI_PER_FOTOGRAMMA = 4
PESO_IN_MEMORIA = 96 * 1024 * 1024
MEGA = 1024 * 1024
PESO_DELLE_FOTO = 384 * MEGA
PESO_DELLE_FOTO_MASSIMO = 2048 * MEGA
PARTE_DELLA_RAM_PER_LE_FOTO = 16
PASSO_DELLO_SCHERMO = 256
LATO_MASSIMO_DELLO_SCHERMO = 8192
ATTESA_FRA_I_CONTROLLI = 0.25

a_turno = threading.BoundedSemaphore(INSIEME_AL_MASSIMO)



def filmati_insieme(processori: int | None) -> int:
    if not processori:
        return FILMATI_INSIEME
    return max(FILMATI_INSIEME, min(FILMATI_INSIEME_AL_MASSIMO,
                                    processori // FILI_PER_FOTOGRAMMA))


cantiere = ThreadPoolExecutor(INSIEME_AL_MASSIMO, thread_name_prefix="immagini")
cantiere_delle_piccole = ThreadPoolExecutor(INSIEME_AL_MASSIMO, thread_name_prefix="piccole")
cantiere_dei_filmati = ThreadPoolExecutor(filmati_insieme(os.cpu_count()),
                                          thread_name_prefix="fotogrammi")
cantiere_di_sam = ThreadPoolExecutor(IN_ATTESA_DI_SAM, thread_name_prefix="attesa-sam")


class InMemoria:

    def __init__(self, quanto: int = PESO_IN_MEMORIA):
        self._quanto = quanto
        self._dati: OrderedDict[str, tuple[bytes, str]] = OrderedDict()
        self._peso = 0
        self._lucchetto = threading.Lock()

    def prendi(self, chiave: str) -> tuple[bytes, str] | None:
        with self._lucchetto:
            trovato = self._dati.get(chiave)
            if trovato is not None:
                self._dati.move_to_end(chiave)
            return trovato

    def metti(self, chiave: str, dati: bytes, tipo: str) -> None:
        if len(dati) > self._quanto:
            return
        with self._lucchetto:
            vecchio = self._dati.pop(chiave, None)
            if vecchio is not None:
                self._peso -= len(vecchio[0])
            self._dati[chiave] = (dati, tipo)
            self._peso += len(dati)
            while self._peso > self._quanto:
                _, (tolto, _) = self._dati.popitem(last=False)
                self._peso -= len(tolto)

    def svuota(self) -> None:
        with self._lucchetto:
            self._dati.clear()
            self._peso = 0


def peso_delle_foto(libera: int | None) -> int:
    if not libera:
        return PESO_DELLE_FOTO
    return max(PESO_DELLE_FOTO, min(PESO_DELLE_FOTO_MASSIMO,
                                    libera // PARTE_DELLA_RAM_PER_LE_FOTO))


def _peso_all_avvio() -> int:
    from officina.miglioria import ram

    return peso_delle_foto(ram.libera_all_avvio())


gia_pronte = InMemoria()
foto_pronte = InMemoria(_peso_all_avvio())
foto_dall_archivio = InMemoria(_peso_all_avvio())
_in_preparazione: dict[str, threading.Event] = {}
_lucchetto_della_preparazione = threading.Lock()


def preparata(deposito: InMemoria, chiave: str, funzione, *argomenti) -> tuple[bytes, str] | None:
    while True:
        pronta = deposito.prendi(chiave)
        if pronta is not None:
            return pronta
        with _lucchetto_della_preparazione:
            altrui = _in_preparazione.get(chiave)
            if altrui is None:
                mio = _in_preparazione[chiave] = threading.Event()
                break
        altrui.wait()
        pronta = deposito.prendi(chiave)
        if pronta is not None:
            return pronta
    try:
        fatta = funzione(*argomenti)
        if fatta is not None:
            deposito.metti(chiave, *fatta)
        return fatta
    finally:
        with _lucchetto_della_preparazione:
            _in_preparazione.pop(chiave, None)
        mio.set()


def lato_dello_schermo(lato: int) -> int:
    alto = min(max(int(lato), PASSO_DELLO_SCHERMO), LATO_MASSIMO_DELLO_SCHERMO)
    return -(-alto // PASSO_DELLO_SCHERMO) * PASSO_DELLO_SCHERMO


def _senza_rumore(futuro) -> None:
    if not futuro.cancelled():
        futuro.exception()


async def subito(funzione, *argomenti):
    return await asyncio.to_thread(funzione, *argomenti)


def _quale_cantiere(filmato: bool, piccola: bool) -> ThreadPoolExecutor:
    if filmato:
        return cantiere_dei_filmati
    return cantiere_delle_piccole if piccola else cantiere


async def con_sam(richiesta, funzione, *argomenti):
    return await a_parte(richiesta, funzione, *argomenti, dove=cantiere_di_sam)


async def a_parte(richiesta, funzione, *argomenti, filmato: bool = False,
                  piccola: bool = False, dove: ThreadPoolExecutor | None = None):
    abbandonata = threading.Event()
    contesto = contextvars.copy_context()

    def lavoro():
        if abbandonata.is_set():
            return None
        return contesto.run(funzione, *argomenti)

    futuro = asyncio.get_running_loop().run_in_executor(
        dove or _quale_cantiere(filmato, piccola), lavoro)
    futuro.add_done_callback(_senza_rumore)
    while True:
        finiti, _ = await asyncio.wait({futuro}, timeout=ATTESA_FRA_I_CONTROLLI)
        if finiti:
            return futuro.result()
        if richiesta is not None and await richiesta.is_disconnected():
            abbandonata.set()
            return None


@lru_cache(maxsize=1)
def capacita() -> dict:
    return {
        "avif": bool(features.check("avif")),
        "webp": bool(features.check("webp")),
        "heic": lettura.SA_LEGGERE_HEIC,
    }


def formato_scelto() -> tuple[str, str]:
    if capacita()["avif"]:
        return "AVIF", "image/avif"
    return "JPEG", "image/jpeg"


def da_immagine(immagine: Image.Image, formato: str | None = None,
                qualita: int = QUALITA_JPEG) -> tuple[bytes, str]:
    formato_pillow, tipo = formato_scelto() if formato is None else (formato, "image/jpeg")
    appoggio = io.BytesIO()
    if immagine.mode not in ("RGB", "L"):
        immagine = immagine.convert("RGB")
    if formato_pillow == "AVIF":
        immagine.save(appoggio, "AVIF", quality=QUALITA_AVIF, speed=VELOCITA_AVIF)
    else:
        immagine.save(appoggio, "JPEG", quality=qualita, optimize=True,
                      progressive=True)
    return appoggio.getvalue(), tipo


def per_lo_schermo(immagine: Image.Image) -> tuple[bytes, str]:
    if immagine.mode not in ("RGB", "L"):
        immagine = immagine.convert("RGB")
    appoggio = io.BytesIO()
    immagine.save(appoggio, "JPEG", quality=QUALITA_PIENA, subsampling=0,
                  icc_profile=immagine.info.get("icc_profile"))
    return appoggio.getvalue(), "image/jpeg"


def lato_per_guardare(lato: int | None) -> int:
    return min(max(lato or LATO_PER_GUARDARE, 16), LATO_PER_GUARDARE)


def per_browser(percorso: Path, lato_massimo: int | None = None) -> tuple[bytes, str]:
    immagine = lettura.copia_di_lavoro(percorso, lato_massimo)
    return da_immagine(immagine)


def con_la_luce(percorso: Path, lato_massimo: int | None) -> tuple[bytes, str]:
    from officina.immagini import hdr_foto

    immagine = lettura.copia_di_lavoro(percorso, lato_massimo)
    con_mappa = hdr_foto.in_hdr(percorso, immagine)
    if con_mappa is not None:
        return con_mappa, "image/jpeg"
    if lato_massimo is None:
        return da_immagine(immagine, "JPEG", QUALITA_PIENA)
    return per_lo_schermo(immagine)
