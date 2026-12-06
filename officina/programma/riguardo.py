from __future__ import annotations

import ctypes
import sys

PROCESSORE_SOTTO_IL_NORMALE = 0x00004000
INFORMAZIONE_MEMORIA = 0
MEMORIA_BASSA = 2
INFORMAZIONE_DISCO = 33
DISCO_BASSO = 1


class _Memoria(ctypes.Structure):
    _fields_ = [("MemoryPriority", ctypes.c_uint32)]


def bandiere() -> int:
    return PROCESSORE_SOTTO_IL_NORMALE if sys.platform == "win32" else 0


def con_riguardo(processo, librerie=None) -> dict[str, bool]:
    if sys.platform != "win32":
        return {}
    maniglia = getattr(processo, "_handle", None)
    if maniglia is None:
        return {}
    librerie = librerie or ctypes.windll
    esito: dict[str, bool] = {}
    memoria = _Memoria(MEMORIA_BASSA)
    try:
        esito["memoria"] = bool(librerie.kernel32.SetProcessInformation(
            ctypes.c_void_p(int(maniglia)), INFORMAZIONE_MEMORIA, ctypes.byref(memoria),
            ctypes.sizeof(memoria)))
    except (AttributeError, OSError, ctypes.ArgumentError):
        esito["memoria"] = False
    disco = ctypes.c_uint32(DISCO_BASSO)
    try:
        esito["disco"] = librerie.ntdll.NtSetInformationProcess(
            ctypes.c_void_p(int(maniglia)), INFORMAZIONE_DISCO, ctypes.byref(disco), ctypes.sizeof(disco)) == 0
    except (AttributeError, OSError, ctypes.ArgumentError):
        esito["disco"] = False
    return esito


__all__ = ["bandiere", "con_riguardo"]
