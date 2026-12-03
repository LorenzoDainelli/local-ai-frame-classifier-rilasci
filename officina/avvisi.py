from __future__ import annotations

import secrets
import threading
from collections import deque

SOGLIA = 120.0
QUANTI = 50

_lucchetto = threading.Lock()
_elenco: deque[dict] = deque(maxlen=QUANTI)
_ultimo = 0
GIRO = secrets.token_hex(6)


def finito(cosa: str, secondi: float, guasto: str = "") -> None:
    global _ultimo
    if secondi < SOGLIA or not cosa:
        return
    with _lucchetto:
        _ultimo += 1
        _elenco.append({"numero": _ultimo, "cosa": cosa, "guasto": guasto or "",
                        "minuti": round(secondi / 60)})


def dopo(numero: int) -> tuple[int, list[dict]]:
    with _lucchetto:
        return _ultimo, [dict(uno) for uno in _elenco if uno["numero"] > numero]


def svuota() -> None:
    global _ultimo
    with _lucchetto:
        _elenco.clear()
        _ultimo = 0


__all__ = ["GIRO", "QUANTI", "SOGLIA", "dopo", "finito", "svuota"]
