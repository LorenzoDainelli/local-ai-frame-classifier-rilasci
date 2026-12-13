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
FILA = 4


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


def _guadagni_a_celle(dopo: np.ndarray, prima: np.ndarray, cella: int) -> np.ndarray:
    alto, largo = dopo.shape
    righe, colonne = alto // cella, largo // cella
    taglia = (slice(0, righe * cella), slice(0, colonne * cella))
    d = dopo[taglia].reshape(righe, cella, colonne, cella).mean(axis=(1, 3))
    p = prima[taglia].reshape(righe, cella, colonne, cella).mean(axis=(1, 3))
    guadagni = np.log((d + PIATTO) / (p + PIATTO))
    guadagni[(p < PIATTO) & (d < PIATTO)] = np.nan
    return guadagni


def _fila_piu_forte(salti: np.ndarray) -> tuple[float, int, int, int] | None:
    lungo, quante = salti.shape
    if lungo < FILA or quante == 0:
        return None
    migliore = None
    for linea in range(quante):
        colonna = salti[:, linea]
        for inizio in range(lungo - FILA + 1):
            pezzo = colonna[inizio:inizio + FILA]
            validi = pezzo[~np.isnan(pezzo)]
            if validi.size < FILA - 1:
                continue
            media = float(validi.mean())
            if migliore is None or abs(media) > abs(migliore[0]):
                migliore = (media, linea, inizio, 0)
    if migliore is None:
        return None
    media, linea, inizio, _ = migliore
    colonna = salti[:, linea]
    da, a = inizio, inizio + FILA
    while da > 0 and not np.isnan(colonna[da - 1]) and colonna[da - 1] * media > media * media / 2:
        da -= 1
    while a < lungo and not np.isnan(colonna[a]) and colonna[a] * media > media * media / 2:
        a += 1
    return media, linea, da, a


def _linea(dopo: np.ndarray, prima: np.ndarray, cella: int,
           confini_x: list[float], confini_y: list[float]) -> dict:
    guadagni = _guadagni_a_celle(dopo, prima, cella)
    alto, largo = dopo.shape
    candidati = []
    verticali = _fila_piu_forte(guadagni[:, :-1] - guadagni[:, 1:])
    if verticali is not None:
        candidati.append(("verticale", verticali, largo, alto, confini_x))
    orizzontali = _fila_piu_forte((guadagni[:-1, :] - guadagni[1:, :]).T)
    if orizzontali is not None:
        candidati.append(("orizzontale", orizzontali, alto, largo, confini_y))
    if not candidati:
        return {}
    verso, (media, linea, da, a), traverso, lungo, confini = max(
        candidati, key=lambda voce: abs(voce[1][0]))
    dove = (linea + 1) * cella
    fuori = {
        "linea_salto": round(math.exp(abs(media)), 2),
        "linea_verticale": 1 if verso == "verticale" else 0,
        "linea_dove_pct": round(100.0 * dove / traverso, 1),
        "linea_da_pct": round(100.0 * da * cella / lungo, 1),
        "linea_a_pct": round(100.0 * a * cella / lungo, 1),
        "linea_meglio_dopo": 0 if media > 0 else 1,
    }
    if confini:
        fuori["linea_dal_confine_px"] = round(min(abs(dove - c) for c in confini))
    return fuori


def _pezzi(dopo: np.ndarray, prima: np.ndarray, sinistre: list[int], cime: list[int],
           piccolo: int, scala_x: float, scala_y: float) -> dict:
    quarto = piccolo / 4.0
    guadagni = []
    for riga, cima in enumerate(cime):
        for colonna, sinistra in enumerate(sinistre):
            y0, y1 = round((cima + quarto) * scala_y), round((cima + 3 * quarto) * scala_y)
            x0, x1 = round((sinistra + quarto) * scala_x), round((sinistra + 3 * quarto) * scala_x)
            guadagno = _guadagno(dopo[y0:y1, x0:x1], prima[y0:y1, x0:x1])
            if guadagno is not None:
                guadagni.append((guadagno, riga, colonna))
    if len(guadagni) < 2:
        return {}
    meno, piu = min(guadagni), max(guadagni)
    return {
        "pezzo_meno": round(math.exp(meno[0]), 2),
        "pezzo_piu": round(math.exp(piu[0]), 2),
        "pezzo_meno_riga": meno[1] + 1,
        "pezzo_meno_colonna": meno[2] + 1,
    }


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
        **_pezzi(d, p, sinistre, cime, piccolo, scala_x, scala_y),
        **_linea(d, p, striscia, [c for c, _ in confini(sinistre, scala_x)],
                 [c for c, _ in confini(cime, scala_y)]),
        "pezzi": len(sinistre) * len(cime),
        "salto_confini": _alto(ai_confini),
        "salto_dentro": _alto(in_mezzo),
        "ferme_pct": _ferme(d, p, max(8, round(BLOCCO * scala_x / volte))),
        "dettaglio_aggiunto": round(math.exp(_guadagno(d, p) or 0.0), 2),
    }
    return {chiave: valore for chiave, valore in fuori.items() if valore is not None}
