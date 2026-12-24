from __future__ import annotations

import ctypes
import os
import sys
import threading

MENO_DI_TUTTI = -2


def questo_filo_per_ultimo() -> bool:
    try:
        if sys.platform == "win32":
            nucleo = ctypes.WinDLL("kernel32")
            nucleo.GetCurrentThread.restype = ctypes.c_void_p
            nucleo.SetThreadPriority.argtypes = (ctypes.c_void_p, ctypes.c_int)
            return bool(nucleo.SetThreadPriority(nucleo.GetCurrentThread(), MENO_DI_TUTTI))
        if sys.platform == "linux":
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
            return True
    except OSError:
        return False
    return False
