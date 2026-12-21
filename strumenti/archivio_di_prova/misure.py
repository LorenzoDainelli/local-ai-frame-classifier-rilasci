from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from strumenti.archivio_di_prova import dati_oi, rete

LATO_DI_MISURA = 512
SOGLIA_PICCOLO = 0.01


def misura_pixel(percorso: Path) -> dict:
    dati = percorso.read_bytes()
    with Image.open(percorso) as immagine:
        larghezza, altezza = immagine.size
        orientamento = int(immagine.getexif().get(0x0112, 1) or 1)
        grigia = immagine.convert("L")
        grigia.thumbnail((LATO_DI_MISURA, LATO_DI_MISURA), Image.Resampling.LANCZOS)
    matrice = np.asarray(grigia, dtype=np.float64)
    return {
        "sha256": hashlib.sha256(dati).hexdigest(),
        "byte": len(dati),
        "larghezza": larghezza,
        "altezza": altezza,
        "orientamento_exif": orientamento,
        "luminanza": round(float(matrice.mean()), 3),
        "nitidezza": round(float(cv2.Laplacian(matrice, cv2.CV_64F).var()), 3),
    }


def _una(identificatore: str, cartella: Path) -> tuple[str, dict | None]:
    percorso = cartella / "foto" / f"{identificatore}.jpg"
    try:
        if not percorso.exists():
            rete.scarica(dati_oi.URL_FOTO.format(id=identificatore), percorso)
        return identificatore, misura_pixel(percorso)
    except (RuntimeError, OSError, ValueError):
        return identificatore, None


def misura_tutte(identificatori: list[str], cartella: Path, fili: int = 16) -> dict[str, dict]:
    archivio = cartella / "misure.json"
    note: dict[str, dict] = json.loads(archivio.read_text()) if archivio.exists() else {}
    da_fare = [i for i in identificatori if i not in note]
    with ThreadPoolExecutor(max_workers=fili) as gruppo:
        for indice, (identificatore, misure) in enumerate(
                gruppo.map(lambda i: _una(i, cartella), da_fare), 1):
            if misure is not None:
                note[identificatore] = misure
            if indice % 200 == 0:
                archivio.write_text(json.dumps(note))
    archivio.write_text(json.dumps(note))
    return note


def riquadri_piccoli(riquadri: list[dict]) -> int:
    return sum(1 for r in riquadri if (r["x1"] - r["x0"]) * (r["y1"] - r["y0"]) < SOGLIA_PICCOLO)


def riquadri_coperti_o_tagliati(riquadri: list[dict]) -> int:
    return sum(1 for r in riquadri if r["coperto"] or r["tagliato"])


def riquadri_di_gruppo(riquadri: list[dict]) -> int:
    return sum(1 for r in riquadri if r["gruppo"])
