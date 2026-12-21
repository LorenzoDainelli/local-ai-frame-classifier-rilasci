from __future__ import annotations

import threading
from collections.abc import Callable

from officina import registro

OGNI_QUANTO = 60.0
MINIMO_MINUTI = 15
DORME_GIA = ("L'archivio si è chiuso del tutto perché non lo usavi da tanto. Scrivi la "
             "password e lo riapro: con un archivio grande ci vuole qualche minuto.")

_dorme = threading.Event()
_lucchetto = threading.Lock()
_sveglia: Callable[[str], None] | None = None
_rimandato_per: str | None = None


def dorme() -> bool:
    return _dorme.is_set()


def comincia() -> None:
    _dorme.set()


def finisce() -> None:
    global _rimandato_per
    _dorme.clear()
    _rimandato_per = None


def imposta_la_sveglia(funzione: Callable[[str], None] | None) -> None:
    global _sveglia
    with _lucchetto:
        _sveglia = funzione


def sveglia(password: str) -> None:
    with _lucchetto:
        funzione = _sveglia
    if funzione is not None and dorme():
        funzione(password)


def minuti_di_chiusura(scritti) -> int:
    try:
        minuti = int(scritti or 0)
    except (TypeError, ValueError):
        return 0
    if minuti <= 0:
        return 0
    return max(minuti, MINIMO_MINUTI)


def e_ora(fermo_da_secondi: float, blocco_minuti: int, chiusura_minuti: int) -> bool:
    if blocco_minuti <= 0 or chiusura_minuti <= 0:
        return False
    return fermo_da_secondi >= chiusura_minuti * 60


def rimanda(perche: str, quanti: int) -> None:
    global _rimandato_per
    if _rimandato_per == perche:
        return
    _rimandato_per = perche
    registro.avviso("sonno.rimandato", perche=registro.Parola(perche), quanti=quanti)


def non_piu_rimandato() -> None:
    global _rimandato_per
    _rimandato_per = None
