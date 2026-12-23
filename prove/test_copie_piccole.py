from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from officina import descrittori
from officina.archivio import copie, copie_piccole, motore
from prove.test_riquadri_tolti import CASELLE, DINO, RADIO, _metti

VECCHIA = 1_760_000_000


@pytest.fixture(params=["in chiaro", "con la password"])
def mondo(archivio_pieno, monkeypatch, request):
    vero = descrittori.in_casa
    monkeypatch.setattr(descrittori, "in_casa",
                        lambda nome, dove: nome == "dinov3" or vero(nome, dove))
    monkeypatch.setattr(copie_piccole, "GB", 1)
    archivio = archivio_pieno
    with archivio.scrittura() as c:
        c.execute("DELETE FROM impronte")
        scatti = [riga[0] for riga in c.execute("SELECT id FROM scatti ORDER BY id").fetchall()]
        for scatto in scatti:
            _metti(c, scatto, RADIO, ["intera", *CASELLE])
            if scatto != scatti[-1]:
                _metti(c, scatto, DINO, ["intera", *CASELLE])
        c.execute("CREATE TABLE da_buttare (id INTEGER PRIMARY KEY, roba BLOB)")
        c.executemany("INSERT INTO da_buttare (roba) VALUES (?)", [(b"x" * 90_000,)] * 40)
        c.execute("DELETE FROM da_buttare")
    for vecchia in archivio.dove.copie.glob("*.sqlite"):
        vecchia.unlink()
    copia = archivio.copia_adesso("manuale").percorso
    chiave = None
    if request.param == "con la password":
        chiave = b"k" * motore.LUNGHEZZA_CHIAVE
        cifrata = copia.with_name("cifrata.tmp")
        motore.esporta(copia, cifrata, None, chiave)
        with motore.connetti(cifrata, chiave) as c:
            c.execute("CREATE TABLE altro_vuoto (roba BLOB)")
            c.executemany("INSERT INTO altro_vuoto VALUES (?)", [(b"x" * 90_000,)] * 40)
            c.commit()
            c.execute("DELETE FROM altro_vuoto")
            c.commit()
        c.close()
        os.replace(cifrata, copia)
        vera = motore.chiave_per
        monkeypatch.setattr(motore, "chiave_per", lambda percorso: (
            chiave if Path(percorso).parent == archivio.dove.copie else vera(percorso)))
    os.utime(copia, (VECCHIA, VECCHIA))
    yield archivio, copia, chiave, scatti


def _quante(copia, chiave, dove):
    c = motore.solo_per_leggere(copia, chiave)
    try:
        return c.execute("SELECT count(*) FROM impronte WHERE " + dove).fetchone()[0]
    finally:
        c.close()


def _solo_lei(archivio, copia):
    assert [uno.name for uno in archivio.dove.copie.iterdir()] == [copia.name]


RIQUADRI = "inquadratura GLOB 'griglia_*'"


def test_diventa_piccola_e_perde_solo_i_riquadri(mondo, tmp_path):
    archivio, copia, chiave, scatti = mondo
    grande = tmp_path / "grande.sqlite"
    grande.write_bytes(copia.read_bytes())
    conti = copie_piccole.stima(archivio)
    assert conti["quante"] == 1 and conti["dopo"] < conti["prima"]
    esito = copie_piccole.rimpicciolisci(archivio)
    assert esito["fatte"] == 1 and not esito["intatte"] and not esito["fermata"]
    assert esito["liberati"] == grande.stat().st_size - copia.stat().st_size > 1_000_000
    assert _quante(copia, chiave, f"descrittore = 'radio4' AND {RIQUADRI}") == len(CASELLE)
    assert _quante(copia, chiave, f"scatto_id = {scatti[-1]} AND {RIQUADRI}") == len(CASELLE)
    for resta in ("descrittore = 'dinov3'", "inquadratura = 'intera'"):
        assert _quante(copia, chiave, resta) == _quante(grande, chiave, resta) > 0
    solo_una = f"descrittore = 'radio4' AND {RIQUADRI} AND scatto_id != {scatti[-1]}"
    assert motore.confronta(grande, chiave, copia, chiave, tranne={"impronte": solo_una}) > 0
    assert int(copia.stat().st_mtime) == VECCHIA
    _solo_lei(archivio, copia)
    assert copie_piccole.stima(archivio)["quante"] == 0
    copie.verifica(copia)


def test_se_il_controllo_non_torna_resta_quella_grande(mondo, monkeypatch):
    archivio, copia, _, _ = mondo
    prima = copia.read_bytes()
    vera = motore.esporta

    def ne_perde_una(da, verso, chiave_da, chiave_verso, **altro):
        vera(da, verso, chiave_da, chiave_verso, **altro)
        c = motore.connetti(verso, chiave_verso)
        c.execute("DELETE FROM impronte WHERE id = (SELECT max(id) FROM impronte)")
        c.commit()
        c.close()

    monkeypatch.setattr(motore, "esporta", ne_perde_una)
    esito = copie_piccole.rimpicciolisci(archivio)
    assert (esito["fatte"], esito["intatte"], esito["liberati"]) == (0, 1, 0)
    assert copia.read_bytes() == prima
    _solo_lei(archivio, copia)


def test_un_riquadro_in_piu_nella_nuova_non_passa(mondo):
    _, copia, chiave, scatti = mondo
    with pytest.raises(motore.Diversi):
        motore.confronta(copia, chiave, copia, chiave,
                         tranne={"impronte": f"scatto_id = {scatti[0]}"})


@pytest.mark.parametrize("quando", ["esporta", "confronta"])
def test_fermata_a_meta_non_cambia_niente(mondo, monkeypatch, quando):
    archivio, copia, _, _ = mondo
    prima = copia.read_bytes()
    vera = getattr(motore, quando)

    def si_ferma(*cosa, **altro):
        copie_piccole._basta.set()
        return vera(*cosa, **altro)

    monkeypatch.setattr(motore, quando, si_ferma)
    esito = copie_piccole.rimpicciolisci(archivio)
    assert esito["fermata"] and not esito["fatte"]
    assert copia.read_bytes() == prima
    _solo_lei(archivio, copia)
    assert copie_piccole.ferma_e_aspetta(0.1)


@pytest.mark.parametrize("cosa", ["tolta", "cambiata", "prenotata"])
def test_se_la_copia_cambia_mentre_lavora_non_la_sostituisce(mondo, monkeypatch, cosa):
    archivio, copia, _, _ = mondo
    vera = copie_piccole._integra
    fine = {}

    def intanto(percorso, chiave):
        vera(percorso, chiave)
        if cosa == "tolta":
            copia.unlink()
        elif cosa == "cambiata":
            os.utime(copia, (VECCHIA + 5, VECCHIA + 5))
        else:
            (archivio.dove.copie / copie.PRENOTAZIONE).write_text(copia.name, encoding="utf-8")
        fine["file"] = sorted((uno.name, uno.stat().st_size) for uno in archivio.dove.copie.iterdir()
                              if copie.IN_ARRIVO not in uno.name)

    monkeypatch.setattr(copie_piccole, "_integra", intanto)
    esito = copie_piccole.rimpicciolisci(archivio)
    assert esito["fatte"] == 0
    assert sorted((uno.name, uno.stat().st_size)
                  for uno in archivio.dove.copie.iterdir()) == fine["file"]


def test_una_copia_illeggibile_non_ferma_le_altre(mondo):
    archivio, copia, _, _ = mondo
    rotta = copia.with_name("20200101-000000.manuale.sqlite")
    rotta.write_bytes(b"non sono un database" * 500)
    esito = copie_piccole.rimpicciolisci(archivio)
    assert esito["fatte"] == 1 and esito["intatte"] == 1
    assert rotta.read_bytes() == b"non sono un database" * 500


def test_senza_spazio_non_comincia(mondo, monkeypatch):
    archivio, copia, _, _ = mondo
    prima = copia.read_bytes()
    monkeypatch.setattr(copie_piccole, "_libero_in", lambda _: 10)
    assert copie_piccole.stima_a_parole(copie_piccole.stima(archivio))[1] is False
    assert copie_piccole.rimpicciolisci(archivio)["poco_disco"]
    assert copia.read_bytes() == prima


def test_se_i_riquadri_servono_non_si_tolgono(mondo, monkeypatch):
    archivio, copia, chiave, scatti = mondo
    monkeypatch.setattr(descrittori, "usa_i_riquadri", lambda nome, dove: True)
    assert copie_piccole.rimpicciolisci(archivio)["fatte"] == 1
    assert _quante(copia, chiave, f"descrittore = 'radio4' AND {RIQUADRI}") == (
        len(scatti) * len(CASELLE))


def test_chiudere_il_programma_ferma_il_lavoro_senza_danni(mondo, monkeypatch):
    import threading

    archivio, copia, _, _ = mondo
    prima = copia.read_bytes()
    vera, dentro = motore.confronta, threading.Event()

    def lenta(*cosa, **altro):
        dentro.set()
        copie_piccole._basta.wait(10)
        return vera(*cosa, **altro)

    monkeypatch.setattr(motore, "confronta", lenta)
    filo = threading.Thread(target=copie_piccole.rimpicciolisci, args=(archivio,))
    filo.start()
    assert dentro.wait(10)
    archivio.chiudi(con_copia=False)
    filo.join(10)
    assert not filo.is_alive()
    assert copia.read_bytes() == prima
    _solo_lei(archivio, copia)


def test_dalla_pagina_prima_il_conto_poi_il_lavoro(archivio_pieno, monkeypatch):
    from fastapi.testclient import TestClient

    from officina.web import lavori
    from officina.web.server import app
    from officina.web.strade import banco_prove

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    monkeypatch.setattr(banco_prove, "_copie", {"stato": "mai", "testo": "", "si_puo": False})
    monkeypatch.setattr(copie_piccole, "stima", lambda _: {
        "quante": 7, "prima": 127 * 2 ** 30, "dopo": 40 * 2 ** 30, "illeggibili": 0,
        "serve": 7 * 2 ** 30, "libero": 90 * 2 ** 30})
    chiamate = []

    def finta(archivio, di):
        di("Copia 1 di 7: controllo riga per riga…")
        chiamate.append(1)
        return {"fatte": 7, "liberati": 87 * 2 ** 30, "intatte": 0, "fermata": False,
                "poco_disco": False}

    monkeypatch.setattr(copie_piccole, "rimpicciolisci", finta)

    def aspetta(stato):
        for _ in range(200):
            dati = cliente.get("/api/copie-piccole").json()
            if dati["stato"] == stato:
                return dati
            time.sleep(0.02)
        raise AssertionError(dati)

    assert "prima" in cliente.post("/api/copie-piccole").json()["testo"]
    cliente.post("/api/copie-piccole/stima")
    dati = aspetta("stimato")
    assert dati["si_puo"] and "7 copie: da 127,0 GB a circa 40,0 GB" in dati["testo"]
    monkeypatch.setattr(lavori, "lunghi_in_corso", lambda: ["la prova sul video"])
    assert "la prova sul video" in cliente.post("/api/copie-piccole").json()["testo"]
    assert not chiamate
    monkeypatch.setattr(lavori, "lunghi_in_corso", list)
    cliente.post("/api/copie-piccole")
    assert "87,0 GB liberi in più" in aspetta("fatto")["testo"]
