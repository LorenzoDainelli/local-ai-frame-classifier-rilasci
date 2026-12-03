from __future__ import annotations

import html

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from officina.importazione.motore import Motore
from officina.modello import scatti
from officina.modello.scatti import Filtro
from officina.web import conteggi, vista
from officina.web.strade import comune

MISURE = {"piccola.png": (1919, 1080), "fhd.png": (1920, 1080), "quasi2k.png": (2559, 1440),
          "2k.png": (2560, 1440), "verticale4k.png": (2160, 3840), "grande.png": (4000, 3000)}
ATTESE = {"sotto_fhd": {"piccola.png"}, "fhd": {"fhd.png", "quasi2k.png"},
          "2k": {"2k.png"}, "4k": {"verticale4k.png", "grande.png"}}


@pytest.fixture
def importato(archivio, tmp_path):
    dove = tmp_path / "foto"
    dove.mkdir()
    for numero, (nome, lati) in enumerate(MISURE.items()):
        Image.new("RGB", lati, (numero * 30, 90, 200)).save(dove / nome)
    motore = Motore(archivio)
    motore.prepara([dove])
    motore.esegui()
    return archivio


def test_le_fasce_di_risoluzione_contano_i_punti_della_foto(importato):
    with importato.lettura() as connessione:
        for fascia, nomi in ATTESE.items():
            assert scatti.conta(connessione, Filtro(misura=fascia)) == len(nomi), fascia
        conti = conteggi.della_colonna(connessione, Filtro())
    assert conti["misura"] == {fascia: len(nomi) for fascia, nomi in ATTESE.items()}


def test_la_risoluzione_passa_dall_indirizzo_e_ha_la_sua_pillola(importato):
    filtro = vista.filtro_da_parametri({"misura": "2k"})
    assert filtro.misura == "2k" and not filtro.e_vuoto()
    assert vista.parametri_da_filtro(filtro)["misura"] == "2k"
    assert vista.filtro_da_parametri({"misura": "8k"}).misura is None
    with importato.lettura() as connessione:
        pillole = vista.pillole_attive(connessione, filtro)
    assert any("Risoluzione 2K" in str(p) for p in pillole)


def test_la_galleria_ha_la_tendina_della_risoluzione(importato, monkeypatch):
    from officina.web.server import app

    monkeypatch.setattr(comune, "gia_ripreso", True)
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    pagina = html.unescape(cliente.get("/").text)
    assert 'data-gruppo="misura"' in pagina
    for nome, quanti in vista.MISURE.values():
        assert nome in pagina and quanti in pagina
    assert 'data-numero="misura:4k"' in pagina
    filtrata = html.unescape(cliente.get("/?misura=4k").text)
    assert "Risoluzione 4K" in filtrata
