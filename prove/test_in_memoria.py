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
