from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from officina.archivio import accesso
from officina.modello import oggetti


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _elenco():
    with accesso.aperto().lettura() as connessione:
        return oggetti.elenco(connessione)


def test_la_pagina_mostra_gli_oggetti_sopra_le_parti(cliente):
    testo = cliente.get("/intelligenza/parti").text
    assert "Oggetti e parti del corpo" in testo
    assert testo.index('id="pdc-oggetti"') < testo.index("<h2>Parti del corpo</h2>")
    assert "Nessun oggetto ancora" in testo


def test_si_fa_un_albero_si_cambia_e_si_toglie(cliente):
    risposta = cliente.post("/intelligenza/oggetti", data={"nome": "Telefono", "parola": "Phone"},
                            follow_redirects=False)
    assert risposta.status_code == 303
    telefono = _elenco()[0]["id"]
    cliente.post("/intelligenza/oggetti",
                 data={"nome": "iPhone 7", "parola": "", "genitore": str(telefono)})
    assert [(v["nome"], v["parola"], v["livello"]) for v in _elenco()] == [
        ("Telefono", "phone", 0), ("iPhone 7", None, 1)]
    testo = cliente.get("/intelligenza/parti").text
    assert 'value="phone"' in testo and 'placeholder="dai tuoi esempi"' in testo
    cliente.post(f"/intelligenza/oggetti/{telefono}", data={"nome": "Cellulare", "parola": "cell phone"})
    assert _elenco()[0]["parola"] == "cell phone"
    cliente.post(f"/intelligenza/oggetti/{telefono}/togli")
    assert _elenco() == []


def test_un_oggetto_principale_senza_parola_si_rifiuta_con_parole_chiare(cliente):
    risposta = cliente.post("/intelligenza/oggetti", data={"nome": "Telefono", "parola": ""},
                            headers={"accept": "application/json"})
    assert risposta.status_code == 400
    assert "parola inglese" in risposta.json()["messaggio"]
    assert _elenco() == []


def test_la_prova_risponde_con_le_foto_e_non_salva_niente(cliente, monkeypatch):
    from officina.corpi import oggetti as lavoro

    monkeypatch.setattr(lavoro, "cosa_manca", lambda casa: "")
    monkeypatch.setattr(lavoro, "prova", lambda archivio, parola: [
        {"scatto_id": 1, "file_id": 1, "trovate": [
            {"riquadro": [0.1, 0.1, 0.2, 0.2], "sicurezza": 0.9}]}])
    risposta = cliente.post("/intelligenza/oggetti/prova", data={"parola": "phone"},
                            headers={"accept": "application/json"})
    assert risposta.status_code == 200
    assert risposta.json()["foto"][0]["trovate"][0]["sicurezza"] == 0.9
    assert _elenco() == []


def test_si_collegano_e_si_scollegano_i_nodi_che_l_oggetto_aiuta(cliente):
    from officina.modello import nodi

    with accesso.aperto().scrittura() as connessione:
        scrollare = nodi.crea(connessione, "scrollare")
    cliente.post("/intelligenza/oggetti", data={"nome": "Telefono", "parola": "phone"})
    telefono = _elenco()[0]["id"]
    assert "nessuno scelto da te" in cliente.get("/intelligenza/parti").text
    risposta = cliente.post(f"/intelligenza/oggetti/{telefono}/nodi",
                            data={"nodo": str(scrollare)}, follow_redirects=False)
    assert risposta.status_code == 303
    assert _elenco()[0]["nodi"] == [{"nodo_id": scrollare, "nome": "scrollare"}]
    testo = cliente.get("/intelligenza/parti").text
    assert f"/intelligenza/oggetti/{telefono}/nodi/{scrollare}/togli" in testo
    vuota = cliente.post(f"/intelligenza/oggetti/{telefono}/nodi", data={"nodo": ""},
                         headers={"accept": "application/json"})
    assert vuota.status_code == 400
    cliente.post(f"/intelligenza/oggetti/{telefono}/nodi/{scrollare}/togli")
    assert _elenco()[0]["nodi"] == []
