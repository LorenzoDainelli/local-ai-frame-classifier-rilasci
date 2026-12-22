from __future__ import annotations

import atexit
import contextlib
import ctypes
import os
import secrets
import select
import signal
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from officina import forziere, registro
from officina.errori import ErroreOfficina

SEGNO = "figlio-"
CODA = ".vivo"
PADRE = "OFFICINA_PADRE"
SEGNO_IN_CASA = "OFFICINA_SEGNO_DEL_FIGLIO"
OGNI_QUANTO = 0.25
ATTESA = 30.0
PER_MORIRE = 10.0
ORFANO = 86
ASPETTA_E_BASTA = 0x00100000
TERMINA = 0x0001
PER_ACCORGERSI = 4 * OGNI_QUANTO
PER_SEMPRE = 0xFFFFFFFF
UNO_LAVORA_ANCORA = (
    "Un lavoro dell'altra volta (il programma si era chiuso di colpo) sta ancora finendo e "
    "tiene aperto l'archivio. Aspetta un minuto e riprova. Non ho toccato niente.")

_tenuti: dict[str, int] = {}


@dataclass(repr=False)
class Legame:
    nome: str
    radice: str
    aperto: bool
    chiave: bytes | None = None
    segno: str | None = None


def _del_forziere(radice) -> str:
    radice = Path(radice)
    return f".{radice.name}.{SEGNO}"


def segno_nuovo(radice) -> str | None:
    if forziere.chiave_aperta(radice) is None:
        return None
    radice = Path(radice)
    return str(radice.with_name(f"{_del_forziere(radice)}{secrets.token_hex(6)}{CODA}"))


def _blocca(file: int) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(file, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def segna(segno: str) -> None:
    file = os.open(segno, os.O_RDWR | os.O_CREAT, 0o600)
    if not _blocca(file):
        os.close(file)
        raise ErroreOfficina(UNO_LAVORA_ANCORA, codice="figlio_vivo")
    _tenuti[segno] = file


def lascia() -> None:
    while _tenuti:
        segno, file = _tenuti.popitem()
        os.close(file)
        with contextlib.suppress(OSError):
            os.unlink(segno)


def aspetta_i_figli(radice) -> None:
    radice = Path(radice)
    scadenza = time.monotonic() + ATTESA
    for segno in sorted(radice.parent.glob(f"{_del_forziere(radice)}*{CODA}")):
        while not _togli_se_morto(segno):
            if time.monotonic() >= scadenza:
                registro.avviso("forziere.un_figlio_lavora_ancora")
                raise ErroreOfficina(UNO_LAVORA_ANCORA, codice="figlio_vivo")
            time.sleep(OGNI_QUANTO)


def _togli_se_morto(segno: Path) -> bool:
    try:
        file = os.open(segno, os.O_RDWR)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    try:
        if not _blocca(file):
            return False
    finally:
        os.close(file)
    with contextlib.suppress(OSError):
        segno.unlink()
    return True


def _aspetta_il_pid(padre: int) -> None:
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = ctypes.c_void_p
        maniglia = kernel.OpenProcess(ASPETTA_E_BASTA, False, padre)
        if maniglia:
            kernel.WaitForSingleObject(ctypes.c_void_p(maniglia), PER_SEMPRE)
        return
    while os.getppid() == padre:
        time.sleep(OGNI_QUANTO)


def _esci_quando(aspetta) -> None:
    def guarda() -> None:
        try:
            aspetta()
        finally:
            os._exit(ORFANO)

    threading.Thread(target=guarda, name="senza-padre", daemon=True).start()


def con_il_segno(bersaglio, segno: str | None, *argomenti) -> None:
    import multiprocessing

    if segno is not None:
        genitore = multiprocessing.parent_process()
        if genitore is not None:
            _esci_quando(genitore.join)
        segna(segno)
    try:
        bersaglio(*argomenti)
    finally:
        lascia()


def per_la_stanza() -> dict[str, str]:
    ambiente = {**os.environ, PADRE: str(os.getpid())}
    ambiente.pop(SEGNO_IN_CASA, None)
    from officina.archivio import accesso

    try:
        segno = segno_nuovo(accesso.aperto().dove.radice)
    except ErroreOfficina:
        segno = None
    if segno is not None:
        ambiente[SEGNO_IN_CASA] = segno
    return ambiente


def nella_stanza() -> None:
    padre, segno = os.environ.get(PADRE, ""), os.environ.get(SEGNO_IN_CASA)
    if not padre.isdecimal() or not segno:
        return
    _esci_quando(lambda: _aspetta_il_pid(int(padre)))
    segna(segno)
    atexit.register(lascia)


def _tieni(pid: int):
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = ctypes.c_void_p
        return kernel.OpenProcess(ASPETTA_E_BASTA | TERMINA, False, pid) or None
    if hasattr(os, "pidfd_open"):
        try:
            return os.pidfd_open(pid)
        except OSError:
            return None
    return None


def _uccidi(maniglia) -> bool:
    if sys.platform == "win32":
        kernel = ctypes.windll.kernel32
        kernel.TerminateProcess(ctypes.c_void_p(maniglia), ORFANO)
        morto = kernel.WaitForSingleObject(ctypes.c_void_p(maniglia),
                                           int(PER_MORIRE * 1000)) == 0
        kernel.CloseHandle(ctypes.c_void_p(maniglia))
        return morto
    try:
        with contextlib.suppress(ProcessLookupError):
            signal.pidfd_send_signal(maniglia, signal.SIGKILL)
        return bool(select.select([maniglia], [], [], PER_MORIRE)[0])
    finally:
        os.close(maniglia)


class Nipoti:

    def __init__(self):
        self._maniglie: list = []
        self._quanti = 0

    def nato(self, pid: int) -> None:
        self._quanti += 1
        maniglia = _tieni(int(pid))
        if maniglia is not None:
            self._maniglie.append(maniglia)

    def finiscono(self) -> None:
        maniglie, self._maniglie = self._maniglie, []
        restano = sum(not _uccidi(maniglia) for maniglia in maniglie)
        if self._quanti > len(maniglie):
            time.sleep(PER_ACCORGERSI)
        self._quanti = 0
        if restano:
            registro.avviso("forziere.un_nipote_non_muore", quanti=restano)


__all__ = ["Legame", "Nipoti", "aspetta_i_figli", "con_il_segno", "lascia", "nella_stanza",
           "per_la_stanza", "segna", "segno_nuovo"]
