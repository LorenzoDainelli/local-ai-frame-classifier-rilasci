from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "strumenti"))

import gara_specchio as gara


@pytest.mark.parametrize("come", gara.RIFLESSI)
def test_il_riflesso_e_un_volto_girato_della_stessa_misura(come):
    import numpy
    from PIL import Image

    pixel = numpy.zeros((112, 112, 3), numpy.uint8)
    pixel[:, :30] = 255
    riflesso = gara.rifletti(Image.fromarray(pixel), come, 3)
    dentro = numpy.asarray(riflesso, dtype=numpy.float32).mean(axis=2)
    assert riflesso.size == (112, 112)
    assert dentro[:, 90:].mean() > dentro[:, :20].mean()


def test_i_pezzi_si_dividono_le_coppie_senza_doppioni():
    pezzi = [gara.coppie_del_pezzo(103, p, 5) for p in range(1, 6)]
    assert sorted(n for pezzo in pezzi for n in pezzo) == list(range(103))


def test_la_soglia_sicura_sta_sopra_ogni_coppia_diversa():
    assert gara.soglia_sicura([0.1, 0.437, 0.2]) == 0.44
    assert gara.soglia_sicura([0.44]) == 0.45


def test_i_pezzi_si_uniscono_e_il_resoconto_dice_la_soglia():
    uno = {"modello": "m", "pezzo": 1, "prove": {"lfw": {
        "stessa persona": [0.7, 0.3], "persone diverse": [0.2, 0.31],
        **{c: [0.9] for c in gara.RIFLESSI}}}}
    due = {"modello": "m", "pezzo": 2, "prove": {"lfw": {
        "stessa persona": [0.8], "persone diverse": [0.1],
        **{c: [0.2] for c in gara.RIFLESSI}}}}
    tutto = gara.unisci([uno, due])
    assert tutto["prove"]["lfw"]["stessa persona"] == [0.7, 0.3, 0.8]
    testo, numeri = gara.resoconto(tutto)
    assert numeri["soglia"] == 0.32
    assert "**0.32**" in testo and "66.7% (2/3)" in testo and "50.0% (1/2)" in testo
