from __future__ import annotations

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from officina.miglioria import catena, finitura

LATO = 1024
SCALA = 4
VOLTO = (0.2, 0.15, 0.6, 0.7)


def _vera(seme: int = 5) -> np.ndarray:
    caso = np.random.default_rng(seme)
    luce = np.full((LATO, LATO), 150.0, np.float32)
    for sigma, forza in ((0.7, 10.0), (1.5, 10.0), (3.0, 10.0), (6.0, 10.0)):
        rumore = cv2.GaussianBlur(caso.normal(0, 1, (LATO, LATO)).astype(np.float32),
                                  (0, 0), sigma)
        luce += rumore / rumore.std() * forza
    pixel = np.stack([luce + 40, luce, luce - 20], axis=-1)
    return np.clip(np.round(pixel), 0, 255).astype(np.uint8)


def _piccola(vera):
    lato = LATO // SCALA
    return cv2.resize(vera, (lato, lato), interpolation=cv2.INTER_AREA)


def _plastica(piccola):
    grande = cv2.resize(piccola, (LATO, LATO), interpolation=cv2.INTER_LANCZOS4)
    return cv2.bilateralFilter(grande, 15, 40, 9)


def _banda(pixel, sigma):
    luce = cv2.cvtColor(pixel, cv2.COLOR_RGB2GRAY).astype(np.float32)
    banda = cv2.GaussianBlur(luce, (0, 0), sigma) - cv2.GaussianBlur(luce, (0, 0), 2 * sigma)
    x, y, w, h = (int(v * pixel.shape[0]) for v in VOLTO)
    return float(np.sqrt((banda[y + h // 3:y + 2 * h // 3, x + w // 8:x + w // 3] ** 2).mean()))


def test_le_ottave_nuove_sono_quelle_piu_fini_dell_originale():
    assert finitura.ottave_nuove(4) == [1.0, 0.5]
    assert finitura.ottave_nuove(2) == [0.5]
    assert finitura.ottave_nuove(1) == []


def test_la_pendenza_si_legge_da_una_legge_di_potenza():
    forze = [3.0 * sigma ** 0.4 for sigma in finitura.OTTAVE]
    assert finitura.pendenza(forze) == pytest.approx(0.4)
    assert finitura.pendenza([3.0, 2.0, 1.0]) == 0.0


def test_la_pelle_di_plastica_riprende_la_grana_vera():
    vera = _vera()
    piccola = _piccola(vera)
    plastica = _plastica(piccola)
    rifinita, fatta = finitura.rifinisci(piccola, plastica, [VOLTO])
    assert fatta
    for sigma in (0.5, 1.0, 2.0, 4.0):
        giusta, prima, dopo = _banda(vera, sigma), _banda(plastica, sigma), _banda(rifinita, sigma)
        assert abs(dopo - giusta) < abs(prima - giusta)
        assert dopo <= giusta * 1.15


def test_fuori_dai_volti_non_cambia_niente():
    vera = _vera()
    piccola = _piccola(vera)
    plastica = _plastica(piccola)
    rifinita, fatta = finitura.rifinisci(piccola, plastica, [(0.05, 0.05, 0.3, 0.3)])
    assert fatta
    assert (rifinita[512:, 512:] == plastica[512:, 512:]).all()


def test_senza_volti_o_con_volti_minuscoli_non_tocca_niente():
    piccola = _piccola(_vera())
    plastica = _plastica(piccola)
    assert finitura.rifinisci(piccola, plastica, [])[1] is False
    rifinita, fatta = finitura.rifinisci(piccola, plastica, [(0.5, 0.5, 0.05, 0.05)])
    assert fatta is False and rifinita is plastica


def test_una_pelle_gia_granosa_non_riceve_rumore_in_piu():
    vera = _vera()
    piccola = _piccola(vera)
    caso = np.random.default_rng(11)
    granosa = np.clip(vera.astype(np.float32)
                      + caso.normal(0, 16, vera.shape[:2])[..., None], 0, 255).astype(np.uint8)
    su = cv2.resize(piccola, (LATO, LATO), interpolation=cv2.INTER_LANCZOS4)
    rifinita, _ = finitura.rifinisci(piccola, granosa, [VOLTO])
    for sigma in (0.5, 1.0):
        assert _banda(rifinita, sigma) == pytest.approx(_banda(granosa, sigma), rel=0.01)
    for sigma in (2.0, 4.0, 8.0):
        assert _banda(rifinita, sigma) <= max(_banda(granosa, sigma), _banda(su, sigma)) * 1.01


def test_a_sedici_bit_resta_a_sedici_bit():
    vera = _vera().astype(np.uint16) * 257
    piccola = cv2.resize(vera, (LATO // SCALA,) * 2, interpolation=cv2.INTER_AREA)
    plastica = cv2.resize(piccola, (LATO, LATO), interpolation=cv2.INTER_LANCZOS4)
    rifinita, fatta = finitura.rifinisci(piccola, plastica, [VOLTO])
    assert fatta and rifinita.dtype == np.uint16


class _Aperta:
    def __init__(self, immagine):
        self.immagine = immagine
        self.profonda = None


def test_nella_catena_un_guasto_lascia_la_foto_com_era(monkeypatch):
    from PIL import Image

    def rotto(lavoro, immagine):
        raise RuntimeError("no")

    monkeypatch.setattr(catena, "_facce_di", rotto)
    grande = Image.new("RGB", (64, 64))
    assert catena._rifinisci({}, _Aperta(Image.new("RGB", (16, 16))), grande, None) == (
        grande, None, False)


def test_nella_catena_i_volti_trovati_si_rifiniscono(monkeypatch):
    from PIL import Image

    vera = _vera()
    piccola = _piccola(vera)
    plastica = Image.fromarray(_plastica(piccola))
    monkeypatch.setattr(catena, "_facce_di", lambda lavoro, immagine: [VOLTO])
    grande, alta, fatta = catena._rifinisci({}, _Aperta(Image.fromarray(piccola)),
                                            plastica, None)
    assert fatta and alta is None and grande.size == plastica.size
    assert _banda(np.asarray(grande), 0.5) > _banda(np.asarray(plastica), 0.5)
