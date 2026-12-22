from __future__ import annotations

import hashlib
import math
import re

from officina.descrittori import base, vettori
from officina.finto import prova_nomi

SEME = "officina-prova-1"
DESCRITTORI = ("dinov3", "radio4")
DELLE_PAROLE = "radio4"
VOLTO = 512

PESO_NODO = 1.0
PESO_RAMO = 0.45
PESO_ETICHETTA = 0.30
PESO_RUMORE = 0.55


def _seme(*pezzi) -> int:
    testo = "\x1f".join((SEME, *map(str, pezzi)))
    return int.from_bytes(hashlib.sha256(testo.encode("utf-8")).digest()[:8], "big")


def caso(*pezzi) -> float:
    return _seme(*pezzi) / 2 ** 64


def direzione(dimensione: int, *pezzi):
    numpy = vettori.numpy_o_spiega()
    crudo = numpy.random.default_rng(_seme(dimensione, *pezzi)).standard_normal(dimensione)
    return crudo / numpy.linalg.norm(crudo)


class Impronte:

    def __init__(self, quante_per_etichetta: dict[str, int], totale: int):
        self.quante = quante_per_etichetta
        self.totale = max(1, totale)
        self._tenute: dict[tuple, object] = {}

    def _direzione(self, dimensione: int, *pezzi):
        chiave = (dimensione, *pezzi)
        if chiave not in self._tenute:
            self._tenute[chiave] = direzione(dimensione, *pezzi)
        return self._tenute[chiave]

    def _rarita(self, etichetta: str) -> float:
        if etichetta in prova_nomi.TROPPO_COMUNI:
            return 0.15
        quante = self.quante.get(etichetta, 1)
        return min(1.0, 0.25 + math.log(self.totale / quante) / math.log(self.totale + 1))

    def di(self, descrittore: str, dimensione: int, chiave: str, etichette, fotogramma: int = 0):
        numpy = vettori.numpy_o_spiega()
        somma = PESO_RUMORE * direzione(dimensione, "rumore", descrittore, chiave)
        if fotogramma:
            somma = somma + 0.25 * direzione(dimensione, "fotogramma", descrittore, chiave,
                                             fotogramma)
        rami = set()
        foglie = prova_nomi.foglie()
        for nodo in prova_nomi.nodi_di(etichette):
            somma = somma + PESO_NODO * self._direzione(dimensione, "nodo", nodo)
            rami.add(foglie[nodo][0])
        for ramo in sorted(rami):
            somma = somma + PESO_RAMO * self._direzione(dimensione, "nodo", ramo)
        for etichetta in sorted(set(etichette)):
            somma = somma + PESO_ETICHETTA * self._rarita(etichetta) * self._direzione(
                dimensione, "etichetta", etichetta)
        return (somma / numpy.linalg.norm(somma)).tolist()


def volto(identita: str, chiave: str, vicino_a: str | None = None) -> list[float]:
    centro = direzione(VOLTO, "persona", identita)
    if vicino_a:
        centro = 0.62 * direzione(VOLTO, "persona", vicino_a) + 0.785 * centro
    return (0.90 * centro + 0.436 * direzione(VOLTO, "scatto", chiave)).tolist()


def delle_parole(frase: str, dimensione: int) -> list[float]:
    numpy = vettori.numpy_o_spiega()
    parole = re.findall(r"[^\W\d_]+", frase.lower())
    somma = numpy.zeros(dimensione)
    inglesi = _etichette_in_minuscolo()
    for parola in parole:
        if parola in prova_nomi.PAROLE:
            somma = somma + direzione(dimensione, "nodo", prova_nomi.PAROLE[parola])
        elif parola in inglesi:
            somma = somma + direzione(dimensione, "etichetta", inglesi[parola])
            for nodo in prova_nomi.nodi_di([inglesi[parola]]):
                somma = somma + direzione(dimensione, "nodo", nodo)
    lunga = float(numpy.linalg.norm(somma))
    return (somma / lunga if lunga else somma).tolist()


def _etichette_in_minuscolo() -> dict[str, str]:
    fuori = {}
    for _, etichette in prova_nomi.foglie().values():
        for etichetta in etichette:
            if " " not in etichetta:
                fuori[etichetta.lower()] = etichetta
    return fuori


def descrittore_finto(vero):

    class DescrittoreDiProva(base.Descrittore):
        scheda = vero.scheda

        def __init__(self, _cartella=None):
            super().__init__()

        def descrivi_parole(self, frasi):
            return [delle_parole(frase, self.scheda.dimensione) for frase in frasi]

    return DescrittoreDiProva
