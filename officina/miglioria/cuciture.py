from __future__ import annotations

import math
from itertools import pairwise

import numpy as np
from PIL import Image

STRISCIA = 96
PIATTO = 0.5
BLOCCO = 64
FERMO = 1.15
SFOCATO = 2.0
ALTO = 0.9


def posizioni(lunghezza: int, pezzo: int, passo: int) -> list[int]:
    if lunghezza <= pezzo:
        return [0]
    dove = list(range(0, lunghezza - pezzo, passo))
    if dove[-1] + pezzo < lunghezza:
        dove.append(lunghezza - pezzo)
    return dove


def _luce(immagine: Image.Image) -> np.ndarray:
    return np.asarray(immagine.convert("L"), dtype=np.float32)


def _dettaglio(luce: np.ndarray) -> np.ndarray:
    bordo = np.pad(luce, 1, mode="edge")
    return np.abs(4.0 * luce - bordo[:-2, 1:-1] - bordo[2:, 1:-1]
                  - bordo[1:-1, :-2] - bordo[1:-1, 2:])


def _guadagno(dopo: np.ndarray, prima: np.ndarray) -> float | None:
    p = float(prima.mean()) if prima.size else 0.0
    d = float(dopo.mean()) if dopo.size else 0.0
    if p < PIATTO and d < PIATTO:
        return None
    return math.log((d + PIATTO) / (p + PIATTO))


def _salti(dopo: np.ndarray, prima: np.ndarray, linee: list[tuple[float, float]],
           striscia: int, verticali: bool) -> list[float]:
    alto, largo = dopo.shape
    lungo = alto if verticali else largo
    traverso = largo if verticali else alto
    fascia = 2 * striscia
    salti = []
    for linea, mezza in linee:
        a0, a1 = round(linea - mezza - striscia), round(linea - mezza)
        b0, b1 = round(linea + mezza), round(linea + mezza + striscia)
        if a0 < 0 or b1 > traverso:
            continue
        for inizio in range(0, lungo - fascia + 1, fascia):
            fine = inizio + fascia
            if verticali:
                sa, sb = (slice(inizio, fine), slice(a0, a1)), (slice(inizio, fine), slice(b0, b1))
            else:
                sa, sb = (slice(a0, a1), slice(inizio, fine)), (slice(b0, b1), slice(inizio, fine))
            ga, gb = _guadagno(dopo[sa], prima[sa]), _guadagno(dopo[sb], prima[sb])
            if ga is not None and gb is not None:
                salti.append(abs(ga - gb))
    return salti


def _alto(valori: list[float]) -> float | None:
    if not valori:
        return None
    return round(math.exp(float(np.quantile(np.asarray(valori), ALTO))), 2)


def _ferme(dopo: np.ndarray, prima: np.ndarray, blocco: int) -> float | None:
    alto, largo = dopo.shape
    righe, colonne = alto // blocco, largo // blocco
    if righe == 0 or colonne == 0:
        return None
    taglia = (slice(0, righe * blocco), slice(0, colonne * blocco))
    d = dopo[taglia].reshape(righe, blocco, colonne, blocco).mean(axis=(1, 3))
    p = prima[taglia].reshape(righe, blocco, colonne, blocco).mean(axis=(1, 3))
    vivi = (p >= PIATTO) | (d >= PIATTO)
    if not vivi.any():
        return None
    ferme = vivi & (p < SFOCATO) & (d <= FERMO * p + PIATTO)
    return round(100.0 * float(ferme.sum()) / float(vivi.sum()), 1)


def misura(prima: Image.Image, dopo: Image.Image, volte: int, pezzo: int,
           sovrapposto: float) -> dict:
    largo, alto = dopo.size
    allargata = prima.convert("RGB").resize((largo, alto), Image.Resampling.BICUBIC)
    d, p = _dettaglio(_luce(dopo)), _dettaglio(_luce(allargata))
    piccolo = max(1, pezzo // volte)
    passo = max(1, int(piccolo * (1.0 - sovrapposto)))
    scala_x, scala_y = largo / prima.width, alto / prima.height
    sinistre = posizioni(prima.width, piccolo, passo)
    cime = posizioni(prima.height, piccolo, passo)
    striscia = max(8, round(STRISCIA * scala_x / volte))

    def confini(inizi: list[int], scala: float) -> list[tuple[float, float]]:
        return [((b + a + piccolo) / 2.0 * scala, max(0.0, (a + piccolo - b) / 2.0 * scala))
                for a, b in pairwise(inizi)]

    def centri(inizi: list[int], scala: float) -> list[tuple[float, float]]:
        mezza = (piccolo - passo) / 2.0 * scala
        return [((a + piccolo / 2.0) * scala, mezza) for a in inizi]

    ai_confini = (_salti(d, p, confini(sinistre, scala_x), striscia, True)
                  + _salti(d, p, confini(cime, scala_y), striscia, False))
    in_mezzo = (_salti(d, p, centri(sinistre, scala_x), striscia, True)
                + _salti(d, p, centri(cime, scala_y), striscia, False))
    fuori = {
        "pezzi": len(sinistre) * len(cime),
        "salto_confini": _alto(ai_confini),
        "salto_dentro": _alto(in_mezzo),
        "ferme_pct": _ferme(d, p, max(8, round(BLOCCO * scala_x / volte))),
        "dettaglio_aggiunto": round(math.exp(_guadagno(d, p) or 0.0), 2),
    }
    return {chiave: valore for chiave, valore in fuori.items() if valore is not None}
