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


def test_alla_chiusura_si_scrive_chi_teneva_occupato_il_database(archivio, tmp_path, monkeypatch):
    import threading
    import time

    from officina.archivio import accesso

    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path / "casa"))
    dentro = threading.Event()
    lascia = threading.Event()

    def legge_a_lungo():
        with archivio.lettura() as connessione:
            with archivio.lettura():
                connessione.execute("SELECT 1").fetchone()
            dentro.set()
            lascia.wait(10)

    filo = threading.Thread(target=legge_a_lungo, name="lettura-di-prova")
    filo.start()
    assert dentro.wait(10)
    threading.Timer(0.3, lascia.set).start()
    cronometro.parti("fisso")
    partita = time.monotonic()
    accesso.chiudi(con_copia=False)
    cronometro.finisci()
    filo.join(10)
    assert time.monotonic() - partita >= 0.3
    scritto = json.loads((tmp_path / "casa" / cronometro.NOME_DEL_FILE).read_text(encoding="utf-8"))
    passi = dict((nome, ms) for nome, ms in scritto["passi"])
    aspettati = [nome for nome in passi if nome.startswith("lettore aspettato: ")]
    assert aspettati == ["lettore aspettato: lettura-di-prova"]
    assert passi[aspettati[0]] >= 250
    assert "sentinelle chiuse" in passi and "lettori chiusi" in passi


def test_alla_chiusura_un_lettore_libero_non_si_aspetta(archivio, tmp_path, monkeypatch):
    from officina.archivio import accesso

    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path / "casa"))
    with archivio.lettura() as connessione:
        connessione.execute("SELECT 1").fetchone()
    cronometro.parti("fisso")
    accesso.chiudi(con_copia=False)
    cronometro.finisci()
    scritto = json.loads((tmp_path / "casa" / cronometro.NOME_DEL_FILE).read_text(encoding="utf-8"))
    assert not [nome for nome, _ in scritto["passi"] if nome.startswith("lettore aspettato")]


def test_chi_tiene_il_database_si_dice_coi_pezzi_del_programma():
    import threading
    import time

    from officina.archivio import accesso
    from officina.telefono import cavo_lontano

    pronto = threading.Event()
    banco = cavo_lontano.Banco()
    banco.apri()

    def aspetta():
        pronto.set()
        banco.prossimo(attesa=5)

    filo = threading.Thread(target=aspetta, name="Thread-7 (aspetta)")
    filo.start()
    assert pronto.wait(5)
    time.sleep(0.2)
    detto = accesso._chi_e(filo)
    banco.chiudi()
    filo.join(5)
    assert detto == "Thread-7 · telefono.cavo_lontano.prossimo"
    assert accesso._chi_e(None) == "lavoro sconosciuto"
