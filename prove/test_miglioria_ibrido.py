from __future__ import annotations

import numpy as np
import pytest

from officina.miglioria import ibrido

FACCIA = (0.25, 0.25, 0.25, 0.3)


def _due(tipo=np.uint8):
    massimo = np.iinfo(tipo).max
    intera = np.full((200, 300, 3), massimo // 4, tipo)
    volti = np.full((200, 300, 3), massimo // 4 * 3, tipo)
    return intera, volti


def test_dentro_il_volto_viene_dal_3b_e_fuori_dal_7b():
    intera, volti = _due()
    unita, toccata = ibrido.unisci(intera, volti, [FACCIA])
    assert toccata
    assert (unita[80, 112] == volti[80, 112]).all()
    assert (unita[190, 290] == intera[190, 290]).all()
    assert (unita[5, 5] == intera[5, 5]).all()


def test_il_passaggio_e_morbido():
    intera, volti = _due()
    unita, _ = ibrido.unisci(intera, volti, [FACCIA])
    riga = unita[80, :, 0].astype(int)
    salti = np.abs(np.diff(riga))
    sigma = ibrido.finitura.SFUMA * FACCIA[2] * 300
    gradino = int(np.ceil(127 / (np.sqrt(2 * np.pi) * sigma))) + 1
    assert salti.max() <= gradino
    assert len(set(riga.tolist())) > 10


def test_senza_volti_resta_il_7b():
    intera, volti = _due()
    unita, toccata = ibrido.unisci(intera, volti, [])
    assert not toccata and unita is intera


def test_sedici_bit_restano_sedici_bit():
    intera, volti = _due(np.uint16)
    unita, toccata = ibrido.unisci(intera, volti, [FACCIA])
    assert toccata and unita.dtype == np.uint16
    assert unita[80, 112, 0] == volti[80, 112, 0]


def test_due_volti_vicini_non_si_sommano():
    intera, volti = _due()
    peso = ibrido.maschera(200, 300, [FACCIA, (0.3, 0.3, 0.25, 0.3)])
    assert peso.max() <= 1.0
    unita, _ = ibrido.unisci(intera, volti, [FACCIA, (0.3, 0.3, 0.25, 0.3)])
    assert unita.max() <= volti.max()


def test_misure_diverse_non_si_uniscono():
    intera, volti = _due()
    with pytest.raises(ValueError):
        ibrido.unisci(intera, volti[:100], [FACCIA])
