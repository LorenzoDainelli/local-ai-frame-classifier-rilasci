from __future__ import annotations

import pytest

from officina.immagini import consegna, lettura

GIGA = 1024 * 1024 * 1024


@pytest.mark.parametrize(("libera", "atteso"), [
    (None, consegna.PESO_DELLE_FOTO),
    (2 * GIGA, consegna.PESO_DELLE_FOTO),
    (16 * GIGA, GIGA),
    (29 * GIGA, 29 * GIGA // 16),
    (64 * GIGA, consegna.PESO_DELLE_FOTO_MASSIMO),
])
def test_la_memoria_delle_foto_segue_la_ram_libera(libera, atteso):
    assert consegna.peso_delle_foto(libera) == atteso


@pytest.mark.parametrize(("libera", "attese"), [
    (None, 1),
    (3 * GIGA, 1),
    (8 * GIGA, 2),
    (16 * GIGA, 3),
    (64 * GIGA, 3),
])
def test_le_foto_grandi_insieme_seguono_la_ram_libera(libera, attese):
    assert lettura.grandi_insieme(libera) == attese


def test_mai_piu_foto_grandi_dei_lavoratori():
    assert lettura.GRANDI_INSIEME_AL_MASSIMO <= consegna.INSIEME_AL_MASSIMO


@pytest.mark.parametrize(("processori", "attesi"), [
    (None, 2), (4, 2), (8, 2), (12, 3), (16, 4), (64, 4),
])
def test_i_lavoratori_dei_video_seguono_i_processori(processori, attesi):
    assert consegna.filmati_insieme(processori) == attesi


def test_un_fotogramma_usa_i_fili_contati():
    from officina.immagini import fotogrammi

    assert fotogrammi.FILI_PER_UNO == consegna.FILI_PER_FOTOGRAMMA


def test_miniature_e_volti_non_fanno_la_fila_della_foto_grande():
    assert consegna._quale_cantiere(False, False) is consegna.cantiere
    assert consegna._quale_cantiere(False, True) is consegna.cantiere_delle_piccole
    assert consegna._quale_cantiere(True, True) is consegna.cantiere_dei_filmati
    assert consegna.cantiere_delle_piccole is not consegna.cantiere
