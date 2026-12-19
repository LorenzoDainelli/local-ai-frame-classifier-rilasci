from __future__ import annotations

import html
import json
import re

import pytest
from fastapi.testclient import TestClient

from prove.test_persona_i_suoi_scatti import _senza_nome_in


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _nella_griglia(pagina: str) -> list[int]:
    dati = re.search(r'<script type="application/json" id="dati-griglia">(.*?)</script>',
                     pagina, re.DOTALL)
    return sorted(voce["id"] for voce in json.loads(dati.group(1))["scatti"])


def _collegamento_nell_albero(pagina: str, persona_id: int) -> str:
    tutti = re.findall(r'<a href="(/[^"]*)"\s+title="Tutti gli scatti in cui compare"', pagina)
    giusti = [html.unescape(x) for x in tutti
              if f"persona={persona_id}" in x or f"/persone/{persona_id}/" in x]
    assert giusti, "la persona non è nella scheda Persone dell'albero"
    return giusti[0]


@pytest.mark.parametrize("segni", [{"fuori_archivio": 1}, {"evidenziato": 1},
                                   {"fuori_archivio": 1, "evidenziato": 1}])
def test_dall_albero_i_suoi_scatti_si_vedono_anche_se_sono_fuori_dalla_galleria(
        cliente, archivio_pieno, segni):
    chi, scelti = _senza_nome_in(archivio_pieno.connessione, 3, **segni)
    albero = cliente.get("/api/albero/schermata").text
    vai = _collegamento_nell_albero(albero, chi)
    assert _nella_griglia(cliente.get(vai).text) == scelti


def test_dall_albero_se_sono_in_galleria_si_arriva_alla_galleria_di_sempre(
        cliente, archivio_pieno):
    chi, scelti = _senza_nome_in(archivio_pieno.connessione, 2)
    albero = cliente.get("/api/albero/schermata").text
    vai = _collegamento_nell_albero(albero, chi)
    risposta = cliente.get(vai, follow_redirects=False)
    assert risposta.status_code == 303
    assert risposta.headers["location"] == f"/?persona={chi}"
    assert _nella_griglia(cliente.get(f"/?persona={chi}").text) == scelti


def test_il_collegamento_di_una_persona_che_non_c_e_piu(cliente):
    risposta = cliente.get("/persone/999999/in-galleria", follow_redirects=False)
    assert risposta.status_code >= 400
