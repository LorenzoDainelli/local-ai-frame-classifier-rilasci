from __future__ import annotations

import random

import pytest

from officina.archivio import database
from officina.corpi import motore as corpi
from officina.modello import mappa, scatti

QUANTI = 3000


@pytest.fixture
def pieno(archivio):
    caso = random.Random(7)
    with archivio.scrittura() as connessione:
        connessione.executemany(
            "INSERT INTO scatti (id, genere, data_locale, giorno, latitudine, longitudine, "
            "sembra_schermata, evidenziato, fuori_archivio, creato_il) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '2024-01-01T00:00:00Z')",
            [(numero, caso.choice(["foto", "video", "live"]),
              *((None, None) if caso.random() < 0.05 else
                (f"20{caso.randrange(10, 24)}-0{caso.randrange(1, 9)}-11T10:00:00",
                 f"20{caso.randrange(10, 24)}-01-11")),
              *((None, None) if caso.random() < 0.3 else
                (caso.uniform(-95, 95), caso.uniform(-185, 185))),
              int(caso.random() < 0.05), int(caso.random() < 0.1), int(caso.random() < 0.1))
             for numero in range(1, QUANTI + 1)])
        connessione.executemany(
            "INSERT INTO corpi (scatto_id, riquadro, area, sicurezza, modello, versione, "
            "trovato_il, punti_scala) "
            "VALUES (?, '[]', 1, 1, 'finto', '1', '2024-01-01T00:00:00Z', ?)",
            [(caso.randrange(1, QUANTI), caso.choice([0.1, 99.0])) for _ in range(900)])
        database.impara_com_e_fatto(connessione)
    return archivio


def _come(connessione, sql: str, parametri=()) -> str:
    return " / ".join(riga[3] for riga in connessione.execute(
        "EXPLAIN QUERY PLAN " + sql, parametri))


@pytest.mark.parametrize(("filtro", "colonna", "indice"), [
    ({"senza_data": True}, "data_locale IS NULL", "scatti_senza_data"),
    ({"solo_schermate": True}, "sembra_schermata = 1", "scatti_schermate")])
def test_i_pochi_si_contano_senza_leggere_tutti_gli_scatti(pieno, filtro, colonna, indice):
    with pieno.lettura() as connessione:
        for evidenziati in (False, True):
            cercato = scatti.Filtro(**filtro, evidenziati=evidenziati)
            giusti = {riga[0] for riga in connessione.execute(
                f"SELECT id FROM scatti WHERE {colonna} AND fuori_archivio = 0 "
                f"AND evidenziato = {int(evidenziati)}")}
            assert giusti and scatti.conta(connessione, cercato) == len(giusti)
            assert set(scatti.soli_numeri(connessione, cercato)) == giusti
        dove, parametri = scatti._condizioni(connessione, scatti.Filtro(**filtro))
        assert indice in _come(
            connessione, f"SELECT count(*) FROM scatti s WHERE {dove}", parametri)


def test_i_punti_della_mappa_sono_gli_stessi_con_l_indice(pieno):
    with pieno.lettura() as connessione:
        tutti = mappa.punti(connessione)
        come_prima = mappa.punti(connessione, dal="0000-00-00")
        senza_giorno = connessione.execute(
            "SELECT count(*) FROM scatti WHERE giorno IS NULL AND fuori_archivio = 0 "
            "AND evidenziato = 0 AND latitudine BETWEEN -90 AND 90 "
            "AND longitudine BETWEEN -180 AND 180").fetchone()[0]
        assert tutti["quanti"] == come_prima["quanti"] + senza_giorno > 0
        assert "SCAN scatti" not in _come(connessione, mappa.DI_SEMPRE)
        assert "scatti_per_posizione" in _come(connessione, mappa.DI_SEMPRE)
        giusti = sorted(tuple(riga) for riga in connessione.execute(
            "SELECT latitudine, longitudine FROM scatti WHERE +fuori_archivio = 0 "
            "AND +evidenziato = 0 AND +latitudine BETWEEN -90 AND 90 "
            "AND +longitudine BETWEEN -180 AND 180"))
        assert sorted(tuple(riga) for riga in connessione.execute(mappa.DI_SEMPRE)) == giusti


def test_i_corpi_da_ripuntare_si_contano_uguali(pieno):
    with pieno.lettura() as connessione:
        [(giusti,)] = [tuple(riga) for riga in connessione.execute(
            corpi._domanda_da_ripuntare("count(DISTINCT s.id)"),
            (corpi.rilevatore_mod.SCALA_DEI_PUNTI,))]
        assert corpi.quanti_da_ripuntare_senza_aprire(connessione) == giusti > 0
        assert "COVERING INDEX" in _come(connessione, corpi._domanda_quanti_da_ripuntare(""),
                                         (corpi.rilevatore_mod.SCALA_DEI_PUNTI,)).split(" / ")[0]
