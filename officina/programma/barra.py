from __future__ import annotations

import ctypes
import sys

SENZA = 0
SENZA_NUMERO = 1
NORMALE = 2
TOTALE = 1000
_CLSID = "{56FDF344-FD6D-11d0-958A-006097C9A090}"
_IID = "{EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF}"
_CLSCTX_INPROC_SERVER = 1
_HR_INIT = 3
_SET_PROGRESS_VALUE = 9
_SET_PROGRESS_STATE = 10


class _Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort),
                ("d", ctypes.c_ubyte * 8)]


def _guid(testo: str) -> _Guid:
    guid = _Guid()
    ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(testo), ctypes.byref(guid))
    return guid


def stato_di(percento) -> tuple[int, int]:
    if percento is None:
        return SENZA, 0
    if percento < 0:
        return SENZA_NUMERO, 0
    return NORMALE, round(min(float(percento), 100.0) * TOTALE / 100)


class BarraDelleApplicazioni:

    def __init__(self):
        self._lista = None

    def _metodo(self, indice: int, *tipi):
        tabella = ctypes.cast(self._lista, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        prototipo = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *tipi)
        return prototipo(tabella[indice])

    def _accendi(self) -> None:
        if self._lista is not None:
            return
        lista = ctypes.c_void_p()
        ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(_guid(_CLSID)), None,
                                             _CLSCTX_INPROC_SERVER, ctypes.byref(_guid(_IID)),
                                             ctypes.byref(lista))
        self._lista = lista
        risposta = self._metodo(_HR_INIT)(self._lista)
        if risposta < 0:
            self._lista = None
            raise OSError(f"ITaskbarList3.HrInit: {risposta:#x}")

    def mostra(self, finestra: int, percento) -> None:
        if sys.platform != "win32":
            return
        self._accendi()
        stato, fatto = stato_di(percento)
        if stato == NORMALE:
            self._metodo(_SET_PROGRESS_VALUE, ctypes.c_void_p, ctypes.c_ulonglong,
                         ctypes.c_ulonglong)(self._lista, finestra, fatto, TOTALE)
        self._metodo(_SET_PROGRESS_STATE, ctypes.c_void_p, ctypes.c_int)(
            self._lista, finestra, stato)


__all__ = ["NORMALE", "SENZA", "SENZA_NUMERO", "TOTALE", "BarraDelleApplicazioni", "stato_di"]
