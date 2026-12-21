from __future__ import annotations

import math
from collections.abc import Iterable

LATO = 256
PIU_LONTANE = 32
QUASI_MAI = 0.99
POCHE = 20
TROPPO = "troppo"
MANCA = "manca"
COPPIE = "coppie"


def griglia(maschera, lato: int = LATO):
    import numpy

    maschera = numpy.asarray(maschera, dtype=bool)
    if maschera.ndim != 2 or not maschera.size:
        return numpy.zeros((lato, lato), dtype=bool)
    centri = (numpy.arange(lato) + 0.5) / lato
    righe = numpy.minimum((centri * maschera.shape[0]).astype(int), maschera.shape[0] - 1)
    colonne = numpy.minimum((centri * maschera.shape[1]).astype(int), maschera.shape[1] - 1)
    return maschera[numpy.ix_(righe, colonne)]


def cambio(prima, dopo) -> tuple[float, float] | None:
    quanta = int(prima.sum())
    if not quanta:
        return None
    return (float((dopo & ~prima).sum()) / quanta, float((prima & ~dopo).sum()) / quanta)


def _quantile(valori: list[float], quota: float) -> float:
    ordinati = sorted(valori)
    posto = min(len(ordinati) - 1, max(0, math.ceil(quota * len(ordinati)) - 1))
    return ordinati[posto]


def limiti(video: Iterable[dict], piu_lontane: int = PIU_LONTANE,
           quota: float = QUASI_MAI, poche: int = POCHE) -> dict | None:
    troppo: dict[int, list[float]] = {}
    manca: dict[int, list[float]] = {}
    for griglie in video:
        fotogrammi = sorted(griglie)
        posti = set(fotogrammi)
        for f in fotogrammi:
            for passo in range(1, piu_lontane + 1):
                if f + passo not in posti:
                    continue
                visto = cambio(griglie[f], griglie[f + passo])
                if visto is None:
                    continue
                troppo.setdefault(passo, []).append(visto[0])
                manca.setdefault(passo, []).append(visto[1])
    if len(troppo.get(1, ())) < poche:
        return None
    fuori_t: list[float] = []
    fuori_m: list[float] = []
    coppie: list[int] = []
    for passo in range(1, piu_lontane + 1):
        if len(troppo.get(passo, ())) >= poche:
            fuori_t.append(max([_quantile(troppo[passo], quota), *fuori_t[-1:]]))
            fuori_m.append(max([_quantile(manca[passo], quota), *fuori_m[-1:]]))
            coppie.append(len(troppo[passo]))
        else:
            fuori_t.append(fuori_t[-1])
            fuori_m.append(fuori_m[-1])
            coppie.append(0)
    return {TROPPO: [round(v, 4) for v in fuori_t], MANCA: [round(v, 4) for v in fuori_m],
            COPPIE: coppie}


class Filtro:

    def __init__(self, limiti_: dict, da: int, ancora) -> None:
        self.troppo = list(limiti_[TROPPO])
        self.manca = list(limiti_[MANCA])
        self.ultimo = int(da)
        self.base = griglia(ancora)
        self.tenute = 0
        self.tolte = 0

    def entra(self, indice: int, maschera) -> bool:
        nuova = griglia(maschera)
        visto = cambio(self.base, nuova)
        if visto is None or not nuova.any():
            self.tolte += 1
            return False
        passo = min(max(1, abs(int(indice) - self.ultimo)), len(self.troppo))
        if visto[0] > self.troppo[passo - 1] or visto[1] > self.manca[passo - 1]:
            self.tolte += 1
            return False
        self.base = nuova
        self.ultimo = int(indice)
        self.tenute += 1
        return True
