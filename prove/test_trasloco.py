import json
import os
import sqlite3
from pathlib import Path

import pytest

from officina.programma import carta, trasloco


@pytest.fixture
def posto(tmp_path, monkeypatch):
    casa = tmp_path / "casa"
    vecchia = tmp_path / "Officina"
    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(casa))
    monkeypatch.delenv("OFFICINA_ARCHIVIO", raising=False)
    monkeypatch.setattr(carta, "cartella_della_versione_1", lambda: vecchia)
    reale = vecchia / "reale"
    reale.mkdir(parents=True)
    with sqlite3.connect(reale / "archivio.sqlite") as c:
        c.execute("CREATE TABLE telefoni (id INTEGER PRIMARY KEY, cartella TEXT, dati BLOB, quanti INTEGER)")
        c.execute("CREATE TABLE impostazioni (chiave TEXT PRIMARY KEY, valore)")
        c.execute("INSERT INTO telefoni VALUES (1, ?, ?, 3)", (str(vecchia / "Visore" / "reale"), str(vecchia).encode() + b"/x"))
        c.execute("INSERT INTO telefoni VALUES (2, ?, NULL, 4)", (str(vecchia),))
        c.execute("INSERT INTO telefoni VALUES (3, ?, NULL, 5)", (str(vecchia) + "Altro/x",))
        c.execute("INSERT INTO impostazioni VALUES ('raccolta', ?)",
                  (json.dumps({"dove": str(vecchia / "raccolta")}),))
    (reale / "dopo-la-chiusura.json").write_text(json.dumps({"file": str(reale / "a.txt")}), encoding="utf-8")
    (vecchia / "modelli").mkdir()
    (vecchia / "modelli" / "carta.json").write_text(str(vecchia / "m"), encoding="utf-8")
    carta.aggiorna(cartella_dati=str(vecchia.resolve()), copia_esterna=str(vecchia / "fuori"))
    return vecchia, carta.cartella_dati_nuova()


def _apri(dove: Path):
    connessione = sqlite3.connect(dove / "reale" / "archivio.sqlite")
    connessione.row_factory = sqlite3.Row
    return connessione


def test_la_cartella_si_sposta_e_i_percorsi_seguono(posto):
    vecchia, nuova = posto
    assert trasloco.sposta_se_serve(lambda: False) == "fatto"
    assert not vecchia.exists()
    assert (nuova / "reale" / "archivio.sqlite").is_file()
    assert carta.cartella_dati() == nuova
    assert carta.leggi()["copia_esterna"] == str(nuova / "fuori")
    assert json.loads((nuova / "reale" / "dopo-la-chiusura.json").read_text())["file"] == str(nuova / "reale" / "a.txt")
    assert (nuova / "modelli" / "carta.json").read_text() == str(vecchia / "m")
    assert trasloco.da_sistemare(nuova / "reale")

    connessione = _apri(nuova)
    assert trasloco.sistema_il_database(connessione, nuova / "reale") == 3
    righe = {r["id"]: r for r in connessione.execute("SELECT * FROM telefoni")}
    assert righe[1]["cartella"] == str(nuova / "Visore" / "reale")
    assert righe[1]["dati"] == str(vecchia).encode() + b"/x"
    assert righe[2]["cartella"] == str(nuova)
    assert righe[3]["cartella"] == str(vecchia) + "Altro/x"
    valore = connessione.execute("SELECT valore FROM impostazioni").fetchone()[0]
    assert json.loads(valore)["dove"] == str(nuova / "raccolta")
    assert trasloco.SEGNO not in carta.leggi()
    assert trasloco.sistema_il_database(connessione, nuova / "reale") == 0


def test_un_altro_archivio_non_toglie_il_segno(posto, tmp_path):
    trasloco.sposta_se_serve(lambda: False)
    altrove = tmp_path / "altrove" / "finto"
    altrove.mkdir(parents=True)
    assert not trasloco.da_sistemare(altrove)
    assert trasloco.sistema_il_database(sqlite3.connect(":memory:"), altrove) == 0
    assert trasloco.SEGNO in carta.leggi()


def test_con_la_versione_vecchia_aperta_non_si_sposta(posto):
    vecchia, _ = posto
    assert trasloco.sposta_se_serve(lambda: True) == "versione_vecchia_aperta"
    assert vecchia.is_dir()
    assert carta.cartella_dati() == vecchia.resolve()
    assert trasloco.SEGNO not in carta.leggi()


def test_con_l_archivio_scelto_a_mano_non_si_sposta(posto, monkeypatch, tmp_path):
    vecchia, _ = posto
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(tmp_path / "scelto"))
    assert trasloco.sposta_se_serve(lambda: False) == "archivio_scelto_a_mano"
    assert vecchia.is_dir()


def test_se_la_cartella_nuova_ha_gia_qualcosa_non_si_tocca(posto):
    vecchia, nuova = posto
    nuova.mkdir(parents=True)
    (nuova / "mio.txt").write_text("x")
    assert trasloco.sposta_se_serve(lambda: False) == "la_nuova_non_e_vuota"
    assert vecchia.is_dir()
    assert (nuova / "mio.txt").read_text() == "x"


def test_un_altra_cartella_scelta_non_si_sposta(posto, tmp_path):
    vecchia, _ = posto
    carta.aggiorna(cartella_dati=str(tmp_path / "mia"))
    assert trasloco.sposta_se_serve(lambda: False) == "non_e_la_cartella_vecchia"
    assert vecchia.is_dir()


def test_un_file_aperto_lascia_tutto_com_era(posto, monkeypatch):
    vecchia, _ = posto

    def occupato(*_):
        raise PermissionError(13, "in uso")

    monkeypatch.setattr(os, "rename", occupato)
    assert trasloco.sposta_se_serve(lambda: False) == "file_aperto"
    assert vecchia.is_dir()
    assert carta.cartella_dati() == vecchia.resolve()
    assert trasloco.SEGNO not in carta.leggi()
    assert carta.leggi()["copia_esterna"] == str(vecchia / "fuori")


def test_interrotto_dopo_lo_spostamento_si_finisce_al_riavvio(posto):
    vecchia, nuova = posto
    segno = {"da": str(vecchia.resolve()), "a": str(nuova), "fase": trasloco.RINOMINA,
             "coppie": trasloco._varianti(vecchia.resolve(), nuova),
             "uguali": trasloco._uguali(vecchia.resolve(), nuova)}
    carta.aggiorna(**{trasloco.SEGNO: segno})
    nuova.parent.mkdir(parents=True, exist_ok=True)
    os.rename(vecchia, nuova)
    assert trasloco.sposta_se_serve(lambda: False) == "ripreso"
    assert carta.cartella_dati() == nuova
    assert carta.leggi()["copia_esterna"] == str(nuova / "fuori")
    assert trasloco.da_sistemare(nuova / "reale")


def test_interrotto_prima_dello_spostamento_si_lascia_stare(posto):
    vecchia, nuova = posto
    carta.aggiorna(**{trasloco.SEGNO: {"da": str(vecchia.resolve()), "a": str(nuova),
                                       "fase": trasloco.RINOMINA, "coppie": [], "uguali": []}})
    assert trasloco.sposta_se_serve(lambda: False) == "ripreso"
    assert vecchia.is_dir()
    assert carta.cartella_dati() == vecchia.resolve()
    assert trasloco.SEGNO not in carta.leggi()
    assert trasloco.sposta_se_serve(lambda: False) == "fatto"


def test_l_apertura_dell_archivio_sistema_i_percorsi(tmp_path, monkeypatch):
    from officina.archivio.accesso import Archivio
    from officina.impostazioni import Posizione

    casa = tmp_path / "casa"
    vecchia = tmp_path / "Officina"
    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(casa))
    monkeypatch.delenv("OFFICINA_ARCHIVIO", raising=False)
    monkeypatch.setattr(carta, "cartella_della_versione_1", lambda: vecchia)
    archivio = Archivio(Posizione(vecchia / "reale", "reale")).apri()
    with archivio.scrittura() as connessione:
        connessione.execute("INSERT OR REPLACE INTO impostazioni (chiave, valore) VALUES ('prova', ?)",
                            (json.dumps(str(vecchia / "Visore" / "reale")),))
    archivio.chiudi(con_copia=False)
    carta.aggiorna(cartella_dati=str(vecchia.resolve()))
    nuova = carta.cartella_dati_nuova()

    assert trasloco.sposta_se_serve(lambda: False) == "fatto"
    archivio = Archivio(Posizione(nuova / "reale", "reale")).apri()
    try:
        with archivio.lettura() as connessione:
            valore = connessione.execute("SELECT valore FROM impostazioni WHERE chiave = 'prova'").fetchone()[0]
    finally:
        archivio.chiudi(con_copia=False)
    assert json.loads(valore) == str(nuova / "Visore" / "reale")
    assert trasloco.SEGNO not in carta.leggi()
