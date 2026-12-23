from __future__ import annotations

import argparse
import contextlib
import ctypes
import hashlib
import os
import random
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from officina.archivio import in_anticipo, motore
from officina.miglioria import ram

MEGA = 1024 * 1024
TABELLE = ("scatti", "impronte", "maschere", "volti")
PESI = {"scatti": (200, 500), "impronte": (4096,), "maschere": (900, 6000, 30000),
        "volti": (2048, 2600)}


def crea(dove: Path, mega: int) -> None:
    caso = random.Random(7)
    c = sqlite3.connect(dove, isolation_level=None)
    c.execute("PRAGMA cache_size = -800000")
    c.execute("PRAGMA synchronous = OFF")
    c.execute("PRAGMA journal_mode = MEMORY")
    for t in TABELLE:
        c.execute(f"CREATE TABLE {t} (id INTEGER PRIMARY KEY, chi INTEGER, nome TEXT, dati BLOB)")
        c.execute(f"CREATE INDEX i_{t}_chi ON {t} (chi)")
        c.execute(f"CREATE INDEX i_{t}_nome ON {t} (nome)")
    c.execute("BEGIN")
    scritti = numero = 0
    while scritti < mega * MEGA * 0.8:
        t = TABELLE[numero % len(TABELLE)]
        quanto = caso.choice(PESI[t])
        nome = hashlib.sha256(str(numero).encode()).hexdigest()
        c.execute(f"INSERT INTO {t} (chi, nome, dati) VALUES (?, ?, ?)",
                  (caso.randrange(5000), nome, os.urandom(quanto)))
        scritti += quanto + 200
        numero += 1
    c.execute("COMMIT")
    c.close()


def raffredda(file: Path) -> None:
    if sys.platform == "win32":
        apri = ctypes.windll.kernel32.CreateFileW
        apri.restype = ctypes.c_void_p
        maniglia = apri(str(file), 0x80000000, 7, None, 3, 0x20000000, None)
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(maniglia))
        return
    with open(file, "rb+") as dentro:
        os.fsync(dentro.fileno())
        os.posix_fadvise(dentro.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)


def corri(nome: str, aiuta: bool, da: Path, verso: Path, chiave: bytes) -> float:
    def passo(cosa: str, fai, *file: Path) -> float:
        for uno in file:
            raffredda(uno)
        parte = time.perf_counter()
        with in_anticipo.leggi(*file) if aiuta else contextlib.nullcontext():
            fai()
        secondi = time.perf_counter() - parte
        mega = da.stat().st_size / MEGA
        print(f"{nome:24} {cosa:10} {secondi:7.1f} s  {mega / secondi:7.0f} MB/s", flush=True)
        return secondi

    try:
        return (passo("copia", lambda: motore.esporta(da, verso, None, chiave), da)
                + passo("controllo", lambda: motore.confronta(da, None, verso, chiave), da, verso))
    finally:
        verso.unlink(missing_ok=True)


def main() -> None:
    legge = argparse.ArgumentParser()
    legge.add_argument("--mega", type=int, default=1500)
    legge.add_argument("--dove", type=Path, required=True)
    scelte = legge.parse_args()
    scelte.dove.mkdir(parents=True, exist_ok=True)
    da, verso = scelte.dove / "da.sqlite", scelte.dove / "verso.sqlite"
    da.unlink(missing_ok=True)
    crea(da, scelte.mega)
    print(f"database {da.stat().st_size / MEGA:.0f} MB, RAM libera "
          f"{(ram.libera() or 0) / MEGA:.0f} MB, processori {os.cpu_count()}", flush=True)
    chiave = bytes(range(32))
    senza = corri("senza lettura in anticipo", False, da, verso, chiave)
    con = corri("come il programma", True, da, verso, chiave)
    print(f"{senza / con:.2f} volte più veloce")
    da.unlink()


if __name__ == "__main__":
    main()
