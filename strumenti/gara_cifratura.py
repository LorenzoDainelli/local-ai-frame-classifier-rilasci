from __future__ import annotations

import argparse
import ctypes
import hashlib
import os
import random
import sqlite3
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from officina.archivio import motore
from officina.miglioria import ram

MEGA = 1024 * 1024
PEZZO = 8 * MEGA
TABELLE = ("scatti", "impronte", "maschere", "volti")
PESI = {"scatti": (200, 500), "impronte": (4096,), "maschere": (900, 6000, 30000),
        "volti": (2048, 2600)}
FILI = 8
RIGHE = 400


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


def tutto_di_fila(file: Path, basta: threading.Event) -> None:
    posto = bytearray(PEZZO)
    with open(file, "rb", buffering=0) as dentro:
        while not basta.is_set() and dentro.readinto(posto):
            pass


def in_tanti(file: Path, chiave: bytes | None, basta: threading.Event) -> None:
    prima = motore._solo_cifrato(file, chiave)
    lavori = []
    for t in TABELLE:
        ultimo = prima.execute(f"SELECT max(id) FROM {t}").fetchone()[0]
        lavori += [(t, da) for da in range(0, ultimo + 1, RIGHE)]
    prima.close()
    serratura = threading.Lock()
    coda = iter(lavori)

    def uno() -> None:
        c = motore._solo_cifrato(file, chiave)
        try:
            while not basta.is_set():
                with serratura:
                    voce = next(coda, None)
                if voce is None:
                    return
                t, da = voce
                c.execute(f"SELECT sum(length(substr(dati, -1))) FROM {t} WHERE id >= ? AND id < ?",
                          (da, da + RIGHE)).fetchone()
        finally:
            c.close()

    fili = [threading.Thread(target=uno) for _ in range(FILI)]
    for filo in fili:
        filo.start()
    for filo in fili:
        filo.join()


def con_memoria(mega: int):
    vera = motore._copia_dentro

    def copia(arrivo) -> None:
        arrivo.execute(f"PRAGMA main.cache_size = -{mega * 1024}")
        vera(arrivo)

    motore._copia_dentro = copia
    return lambda: setattr(motore, "_copia_dentro", vera)


def corri(nome: str, aiuto: str, memoria: int, da: Path, verso: Path, chiave: bytes) -> float:
    rimetti = con_memoria(memoria) if memoria else (lambda: None)

    def passo(cosa: str, fai, file: list[tuple[Path, bytes | None]]) -> float:
        for uno, _ in file:
            raffredda(uno)
        basta = threading.Event()
        fili = []
        for uno, sua in file:
            if aiuto == "di_fila":
                fili.append(threading.Thread(target=tutto_di_fila, args=(uno, basta)))
            elif aiuto == "in_tanti":
                fili.append(threading.Thread(target=in_tanti, args=(uno, sua, basta)))
        parte, lavoro = time.perf_counter(), time.process_time()
        for filo in fili:
            filo.start()
        fai()
        secondi = time.perf_counter() - parte
        basta.set()
        for filo in fili:
            filo.join()
        mega = da.stat().st_size / MEGA
        print(f"{nome:28} {cosa:10} {secondi:7.1f} s  {mega / secondi:7.0f} MB/s  "
              f"processore {time.process_time() - lavoro:6.1f} s", flush=True)
        return secondi

    try:
        uno = passo("copia", lambda: motore.esporta(da, verso, None, chiave), [(da, None)])
        due = passo("controllo", lambda: motore.confronta(da, None, verso, chiave),
                    [(da, None), (verso, chiave)])
    finally:
        rimetti()
        verso.unlink(missing_ok=True)
    return uno + due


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
    raffredda(da)
    parte = time.perf_counter()
    tutto_di_fila(da, threading.Event())
    print(f"lettura di fila a freddo {da.stat().st_size / MEGA / (time.perf_counter() - parte):.0f} MB/s")
    chiave = bytes(range(32))
    tempi = {}
    for nome, aiuto, memoria in (("come adesso", "", 0), ("piu memoria", "", 512),
                                 ("letto prima di fila", "di_fila", 0),
                                 ("letto prima in tanti", "in_tanti", 0),
                                 ("di fila e piu memoria", "di_fila", 512),
                                 ("come adesso, di nuovo", "", 0)):
        tempi[nome] = corri(nome, aiuto, memoria, da, verso, chiave)
    base = min(tempi["come adesso"], tempi["come adesso, di nuovo"])
    for nome, secondi in tempi.items():
        print(f"{nome:28} {secondi:7.1f} s  {base / secondi:5.2f} volte")
    da.unlink()


if __name__ == "__main__":
    main()
