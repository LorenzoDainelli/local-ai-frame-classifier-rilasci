from __future__ import annotations

import contextlib
import threading
from pathlib import Path

from officina import registro
from officina.miglioria import ram

PEZZO = 8 * 1024 * 1024
DA_LASCIARE_LIBERA = 2 * 1024 ** 3


def quanto_ci_sta(libera: int | None) -> int:
    return max(0, (libera or 0) - DA_LASCIARE_LIBERA)


def _quote(file: tuple[Path, ...], posto: int) -> list[tuple[Path, int]]:
    quote = []
    for uno in file:
        try:
            quanto = min(uno.stat().st_size, posto)
        except OSError:
            continue
        posto -= quanto
        if quanto > 0:
            quote.append((uno, quanto))
    return quote


def _leggi(file: Path, quanto: int, basta: threading.Event) -> None:
    posto = bytearray(PEZZO)
    letti = 0
    try:
        with open(file, "rb", buffering=0) as dentro:
            while letti < quanto and not basta.is_set():
                presi = dentro.readinto(posto)
                if not presi:
                    return
                letti += presi
    except OSError as errore:
        registro.avviso("archivio.non_letto_in_anticipo",
                        tipo=registro.tipo_di(errore))


@contextlib.contextmanager
def leggi(*file: Path):
    try:
        libera = ram.libera()
    except (OSError, ValueError, AttributeError):
        libera = None
    basta = threading.Event()
    fili = [threading.Thread(target=_leggi, args=(uno, quanto, basta), daemon=True,
                             name="legge in anticipo")
            for uno, quanto in _quote(file, quanto_ci_sta(libera))]
    for filo in fili:
        filo.start()
    try:
        yield
    finally:
        basta.set()
        for filo in fili:
            filo.join()


__all__ = ["leggi", "quanto_ci_sta"]
