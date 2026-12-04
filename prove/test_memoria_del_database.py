from officina.archivio import database

MEGA = 1024 * 1024
GIGA = 1024 * MEGA


def test_con_32_giga_quasi_liberi():
    assert database.memoria_per(True, 29 * GIGA) == 512 * MEGA
    assert database.memoria_per(False, 29 * GIGA) == 116 * MEGA


def test_con_poca_ram_resta_il_minimo():
    assert database.memoria_per(True, GIGA) == 64 * MEGA
    assert database.memoria_per(False, GIGA) == 16 * MEGA


def test_senza_sapere_la_ram_resta_il_minimo():
    assert database.memoria_per(True, 0) == 64 * MEGA
    assert database.memoria_per(False, 0) == 16 * MEGA


def test_la_connessione_usa_la_memoria_calcolata(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "_ram_libera_all_avvio", lambda: 29 * GIGA)
    principale = database.connetti(tmp_path / "a.db", principale=True)
    lettore = database.connetti(tmp_path / "a.db")
    try:
        assert principale.execute("PRAGMA cache_size").fetchone()[0] == -512 * 1024
        assert lettore.execute("PRAGMA cache_size").fetchone()[0] == -116 * 1024
    finally:
        principale.close()
        lettore.close()
