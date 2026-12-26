from __future__ import annotations

import sys
import threading
import time

TESTO_UNICODE = 13
SPOSTABILE = 0x0002
TENTATIVI = 10
ATTESA = 0.05
MASSIMO = 4 * 1024 * 1024
DURA_UN_SEGRETO = 30.0
FUORI_DALLA_CRONOLOGIA = ("ExcludeClipboardContentFromMonitorProcessing",
                          "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")


class AppuntiOccupati(Exception):
    pass


def _funzioni():
    import ctypes
    from ctypes import wintypes

    utente = ctypes.WinDLL("user32", use_last_error=True)
    nucleo = ctypes.WinDLL("kernel32", use_last_error=True)
    utente.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                       wintypes.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    utente.CreateWindowExW.restype = wintypes.HWND
    utente.DestroyWindow.argtypes = [wintypes.HWND]
    utente.DestroyWindow.restype = wintypes.BOOL
    utente.OpenClipboard.argtypes = [wintypes.HWND]
    utente.OpenClipboard.restype = wintypes.BOOL
    utente.EmptyClipboard.restype = wintypes.BOOL
    utente.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    utente.SetClipboardData.restype = wintypes.HANDLE
    utente.CloseClipboard.restype = wintypes.BOOL
    utente.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    utente.RegisterClipboardFormatW.restype = wintypes.UINT
    utente.GetClipboardSequenceNumber.argtypes = []
    utente.GetClipboardSequenceNumber.restype = wintypes.DWORD
    nucleo.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    nucleo.GlobalAlloc.restype = wintypes.HGLOBAL
    nucleo.GlobalLock.argtypes = [wintypes.HGLOBAL]
    nucleo.GlobalLock.restype = ctypes.c_void_p
    nucleo.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    nucleo.GlobalFree.argtypes = [wintypes.HGLOBAL]
    nucleo.GlobalFree.restype = wintypes.HGLOBAL
    return ctypes, utente, nucleo


def copia_un_segreto(testo: str) -> None:
    copia(testo, segreto=True)
    segno = _segno()
    if segno:
        filo = threading.Timer(DURA_UN_SEGRETO, svuota_se_e_ancora, [segno])
        filo.daemon = True
        filo.start()


def _segno() -> int:
    return _funzioni()[1].GetClipboardSequenceNumber() if sys.platform == "win32" else 0


def svuota_se_e_ancora(segno: int) -> bool:
    if sys.platform != "win32" or _segno() != segno:
        return False
    _, utente, _ = _funzioni()
    finestra = utente.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
    if not finestra:
        return False
    try:
        if not _prendi_gli_appunti(utente, finestra):
            return False
        try:
            return _segno() == segno and bool(utente.EmptyClipboard())
        finally:
            utente.CloseClipboard()
    finally:
        utente.DestroyWindow(finestra)


def copia(testo: str, segreto: bool = False) -> None:
    if not isinstance(testo, str) or len(testo) > MASSIMO:
        raise ValueError
    if sys.platform != "win32":
        raise AppuntiOccupati
    ctypes, utente, nucleo = _funzioni()
    dati = (testo + "\0").encode("utf-16-le")
    finestra = utente.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
    if not finestra:
        raise AppuntiOccupati
    try:
        _metti(ctypes, utente, nucleo, finestra, dati, segreto)
    finally:
        utente.DestroyWindow(finestra)


def _prendi_gli_appunti(utente, finestra) -> bool:
    for _ in range(TENTATIVI):
        if utente.OpenClipboard(finestra):
            return True
        time.sleep(ATTESA)
    return False


def _un_formato(ctypes, utente, nucleo, formato: int, dati: bytes) -> None:
    blocco = nucleo.GlobalAlloc(SPOSTABILE, len(dati))
    if not blocco:
        raise AppuntiOccupati
    dove = nucleo.GlobalLock(blocco)
    if not dove:
        nucleo.GlobalFree(blocco)
        raise AppuntiOccupati
    ctypes.memmove(dove, dati, len(dati))
    nucleo.GlobalUnlock(blocco)
    if not utente.SetClipboardData(formato, blocco):
        nucleo.GlobalFree(blocco)
        raise AppuntiOccupati


def _metti(ctypes, utente, nucleo, finestra, dati: bytes, segreto: bool = False) -> None:
    if not _prendi_gli_appunti(utente, finestra):
        raise AppuntiOccupati
    try:
        if not utente.EmptyClipboard():
            raise AppuntiOccupati
        for nome in FUORI_DALLA_CRONOLOGIA if segreto else ():
            formato = utente.RegisterClipboardFormatW(nome)
            if not formato:
                raise AppuntiOccupati
            _un_formato(ctypes, utente, nucleo, formato, bytes(4))
        _un_formato(ctypes, utente, nucleo, TESTO_UNICODE, dati)
    finally:
        utente.CloseClipboard()
