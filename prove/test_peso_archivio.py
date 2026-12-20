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


def test_pesa_tutto_conta_tabelle_e_indici_senza_nomi(archivio):
    with archivio.scrittura() as connessione:
        nodi.crea(connessione, "nome_privato_del_nodo")
    testo = peso_archivio.pesa_tutto(archivio)
    assert "misurato: pagine vere sul disco" in testo
    righe = {riga.split(" · ")[0]: riga.split(" · ")[1:] for riga in testo.splitlines()
             if riga.count(" · ") == 4}
    assert righe["nodi"][0] == "1"
    assert all(float(valore) >= 0 for valore in righe["nodi"][1:])
    assert "tabella" in righe and len(righe) > 50
    assert "letto per intero in" in testo
    assert "nome_privato_del_nodo" not in testo


def test_senza_dbstat_pesa_i_dati_di_tutte_le_tabelle(archivio, monkeypatch):
    with archivio.scrittura() as connessione:
        nodi.crea(connessione, "nome_privato_del_nodo")
    monkeypatch.setattr(peso_archivio, "_pesi_delle_pagine", lambda connessione: None)
    testo = peso_archivio.pesa_tutto(archivio)
    assert "misurato: solo i dati dentro le righe" in testo
    assert any(riga.startswith("nodi · 1 · ") for riga in testo.splitlines())
    assert "nome_privato_del_nodo" not in testo


def test_pesa_tutto_divide_le_impronte_per_modello(archivio_misurabile):
    from officina.archivio.database import tutti

    with archivio_misurabile.lettura() as connessione:
        attese = {(r["descrittore"], r["versione"]) for r in tutti(
            connessione, "SELECT DISTINCT descrittore, versione FROM impronte")}
    testo = peso_archivio.pesa_tutto(archivio_misurabile)
    righe = testo.splitlines()
    inizio = righe.index(next(r for r in righe if r.startswith("impronte divise:")))
    fine = righe.index(next(r for r in righe if r.startswith("aspetti divisi:")))
    divise = [r.split(" · ") for r in righe[inizio + 1:fine]]
    assert attese and {(d[0], d[1]) for d in divise} == attese
    assert all(d[2] in ("intera", "griglia", "persona", "stretto") and len(d) == 8 for d in divise)
    assert any("proposte" in d[7] for d in divise)
