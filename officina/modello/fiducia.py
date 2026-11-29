from __future__ import annotations

import math

Z = 1.96

GIUSTE_ALMENO = 0.95


def giuste_almeno(giuste: int, quante: int, z: float = Z) -> float:
    if quante <= 0:
        return 0.0
    p = giuste / quante
    z2 = z * z
    centro = p + z2 / (2 * quante)
    margine = z * math.sqrt(p * (1 - p) / quante + z2 / (4 * quante * quante))
    return (centro - margine) / (1 + z2 / quante)
