from __future__ import annotations

import importlib.util
import sys


def c_e(nome: str) -> bool:
    if nome in sys.modules:
        return sys.modules[nome] is not None
    try:
        return importlib.util.find_spec(nome) is not None
    except (ImportError, ValueError):
        return False
