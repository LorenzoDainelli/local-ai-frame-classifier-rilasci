from __future__ import annotations

import json
import struct
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from strumenti.archivio_di_prova import dati_oi, rete

PEZZO = 16384
SOF = set(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def misure_da_jpeg(dati: bytes) -> tuple[int, int] | None:
    if dati[:2] != b"\xff\xd8":
        return None
    posizione = 2
    while posizione + 4 <= len(dati):
        if dati[posizione] != 0xFF:
            posizione += 1
            continue
        marcatore = dati[posizione + 1]
        if marcatore == 0xFF:
            posizione += 1
            continue
        if marcatore in (0xD8, 0x01) or 0xD0 <= marcatore <= 0xD7:
            posizione += 2
            continue
        lunghezza = struct.unpack(">H", dati[posizione + 2:posizione + 4])[0]
        if marcatore in SOF:
            if posizione + 9 > len(dati):
                return None
            altezza, larghezza = struct.unpack(">HH", dati[posizione + 5:posizione + 9])
            return larghezza, altezza
        posizione += 2 + lunghezza
    return None


def _una(identificatore: str) -> tuple[str, list[int] | None]:
    url = dati_oi.URL_FOTO.format(id=identificatore)
    for _ in range(4):
        try:
            richiesta = urllib.request.Request(
                url, headers={"User-Agent": rete.AGENTE, "Range": f"bytes=0-{PEZZO - 1}"})
            with urllib.request.urlopen(richiesta, timeout=30) as risposta:
                misure = misure_da_jpeg(risposta.read())
            return identificatore, list(misure) if misure else None
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            continue
    return identificatore, None


def leggi_tutte(identificatori: list[str], archivio: Path, fili: int = 32) -> dict[str, list[int]]:
    note: dict[str, list[int]] = json.loads(archivio.read_text()) if archivio.exists() else {}
    da_fare = [i for i in identificatori if i not in note]
    with ThreadPoolExecutor(max_workers=fili) as gruppo:
        for indice, (identificatore, misure) in enumerate(gruppo.map(_una, da_fare), 1):
            if misure:
                note[identificatore] = misure
            if indice % 2000 == 0:
                archivio.write_text(json.dumps(note))
    archivio.write_text(json.dumps(note))
    return note
