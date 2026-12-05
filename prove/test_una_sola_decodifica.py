from __future__ import annotations

import random

import pytest
from PIL import Image

from officina.doppioni import occhio
from officina.immagini import lettura


def _foto(cartella, formato, estensione, orientamento):
    caso = random.Random(orientamento)
    immagine = Image.new("RGB", (1500, 1000))
    immagine.putdata([(x * 255 // 1500, caso.randrange(256), (x + y) % 256)
                      for y in range(1000) for x in range(1500)])
    exif = Image.Exif()
    exif[0x0112] = orientamento
    percorso = cartella / f"prova{orientamento}.{estensione}"
    immagine.save(percorso, formato, exif=exif.tobytes())
    return percorso


@pytest.mark.parametrize("orientamento", [1, 6, 3])
@pytest.mark.parametrize("formato,estensione", [("PNG", "png"), ("WEBP", "webp"), ("HEIF", "heic")])
def test_dalla_foto_intera_escono_la_stessa_impronta_e_la_stessa_miniatura(
        tmp_path, formato, estensione, orientamento):
    if formato == "HEIF":
        pytest.importorskip("pillow_heif").register_heif_opener()
    percorso = _foto(tmp_path, formato, estensione, orientamento)
    intera = lettura.intera_se_non_si_riduce(percorso)
    assert intera is not None
    with intera, lettura.copia_di_lavoro(percorso, 640) as prima, lettura.ridotta(intera, 640) as dopo:
        assert occhio.dell_intera(intera) == occhio.del_percorso(percorso)
        assert prima.size == dopo.size and prima.tobytes() == dopo.tobytes()


def test_le_jpeg_si_aprono_ancora_ridotte(tmp_path):
    percorso = tmp_path / "prova.jpg"
    Image.new("RGB", (800, 600), "teal").save(percorso, "JPEG")
    assert lettura.intera_se_non_si_riduce(percorso) is None


def test_il_colore_della_miniatura_appena_fatta_non_si_rilegge(archivio, tmp_path):
    from officina.importazione import miniature

    percorso = tmp_path / "prova.png"
    Image.new("RGB", (900, 600), (200, 40, 90)).save(percorso)
    nome = miniature.fai(archivio, "a" * 64, percorso, "immagine", 640)
    assert nome
    trovato, colore = miniature._colore_appena_fatto(nome)
    assert trovato and colore == miniature.colore_di(archivio.leggi_miniatura(nome))
    assert miniature._colore_appena_fatto(nome) == (False, None)
