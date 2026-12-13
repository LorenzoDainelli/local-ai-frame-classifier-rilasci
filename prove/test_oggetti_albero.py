from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from officina.modello import oggetti


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def test_gli_oggetti_si_creano_e_si_muovono_dall_albero(archivio_pieno, cliente):
    telefono = cliente.post("/api/oggetti/crea", data={"nome": "Telefono", "parola": "phone, cellphone"}).json()
    assert cliente.post("/api/oggetti/crea", data={"nome": "Senza parola"}).status_code >= 400
    sette = cliente.post("/api/oggetti/crea", data={
        "nome": "iPhone 7", "genitore_id": telefono["nodo_id"]}).json()
    assert sette["percorso"] == "Telefono › iPhone 7"
    elettronica = cliente.post("/api/oggetti/crea", data={"nome": "Elettronica", "parola": "electronics"}).json()

    forma = {v["id"]: v for v in cliente.get("/api/oggetti/albero").json()["nodi"]}
    assert forma[telefono["nodo_id"]]["corsia"] == "salute"
    assert forma[sette["nodo_id"]]["corsia"] == "nutrire"
    assert forma[sette["nodo_id"]]["genitore"] == telefono["nodo_id"]

    voce = cliente.get(f"/api/oggetti/oggetto/{sette['nodo_id']}").json()
    assert voce["parole"] == [] and voce["con_padre"] and voce["cercato_come"] == "Telefono"
    assert voce["percorso"] == "Telefono"
    assert cliente.get(f"/api/oggetti/oggetto/{telefono['nodo_id']}").json()["parole"] == ["phone", "cellphone"]

    assert cliente.post("/api/oggetti/sposta", data={
        "nodo_id": elettronica["nodo_id"], "come": "in_mezzo",
        "destinazione": telefono["nodo_id"]}).json()["fatto"]
    with archivio_pieno.lettura() as c:
        assert oggetti.uno_solo(c, telefono["nodo_id"])["genitore_id"] == elettronica["nodo_id"]
        assert oggetti.uno_solo(c, elettronica["nodo_id"])["genitore_id"] is None
    assert cliente.post("/api/oggetti/sposta", data={
        "nodo_id": sette["nodo_id"], "come": "radice"}).status_code >= 400
    cliente.post("/api/oggetti/rimetti", data={
        "coppie": f'[{{"nodo_id": {telefono["nodo_id"]}, "genitore_id": null}}]'})

    cliente.post("/api/oggetti/rinomina", data={"nodo_id": sette["nodo_id"], "nome": "iPhone sette"})
    risposta = cliente.post("/api/oggetti/parole", data={"nodo_id": sette["nodo_id"], "parola": "iphone"})
    assert risposta.status_code == 200, risposta.text
    esito = risposta.json()
    assert esito["parole"] == ["iphone"]
    with archivio_pieno.lettura() as c:
        assert oggetti.uno_solo(c, telefono["nodo_id"])["genitore_id"] is None
        assert oggetti.uno_solo(c, sette["nodo_id"])["nome"] == "iPhone sette"
    assert cliente.post("/api/oggetti/cestina", data={"nodo_id": telefono["nodo_id"]}).json()["quanti"] == 2

    mappa = cliente.get("/api/albero/schermata").text
    assert 'id="scheda-oggetti"' in mappa and 'id="oggetti-albero-tela"' in mappa
    assert cliente.get("/albero?scheda=oggetti").status_code == 200


def test_la_scheda_oggetti_funziona_nel_browser(archivio_pieno):
    from prove.test_luoghi_nel_browser import apri

    with archivio_pieno.scrittura() as c:
        telefono = oggetti.aggiungi(c, "Telefono", "phone")
    gestore, browser, pagina, errori = apri(archivio_pieno, 1600, 1000)
    try:
        pagina.goto("http://prova/officina?albero=1&scheda=oggetti")
        nodo = pagina.locator(f'#oggetti-albero-mondo .nodo[data-nodo="{telefono}"]')
        nodo.wait_for()
        nodo.click()
        pagina.wait_for_function(
            "() => document.querySelector('#oggetti-pannello h2')?.textContent === 'Telefono'")
        assert "phone" in pagina.locator("#oggetti-pannello").inner_text()
        pagina.locator("#oggetti-nuovo-nodo").click()
        pagina.locator("dialog.finestrina .finestrina-campo").fill("iPhone 7")
        pagina.locator("dialog.finestrina [data-si]").click()
        pagina.wait_for_function(
            "() => document.querySelector('#finestrina-titolo')?.textContent.includes('Parole inglesi')")
        pagina.locator("dialog.finestrina [data-si]").click()
        pagina.wait_for_function(
            "() => document.querySelectorAll('#oggetti-albero-mondo .nodo[data-nodo]').length === 2")
        with archivio_pieno.lettura() as c:
            figli = [v for v in oggetti.elenco(c) if v["genitore_id"] == telefono]
        assert [v["nome"] for v in figli] == ["iPhone 7"] and figli[0]["parola"] is None
        assert not errori, errori
    finally:
        browser.close()
        gestore.stop()
