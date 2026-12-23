from __future__ import annotations

import threading
import time
from pathlib import Path

PREPARA = "Preparo l'archivio"
COPIA = "Cifro"
CONTROLLA = "Rileggo e controllo"
DATABASE = "il database"
RISERVA = "la copia di riserva {numero} di {quante}"
FILE = "gli altri file"
VOLTE_DI_UN_DATABASE = 2
QUASI = 0.99
SECONDI_PER_STIMARE = 20.0
PARTE_PER_STIMARE = 0.02

_serratura = threading.Lock()
_vuoto = {"in_corso": False, "cosa": "", "fatti": 0, "totale": 0, "dal": None,
          "cresce": None, "pezzo": 0, "alto": 0.0}
_stato: dict = dict(_vuoto)


def comincia(totale: int) -> None:
    with _serratura:
        _stato.update(_vuoto, in_corso=True, cosa=PREPARA, totale=max(0, int(totale)),
                      dal=time.monotonic())


def finisci() -> None:
    with _serratura:
        _stato.update(_vuoto)


def di(cosa: str) -> None:
    with _serratura:
        _stato["cosa"] = cosa


def cresce(file: Path, pezzo: int) -> None:
    with _serratura:
        _stato["cresce"], _stato["pezzo"] = file, int(pezzo)


def fatto(quanti: int) -> None:
    with _serratura:
        _stato["cresce"], _stato["pezzo"] = None, 0
        _stato["fatti"] += int(quanti)


def _del_file(file: Path | None, pezzo: int) -> int:
    if file is None:
        return 0
    try:
        return min(file.stat().st_size, pezzo)
    except OSError:
        return 0


def come_va() -> dict:
    with _serratura:
        parte = None
        if _stato["totale"]:
            fatti = _stato["fatti"] + _del_file(_stato["cresce"], _stato["pezzo"])
            parte = _stato["alto"] = max(_stato["alto"], min(QUASI, fatti / _stato["totale"]))
        passati = time.monotonic() - _stato["dal"] if _stato["dal"] is not None else 0.0
        mancano = None
        if parte and parte >= PARTE_PER_STIMARE and passati >= SECONDI_PER_STIMARE:
            mancano = round(passati * (1 - parte) / parte)
        return {"in_corso": _stato["in_corso"], "cosa": _stato["cosa"],
                "percento": None if parte is None else int(parte * 100),
                "secondi": round(passati), "mancano": mancano}
