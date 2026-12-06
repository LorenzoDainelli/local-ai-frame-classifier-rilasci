from __future__ import annotations

import bisect
import collections
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from officina import registro
from officina.immagini import colori_video, consegna
from officina.immagini import fotogrammi as estrattore
from officina.importazione import quicktime

PESO_MASSIMO = 1536 * consegna.MEGA
PESO_SENZA_MISURA = 512 * consegna.MEGA
PARTE_DELLA_RAM_LIBERA = 4
SCADENZA = 600.0
OGNI_QUANTO_GUARDO = 30.0
LATO_DELLA_PAGINA = 1600


def _ram_libera() -> int | None:
    try:
        import psutil
    except ImportError:
        return None
    try:
        return int(psutil.virtual_memory().available)
    except (psutil.Error, OSError):
        return None


def peso_concesso(libera: int | None) -> int:
    if not libera:
        return PESO_SENZA_MISURA
    return min(PESO_MASSIMO, libera // PARTE_DELLA_RAM_LIBERA)


def quanti_codificano(processori: int | None) -> int:
    return max(1, (processori or 4) // 4)


class _Video:

    def __init__(self, impronta: str, misura: int, adesso: float) -> None:
        self.impronta = impronta
        self.misura = misura
        self.usato = adesso
        self.istanti: list[float] = []
        self.quadri: list[tuple[bytes, str]] = []
        self.peso = 0
        self.finito = False
        self.interrotto = False
        self.fermo = threading.Event()


class Magazzino:

    def __init__(self, orologio=time.monotonic, ram_libera=_ram_libera,
                 ogni_quanto: float = OGNI_QUANTO_GUARDO) -> None:
        self._orologio = orologio
        self._ram_libera = ram_libera
        self._ogni_quanto = ogni_quanto
        self._lucchetto = threading.Lock()
        self._video: _Video | None = None
        self.filo: threading.Thread | None = None

    def riempi(self, percorso: Path, impronta: str, misura: int) -> None:
        adesso = self._orologio()
        with self._lucchetto:
            vecchio = self._video
            if (vecchio is not None and vecchio.impronta == impronta
                    and vecchio.misura == misura and not vecchio.fermo.is_set()):
                vecchio.usato = adesso
                return
            if vecchio is not None:
                vecchio.fermo.set()
            nuovo = _Video(impronta, misura, adesso)
            self._video = nuovo
            self.filo = threading.Thread(target=self._gira, args=(nuovo, percorso),
                                         name="fotogrammi-in-ram", daemon=True)
            self.filo.start()

    def prendi(self, impronta: str, misura: int, numero: int,
               istante: int | None) -> tuple[bytes, str] | None:
        adesso = self._orologio()
        with self._lucchetto:
            video = self._video
            if video is None or video.impronta != impronta or video.misura != misura:
                return None
            if adesso - video.usato > SCADENZA:
                self._togli(video)
                return None
            video.usato = adesso
            if istante:
                indice = bisect.bisect_left(video.istanti, istante - 0.5)
                if indice == len(video.istanti):
                    if not (video.finito and video.istanti):
                        return None
                    indice -= 1
            else:
                indice = numero
                if not 0 <= indice < len(video.quadri):
                    return None
            return video.quadri[indice]

    def svuota(self) -> None:
        with self._lucchetto:
            if self._video is not None:
                self._togli(self._video)

    def stato(self) -> dict:
        with self._lucchetto:
            video = self._video
            if video is None:
                return {"quanti": 0, "peso": 0, "finito": False, "interrotto": False}
            return {"quanti": len(video.quadri), "peso": video.peso,
                    "finito": video.finito, "interrotto": video.interrotto}

    def _togli(self, video: _Video) -> None:
        video.fermo.set()
        video.istanti, video.quadri, video.peso = [], [], 0
        if self._video is video:
            self._video = None

    def _gira(self, video: _Video, percorso: Path) -> None:
        try:
            self._leggi(video, percorso)
        except (OSError, ValueError, RuntimeError, MemoryError) as errore:
            registro.avviso("sagome.fotogrammi_in_ram", tipo=registro.tipo_di(errore))
        finally:
            if not video.finito:
                video.interrotto = True
            self._aspetta_che_scada(video)

    def _aspetta_che_scada(self, video: _Video) -> None:
        while not video.fermo.wait(self._ogni_quanto):
            with self._lucchetto:
                if self._orologio() - video.usato > SCADENZA:
                    self._togli(video)

    def _leggi(self, video: _Video, percorso: Path) -> None:
        if quicktime.campioni_jpeg(percorso) or not estrattore.c_e_il_decodificatore():
            video.interrotto = True
            return
        concesso = peso_concesso(self._ram_libera())
        quanti = quanti_codificano(os.cpu_count())
        in_volo: collections.deque = collections.deque()
        with ThreadPoolExecutor(quanti, thread_name_prefix="fotogrammi-in-ram") as cantiere:
            fila = estrattore.in_fila(percorso, video.misura, colori_video.FINESTRA)
            try:
                for istante, immagine in fila:
                    if video.fermo.is_set() or istante is None:
                        video.interrotto = istante is None
                        return
                    in_volo.append((istante, cantiere.submit(consegna.da_immagine, immagine)))
                    while in_volo and (len(in_volo) > 2 * quanti or in_volo[0][1].done()):
                        if not self._metti(video, concesso, *in_volo.popleft()):
                            return
                while in_volo:
                    if not self._metti(video, concesso, *in_volo.popleft()):
                        return
            finally:
                fila.close()
                for _, lavoro in in_volo:
                    lavoro.cancel()
        with self._lucchetto:
            video.finito = not video.fermo.is_set()

    def _metti(self, video: _Video, concesso: int, istante: float, lavoro) -> bool:
        dati, tipo = lavoro.result()
        with self._lucchetto:
            if video.fermo.is_set():
                return False
            if (video.istanti and istante < video.istanti[-1]) or video.peso + len(dati) > concesso:
                video.interrotto = True
                return False
            video.istanti.append(istante)
            video.quadri.append((dati, tipo))
            video.peso += len(dati)
            return True


magazzino = Magazzino()
