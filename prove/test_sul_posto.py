from __future__ import annotations

import pytest

from prove.test_ritocca_nel_browser import _apri

sync_api = pytest.importorskip("playwright.sync_api")

MODULO = """() => {
    const modulo = document.createElement("form");
    modulo.method = "post";
    modulo.action = "/ambito/miglioramento";
    modulo.innerHTML = '<input type="hidden" name="dove" value="/miglioramento">'
        + '<input type="hidden" name="gruppo" value=""><button id="prova-avvia" type="submit">Avvia</button>';
    document.querySelector(".zona-principale").prepend(modulo);
}"""


@pytest.fixture
def cliente(archivio_pieno):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def test_un_pulsante_non_fa_sembrare_un_cambio_di_pagina(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.set_viewport_size({"width": 1280, "height": 320})
        pagina.goto("http://prova/miglioramento")
        pagina.wait_for_selector(".zona-principale")
        alto = pagina.evaluate("() => { const m = document.querySelector('.zona-principale');"
                               " m.scrollTop = m.scrollHeight; return m.scrollTop; }")
        assert alto > 0
        pagina.evaluate(MODULO)
        trattenute = []
        pagina.route("**/ambito/**", lambda rotta: trattenute.append(rotta))
        visto = pagina.evaluate("""() => new Promise((fatto) => {
            const tasto = document.getElementById('prova-avvia');
            tasto.click();
            setTimeout(() => {
                tasto.click();
                fatto({tasto: tasto.classList.contains('sta-partendo'), occupato: tasto.getAttribute('aria-busy'),
                       linea: !!document.querySelector('.sta-andando'),
                       ossatura: document.querySelectorAll('#contenuto [class*=ossatura]').length,
                       da: JSON.parse(sessionStorage.getItem('sul-posto')).da});
            }, 900);
        })""")
        assert visto == {"tasto": True, "occupato": "true", "linea": False, "ossatura": 0,
                         "da": "/miglioramento"}
        assert len(trattenute) == 1
        trattenute[0].fulfill(status=204)
        pagina.unroute("**/ambito/**")
        pagina.goto("http://prova/miglioramento")
        pagina.wait_for_selector(".zona-principale")
        assert pagina.evaluate("document.documentElement.dataset.sulPosto") == "1"
        pagina.wait_for_function("(alto) => Math.abs(document.querySelector('.zona-principale')"
                                 ".scrollTop - alto) <= 2", arg=alto, timeout=5000)
        pagina.reload()
        pagina.wait_for_selector(".zona-principale")
        assert pagina.evaluate("document.documentElement.dataset.sulPosto") == "1"
        pagina.goto("http://prova/")
        pagina.wait_for_selector("#contenuto")
        assert pagina.evaluate("document.documentElement.dataset.sulPosto") is None
        assert not errori, errori
        browser.close()


def test_un_modulo_gestito_dalla_pagina_resta_suo(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/miglioramento")
        pagina.wait_for_selector(".zona-principale")
        pagina.evaluate(MODULO)
        pagina.evaluate("""() => {
            const modulo = document.getElementById('prova-avvia').form;
            modulo.addEventListener('submit', (e) => e.preventDefault());
            document.getElementById('prova-avvia').click();
            document.getElementById('prova-avvia').click();
        }""")
        pagina.wait_for_timeout(100)
        assert pagina.evaluate("document.getElementById('prova-avvia').className") == ""
        assert pagina.evaluate("document.getElementById('prova-avvia').form.dataset.inviato") is None
        assert not errori, errori
        browser.close()
