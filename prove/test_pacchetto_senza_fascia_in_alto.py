from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from officina.web import lavori
from officina.web import telefono as telefono_web
from prove.test_copia_incolla_nel_browser import _apri

sync_api = pytest.importorskip("playwright.sync_api")

PAGINE = ["/", "/fuori", "/lavoro", "/officina", "/persone", "/luoghi", "/impostazioni"]


@pytest.fixture
def pacchetto_in_corso(monkeypatch):
    monkeypatch.setattr(lavori.Lavoro, "sta_lavorando", property(lambda self: True))
    yield telefono_web.in_corso


def test_mentre_si_prepara_il_pacchetto_non_c_e_la_fascia_in_alto(archivio_pieno, pacchetto_in_corso):
    from officina.web.server import app

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    for dove in PAGINE:
        testo = cliente.get(dove).text
        assert "Sto preparando il pacchetto per" not in testo, dove
        assert "col-travaso" not in testo, dove
    assert not Path("officina/web/templates/_travaso.html").exists()


def test_la_pagina_non_e_mai_piu_alta_dello_schermo(archivio_pieno, pacchetto_in_corso):
    from officina.web.server import app

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        for dove in PAGINE:
            pagina.goto("http://prova" + dove)
            fuori = pagina.evaluate("() => document.scrollingElement.scrollHeight - innerHeight")
            assert fuori <= 0, (dove, fuori)
            pagina.evaluate("() => { const alto = document.createElement('div'); alto.style.height = '3000px'; document.body.append(alto); }")
            pagina.mouse.move(700, 450)
            pagina.mouse.wheel(0, 4000)
            pagina.wait_for_timeout(200)
            assert pagina.evaluate("() => window.scrollY") == 0, dove
        browser.close()
