from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def cliente(archivio):
    from officina.programma import carta
    from officina.web.server import app

    def pulisci():
        tutta = carta.leggi()
        tutta.pop("aspetto", None)
        carta.scrivi(tutta)

    pulisci()
    yield TestClient(app, client=("127.0.0.1", 51000))
    pulisci()


def test_le_impostazioni_hanno_l_indice_e_tutti_i_gruppi(cliente):
    pagina = cliente.get("/impostazioni").text
    assert "imp-a" in pagina and 'id="indice"' in pagina and 'id="imp-cerca"' in pagina
    assert "impostazioni_versioni.js" in pagina
    for gruppo in ('id="aspetto"', 'id="c1"', 'id="c6"', 'id="tasti"', 'id="novita"', 'id="c7"'):
        assert gruppo in pagina, gruppo
    classi = set(" ".join(re.findall(r'class="([^"]*)"', pagina)).split())
    assert not classi & {"imp-sei", "imp-b", "imp-c"}
    assert "/prova/comincia" not in pagina
