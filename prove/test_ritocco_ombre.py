from __future__ import annotations

import numpy
import pytest
from PIL import Image

from officina.ritocco import ombre, togliere, togliere_video

pytest.importorskip("cv2")
LARGA, ALTA = 640, 480


def _scena():
    caso = numpy.random.default_rng(3)
    grana = caso.normal(0, 3, (ALTA, LARGA, 1))
    vero = numpy.clip(150 + grana + numpy.linspace(0, 30, LARGA)[None, :, None], 0, 255)
    vero = numpy.repeat(vero, 3, axis=2).astype(numpy.uint8)
    buco = numpy.zeros((ALTA, LARGA), dtype=bool)
    buco[180:280, 280:340] = True
    ombra = numpy.zeros_like(buco)
    ombra[260:285, 335:420] = True
    con = vero.copy()
    con[ombra] = (con[ombra] * 0.6).astype(numpy.uint8)
    con[buco] = (200, 40, 40)
    return vero, con, buco, ombra & ~buco


class _Bravo:

    lato = 1024

    def __init__(self, vero, cambia=0.0):
        self.vero = vero.astype(numpy.float32)
        if cambia:
            onde = numpy.sin(numpy.linspace(0, 12, LARGA))[None, :, None] * cambia
            self.vero = self.vero + onde

    def togli(self, immagine, _maschera):
        x0, y0, x1, y1 = self.dove
        pezzo = self.vero[y0:y1, x0:x1].clip(0, 255).astype(numpy.uint8)
        return Image.fromarray(pezzo).resize(immagine.size, Image.Resampling.LANCZOS)


def _togli(vero, con, buco, cambia=0.0):
    motore = _Bravo(vero, cambia)
    motore.dove = togliere.riquadro(buco, togliere.MARGINI[0])
    toppa = togliere.togli(Image.fromarray(con), buco, motore)
    return numpy.asarray(toppa.metti(Image.fromarray(con))).astype(int), toppa


def test_l_ombra_se_ne_va_con_la_cosa():
    vero, con, buco, ombra = _scena()
    dopo, toppa = _togli(vero, con, buco)
    dentro = ombra.copy()
    dentro[:, togliere.riquadro(buco, 0.5)[2] - ombre.SFUMA_AI_LATI:] = False
    assert numpy.abs(con.astype(int) - vero)[dentro].mean() > 50
    assert numpy.abs(dopo - vero)[dentro].mean() < 8
    lontano = numpy.ones_like(buco)
    lontano[160:310, 260:440] = False
    assert (dopo[lontano] == con[lontano]).all()
    assert toppa.immagine.getchannel("A").getpixel((toppa.immagine.width - 1, 150)) == 0


def test_se_il_modello_cambia_lo_sfondo_si_incolla_solo_la_sagoma():
    vero, con, buco, ombra = _scena()
    dopo, _ = _togli(vero, con, buco, cambia=25.0)
    lontana = ombra.copy()
    lontana[:, :360] = False
    assert (dopo[lontana] == con[lontana]).all()


def test_se_l_ombra_resta_nel_modello_non_si_tocca_niente():
    _, con, buco, _ = _scena()
    assert not ombre.segui(con, con, buco).any()


def test_una_zona_scurita_non_e_un_ombra_tolta():
    vero, con, buco, _ = _scena()
    assert not ombre.segui(con, vero, buco).any()


def test_i_lati_tagliati_sfumano_e_quelli_della_foto_no():
    piena = numpy.full((60, 80), 255.0)
    fuori = ombre.sfuma_ai_lati(piena, (True, False, False, False))
    assert fuori[30, 0] == 0 and fuori[30, 79] == 255 and fuori[0, 40] == 255


def _pesi():
    return togliere_video.Peso(0, 0, LARGA, ALTA, (LARGA, ALTA))


def test_nei_video_l_ombra_non_si_accende_e_spegne():
    vero, con, buco, ombra = _scena()
    pesi = _pesi()
    primo = pesi.al(vero, con, buco)
    assert primo[ombra].mean() > 0.9
    saltato = pesi.al(con, con, buco)
    assert numpy.abs(saltato - primo).max() <= 0.11
    for _ in range(60):
        spento = pesi.al(con, con, buco)
    assert spento[ombra].max() < 0.01 or (togliere_video.alfa(buco)[ombra] > 0).any()
    assert (spento >= togliere_video.alfa(buco)).all()


def test_nei_video_un_ombra_nuova_entra_piano():
    vero, con, buco, ombra = _scena()
    pesi = _pesi()
    lontana = ombra & (togliere_video.alfa(buco) == 0)
    assert pesi.al(con, con, buco)[lontana].max() == 0
    assert pesi.al(vero, con, buco)[lontana].max() <= togliere_video.L_OMBRA_SALE + 1e-6


def test_senza_la_cosa_nel_fotogramma_non_si_tocca_niente():
    vero, con, buco, _ = _scena()
    pesi = _pesi()
    pesi.al(vero, con, buco)
    assert not pesi.al(vero, con, numpy.zeros_like(buco)).any()
