from __future__ import annotations

import json
import sqlite3

from officina.archivio import database
from officina.programma import cronometro


def test_i_passi_della_chiusura_si_scrivono_solo_coi_nomi_e_i_millisecondi(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path))
    cronometro.parti("fisso")
    cronometro.passo("lavori fermati")
    cronometro.passo("database chiuso")
    cronometro.finisci()
    scritto = json.loads((tmp_path / cronometro.NOME_DEL_FILE).read_text(encoding="utf-8"))
    assert scritto["dove"] == "fisso"
    assert [nome for nome, _ in scritto["passi"]] == ["lavori fermati", "database chiuso"]
    assert all(isinstance(ms, int) and ms >= 0 for _, ms in scritto["passi"])
    testo = cronometro.resoconto()
    assert testo.startswith("Ultima chiusura · fisso")
    assert "lavori fermati · " in testo and "database chiuso · " in testo


def test_senza_cronometro_acceso_i_passi_non_fanno_niente(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path))
    monkeypatch.setattr(cronometro, "_attivo", [None])
    cronometro.passo("niente")
    cronometro.finisci()
    assert not (tmp_path / cronometro.NOME_DEL_FILE).exists()
    assert "non ancora misurata" in cronometro.resoconto()


def test_un_file_rovinato_non_rompe_il_resoconto(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path))
    (tmp_path / cronometro.NOME_DEL_FILE).write_text("{rotto", encoding="utf-8")
    assert "non ancora misurata" in cronometro.resoconto()


def test_le_statistiche_alla_chiusura_leggono_un_campione_limitato(tmp_path):
    connessione = sqlite3.connect(tmp_path / "a.db")
    database.ripassa_com_e_fatto(connessione)
    limite = connessione.execute("PRAGMA analysis_limit").fetchone()[0]
    assert limite == database.RIGHE_PER_LE_STATISTICHE
    connessione.close()


def test_se_non_si_chiude_il_cronometro_non_resta_acceso(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path))
    cronometro.parti("fisso")
    cronometro.passo("domanda sui lavori")
    cronometro.lascia()
    cronometro.finisci()
    assert not (tmp_path / cronometro.NOME_DEL_FILE).exists()
