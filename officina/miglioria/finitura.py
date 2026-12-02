from __future__ import annotations

from functools import cache

import numpy as np

from officina.miglioria import fedelta, grana

NOME = "pelle"
VERSIONE = "1"
OTTAVE = (0.5, 1.0, 2.0)
ALLARGA = 1.1
SFUMA = 0.08
SOPRA_IL_PAVIMENTO = 2.0
GRADINO_DEL_PAVIMENTO = 1.0 / 255.0
LATO_DEL_RUMORE = 256
FINESTRA = 8.0
VUOTO = 1e-6
SEME = 0


def _massimo(pixel: np.ndarray) -> float:
    return 65535.0 if pixel.dtype == np.uint16 else 255.0


def _ottava(luce: np.ndarray, sigma: float) -> np.ndarray:
    return grana._sfoca(luce, sigma) - grana._sfoca(luce, 2.0 * sigma)


@cache
def _guadagno(sigma: float) -> float:
    rumore = np.random.default_rng(SEME).normal(0.0, 1.0, (LATO_DEL_RUMORE,) * 2)
    return float(np.sqrt((_ottava(rumore.astype(np.float32), sigma) ** 2).mean()))


def pavimento(sigma: float) -> float:
    return _guadagno(sigma) * GRADINO_DEL_PAVIMENTO / np.sqrt(12.0)


def _guance(banda: np.ndarray, riquadro) -> list | None:
    alta, larga = banda.shape
    x, y, w, h = riquadro
    return fedelta._guance(banda, (x / larga, y / alta, w / larga, h / alta))


def _forza(banda: np.ndarray, riquadro) -> float | None:
    pezzi = _guance(banda, riquadro)
    return None if pezzi is None else fedelta._forza(pezzi)


def pendenza(forze: list[float]) -> float:
    x = np.log(np.asarray(OTTAVE, np.float64))
    y = np.log(np.maximum(np.asarray(forze, np.float64), 1e-12))
    x = x - x.mean()
    return max(0.0, float((x * (y - y.mean())).sum() / (x * x).sum()))


def ottave_nuove(scala: float) -> list[float]:
    nuove = []
    sigma = OTTAVE[0]
    while sigma / scala < OTTAVE[0]:
        nuove.append(sigma)
        sigma *= 2.0
    return nuove[::-1]


def bersaglio(fine: float, k: float, sigma: float, scala: float) -> float:
    return fine * ((sigma / scala) / OTTAVE[0]) ** k


def _energia(banda: np.ndarray, finestra: float) -> np.ndarray:
    return np.sqrt(np.maximum(grana._sfoca(banda ** 2, finestra), 0.0))


def riprendi(su: np.ndarray, pezzo: np.ndarray, maschera: np.ndarray, scala: float) -> None:
    for sigma in OTTAVE:
        largo = sigma * scala
        vero = _ottava(su, largo)
        fatto = _ottava(pezzo, largo)
        quanto_vero = _energia(grana._luce(vero), FINESTRA * largo)
        quanto_fatto = _energia(grana._luce(fatto), FINESTRA * largo)
        peso = np.clip((quanto_vero - quanto_fatto) / (quanto_vero + VUOTO), 0.0, 1.0)
        pezzo += (maschera * peso)[..., None] * (vero - fatto)


def _maschera(alta: int, larga: int, riquadro) -> np.ndarray:
    import cv2

    x, y, w, h = riquadro
    tela = np.zeros((alta, larga), np.float32)
    centro = (round(x + w / 2), round(y + h / 2))
    assi = (max(1, round(w / 2 * ALLARGA)), max(1, round(h / 2 * ALLARGA)))
    cv2.ellipse(tela, centro, assi, 0, 0, 360, 1.0, -1)
    return grana._sfoca(tela, max(0.5, SFUMA * w))


def _rumore(alta: int, larga: int, sigma: float, caso) -> np.ndarray:
    banda = _ottava(caso.normal(0.0, 1.0, (alta, larga)).astype(np.float32), sigma)
    return banda / max(float(np.sqrt((banda ** 2).mean())), 1e-12)


def _taglio(alta: int, larga: int, riquadro) -> tuple[int, int, int, int]:
    x, y, w, h = riquadro
    margine = w * (ALLARGA - 1.0) / 2 + 3.0 * SFUMA * w
    alto = h * (ALLARGA - 1.0) / 2 + 3.0 * SFUMA * w
    return (max(0, int(x - margine)), max(0, int(y - alto)),
            min(larga, int(np.ceil(x + w + margine))), min(alta, int(np.ceil(y + h + alto))))


def _una(vera_luce: np.ndarray, su: np.ndarray, fatta: np.ndarray, faccia, scala: float,
         caso) -> bool:
    alta_o, larga_o = vera_luce.shape
    x, y, w, h = faccia
    nel_vero = (x * larga_o, y * alta_o, w * larga_o, h * alta_o)
    forze = [_forza(_ottava(vera_luce, sigma), nel_vero) for sigma in OTTAVE]
    if any(forza is None for forza in forze):
        return False

    alta, larga = fatta.shape[:2]
    nel_fatto = (x * larga, y * alta, w * larga, h * alta)
    a, b, c, d = _taglio(alta, larga, nel_fatto)
    pezzo = fatta[b:d, a:c]
    dentro = (nel_fatto[0] - a, nel_fatto[1] - b, nel_fatto[2], nel_fatto[3])
    maschera = _maschera(d - b, c - a, dentro)

    riprendi(su[b:d, a:c], pezzo, maschera, scala)

    fine, k = forze[0], pendenza(forze)
    if fine >= SOPRA_IL_PAVIMENTO * pavimento(OTTAVE[0]):
        for sigma in ottave_nuove(scala):
            ora = _forza(_ottava(grana._luce(pezzo), sigma), dentro)
            if ora is None:
                break
            manca = bersaglio(fine, k, sigma, scala) ** 2 - ora ** 2
            if manca <= 0:
                continue
            aggiunta = (np.sqrt(manca) * maschera
                        * _rumore(d - b, c - a, sigma, caso))[..., None]
            pezzo += aggiunta
    np.clip(pezzo, 0.0, 1.0, out=pezzo)
    return True


def rifinisci(originale: np.ndarray, migliorata: np.ndarray, facce) -> tuple[np.ndarray, bool]:
    import cv2

    if not facce or originale.ndim != 3 or migliorata.ndim != 3:
        return migliorata, False
    vera = originale[..., :3].astype(np.float32) / _massimo(originale)
    fatta = migliorata[..., :3].astype(np.float32) / _massimo(migliorata)
    alta, larga = fatta.shape[:2]
    scala = grana.scala_di(vera, fatta)
    if scala <= 1.0:
        return migliorata, False
    su = cv2.resize(vera, (larga, alta), interpolation=cv2.INTER_LANCZOS4)
    vera_luce = grana._luce(vera)
    caso = np.random.default_rng(SEME)
    toccata = False
    for faccia in facce:
        toccata = _una(vera_luce, su, fatta, faccia, scala, caso) or toccata
    if not toccata:
        return migliorata, False
    fuori = migliorata.copy()
    fuori[..., :3] = np.round(fatta * _massimo(migliorata)).astype(migliorata.dtype)
    return fuori, True


__all__ = ["NOME", "VERSIONE", "bersaglio", "ottave_nuove", "pavimento", "pendenza",
           "rifinisci",
           "riprendi"]
