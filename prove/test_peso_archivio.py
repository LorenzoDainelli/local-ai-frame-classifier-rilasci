from __future__ import annotations

from officina.modello import nodi
from officina.programma import peso_archivio


def test_il_peso_dell_archivio_dice_tabelle_e_copie_senza_nomi(archivio):
    with archivio.scrittura() as connessione:
        nodi.crea(connessione, "nome_privato_del_nodo")
    archivio.copia_adesso("prova")
    archivio.copia_adesso("prova")
    testo = peso_archivio.resoconto(archivio)
    assert "Database: GB" in testo
    assert "libere" in testo
    assert "nodi · 1 · " in testo
    assert "Copie di riserva: 2 · in tutto GB" in testo
    assert "prova 2" in testo
    assert "nome_privato_del_nodo" not in testo


def test_senza_tempo_non_misura_le_tabelle_ma_dice_quante_sono(archivio, monkeypatch):
    monkeypatch.setattr(peso_archivio, "SECONDI_PER_LE_TABELLE", 0)
    testo = peso_archivio.resoconto(archivio)
    assert "tabelle misurate: 0 di " in testo
    assert "Database: GB" in testo


def test_una_tabella_grande_si_ferma_quando_scade_il_tempo():
    import sqlite3
    import time

    connessione = sqlite3.connect(":memory:")
    connessione.execute("CREATE TABLE grande (testo TEXT)")
    connessione.executemany("INSERT INTO grande VALUES (?)", (("x" * 2000,) for _ in range(200_000)))
    partita = time.monotonic()
    misurate, quante = peso_archivio._per_tabella(connessione, 0.02)
    assert time.monotonic() - partita < 0.5
    assert (misurate, quante) == ([], 1)
    assert peso_archivio._per_tabella(connessione, 60) == ([("grande", 200_000, 400_000_000)], 1)
