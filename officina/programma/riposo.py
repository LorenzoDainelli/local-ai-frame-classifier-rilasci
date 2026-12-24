from __future__ import annotations

import ctypes
import sys

GIRO_DELL_OROLOGIO = 0xFFFFFFFF


class _UltimoTocco(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def computer_fermo_da() -> float | None:
    if sys.platform != "win32":
        return None
    tocco = _UltimoTocco()
    tocco.cbSize = ctypes.sizeof(tocco)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(tocco)):
        return None
    adesso = ctypes.windll.kernel32.GetTickCount()
    return ((adesso - tocco.dwTime) & GIRO_DELL_OROLOGIO) / 1000.0


def nessuno_lo_usa(secondi: float) -> bool:
    from officina.web import blocco

    fermo = computer_fermo_da()
    if fermo is not None and fermo < secondi:
        return False
    return not blocco.guardia.usato_da_poco(secondi)
