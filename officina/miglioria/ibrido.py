from __future__ import annotations

import numpy as np

from officina.miglioria import finitura

NOME = "ibrido"
VERSIONE = "1"


def maschera(alta: int, larga: int, facce) -> np.ndarray:
    tutta = np.zeros((alta, larga), np.float32)
    for x, y, w, h in facce:
        riquadro = (x * larga, y * alta, w * larga, h * alta)
        a, b, c, d = finitura._taglio(alta, larga, riquadro)
        if c <= a or d <= b:
            continue
        dentro = (riquadro[0] - a, riquadro[1] - b, riquadro[2], riquadro[3])
        np.maximum(tutta[b:d, a:c], finitura._maschera(d - b, c - a, dentro),
                   out=tutta[b:d, a:c])
    return np.clip(tutta, 0.0, 1.0)


def unisci(intera: np.ndarray, volti: np.ndarray, facce) -> tuple[np.ndarray, bool]:
    if intera.shape != volti.shape or intera.dtype != volti.dtype:
        raise ValueError("le due foto devono avere la stessa misura e la stessa profondità")
    if not facce:
        return intera, False
    alta, larga = intera.shape[:2]
    peso = maschera(alta, larga, facce)
    if not peso.any():
        return intera, False
    peso = peso[..., None] if intera.ndim == 3 else peso
    unita = intera.astype(np.float32) * (1.0 - peso) + volti.astype(np.float32) * peso
    massimo = np.iinfo(intera.dtype).max
    return np.clip(np.round(unita), 0, massimo).astype(intera.dtype), True


__all__ = ["NOME", "VERSIONE", "maschera", "unisci"]
