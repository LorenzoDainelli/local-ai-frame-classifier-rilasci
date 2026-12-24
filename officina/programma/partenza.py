from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from officina.programma import carta

NOME_DEL_FILE = "ultimo-avvio.json"
OGNI = 15.0
PER_QUANTO = 600.0
MEGA = 2 ** 20
NOME_NOSTRO = re.compile(r"^[a-z][a-z_-]*$")
PAGINA_PESANTE = 0.5
PAGINE_PER_RIGA = 5

_avviata: list = [None]


def file_dell_avvio() -> Path:
    return carta.casa() / NOME_DEL_FILE


def _byte_nostri() -> tuple[int, int] | None:
    try:
        import psutil
    except ImportError:
        return None
    try:
        processo = psutil.Process()
        tutti = [processo, *processo.children(recursive=True)]
    except (psutil.Error, OSError):
        return None
    letti = scritti = 0
    for uno in tutti:
        try:
            conti = uno.io_counters()
        except (psutil.Error, OSError, AttributeError):
            continue
        letti += int(conti.read_bytes)
        scritti += int(conti.write_bytes)
    return letti, scritti


def _byte_di_tutti() -> tuple[int, int] | None:
    try:
        import psutil

        conti = psutil.disk_io_counters()
    except (ImportError, OSError, RuntimeError):
        return None
    if conti is None:
        return None
    return int(conti.read_bytes), int(conti.write_bytes)


def _fili() -> list[str]:
    return sorted({filo.name for filo in threading.enumerate()
                   if NOME_NOSTRO.match(filo.name or "")})


def _pagine() -> list[list]:
    tempi = sys.modules.get("officina.web.tempi")
    if tempi is None:
        return []
    presi = tempi.prendi_la_finestra()
    pesanti = sorted(((secondi, strada) for strada, secondi in presi.items()
                      if secondi >= PAGINA_PESANTE), reverse=True)[:PAGINE_PER_RIGA]
    return [[strada, round(secondi, 1)] for secondi, strada in pesanti]


def _mb(prima: tuple[int, int] | None, dopo: tuple[int, int] | None) -> list[int | None]:
    if prima is None or dopo is None:
        return [None, None]
    return [max(0, round((d - p) / MEGA)) for p, d in zip(prima, dopo, strict=True)]


class Partenza:

    def __init__(self, versione: str, nostri=_byte_nostri, tutti=_byte_di_tutti,
                 fili=_fili, orologio=time.monotonic, pagine=_pagine) -> None:
        self.versione = versione
        self.quando = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        self._nostri, self._tutti, self._fili, self._orologio = nostri, tutti, fili, orologio
        self._pagine = pagine
        self.partita = orologio()
        self._prima = (self.partita, nostri(), tutti())
        self.righe: list[list] = []
        self._basta = threading.Event()

    def misura(self) -> None:
        adesso, nostri, tutti = self._orologio(), self._nostri(), self._tutti()
        _quando, nostri_prima, tutti_prima = self._prima
        self.righe.append([round(adesso - self.partita), *_mb(nostri_prima, nostri),
                           *_mb(tutti_prima, tutti), self._fili(), self._pagine()])
        self._prima = (adesso, nostri, tutti)
        self.scrivi()

    def scrivi(self) -> None:
        dentro = {"versione": self.versione, "quando": self.quando, "righe": self.righe}
        dove = file_dell_avvio()
        provvisorio = dove.with_suffix(".scrittura")
        try:
            dove.parent.mkdir(parents=True, exist_ok=True)
            provvisorio.write_text(json.dumps(dentro), encoding="utf-8")
            os.replace(provvisorio, dove)
        except OSError:
            pass

    def gira(self, ogni: float = OGNI, per_quanto: float = PER_QUANTO) -> None:
        while not self._basta.wait(ogni):
            self.misura()
            if self._orologio() - self.partita >= per_quanto:
                return

    def ferma(self) -> None:
        self._basta.set()


def parti(versione: str) -> Partenza:
    partenza = Partenza(versione)
    _avviata[0] = partenza
    threading.Thread(target=partenza.gira, name="misura_dell_avvio", daemon=True).start()
    return partenza


def una_volta(versione: str) -> Partenza:
    return _avviata[0] if _avviata[0] is not None else parti(versione)


def _numero(valore) -> str:
    return "?" if valore is None else str(int(valore))


def resoconto() -> str:
    try:
        dentro = json.loads(file_dell_avvio().read_text(encoding="utf-8"))
        testa = f"Ultimo avvio · {dentro['versione']} · {dentro['quando']}"
        righe = [(int(r[0]), r[1], r[2], r[3], r[4], [str(f) for f in r[5]],
                  [f"{p[0]} {float(p[1]):g} s" for p in (r[6] if len(r) > 6 else [])])
                 for r in dentro["righe"]]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return "Ultimo avvio: non ancora misurato su questo computer."
    fuori = [testa, ("secondi · nostri letti MB · nostri scritti MB · "
                     "disco intero letti MB · disco intero scritti MB · fili al lavoro · "
                     "pagine che hanno lavorato")]
    fuori += [f"{s} · {_numero(nl)} · {_numero(ns)} · {_numero(tl)} · {_numero(ts)} · "
              f"{', '.join(fili) or '-'} · {', '.join(pagine) or '-'}"
              for s, nl, ns, tl, ts, fili, pagine in righe]
    return "\n".join(fuori)


__all__ = ["NOME_DEL_FILE", "OGNI", "PER_QUANTO", "Partenza", "file_dell_avvio", "parti",
           "resoconto", "una_volta"]
