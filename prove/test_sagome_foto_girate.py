from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from officina.immagini import lettura
from officina.importazione.motore import Motore
from officina.miglioria import metadati
from prove.test_ritocco import _file_di

LARGA, ALTA = 320, 192
GIRI = {1: None, 2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
        4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
        6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
        8: Image.Transpose.ROTATE_90}


def _quadro() -> Image.Image:
    numeri = np.full((ALTA, LARGA, 3), 90, np.uint8)
    numeri[:ALTA // 2, :LARGA // 2] = (220, 30, 30)
    numeri[:ALTA // 2, LARGA // 2:] = (30, 200, 30)
    numeri[ALTA // 2:, :LARGA // 2] = (30, 30, 220)
    return Image.fromarray(numeri)


def _diverse(una: Image.Image, altra: Image.Image) -> float:
    assert una.size == altra.size
    return float(np.abs(np.asarray(una.convert("RGB"), int)
                        - np.asarray(altra.convert("RGB"), int)).mean())


@pytest.mark.parametrize("formato", ["JPEG", "HEIF"])
@pytest.mark.parametrize("orientamento", GIRI)
def test_sam_e_la_pagina_vedono_la_foto_nello_stesso_verso(archivio, tmp_path, formato,
                                                          orientamento):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    if formato == "HEIF":
        pytest.importorskip("pillow_heif").register_heif_opener()
    nome = f"girata.{'jpg' if formato == 'JPEG' else 'heic'}"
    dove = tmp_path / "foto" / nome
    dove.parent.mkdir()
    exif = Image.Exif()
    exif[lettura.ORIENTAMENTO_EXIF] = orientamento
    _quadro().save(dove, formato, quality=95, exif=exif.tobytes())
    motore = Motore(archivio)
    motore.prepara([dove.parent])
    motore.esegui()
    risposta = TestClient(app, client=("127.0.0.1", 51000)).get(
        f"/immagine/{_file_di(archivio, nome)}?lato=1600")
    assert risposta.status_code == 200
    vista = Image.open(io.BytesIO(risposta.content))
    giro = GIRI[orientamento]
    attesa = _quadro().transpose(giro) if giro is not None else _quadro()
    assert _diverse(metadati.apri(dove).immagine, attesa) < 12
    assert _diverse(vista, attesa) < 12
