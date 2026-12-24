import json
import os
import sqlite3
from pathlib import Path

import pytest

from officina.archivio import riserva
from officina.programma import (
    NOME,
    NOME_DI_PRIMA,
    aggiornamenti,
    carta,
    officina_prova,
    recinto,
    segreti,
    sigillo,
    trasloco,
)
from officina.sicuro import in_chiaro


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.delenv("OFFICINA_CASA_PROGRAMMA", raising=False)
    monkeypatch.delenv("OFFICINA_ARCHIVIO", raising=False)
    monkeypatch.setattr(carta, "_case_nuove", set())
    monkeypatch.setattr(trasloco, "ATTESA", 0)
    nuova, vecchia = tmp_path / NOME, tmp_path / NOME_DI_PRIMA
    monkeypatch.setattr(carta, "case_possibili", lambda: (nuova, vecchia))
    return nuova, vecchia


def _una_casa_vecchia(vecchia: Path) -> None:
    reale = vecchia / "dati" / "reale"
    reale.mkdir(parents=True)
    with sqlite3.connect(reale / "archivio.sqlite") as c:
        c.execute("CREATE TABLE telefoni (id INTEGER PRIMARY KEY, cartella TEXT)")
        c.execute("INSERT INTO telefoni VALUES (1, ?)", (str(vecchia / "dati" / "Visore"),))
        c.execute("INSERT INTO telefoni VALUES (2, ?)", (str(vecchia) + " mio/x",))
    (reale / "a.json").write_text(json.dumps({"file": str(reale / "a.txt")}), encoding="utf-8")
    (reale / "foto.bin").write_bytes(b"\x00\xff" * 50)
    (vecchia / "programma.json").write_text(json.dumps(
        {"cartella_dati": str(vecchia / "dati"), "copia_esterna": "/altro/disco"}))


def test_la_casa_prende_il_nome_nuovo_e_l_archivio_resta_intero(case):
    nuova, vecchia = case
    _una_casa_vecchia(vecchia)
    assert carta.casa() == vecchia
    assert trasloco.rinomina_la_casa() == "fatto"
    assert not vecchia.exists() and carta.casa() == nuova
    reale = nuova / "dati" / "reale"
    assert carta.cartella_dati() == nuova / "dati"
    assert carta.leggi()["copia_esterna"] == "/altro/disco"
    assert json.loads((reale / "a.json").read_text())["file"] == str(reale / "a.txt")
    assert (reale / "foto.bin").read_bytes() == b"\x00\xff" * 50
    with sqlite3.connect(reale / "archivio.sqlite") as c:
        c.row_factory = sqlite3.Row
        assert trasloco.sistema_il_database(c, reale) == 1
        righe = [r["cartella"] for r in c.execute("SELECT cartella FROM telefoni ORDER BY id")]
    assert righe == [str(nuova / "dati" / "Visore"), str(vecchia) + " mio/x"]
    assert trasloco.SEGNO not in carta.leggi()
    assert trasloco.rinomina_la_casa() == "niente_da_rinominare"


def test_se_un_file_e_aperto_si_va_avanti_col_nome_vecchio(case, monkeypatch):
    nuova, vecchia = case
    _una_casa_vecchia(vecchia)
    vera = os.rename
    monkeypatch.setattr(os, "rename", lambda *_: (_ for _ in ()).throw(PermissionError(13, "in uso")))
    assert trasloco.rinomina_la_casa() == "file_aperto"
    assert carta.casa() == vecchia and carta.cartella_dati() == vecchia / "dati"
    assert trasloco.SEGNO not in carta.leggi() and not nuova.exists()
    monkeypatch.setattr(os, "rename", vera)
    assert trasloco.rinomina_la_casa() == "fatto"


def test_se_si_spegne_appena_rinominata_si_finisce_dopo(case, monkeypatch):
    nuova, vecchia = case
    _una_casa_vecchia(vecchia)

    def corrente_via(_):
        raise KeyboardInterrupt

    vero = trasloco._dopo_la_rinomina
    monkeypatch.setattr(trasloco, "_dopo_la_rinomina", corrente_via)
    with pytest.raises(KeyboardInterrupt):
        trasloco.rinomina_la_casa()
    monkeypatch.setattr(trasloco, "_dopo_la_rinomina", vero)
    assert nuova.is_dir() and carta.casa() == nuova
    assert trasloco.rinomina_la_casa() == "ripreso"
    assert carta.cartella_dati() == nuova / "dati"
    assert trasloco.da_sistemare(nuova / "dati" / "reale")


def test_due_case_piene_non_si_mescolano(case):
    nuova, vecchia = case
    _una_casa_vecchia(vecchia)
    nuova.mkdir()
    (nuova / "mio.txt").write_text("x")
    assert trasloco.rinomina_la_casa() == "la_nuova_non_e_vuota"
    assert carta.casa() == vecchia and (nuova / "mio.txt").read_text() == "x"


def test_un_archivio_fuori_dalla_casa_non_si_tocca(case, tmp_path):
    nuova, vecchia = case
    _una_casa_vecchia(vecchia)
    fuori = tmp_path / "mio" / "reale"
    fuori.mkdir(parents=True)
    (vecchia / "programma.json").write_text(json.dumps({"cartella_dati": str(fuori.parent)}))
    assert trasloco.rinomina_la_casa() == "fatto"
    assert carta.casa() == nuova and carta.cartella_dati() == fuori.parent
    assert trasloco.SEGNO not in carta.leggi()


def test_i_segreti_della_password_non_cambiano_nome():
    assert sigillo.ENTROPIA == f"Local AI Frame Classifier/sigillo/{sigillo.VERSIONE}".encode()
    assert sigillo.nome_della_chiave("reale") == "Local AI Frame Classifier - cassaforte - reale"


def test_la_chiave_salvata_passa_al_nome_nuovo_solo_se_si_rilegge(monkeypatch):
    armadio = {f"{NOME_DI_PRIMA}/portatile": "gettone"}
    monkeypatch.setattr(segreti, "si_puo_custodire", lambda: True)
    monkeypatch.setattr(segreti, "_leggi_windows", armadio.get)
    monkeypatch.setattr(segreti, "_togli_windows", lambda n: armadio.pop(n, None) is not None)
    monkeypatch.setattr(segreti, "_scrivi_windows", lambda n, v: False)
    assert segreti.leggi(f"{NOME}/portatile") == "gettone"
    assert armadio == {f"{NOME_DI_PRIMA}/portatile": "gettone"}
    monkeypatch.setattr(segreti, "_scrivi_windows", lambda n, v: armadio.__setitem__(n, v) or True)
    assert segreti.leggi(f"{NOME}/portatile") == "gettone"
    assert armadio == {f"{NOME}/portatile": "gettone"}
    armadio[f"{NOME_DI_PRIMA}/portatile"] = "vecchio"
    assert segreti.togli(f"{NOME}/portatile") and armadio == {}


def test_la_copia_su_un_altro_disco_continua_con_il_nome_nuovo(tmp_path):
    vecchia = tmp_path / "Local AI Frame Classifier" / "reale"
    vecchia.mkdir(parents=True)
    (vecchia / "ultima.json").write_text('{"quando": 1}')
    assert in_chiaro.CARTELLE == (riserva.CARTELLA, riserva.CARTELLA_DI_PRIMA)
    assert riserva.ultima(tmp_path, "reale") == {"quando": 1}
    assert riserva.dove_va(tmp_path, "reale") == tmp_path / "LocBox" / "reale"
    assert not vecchia.exists()


def test_fra_i_due_installatori_si_prende_quello_col_nome_nuovo():
    def file(nome):
        return {"name": nome, "digest": "sha256:" + "a" * 64, "size": 1,
                "browser_download_url": f"https://x/{nome}"}

    dati = [{"tag_name": "v2.0.0-beta.9", "prerelease": True, "assets": [
        file("local-ai-frame-classifier-2.0.0-beta.9.exe"), file("LocBox-2.0.0-beta.9.exe")]}]
    assert aggiornamenti.rilasci_da(dati, lambda _: None)[0].nome_file == "LocBox-2.0.0-beta.9.exe"
    dati[0]["assets"].pop()
    assert aggiornamenti.rilasci_da(dati, lambda _: None)[0].nome_file.startswith("local-ai")


def test_l_archivio_di_prova_cambia_nome_e_resta_suo(tmp_path, monkeypatch):
    monkeypatch.setattr(trasloco, "ATTESA", 0)
    vecchia, nuova = tmp_path / "a" / "Officina prova", tmp_path / "a" / "LocBox prova"
    recinto.metti_il_segno(vecchia)
    (vecchia / "scatti.json").write_text(json.dumps({"uno": str(vecchia / "scatti" / "1.jpg")}))
    assert officina_prova._col_nome_nuovo(nuova, ()) == nuova
    assert not vecchia.exists() and recinto.leggi_il_segno(nuova) is not None
    assert json.loads((nuova / "scatti.json").read_text())["uno"] == str(nuova / "scatti" / "1.jpg")
    assert officina_prova._col_nome_nuovo(nuova, ()) == nuova
