from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import numpy
import pytest

av = pytest.importorskip("av")

from officina.miglioria import video

RITMO = 30
QUADRI = 90
CHIAVI = (0, 11, 37, 52, 80)


def _scena(numero: int, larghezza: int = 64, altezza: int = 48):
    gradiente = numpy.linspace(0, 255, larghezza, dtype=numpy.float32)
    quadro = numpy.empty((altezza, larghezza, 3), dtype=numpy.uint8)
    quadro[..., 0] = (gradiente + numero * 7) % 256
    quadro[..., 1] = (gradiente[::-1] + numero * 3) % 256
    quadro[..., 2] = numero * 2 % 256
    return quadro


def _originale(verso: Path, codec: str) -> Path:
    with av.open(str(verso), "w", format="mp4") as fuori:
        traccia = fuori.add_stream(codec, rate=RITMO)
        traccia.width, traccia.height, traccia.pix_fmt = 64, 48, "yuv420p"
        traccia.time_base = Fraction(1, 600)
        traccia.options = {"g": "1000", "keyint_min": "1000", "sc_threshold": "0",
                           "forced-idr": "1",
                           **({"x265-params": "log-level=error:scenecut=0"}
                              if codec == video.HEVC else {})}
        for numero in range(QUADRI):
            quadro = av.VideoFrame.from_ndarray(_scena(numero), format="rgb24")
            quadro.pts = numero * 20
            quadro.time_base = Fraction(1, 600)
            if numero in CHIAVI:
                quadro.pict_type = av.video.frame.PictureType.I
            for pacchetto in traccia.encode(quadro):
                fuori.mux(pacchetto)
        for pacchetto in traccia.encode():
            fuori.mux(pacchetto)
    return verso


@pytest.mark.parametrize("codec", [video.H264, video.HEVC])
def test_il_migliorato_ha_le_chiavi_dove_le_ha_l_originale(tmp_path, codec):
    originale = _originale(tmp_path / "originale.mp4", codec)
    attese = [Fraction(numero, RITMO) for numero in CHIAVI]
    assert video.istanti_chiave(originale) == attese
    migliorato = tmp_path / "migliorato.mp4"
    video.lavora(originale, migliorato, 128, 96, lambda quadri: iter(list(quadri)))
    trovate = video.istanti_chiave(migliorato)
    assert set(attese) <= set(trovate)


def test_i_tratti_a_120_hanno_le_chiavi_negli_stessi_istanti(tmp_path):
    originale = _originale(tmp_path / "originale.mp4", video.H264)
    verso = Fraction(120)
    chiavi = video.quadri_chiave(video.istanti_chiave(originale), verso)
    assert chiavi == frozenset(numero * 4 for numero in CHIAVI)
    tratti, per_tratto = [], 100
    totale = QUADRI * 4
    for inizio in range(0, totale, per_tratto):
        quanti = min(per_tratto, totale - inizio)
        file = tmp_path / f"{inizio:08d}.mp4"
        video.scrivi_tratto(file, [_scena(n // 4) for n in range(inizio, inizio + quanti)],
                            64, 48, verso, video.H264,
                            chiavi=frozenset(n - inizio for n in chiavi
                                             if inizio <= n < inizio + quanti))
        tratti.append(file)
    unito = tmp_path / "unito.mp4"
    video.unisci_tratti(originale, unito, tratti)
    trovate = set(video.istanti_chiave(unito))
    assert {Fraction(numero, RITMO) for numero in CHIAVI} <= trovate
