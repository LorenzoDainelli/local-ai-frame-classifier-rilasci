from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from officina.archivio import accesso
from officina.modello import oggetti


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _primo_scatto() -> int:
    with accesso.aperto().lettura() as connessione:
        return connessione.execute("SELECT min(id) FROM scatti").fetchone()[0]


def _albero() -> tuple[int, int, int]:
    with accesso.aperto().scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        tredici = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
    return telefono, sette, tredici


def _trova(scatto: int, oggetto: int, sicurezza: float) -> int:
    with accesso.aperto().scrittura() as connessione:
        oggetti.salva(connessione, scatto, None, oggetto,
                      [(0, (0.2, 0.2, 0.3, 0.3), sicurezza, None)], "sam3", "1")
        return oggetti.di_scatto(connessione, scatto)[0]["id"]


def _qui(risposta) -> list[tuple]:
    return [(v["nome"], v["stato"], v["figlio_nome"], v["figlio_come"])
            for v in risposta.json()["oggetti"]]


def test_la_scheda_oggetti_c_e_e_porta_l_albero(cliente):
    _, sette, _ = _albero()
    testo = cliente.get("/officina").text
    assert 'data-parte="3"' in testo and 'id="pillole-oggetti"' in testo
    assert f'"id": {sette}' in testo or f'"id":{sette}' in testo


def test_il_si_e_il_no_sulla_proposta(cliente):
    telefono, _, _ = _albero()
    scatto = _primo_scatto()
    voce = _trova(scatto, telefono, oggetti.SICUREZZA_MOSTRATA + 0.2)
    stato = cliente.get(f"/api/officina/{scatto}").json()
    assert [v["stato"] for v in stato["oggetti"]] == ["proposto"]
    assert _qui(cliente.post("/api/oggetto-trovato",
                             data={"trovato_id": voce, "stato": "si"})) == [
        ("Telefono", "si", None, None)]
    assert _qui(cliente.post("/api/oggetto-trovato",
                             data={"trovato_id": voce, "stato": "no"})) == []


def test_scegliere_il_figlio_dall_albero_usa_quello_trovato(cliente):
    telefono, sette, tredici = _albero()
    scatto = _primo_scatto()
    _trova(scatto, telefono, oggetti.SICUREZZA_MOSTRATA + 0.2)
    risposta = cliente.post("/api/oggetto", data={"scatto_id": scatto, "oggetto_id": sette})
    assert _qui(risposta) == [("Telefono", "si", "iPhone 7", "tuo")]
    risposta = cliente.post("/api/oggetto",
                            data={"scatto_id": scatto, "oggetto_id": sette, "stato": "togli"})
    assert _qui(risposta) == [("Telefono", "si", None, None)]
    risposta = cliente.post("/api/oggetto",
                            data={"scatto_id": scatto, "oggetto_id": telefono, "stato": "togli"})
    assert _qui(risposta) == []
    risposta = cliente.post("/api/oggetto", data={"scatto_id": scatto, "oggetto_id": tredici})
    assert _qui(risposta) == [("Telefono", "si", "iPhone 13", "tuo")]


def test_un_oggetto_non_trovato_lo_metti_tu(cliente):
    telefono, _, _ = _albero()
    scatto = _primo_scatto()
    risposta = cliente.post("/api/oggetto", data={"scatto_id": scatto, "oggetto_id": telefono})
    assert _qui(risposta) == [("Telefono", "si", None, None)]
    with accesso.aperto().lettura() as connessione:
        voce = oggetti.di_scatto(connessione, scatto)[0]
        assert voce["come"] == "tuo" and voce["riquadro"] == [0.0, 0.0, 1.0, 1.0]
        assert oggetti.scatti_con(connessione, telefono) == [scatto]


def test_le_proposte_deboli_non_si_vedono(cliente):
    telefono, _, _ = _albero()
    scatto = _primo_scatto()
    _trova(scatto, telefono, oggetti.SICUREZZA_MOSTRATA - 0.1)
    assert cliente.get(f"/api/officina/{scatto}").json()["oggetti"] == []


def test_la_pagina_ripassa_dice_si_no_e_il_figlio(cliente):
    telefono, sette, _ = _albero()
    with accesso.aperto().lettura() as connessione:
        righe = connessione.execute(
            "SELECT s.id, min(f.id) FROM scatti s JOIN file_media f ON f.scatto_id = s.id "
            "GROUP BY s.id ORDER BY s.id LIMIT 3").fetchall()
    assert len(righe) == 3
    voci = []
    with accesso.aperto().scrittura() as connessione:
        for scatto, file_id in righe:
            oggetti.salva(connessione, scatto, file_id, telefono,
                          [(0, (0.2, 0.2, 0.3, 0.3), oggetti.SICUREZZA_MOSTRATA + 0.2, None)],
                          "sam3", "1")
            voci.append(oggetti.di_scatto(connessione, scatto)[0]["id"])
    testo = cliente.get(f"/intelligenza/oggetti/{telefono}/ripassa").text
    assert "Ripassa: Telefono" in testo and testo.count("data-trovato=") == 3
    assert "Ripassa 3" in cliente.get("/intelligenza/parti").text
    cliente.post("/api/oggetto-trovato", data={"trovato_id": voci[0], "stato": "si"})
    cliente.post("/api/oggetto-trovato", data={"trovato_id": voci[1], "stato": "no"})
    cliente.post("/api/oggetto-trovato-figlio", data={"trovato_id": voci[2], "figlio_id": sette})
    testo = cliente.get(f"/intelligenza/oggetti/{telefono}/ripassa").text
    assert "data-trovato=" not in testo and "Niente da ripassare" in testo
    with accesso.aperto().lettura() as connessione:
        assert oggetti.scatti_con(connessione, sette) == [righe[2][0]]
        assert set(oggetti.scatti_con(connessione, telefono)) == {righe[0][0], righe[2][0]}
    assert cliente.get(f"/intelligenza/oggetti/{sette}/ripassa",
                       follow_redirects=False).status_code == 303
