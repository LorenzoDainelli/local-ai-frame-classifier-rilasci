from __future__ import annotations

import sqlite3

import pytest

from officina.archivio import memoria


@pytest.fixture
def db(tmp_path):
    connessione = sqlite3.connect(tmp_path / "prova.sqlite")
    connessione.execute("CREATE TABLE cose (id INTEGER PRIMARY KEY, valore TEXT)")
    connessione.commit()
    yield connessione
    connessione.close()


def test_non_ricalcola_se_non_e_cambiato_niente(db):
    ricordo = memoria.Ricordo("prova")
    volte = []
    for _ in range(5):
        ricordo.prendi(db, lambda: volte.append(1) or 42)
    assert len(volte) == 1


def test_ricalcola_appena_qualcuno_scrive(db):
    ricordo = memoria.Ricordo("prova")
    quante = {"n": 0}

    def calcola():
        quante["n"] += 1
        return quante["n"]

    assert ricordo.prendi(db, calcola) == 1
    assert ricordo.prendi(db, calcola) == 1
    db.execute("INSERT INTO cose (valore) VALUES ('a')")
    assert ricordo.prendi(db, calcola) == 2


def test_ricalcola_anche_se_ha_scritto_un_altro_programma(db, tmp_path):
    ricordo = memoria.Ricordo("prova")
    quante = {"n": 0}

    def calcola():
        quante["n"] += 1
        return quante["n"]

    db.commit()
    assert ricordo.prendi(db, calcola) == 1
    altro = sqlite3.connect(tmp_path / "prova.sqlite")
    altro.execute("INSERT INTO cose (valore) VALUES ('b')")
    altro.commit()
    altro.close()
    db.commit()
    assert ricordo.prendi(db, calcola) == 2


def test_una_connessione_nuova_non_eredita_il_ricordo(db, tmp_path):
    ricordo = memoria.Ricordo("prova")
    assert ricordo.prendi(db, lambda: "primo") == "primo"
    altro = sqlite3.connect(tmp_path / "secondo.sqlite")
    try:
        assert ricordo.prendi(altro, lambda: "secondo") == "secondo"
    finally:
        altro.close()


def test_scorda_fa_ricalcolare(db):
    ricordo = memoria.Ricordo("prova")
    assert ricordo.prendi(db, lambda: 1) == 1
    ricordo.scorda()
    assert ricordo.prendi(db, lambda: 2) == 2


def test_chiavi_diverse_risposte_diverse(db):
    ricordi = memoria.Ricordi("prova")
    assert ricordi.prendi(db, "a", lambda: "A") == "A"
    assert ricordi.prendi(db, "b", lambda: "B") == "B"
    assert ricordi.prendi(db, "a", lambda: "sbagliata") == "A"


def test_una_scrittura_le_butta_via_tutte(db):
    ricordi = memoria.Ricordi("prova")
    ricordi.prendi(db, "a", lambda: "vecchia")
    ricordi.prendi(db, "b", lambda: "vecchia")
    db.execute("INSERT INTO cose (valore) VALUES ('c')")
    assert ricordi.prendi(db, "a", lambda: "nuova") == "nuova"
    assert ricordi.prendi(db, "b", lambda: "nuova") == "nuova"


def test_si_butta_quella_che_non_si_guarda_da_piu_tempo(db):
    ricordi = memoria.Ricordi("prova", quanti_al_massimo=3)
    for chiave in ("a", "b", "c"):
        ricordi.prendi(db, chiave, lambda chiave=chiave: chiave)
    ricordi.prendi(db, "a", lambda: "non serve")
    ricordi.prendi(db, "d", lambda: "d")
    assert ricordi.prendi(db, "a", lambda: "ricalcolata") == "a"
    assert ricordi.prendi(db, "b", lambda: "ricalcolata") == "ricalcolata"


def test_non_ne_tiene_piu_di_quanti_ne_ha_promessi(db):
    ricordi = memoria.Ricordi("prova", quanti_al_massimo=4)
    for n in range(40):
        ricordi.prendi(db, n, lambda n=n: n)
    assert [len(tenuti) for _, _, tenuti in ricordi._per_connessione.values()] == [4]


def test_il_segno_cambia_solo_quando_cambia_il_database(db):
    prima = memoria.com_e_adesso(db)
    assert memoria.com_e_adesso(db) == prima
    db.execute("INSERT INTO cose (valore) VALUES ('d')")
    assert memoria.com_e_adesso(db) != prima


def test_le_connessioni_allo_stesso_archivio_si_dividono_il_ricordo(db, tmp_path):
    ricordo = memoria.Ricordo("prova")
    ricordi = memoria.Ricordi("prova")
    altra = sqlite3.connect(tmp_path / "prova.sqlite")
    try:
        volte = []
        for _ in range(3):
            for connessione in (db, altra):
                ricordo.prendi(connessione, lambda: volte.append(1) or 7)
                ricordi.prendi(connessione, "a", lambda: volte.append(1) or 8)
        assert len(volte) == 2
    finally:
        altra.close()
        memoria.chiudi_le_sentinelle()


def test_una_scrittura_da_un_altra_connessione_si_vede_da_tutte(db, tmp_path):
    ricordo = memoria.Ricordo("prova")
    lettore = sqlite3.connect(tmp_path / "prova.sqlite", isolation_level=None)
    scrittore = sqlite3.connect(tmp_path / "prova.sqlite", isolation_level=None)
    try:
        assert ricordo.prendi(lettore, lambda: "vecchia") == "vecchia"
        assert ricordo.prendi(scrittore, lambda: "non serve") == "vecchia"
        scrittore.execute("INSERT INTO cose (valore) VALUES ('e')")
        assert ricordo.prendi(lettore, lambda: "nuova") == "nuova"
    finally:
        lettore.close()
        scrittore.close()
        memoria.chiudi_le_sentinelle()


def test_dentro_una_scrittura_non_aperta_usa_il_ricordo_suo(db, tmp_path):
    ricordo = memoria.Ricordo("prova")
    altra = sqlite3.connect(tmp_path / "prova.sqlite", isolation_level=None)
    try:
        assert ricordo.prendi(altra, lambda: "di tutti") == "di tutti"
        altra.execute("BEGIN IMMEDIATE")
        altra.execute("INSERT INTO cose (valore) VALUES ('f')")
        assert ricordo.prendi(altra, lambda: "dentro") == "dentro"
        altra.execute("ROLLBACK")
        assert ricordo.prendi(altra, lambda: "non serve") == "di tutti"
    finally:
        altra.close()
        memoria.chiudi_le_sentinelle()


def test_chiudere_l_archivio_chiude_la_sentinella(archivio):
    from officina.archivio import accesso

    with archivio.lettura() as connessione:
        memoria.Ricordo("prova").prendi(connessione, lambda: 1)
    dove = str(archivio.dove.database)
    assert dove in memoria._sentinelle
    accesso.chiudi(con_copia=False)
    assert dove not in memoria._sentinelle


def test_le_connessioni_ricordate_non_crescono_senza_fine(tmp_path):
    ricordo = memoria.Ricordo("prova")
    aperte = [sqlite3.connect(tmp_path / f"c{n}.sqlite") for n in range(memoria.CONNESSIONI_AL_MASSIMO + 5)]
    try:
        for connessione in aperte:
            ricordo.prendi(connessione, lambda: 1)
        assert len(ricordo._tenuti) == memoria.CONNESSIONI_AL_MASSIMO
    finally:
        for connessione in aperte:
            connessione.close()
