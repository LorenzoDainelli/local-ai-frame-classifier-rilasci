from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from officina.programma import carta

NOME_DEL_FILE = "ultima-chiusura.json"
PASSI_AL_MASSIMO = 64

_lucchetto = threading.Lock()
_attivo: list = [None]


def file_dei_tempi() -> Path:
    return carta.casa() / NOME_DEL_FILE


class Cronometro:

    def __init__(self, dove: str):
        self.dove = dove
        self.partito = time.monotonic()
        self._dal = self.partito
        self.quando = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        self.passi: list[tuple[str, int]] = []

    def passo(self, nome: str) -> None:
        adesso = time.monotonic()
        with _lucchetto:
            if len(self.passi) < PASSI_AL_MASSIMO:
                self.passi.append((nome, round((adesso - self._dal) * 1000)))
            self._dal = adesso

    def scrivi(self) -> None:
        with _lucchetto:
            dentro = {"dove": self.dove, "quando": self.quando,
                      "tutto_ms": round((time.monotonic() - self.partito) * 1000),
                      "passi": [list(p) for p in self.passi]}
        dove = file_dei_tempi()
        provvisorio = dove.with_suffix(".scrittura")
        try:
            dove.parent.mkdir(parents=True, exist_ok=True)
            provvisorio.write_text(json.dumps(dentro), encoding="utf-8")
            os.replace(provvisorio, dove)
        except OSError:
            pass


def parti(dove: str) -> Cronometro:
    cronometro = Cronometro(dove)
    _attivo[0] = cronometro
    return cronometro


def passo(nome: str) -> None:
    cronometro = _attivo[0]
    if cronometro is not None:
        cronometro.passo(nome)


def lascia() -> None:
    _attivo[0] = None


def finisci() -> None:
    cronometro, _attivo[0] = _attivo[0], None
    if cronometro is not None:
        cronometro.scrivi()


def resoconto() -> str:
    try:
        dentro = json.loads(file_dei_tempi().read_text(encoding="utf-8"))
        passi = [(str(nome), int(ms)) for nome, ms in dentro["passi"]]
        testa = (f"Ultima chiusura · {dentro['dove']} · {dentro['quando']} · "
                 f"in tutto {int(dentro['tutto_ms'])} ms")
        fuori = [testa, "passo · ms"]
    except (OSError, ValueError, KeyError, TypeError):
        return "Ultima chiusura: non ancora misurata su questo computer."
    return "\n".join(fuori + [f"{nome} · {ms}" for nome, ms in passi])
