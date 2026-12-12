from __future__ import annotations

import json
import threading
from pathlib import Path

from officina import cartelle

NOME = "miglioramento-diario.json"
QUANTI = 40
_chiave = threading.Lock()


def posto(radice: Path) -> Path:
    return Path(radice) / "registro" / NOME


def leggi(radice: Path) -> list[dict]:
    try:
        dati = json.loads(cartelle.leggi_testo(posto(radice)))
    except (OSError, ValueError):
        return []
    if not isinstance(dati, list):
        return []
    return [voce for voce in dati if isinstance(voce, dict)]


def annota(radice: Path, voce: dict) -> None:
    with _chiave:
        voci = (leggi(radice) + [voce])[-QUANTI:]
        dove = posto(radice)
        dove.parent.mkdir(parents=True, exist_ok=True)
        nuovo = dove.with_name(dove.name + ".nuovo")
        nuovo.write_text(json.dumps(voci, ensure_ascii=False), encoding="utf-8")
        cartelle.sostituisci(nuovo, dove)


__all__ = ["NOME", "QUANTI", "annota", "leggi", "posto"]
