from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def aspetto_pulito():
    from officina.programma import aspetto, carta

    tutta = carta.leggi()
    tutta.pop("aspetto", None)
    carta.scrivi(tutta)
    yield aspetto
    tutta = carta.leggi()
    tutta.pop("aspetto", None)
    carta.scrivi(tutta)


@pytest.fixture
def cliente(archivio, aspetto_pulito):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def test_si_parte_col_tema_di_windows_e_l_arancio(aspetto_pulito):
    scelte = aspetto_pulito.leggi()
    assert scelte == {"tema": "sistema", "accento": "arancio"}
    assert aspetto_pulito.attributi_html(scelte) == ""


def test_le_scelte_restano_e_quelle_sbagliate_si_rifiutano(aspetto_pulito):
    from officina.errori import ErroreOfficina

    aspetto_pulito.imposta("tema", "chiaro")
    aspetto_pulito.imposta("accento", "bianco")
    scelte = aspetto_pulito.leggi()
    assert (scelte["tema"], scelte["accento"]) == ("chiaro", "bianco")
    assert aspetto_pulito.attributi_html(scelte) == 'data-theme="light" data-accento="bianco"'
    with pytest.raises(ErroreOfficina):
        aspetto_pulito.imposta("tema", "viola")
    with pytest.raises(ErroreOfficina):
        aspetto_pulito.imposta("navigazione", "B")
    assert aspetto_pulito.leggi()["tema"] == "chiaro"


def test_una_carta_vecchia_con_le_versioni_non_rompe_niente(aspetto_pulito):
    from officina.programma import carta

    tutta = carta.leggi()
    tutta["aspetto"] = {"tema": "viola", "navigazione": "B", "mv_rivedi": "A", "sconosciuta": 1}
    carta.scrivi(tutta)
    assert aspetto_pulito.leggi() == {"tema": "sistema", "accento": "arancio"}


def test_la_navigazione_e_una_sola(cliente):
    pagina = cliente.get("/stato").text
    assert '<aside class="nav-a"' in pagina
    assert 'name="parole"' in pagina
    for vecchio in ("nav-b", "nav-c", "linguette-sezione", "data-apri-vai", "data-mv-"):
        assert vecchio not in pagina, vecchio


def test_tema_e_accento_arrivano_sulla_pagina(cliente, aspetto_pulito):
    aspetto_pulito.imposta("tema", "scuro")
    aspetto_pulito.imposta("accento", "bianco")
    testa = cliente.get("/").text[:200]
    assert re.search(r'<html lang="it" data-theme="dark" data-accento="bianco">', testa), testa


def test_l_aspetto_si_cambia_dalla_pagina(cliente):
    risposta = cliente.post("/api/aspetto", data={"chiave": "accento", "valore": "bianco"})
    assert risposta.status_code == 200
    assert risposta.json()["accento"] == "bianco"
    assert cliente.post("/api/aspetto", data={"chiave": "lavoro", "valore": "B"},
                        headers={"accept": "application/json"}).status_code == 400


def test_in_corso_dice_quando_non_lavora_niente(cliente):
    assert cliente.get("/api/in-corso").json() == {"lavori": []}


def test_la_prova_delle_versioni_non_c_e_piu(cliente):
    assert cliente.get("/casa", follow_redirects=False).status_code == 404
    assert cliente.post("/prova/comincia", data={"chiave": "foto", "valore": "C"},
                        follow_redirects=False).status_code in (404, 405)
    pagina = cliente.get("/impostazioni").text
    assert "Tema" in pagina and "Accento" in pagina
    for vecchio in ("data-linguetta", "data-pannello", "mini-mv", "/prova/"):
        assert vecchio not in pagina, vecchio
