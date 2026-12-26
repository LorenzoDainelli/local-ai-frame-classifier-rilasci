from __future__ import annotations

import contextlib
import secrets
import shutil
import tempfile
from pathlib import Path

from officina import registro

NOME = "in-partenza"
IN_USO: set[str] = set()


def nuova(dove) -> Path:
    sopra = Path(dove.radice) / NOME
    cartella = sopra / secrets.token_hex(8)
    IN_USO.add(cartella.name)
    cartella.mkdir(parents=True)
    return cartella


def butta(cartella: Path) -> None:
    shutil.rmtree(cartella, ignore_errors=True)
    IN_USO.discard(cartella.name)
    with contextlib.suppress(OSError):
        cartella.parent.rmdir()


def pulisci(dove) -> int:
    sopra = Path(dove.radice) / NOME
    vecchie = [c for c in (sopra.iterdir() if sopra.is_dir() else ()) if c.name not in IN_USO]
    for cartella in vecchie:
        butta(cartella)
    if vecchie:
        registro.evento("passaggio.avanzi_tolti", quanti=len(vecchie))
    return len(vecchie)


def spazio_libero(dove=None) -> int:
    dischi = [Path(tempfile.gettempdir())]
    if dove is not None:
        dischi.append(Path(dove.radice))
    liberi = []
    for disco in dischi:
        with contextlib.suppress(OSError):
            liberi.append(shutil.disk_usage(disco).free)
    return min(liberi, default=0)


__all__ = ["butta", "nuova", "pulisci", "spazio_libero"]
