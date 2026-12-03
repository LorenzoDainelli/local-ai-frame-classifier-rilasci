from __future__ import annotations

import pytest

from officina.archivio.database import adesso, tutti, uno
from officina.modello import persone


@pytest.fixture
def cliente(archivio_pieno):
    from fastapi.testclient import TestClient
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _volto(connessione, scatto, persona=None, area=0.01) -> int:
    return connessione.execute(
        "INSERT INTO volti (scatto_id, riquadro, area, nitidezza, sicurezza, modello, "
        "versione, persona_id, trovato_il) VALUES (?, '[0.1,0.1,0.2,0.2]', ?, 1.0, 0.9, "
        "'volti', '1', ?, ?)", (scatto, area, persona, adesso())).lastrowid


@pytest.fixture
def scena(archivio_pieno):
    c = archivio_pieno.connessione
    scatti = [r["id"] for r in tutti(c, "SELECT id FROM scatti ORDER BY id LIMIT 2")]
    anna = persone.crea(c, "Anna")
    senza = c.execute("INSERT INTO persone (nome, stato, nata_il) "
                      "VALUES (NULL, 'attiva', ?)", (adesso(),)).lastrowid
    grande = _volto(c, scatti[0], None, 0.05)
    di_gruppo = _volto(c, scatti[0], senza, 0.02)
    gia_suo = _volto(c, scatti[0], anna, 0.03)
    altrove = _volto(c, scatti[1], None)
    persone.metti_a_mano(c, scatti[0], anna)
    c.commit()
    return {"c": c, "scatto": scatti[0], "anna": anna, "senza": senza, "grande": grande,
            "di_gruppo": di_gruppo, "gia_suo": gia_suo, "altrove": altrove}


def test_si_vedono_solo_i_volti_senza_nome_di_quello_scatto(scena):
    ids = [v["id"] for v in persone.volti_senza_nome(scena["c"], scena["scatto"])]
    assert ids == [scena["grande"], scena["di_gruppo"]]


def test_scegliere_il_volto_lo_lega_alla_persona(cliente, scena):
    risposta = cliente.post("/api/persona-volto", data={
        "scatto_id": scena["scatto"], "persona_id": scena["anna"], "volto_id": scena["grande"]})
    assert risposta.status_code == 200
    riga = uno(scena["c"], "SELECT persona_id, deciso_da FROM volti WHERE id = ?",
               scena["grande"])
    assert (riga["persona_id"], riga["deciso_da"]) == (scena["anna"], "utente")
    corpo = risposta.json()
    assert [v["id"] for v in corpo["volti_senza_nome"]] == [scena["di_gruppo"]]
    anna = next(p for p in corpo["persone"] if p["persona_id"] == scena["anna"])
    assert anna["volto"] in (scena["grande"], scena["gia_suo"])


@pytest.mark.parametrize("caso", ["volto_altrove", "volto_con_nome", "persona_senza_nome"])
def test_le_scelte_sbagliate_non_toccano_niente(cliente, scena, caso):
    persona, volto = {
        "volto_altrove": (scena["anna"], scena["altrove"]),
        "volto_con_nome": (scena["anna"], scena["gia_suo"]),
        "persona_senza_nome": (scena["senza"], scena["grande"]),
    }[caso]
    prima = tutti(scena["c"], "SELECT id, persona_id, deciso_da FROM volti ORDER BY id")
    risposta = cliente.post("/api/persona-volto", data={
        "scatto_id": scena["scatto"], "persona_id": persona, "volto_id": volto})
    assert risposta.status_code >= 400
    assert tutti(scena["c"], "SELECT id, persona_id, deciso_da FROM volti ORDER BY id") == prima


def test_senza_volti_da_scegliere_dice_perche(archivio_pieno):
    c = archivio_pieno.connessione
    scatti = [r["id"] for r in tutti(c, "SELECT id FROM scatti ORDER BY id LIMIT 3")]
    assert "non ha ancora cercato" in persone.perche_nessun_volto(c, scatti[0])
    c.execute("INSERT INTO volti_guardati (scatto_id, modello, versione, guardato_il) "
              "VALUES (?, 'volti', '1', ?)", (scatti[1], adesso()))
    assert "non ha trovato volti" in persone.perche_nessun_volto(c, scatti[1])
    _volto(c, scatti[2], persone.crea(c, "Bruno"))
    assert "hanno già tutti un nome" in persone.perche_nessun_volto(c, scatti[2])
