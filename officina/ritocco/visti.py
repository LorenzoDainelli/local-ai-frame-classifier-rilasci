from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

from officina.miglioria import ram
from officina.ritocco import gia_seguiti

VISTI = "visti"
NELLO_STATO = "gia_visti"
GB = 1024 ** 3
DA_LASCIARE_LIBERA = 8 * GB
AL_MASSIMO = 12 * GB
PESO_DI_UN_FOTOGRAMMA = 32 * 1024 ** 2
QUANTI_AVANTI = 3
FILI = 2


def posto(libera: int | None) -> int:
    return min(AL_MASSIMO, max(0, (libera or 0) - DA_LASCIARE_LIBERA))


def quanti_ci_stanno(libera: int | None) -> int:
    return posto(libera) // PESO_DI_UN_FOTOGRAMMA


def opzione(gruppo: int, fissi, oltre=()) -> dict:
    fuori = {"gruppo": int(gruppo), "fissi": sorted(int(f) for f in fissi)}
    return {**fuori, gia_seguiti.OLTRE: list(oltre)} if oltre else fuori


def _peso(cosa) -> int:
    if isinstance(cosa, dict):
        return sum(_peso(voce) for voce in cosa.values())
    if isinstance(cosa, (list, tuple)):
        return sum(_peso(voce) for voce in cosa)
    if hasattr(cosa, "tensors"):
        return _peso(cosa.tensors) + _peso(cosa.mask)
    if hasattr(cosa, "element_size"):
        return int(cosa.element_size()) * int(cosa.nelement())
    return 0


def _porta(cosa, come: Callable):
    if isinstance(cosa, dict):
        return {nome: _porta(voce, come) for nome, voce in cosa.items()}
    if isinstance(cosa, (list, tuple)):
        return type(cosa)(_porta(voce, come) for voce in cosa)
    if hasattr(cosa, "tensors"):
        return type(cosa)(_porta(cosa.tensors, come), _porta(cosa.mask, come))
    if hasattr(cosa, "element_size"):
        return come(cosa)
    return cosa


class Visti:

    def __init__(self, libera: Callable[[], int | None] = ram.libera):
        self._libera = libera
        self._chi: tuple | None = None
        self._gruppo: int | None = None
        self._pronti: dict[int, tuple] = {}
        self._pesi: dict[int, int] = {}
        self._uguali: dict[tuple, object] = {}
        self._posto = 0
        self.presi = 0

    def __contains__(self, indice: int) -> bool:
        return int(indice) in self._pronti

    @property
    def peso(self) -> int:
        return sum(self._pesi.values())

    def comincia(self, chiave: str | None, dispositivo: str | None, opzioni: dict) -> None:
        chi = (chiave, dispositivo)
        if chiave is None or chi != self._chi:
            self.svuota()
            self._chi = chi
        gruppo = int(opzioni["gruppo"])
        if gruppo != self._gruppo:
            fissi = set(opzioni.get("fissi") or ())
            for indice in [f for f in self._pronti if f not in fissi]:
                del self._pronti[indice], self._pesi[indice]
            self._gruppo = gruppo
            self._posto = self.peso + posto(self._libera())

    def svuota(self) -> None:
        self._chi = self._gruppo = None
        self._pronti.clear()
        self._pesi.clear()
        self._uguali.clear()
        self._posto = 0

    def _sempre_uguale(self, posto_: tuple, tensore):
        import torch

        gia = self._uguali.get(posto_)
        if gia is None:
            self._uguali[posto_] = tensore
            return tensore
        stesso = (gia.shape == tensore.shape and gia.dtype == tensore.dtype
                  and torch.equal(gia, tensore))
        return gia if stesso else None

    def metti(self, indice: int, visto: tuple | None) -> bool:
        if visto is None or int(indice) in self._pronti:
            return False
        immagine, uscite = _stretta(visto[0]), visto[1]
        fermi, mobili = {}, {}
        for nome, uscita in uscite.items():
            if not isinstance(uscita, dict):
                mobili[nome] = uscita
                continue
            posizioni = [self._sempre_uguale((nome, n), p)
                         for n, p in enumerate(uscita.get("vision_pos_enc") or ())]
            if posizioni and all(p is not None for p in posizioni):
                fermi[nome] = posizioni
                mobili[nome] = {k: v for k, v in uscita.items() if k != "vision_pos_enc"}
            else:
                mobili[nome] = uscita
        peso = _peso(immagine) + _peso(mobili)
        libera = self._libera()
        if self.peso + peso > self._posto or (
                libera is not None and libera - peso < DA_LASCIARE_LIBERA // 2):
            return False
        try:
            fuori = _porta((immagine, mobili), lambda t: (t.device, t.detach().to("cpu", copy=True)))
        except (MemoryError, RuntimeError):
            return False
        self._pronti[int(indice)] = (fuori, fermi)
        self._pesi[int(indice)] = peso
        return True

    def prendi(self, indice: int) -> tuple | None:
        pronto = self._pronti.get(int(indice))
        if pronto is None:
            return None
        (immagine, mobili), fermi = pronto
        uscite = _rimetti(mobili)
        for nome, posizioni in fermi.items():
            uscite[nome]["vision_pos_enc"] = list(posizioni)
        self.presi += 1
        return _rimetti(immagine).float(), uscite


def _stretta(immagine):
    import torch

    mezza = immagine.half()
    return mezza if torch.equal(mezza.float(), immagine) else immagine


def _rimetti(cosa):
    if isinstance(cosa, dict):
        return {nome: _rimetti(voce) for nome, voce in cosa.items()}
    if isinstance(cosa, tuple) and len(cosa) == 2 and hasattr(cosa[1], "element_size"):
        return cosa[1].to(cosa[0], copy=True)
    if isinstance(cosa, (list, tuple)):
        return type(cosa)(_rimetti(voce) for voce in cosa)
    if hasattr(cosa, "tensors"):
        return type(cosa)(_rimetti(cosa.tensors), _rimetti(cosa.mask))
    return cosa


def ricorda_cio_che_vede(modello):
    vede = modello._get_image_feature

    def _get_image_feature(stato, indice, quanti):
        visti = stato.get(NELLO_STATO)
        if visti is None or indice in stato["cached_features"]:
            return vede(stato, indice, quanti)
        pronto = visti.prendi(indice)
        if pronto is not None:
            stato["cached_features"] = {indice: pronto}
            return vede(stato, indice, quanti)
        fuori = vede(stato, indice, quanti)
        visti.metti(indice, stato["cached_features"].get(indice))
        return fuori

    modello._get_image_feature = _get_image_feature
    return modello


class InAnticipo:

    def __init__(self, quadri, salta: Callable[[int], bool] = lambda _: False):
        self.quadri = quadri
        self._salta = salta
        self._pronti: dict[int, Future] = {}
        self._ultimo: int | None = None
        self._lucchetto = threading.Lock()

    def __len__(self) -> int:
        return len(self.quadri)

    def __getitem__(self, indice: int):
        indice = int(indice)
        with self._lucchetto:
            verso = -1 if self._ultimo is not None and indice < self._ultimo else 1
            self._ultimo = indice
            pronto = self._pronti.pop(indice, None)
            prossimi = [indice + verso * n for n in range(1, QUANTI_AVANTI + 1)]
            for vecchio in [f for f in self._pronti if f not in prossimi]:
                self._pronti.pop(vecchio).cancel()
            for f in prossimi:
                if 0 <= f < len(self.quadri) and f not in self._pronti and not self._salta(f):
                    self._pronti[f] = _fili().submit(self.quadri.__getitem__, f)
        if pronto is None or pronto.cancelled():
            return self.quadri[indice]
        return pronto.result()


_aperti: ThreadPoolExecutor | None = None


def _fili() -> ThreadPoolExecutor:
    global _aperti
    if _aperti is None:
        _aperti = ThreadPoolExecutor(FILI, thread_name_prefix="prossimi_fotogrammi")
    return _aperti


__all__ = ["NELLO_STATO", "VISTI", "InAnticipo", "Visti", "opzione", "quanti_ci_stanno",
           "ricorda_cio_che_vede"]
