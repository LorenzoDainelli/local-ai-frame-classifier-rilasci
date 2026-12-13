from __future__ import annotations

import sys
import time

TESTO_UNICODE = 13
SPOSTABILE = 0x0002
TENTATIVI = 10
ATTESA = 0.05
MASSIMO = 4 * 1024 * 1024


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
    nucleo.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    nucleo.GlobalAlloc.restype = wintypes.HGLOBAL
    nucleo.GlobalLock.argtypes = [wintypes.HGLOBAL]
    nucleo.GlobalLock.restype = ctypes.c_void_p
    nucleo.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    nucleo.GlobalFree.argtypes = [wintypes.HGLOBAL]
    nucleo.GlobalFree.restype = wintypes.HGLOBAL
    return ctypes, utente, nucleo


def copia(testo: str) -> None:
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
        _metti(ctypes, utente, nucleo, finestra, dati)
    finally:
        utente.DestroyWindow(finestra)


def _metti(ctypes, utente, nucleo, finestra, dati: bytes) -> None:
    for _ in range(TENTATIVI):
        if utente.OpenClipboard(finestra):
            break
        time.sleep(ATTESA)
    else:
        raise AppuntiOccupati
    try:
        if not utente.EmptyClipboard():
            raise AppuntiOccupati
        blocco = nucleo.GlobalAlloc(SPOSTABILE, len(dati))
        if not blocco:
            raise AppuntiOccupati
        dove = nucleo.GlobalLock(blocco)
        if not dove:
            nucleo.GlobalFree(blocco)
            raise AppuntiOccupati
        ctypes.memmove(dove, dati, len(dati))
        nucleo.GlobalUnlock(blocco)
        if not utente.SetClipboardData(TESTO_UNICODE, blocco):
            nucleo.GlobalFree(blocco)
            raise AppuntiOccupati
    finally:
        utente.CloseClipboard()
