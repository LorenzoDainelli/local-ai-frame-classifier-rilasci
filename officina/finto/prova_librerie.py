from __future__ import annotations

import importlib
import importlib.util
import platform
import sys
import zipfile
from pathlib import Path

from officina.errori import ErroreOfficina
from officina.finto.prova_scarico import SITO_DELLE_LIBRERIE, Voce

VERSIONE = "16.1.0"
LETTORI = {
    ("win32", "amd64"): (
        "fc/7a/22158fb923b2a9a00dfab0e96ef2e8a1763a94dd89e666a5858412383d46",
        "win_amd64",
        "565093ebc93b2f4b76782589564869dadfa83af5b852edebedd8fee746457d06", 31729230),
    ("linux", "x86_64"): (
        "c4/19/a8528d5bba592b3903f44c28dab9cc653c95fcf7393f382d2751a1d1523e",
        "manylinux_2_28_x86_64",
        "adbad2b355c2ee4552cac59762809d791bda90586d134a33c6f13727fb86cb3a", 40874970),
}
SENZA_LETTORE = ("Su questo computer non ho la libreria che legge i video, e non so prenderla da "
                 "solo. L'archivio di prova si prepara su Windows a 64 bit.")
NON_ARRIVATO = ("La libreria che legge i video non è arrivata, e senza non posso preparare gli "
                "scatti. Premi di nuovo per riprovare: quello che è arrivato resta.")


def c_e() -> bool:
    return importlib.util.find_spec("av") is not None


def voce() -> Voce | None:
    if sys.version_info[:2] != (3, 13):
        return None
    trovato = LETTORI.get((sys.platform, platform.machine().lower()))
    if trovato is None:
        return None
    posto, macchina, impronta, byte = trovato
    nome = f"av-{VERSIONE}-cp313-cp313-{macchina}.whl"
    return Voce(f"librerie/{nome}", f"https://{SITO_DELLE_LIBRERIE}/packages/{posto}/{nome}",
                impronta, "sha256", byte, "PyAV")


def _dove(prova: Path) -> Path:
    return Path(prova) / "librerie" / f"av-{VERSIONE}"


def metti_nel_percorso(prova: Path) -> None:
    dove = _dove(prova)
    if dove.is_dir() and not c_e():
        sys.path.append(str(dove))
        importlib.invalidate_caches()


def prepara(prova: Path, scaricati: Path) -> None:
    metti_nel_percorso(prova)
    if c_e():
        return
    presa = voce()
    if presa is None:
        raise ErroreOfficina(SENZA_LETTORE, codice="prova_senza_lettore")
    pacco = Path(scaricati) / presa.nome
    if not pacco.is_file():
        raise ErroreOfficina(NON_ARRIVATO, codice="prova_lettore_non_arrivato")
    dove = _dove(prova)
    a_meta = dove.with_name(dove.name + ".parte")
    a_meta.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(pacco) as chiuso:
        chiuso.extractall(a_meta)
    a_meta.replace(dove)
    metti_nel_percorso(prova)
    if not c_e():
        raise ErroreOfficina(SENZA_LETTORE, codice="prova_senza_lettore")
