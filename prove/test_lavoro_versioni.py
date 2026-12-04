from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def cliente(archivio_misurabile):
    from officina.programma import carta
    from officina.web.server import app

    def pulisci():
        tutta = carta.leggi()
        tutta.pop("aspetto", None)
        carta.scrivi(tutta)

    pulisci()
    yield TestClient(app, client=("127.0.0.1", 51000))
    pulisci()


def test_la_casa_del_lavoro_ha_le_cinque_tappe(cliente):
    import re

    pagina = cliente.get("/lavoro")
    assert pagina.status_code == 200
    tappe = re.findall(r'<h2><a href="([^"]+)">([^<]+)</a></h2>', pagina.text)
    assert tappe == [("/importazione", "Aggiungi scatti"),
                     ("/intelligenza", "Intelligenza artificiale"),
                     ("/sistemare", "Da sistemare"), ("/officina", "Etichetta"),
                     ("/miglioramento", "Miglioramento")]
    assert pagina.text.count('class="pc-tondo') == 5
    assert "pc-grande" in pagina.text


def test_l_etichetta_ha_tutti_i_pezzi(cliente):
    import re

    pagina = cliente.get("/officina").text
    assert 'class="corpo et-pagina"' in pagina
    for pezzo in ("tela", "mondo", "cerca", "risultati", "bordo", "scena", "pillole",
                  "striscia", "info", "persone-qui", "nota", "perche",
                  "b-cuore", "b-stella", "b-info", "b-intero", "conta", "salvato"):
        assert len(re.findall(rf'id="{pezzo}"', pagina)) == 1, pezzo
    assert '<aside class="nav-a"' not in pagina
    assert 'class="linguette-sezione"' not in cliente.get("/sistemare").text
