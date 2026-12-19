from __future__ import annotations

import html
import json
import re

import pytest
from fastapi.testclient import TestClient

from officina.archivio.database import adesso, tutti
from officina.modello import persone


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _senza_nome_in(connessione, quanti: int, **segni) -> tuple[int, list[int]]:
    chi = persone.crea(connessione, None)
    scelti = [r["id"] for r in tutti(connessione, "SELECT id FROM scatti ORDER BY id LIMIT ?", quanti)]
    for scatto_id in scelti:
        connessione.execute(
            "INSERT INTO volti (scatto_id, file_id, riquadro, area, nitidezza, sicurezza, modello, "
            "versione, persona_id, trovato_il) VALUES (?, (SELECT id FROM file_media "
            "WHERE scatto_id = ? AND ruolo = 'principale'), '[0.2,0.2,0.4,0.4]', 0.1, 1, 1, "
            "'m', 'v', ?, ?)",
            (scatto_id, scatto_id, chi, adesso()))
        for colonna, valore in segni.items():
            connessione.execute(f"UPDATE scatti SET {colonna} = ? WHERE id = ?", (valore, scatto_id))
    connessione.commit()
    return chi, scelti


def _nella_griglia(pagina: str) -> list[int]:
    dati = re.search(r'<script type="application/json" id="dati-griglia">(.*?)</script>', pagina, re.DOTALL)
    return sorted(voce["id"] for voce in json.loads(dati.group(1))["scatti"])


def _vedi_in_galleria(pagina: str) -> str:
    trovato = re.search(r'<a [^>]*href="([^"]+)"[^>]*>(?:(?!</a>).)*Vedi i suoi scatti', pagina, re.DOTALL)
    return html.unescape(trovato.group(1))


@pytest.mark.parametrize("segni", [{"fuori_archivio": 1}, {"evidenziato": 1},
                                   {"fuori_archivio": 1, "evidenziato": 1}])
def test_i_suoi_scatti_fuori_dalla_galleria_si_vedono_lo_stesso(cliente, archivio_pieno, segni):
    chi, scelti = _senza_nome_in(archivio_pieno.connessione, 3, **segni)

    assert _nella_griglia(cliente.get(f"/?persona={chi}").text) == []

    pagina = cliente.get(f"/persone/{chi}").text
    assert _nella_griglia(cliente.get(_vedi_in_galleria(pagina)).text) == scelti


def test_se_sono_in_galleria_il_collegamento_resta_quello_di_sempre(cliente, archivio_pieno):
    chi, scelti = _senza_nome_in(archivio_pieno.connessione, 2)
    pagina = cliente.get(f"/persone/{chi}").text
    assert _vedi_in_galleria(pagina) == f"/?persona={chi}"
    assert _nella_griglia(cliente.get(f"/?persona={chi}").text) == scelti


def test_la_pagina_dice_quanti_sono_fuori(cliente, archivio_pieno):
    chi, _ = _senza_nome_in(archivio_pieno.connessione, 2, fuori_archivio=1)
    pagina = cliente.get(f"/persone/{chi}").text
    assert re.search(r'<b class="numeri">2</b> fuori archivio', pagina)
    assert 'id="mostra-scatti-persona"' in pagina
    assert "/statici/js/scatti_persona.js" in pagina


def test_la_tendina_ha_tutti_i_suoi_scatti_anche_quelli_fuori(cliente, archivio_pieno):
    connessione = archivio_pieno.connessione
    chi, scelti = _senza_nome_in(connessione, 3)
    connessione.execute("UPDATE scatti SET fuori_archivio = 1 WHERE id = ?", (scelti[0],))
    connessione.execute("UPDATE scatti SET evidenziato = 1 WHERE id = ?", (scelti[1],))
    connessione.commit()

    dati = cliente.get(f"/api/persone/{chi}/scatti").json()
    assert dati["persona"] == "Senza nome"
    per_id = {voce["id"]: voce for voce in dati["scatti"]}
    assert sorted(per_id) == scelti
    assert per_id[scelti[0]]["fuori"] and not per_id[scelti[0]]["da_parte"]
    assert per_id[scelti[1]]["da_parte"] and not per_id[scelti[1]]["fuori"]
    assert all(voce["file"] for voce in dati["scatti"])


def test_la_tendina_di_una_persona_che_non_c_e_piu(cliente):
    risposta = cliente.get("/api/persone/999999/scatti")
    assert risposta.status_code >= 400


def test_dalla_galleria_si_torna_alla_persona(cliente, archivio_pieno):
    chi, _ = _senza_nome_in(archivio_pieno.connessione, 2)
    pagina = cliente.get(f"/?persona={chi}").text
    assert re.search(rf'id="torna-a-persona" data-torna href="/persone/{chi}"', pagina)
    assert "Torna a Persona senza nome" in pagina


def test_la_galleria_vuota_dice_dove_sono(cliente, archivio_pieno):
    chi, _ = _senza_nome_in(archivio_pieno.connessione, 2, fuori_archivio=1)
    pagina = cliente.get(f"/?persona={chi}").text
    nota = re.search(r'id="altrove-persona">(.*?)</p>', pagina, re.DOTALL).group(1)
    assert "fuori archivio" in nota
    assert "fuori=1" in nota


def test_lo_scatto_aperto_dalla_persona_torna_alla_persona(cliente, archivio_pieno):
    chi, scelti = _senza_nome_in(archivio_pieno.connessione, 3)
    pagina = cliente.get(f"/scatto/{scelti[1]}?persona={chi}&da_persona={chi}").text
    assert re.search(rf'class="torna-tondo" href="/persone/{chi}" data-torna '
                     r'aria-label="Indietro a Senza nome"', pagina)
    frecce = re.findall(r'class="ft-freccia [^"]*" href="([^"]+)"', pagina)
    assert frecce and all(f"da_persona={chi}" in html.unescape(f) for f in frecce)


def test_lo_scatto_aperto_dalla_galleria_resta_com_era(cliente, archivio_pieno):
    chi, scelti = _senza_nome_in(archivio_pieno.connessione, 2)
    pagina = cliente.get(f"/scatto/{scelti[0]}?persona={chi}").text
    assert re.search(rf'class="torna-tondo" href="/\?persona={chi}" data-torna '
                     r'aria-label="Indietro a Galleria"', pagina)
