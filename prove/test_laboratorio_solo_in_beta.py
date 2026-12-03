from __future__ import annotations

import pytest

from officina.programma import aggiornamenti


@pytest.fixture
def cliente(archivio_pieno):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


@pytest.mark.parametrize("canale, si_vede", [(aggiornamenti.BETA, True),
                                              (aggiornamenti.SVILUPPO, True),
                                              (aggiornamenti.FINALE, False)])
def test_il_banco_prove_si_vede_solo_fuori_dalla_versione_finale(cliente, monkeypatch,
                                                                  canale, si_vede):
    monkeypatch.setattr(aggiornamenti, "canale_attuale", lambda: canale)
    for indirizzo in ("/impostazioni", "/miglioramento"):
        pagina = cliente.get(indirizzo)
        assert pagina.status_code == 200
        assert ("/banco-prove" in pagina.text) is si_vede, indirizzo
