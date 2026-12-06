import pytest

from officina.miglioria import gara_motori_stanza as gs
from officina.miglioria import gara_stima as st

P = st.Pezzo


def test_la_stessa_misura_prende_la_media_dei_tempi_veri():
    pezzi = [P(1, "3b", 100, True, 60.0), P(2, "3b", 100, True, 80.0), P(3, "3b", 100, False)]
    assert st.stima(pezzi, None, 0.0) == {"manca": 70, "ignoti": [], "tutto": 66}


def test_lucidflux_piu_grande_costa_piu_che_in_proporzione():
    piccola, grande = 2560 * 1440, 2316 * 3088
    pezzi = [P(1, gs.MEZZO_LUCIDFLUX, piccola, True, 600.0),
             P(2, gs.MEZZO_LUCIDFLUX, grande, False)]
    manca = st.stima(pezzi, None, 0.0)["manca"]
    proporzione = 600.0 * grande / piccola
    assert manca > proporzione * 1.25
    gettoni = grande / 256
    assert st.costo(gs.MEZZO_LUCIDFLUX, grande) == pytest.approx(
        gettoni * (1 + gettoni / (6 * 3072)))
    assert st.costo("7b", grande) == grande


def test_la_foto_in_corso_conta_quanto_manca_a_lei_sola():
    pezzi = [P(1, "7b", 100, True, 100.0), P(2, "7b", 100, False), P(3, "7b", 100, False)]
    dentro = {"foto_id": 2, "chiave": "7b", "da": 1000.0, "quota": 0.0}
    esito = st.stima(pezzi, dentro, 1030.0)
    assert esito["manca"] == 70 + 100
    assert esito["tutto"] == int(130 * 100 / 300)


def test_coi_passi_interni_la_foto_in_corso_segue_la_sua_velocita():
    pezzi = [P(1, gs.MEZZO_LUCIDFLUX, 100, True, 100.0), P(2, gs.MEZZO_LUCIDFLUX, 100, False)]
    dentro = {"foto_id": 2, "chiave": gs.MEZZO_LUCIDFLUX, "da": 0.0, "quota": 0.25}
    assert st.stima(pezzi, dentro, 600.0)["manca"] == 1800


def test_un_motore_senza_tempi_dice_almeno_e_non_inventa_la_percentuale():
    pezzi = [P(1, "7b", 100, True, 100.0), P(2, "7b", 100, False), P(1, "kandinsky", 100, False)]
    esito = st.stima(pezzi, None, 0.0)
    assert esito == {"manca": 100, "ignoti": ["Kandinsky"]}


def test_niente_da_fare_niente_stima():
    assert st.stima([P(1, "7b", 100, True, 10.0)], None, 0.0) is None
