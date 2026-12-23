from __future__ import annotations

import threading
import time

import pytest

from officina import forziere
from officina.archivio import accesso, in_memoria, motore
from officina.errori import ErroreOfficina
from prove.ricevuti_finti import PAROLA

pytest.importorskip("sqlcipher3")


@pytest.fixture
def cifrato(archivio):
    with archivio.scrittura() as connessione:
        connessione.executemany("INSERT INTO nodi (nome, creato_il) VALUES (?, '2026')",
                                [(f"nodo {n}",) for n in range(3000)])
    accesso.chiudi(con_copia=False)
    forziere.Forziere(archivio.dove).accendi(PAROLA)
    yield archivio.dove
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()


def _aspetta(cosa, secondi: float = 60) -> bool:
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        if cosa():
            return True
        time.sleep(0.01)
    return False


def test_finche_c_e_una_pagina_in_corso_non_si_scalda_niente(cifrato, monkeypatch):
    monkeypatch.setattr(in_memoria, "QUIETE", 0.05)
    archivio = accesso.apri("finto", password=PAROLA)
    pagina = in_memoria.pagine.comincia()
    assert not _aspetta(in_memoria.pronto, 0.6)
    in_memoria.pagine.finisce(pagina)
    assert _aspetta(in_memoria.pronto)
    assert archivio.quanti_lettori() == in_memoria.come_va()["lettori"] >= 1
    assert len(archivio._lettori_liberi) == archivio.quanti_lettori()
    assert not in_memoria.pagine.attento


def test_una_pagina_che_non_finisce_mai_non_ferma_per_sempre(cifrato, monkeypatch):
    monkeypatch.setattr(in_memoria, "QUIETE", 0.05)
    monkeypatch.setattr(in_memoria, "PAGINA_LUNGA", 0.3)
    accesso.apri("finto", password=PAROLA)
    pagina = in_memoria.pagine.comincia()
    assert _aspetta(in_memoria.pronto)
    in_memoria.pagine.finisce(pagina)


def test_quando_arriva_una_pagina_il_pezzo_in_corso_si_interrompe_subito(cifrato):
    from officina.archivio import database

    accesso.apri("finto", password=PAROLA)
    accesso.chiudi(con_copia=False)
    accesso.apri("finto", password=PAROLA)
    pagine = in_memoria.Pagine()
    connessione = database.connetti(cifrato.database)
    lento = ("WITH RECURSIVE conta(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM conta "
             "WHERE n < 2000000000) SELECT max(n) FROM conta")
    esito = []
    filo = threading.Thread(target=lambda: esito.append(pagine.scalda(connessione, lento, ())))
    filo.start()
    assert _aspetta(lambda: pagine._chi_scalda is not None, 5)
    time.sleep(0.05)
    inizio = time.monotonic()
    numero = pagine.comincia()
    filo.join(5)
    assert not filo.is_alive() and esito == [(False, None)]
    assert time.monotonic() - inizio < 1
    assert connessione.execute("SELECT count(*) FROM nodi").fetchone()[0] >= 3000
    pagine.finisce(numero)
    connessione.close()


def test_chi_legge_mentre_si_scalda_vede_sempre_tutto(cifrato, monkeypatch):
    monkeypatch.setattr(in_memoria, "QUIETE", 0.0)
    monkeypatch.setattr(in_memoria, "RIGHE_PER_VOLTA", 50)
    archivio = accesso.apri("finto", password=PAROLA)
    guasti = []

    def pagina():
        for _ in range(60):
            numero = in_memoria.pagine.comincia()
            try:
                with archivio.lettura() as connessione:
                    if connessione.execute("SELECT count(*) FROM nodi").fetchone()[0] < 3000:
                        guasti.append("poche righe")
            except (*motore.Error, RuntimeError, ErroreOfficina) as errore:
                guasti.append(repr(errore))
            finally:
                in_memoria.pagine.finisce(numero)
            time.sleep(0.002)

    fili = [threading.Thread(target=pagina) for _ in range(4)]
    for filo in fili:
        filo.start()
    for numero in range(60):
        with archivio.scrittura() as connessione:
            connessione.execute("INSERT INTO nodi (nome, creato_il) VALUES (?, '2026')",
                                (f"nuovo {numero}",))
    for filo in fili:
        filo.join(60)
    assert guasti == []
    assert _aspetta(in_memoria.pronto)


def test_chiudere_mentre_si_scalda_finisce_presto(cifrato, monkeypatch):
    monkeypatch.setattr(in_memoria, "QUIETE", 0.0)
    for _ in range(5):
        accesso.apri("finto", password=PAROLA)
        inizio = time.monotonic()
        accesso.chiudi(con_copia=False)
        assert time.monotonic() - inizio < 10
    assert not in_memoria.pronto()


def test_le_richieste_web_segnano_la_pagina_solo_finche_serve(cifrato):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    accesso.apri("finto", password=PAROLA)
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    visti = []
    vera = in_memoria.pagine.comincia
    in_memoria.pagine.comincia = lambda: (visti.append(1), vera())[1]
    try:
        assert cliente.get("/api/nodi").status_code == 200
        assert len(visti) == 1 and in_memoria.pagine._in_corso == {}
        assert _aspetta(in_memoria.pronto)
        assert cliente.get("/api/nodi").status_code == 200
        assert len(visti) == 1
    finally:
        in_memoria.pagine.comincia = vera


GIGA = 1024 ** 3


def test_la_memoria_calda_ha_un_tetto_anche_con_un_archivio_enorme():
    from officina.archivio import database

    tetto = database.MEMORIA_CALDA_AL_MASSIMO
    assert database.memoria_calda_per(18 * GIGA, 20 * GIGA) == tetto
    calda = database.memoria_calda_per(18 * GIGA, 4 * GIGA)
    assert calda == 4 * GIGA // database.PARTE_CALDA
    for libera in (4 * GIGA, 20 * GIGA, 64 * GIGA):
        calda = database.memoria_calda_per(18 * GIGA, libera)
        assert calda * in_memoria.quanti_lettori(calda, libera) <= libera // 8


def test_ogni_collegamento_cifrato_ha_la_memoria_di_quello_in_chiaro(cifrato):
    from officina.archivio import database

    archivio = accesso.apri("finto", password=PAROLA)
    nuovo = database.connetti(archivio.dove.database)
    try:
        assert nuovo.execute("PRAGMA cache_size").fetchone()[0] == -(
            database.memoria_per(False) // 1024)
    finally:
        nuovo.close()


def test_i_dati_pesanti_non_si_leggono_per_scaldare(cifrato):
    archivio = accesso.apri("finto", password=PAROLA)
    with archivio.scrittura() as connessione:
        connessione.execute("CREATE TABLE pesante (id INTEGER PRIMARY KEY, dati BLOB, t TEXT)")
        connessione.executemany("INSERT INTO pesante (dati, t) VALUES (randomblob(3000), 'x')",
                                [()] * 20000)
        connessione.execute("CREATE INDEX i_pesante ON pesante (t)")
    in_memoria.ferma()
    assert _aspetta(lambda: not [f for f in threading.enumerate() if f.name == "archivio-in-memoria"])
    memoria = 8 * 1024 * 1024
    passi = in_memoria.pezzi(archivio.connessione, memoria)
    domande = []
    riga = None
    try:
        domanda = next(passi)
        while True:
            domande.append(domanda[0])
            riga = archivio.connessione.execute(*domanda).fetchone()
            domanda = passi.send(riga)
    except StopIteration:
        pass
    sulla_pesante = [d for d in domande if '"pesante"' in d]
    assert len(sulla_pesante) == 1
    assert not any("i_pesante" in d for d in domande)
    assert '"scatti"' in domande[0] or any(
        f'"{nome}"' in domande[0] for nome in in_memoria.DI_OGNI_PAGINA)
    assert any('"nodi"' in d for d in domande)
