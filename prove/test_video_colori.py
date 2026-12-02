from __future__ import annotations

from fractions import Fraction

import numpy as np
import pytest

from officina.immagini import fotogrammi
from officina.miglioria import video

av = fotogrammi.decodificatore()

LARGA, ALTA = 1280, 720
QUADRI = 6


def _scrivi(percorso, formato, primari, trasferimento, matrice, livelli):
    with av.open(str(percorso), "w", format="mov") as fuori:
        traccia = fuori.add_stream("libx265", rate=30)
        traccia.width, traccia.height, traccia.pix_fmt = LARGA, ALTA, formato
        traccia.options = {"x265-params": "log-level=error:lossless=1"}
        contesto = traccia.codec_context
        contesto.color_primaries, contesto.color_trc = primari, trasferimento
        contesto.colorspace, contesto.color_range = matrice, video.LIMITATA
        traccia.time_base = Fraction(1, 30)
        for numero in range(QUADRI):
            quadro = av.VideoFrame(LARGA, ALTA, formato)
            tipo = np.uint16 if formato.endswith("10le") else np.uint8
            for piano, valore in zip(quadro.planes, livelli, strict=True):
                tela = np.full((piano.height, piano.line_size // np.dtype(tipo).itemsize),
                               valore, tipo)
                piano.update(tela.tobytes())
            quadro.colorspace, quadro.color_range = matrice, video.LIMITATA
            quadro.pts = numero
            for pacchetto in traccia.encode(quadro):
                fuori.mux(pacchetto)
        for pacchetto in traccia.encode():
            fuori.mux(pacchetto)


def _atteso(livelli, bit, kr, kb):
    passo = 2 ** (bit - 8)
    y = (livelli[0] - 16 * passo) / (219 * passo)
    cb = (livelli[1] - 128 * passo) / (224 * passo)
    cr = (livelli[2] - 128 * passo) / (224 * passo)
    rosso = y + 2 * (1 - kr) * cr
    blu = y + 2 * (1 - kb) * cb
    verde = (y - kr * rosso - kb * blu) / (1 - kr - kb)
    return np.clip(np.array([rosso, verde, blu]), 0, 1)


def _livelli(percorso):
    with av.open(str(percorso)) as dentro:
        quadro = next(dentro.decode(video=0))
        tipo = np.uint16 if video._bit(quadro) > 8 else np.uint8
        return [int(video._piano(p, tipo)[p.height // 2, p.width // 2])
                for p in quadro.planes[:3]], quadro


@pytest.fixture
def sdr(tmp_path):
    percorso = tmp_path / "sdr.mov"
    _scrivi(percorso, "yuv420p", video.BT709, video.BT709, video.BT709, (93, 100, 192))
    return percorso


@pytest.fixture
def hlg(tmp_path):
    percorso = tmp_path / "hlg.mov"
    _scrivi(percorso, "yuv420p10le", video.BT2020, 18, video.BT2020, (372, 400, 769))
    return percorso


def test_il_piano_legge_colori_e_profondita(sdr, hlg):
    assert video.guarda(sdr).colori == video.Colori(1, 1, 1, 1)
    assert not video.guarda(sdr).profondo
    assert video.guarda(hlg).colori == video.Colori(9, 18, 9, 1)
    assert video.guarda(hlg).profondo


def test_un_video_sd_senza_indicazioni_si_legge_come_bt601():
    class Contesto:
        color_primaries = color_trc = colorspace = color_range = 2

    assert video.colori_di(Contesto(), None, 480) == video.Colori(6, 6, 6, 1)
    assert video.colori_di(Contesto(), None, 1080) == video.Colori(1, 1, 1, 1)


def test_gli_8_bit_si_leggono_con_la_matrice_bt709(sdr):
    quadro = next(video.dritti(sdr))
    atteso = np.floor(_atteso((93, 100, 192), 8, 0.2126, 0.0722) * 255 + 0.5)
    assert quadro.dtype == np.uint8
    assert np.abs(quadro[ALTA // 2, LARGA // 2].astype(int) - atteso).max() <= 1


def test_i_10_bit_hdr_si_leggono_a_16_bit_con_la_matrice_bt2020(hlg):
    quadro = next(video.dritti(hlg, profondo=True))
    atteso = np.floor(_atteso((372, 400, 769), 10, 0.2627, 0.0593) * 65535 + 0.5)
    assert quadro.dtype == np.uint16
    assert np.abs(quadro[ALTA // 2, LARGA // 2].astype(int) - atteso).max() <= 64


def _giro(originale, verso, profondo):
    video.lavora(originale, verso, LARGA, ALTA, lambda quadri: (q for q in quadri),
                 profondo=profondo)


def test_un_video_che_passa_senza_cambi_tiene_i_colori(sdr, tmp_path):
    verso = tmp_path / "uscita.mov"
    _giro(sdr, verso, False)
    livelli, quadro = _livelli(verso)
    assert quadro.format.name == "yuv420p"
    assert max(abs(a - b) for a, b in zip(livelli, (93, 100, 192), strict=True)) <= 1
    piano = video.guarda(verso)
    assert piano.colori == video.Colori(1, 1, 1, 1)


def test_un_video_hdr_resta_hdr_a_10_bit(hlg, tmp_path):
    verso = tmp_path / "uscita.mov"
    _giro(hlg, verso, True)
    livelli, quadro = _livelli(verso)
    assert quadro.format.name == "yuv420p10le"
    assert max(abs(a - b) for a, b in zip(livelli, (372, 400, 769), strict=True)) <= 2
    piano = video.guarda(verso)
    assert piano.profondo and piano.colori == video.Colori(9, 18, 9, 1)


def test_le_opzioni_tengono_la_grana():
    assert all(opzioni["tune"] == "grain" for opzioni in video.OPZIONI.values())
    assert video.codec_di_arrivo("h264", profondo=True) == video.HEVC


def test_i_pezzi_a_16_bit_tornano_identici(tmp_path):
    from officina.miglioria import pezzi

    dove = tmp_path / "1-a.mov.pezzi"
    caso = np.random.default_rng(3)
    quadri = [caso.integers(0, 65536, (36, 64, 3), dtype=np.uint16) for _ in range(3)]
    fatti = pezzi.Pezzi(dove, {"prova": 1})
    fatti.salva(0, quadri)
    tornati = list(fatti.rileggi())
    assert all(t.dtype == np.uint16 and np.array_equal(t, q)
               for t, q in zip(tornati, quadri, strict=True))
