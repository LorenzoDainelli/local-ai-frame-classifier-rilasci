from __future__ import annotations

import sqlite3

from officina.modello import oggetti
from officina.telefono import dati


def _scatto(connessione) -> int:
    connessione.execute("INSERT INTO scatti (genere, origine_data, creato_il) "
                        "VALUES ('foto','assente','2026-01-01T00:00:00')")
    return connessione.execute("SELECT max(id) FROM scatti").fetchone()[0]


def _apri(contenuto: bytes) -> sqlite3.Connection:
    fuori = sqlite3.connect(":memory:")
    fuori.deserialize(contenuto)
    return fuori


def test_nel_pacchetto_vanno_solo_gli_oggetti_confermati_col_loro_ramo(archivio, tmp_path):
    with archivio.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        tredici = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        oggetti.aggiungi(connessione, "Bici", "bicycle")
        confermato, figlio, proposto, fuori_scelta = (_scatto(connessione) for _ in range(4))
        oggetti.c_e(connessione, confermato, telefono)
        oggetti.c_e(connessione, figlio, tredici)
        oggetti.salva(connessione, proposto, None, telefono,
                      [(0, (0.1, 0.1, 0.2, 0.2), 0.99, None)], "sam3", "1")
        oggetti.c_e(connessione, fuori_scelta, telefono)
        posti = [dati.Posto(s, f"i{s}", f"foto/00/{s}", 1)
                 for s in (confermato, figlio, proposto)]
        pacchetto = _apri(dati.costruisci(connessione, posti, {}, {}, tmp_path))
        impronte = dati.impronte_degli_scatti(connessione, posti)
    assert sorted(pacchetto.execute(
        "SELECT scatto_id, oggetto_id FROM oggetti_negli_scatti").fetchall()) == [
        (confermato, telefono), (figlio, tredici)]
    assert sorted(pacchetto.execute(
        "SELECT id, genitore_id, nome, quanti, quanti_col_ramo FROM oggetti").fetchall()) == [
        (telefono, None, "Telefono", 1, 2), (tredici, telefono, "iPhone 13", 1, 1)]
    assert impronte[confermato] != impronte[proposto]
