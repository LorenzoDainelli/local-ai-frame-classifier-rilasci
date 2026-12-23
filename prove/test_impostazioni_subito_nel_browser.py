from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from prove.test_sagome_nel_browser import _apri

sync_api = pytest.importorskip("playwright.sync_api")

IN_VISTA = """() => [...document.querySelectorAll('.imp-a .due-colonne > div > section[id]')]
    .filter((s) => s.getClientRects().length).map((s) => s.id)"""
SEGNA_LE_ANIMAZIONI = """window.animate_qui = [];
document.addEventListener('animationstart', (e) => {
    if (e.target.matches('section[id]')) window.animate_qui.push(e.target.id);
}, true);"""


@pytest.fixture
def cliente(archivio, monkeypatch):
    from officina.archivio import accesso
    from officina.web.server import app

    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    return TestClient(app, client=("127.0.0.1", 51000))


@pytest.mark.parametrize("indirizzo, atteso", [
    ("", "aspetto"), ("#c3", "c3"), ("#c7", "c7"), ("#programma", "aspetto"), ("#boh", "aspetto")])
def test_il_riquadro_c_e_gia_prima_dello_script(cliente, indirizzo, atteso):
    with sync_api.sync_playwright() as p:
        browser, pagina, _ = _apri(p, cliente, 1440, 900)
        pagina.route(lambda u: "impostazioni_versioni.js" in u, lambda strada: strada.abort())
        pagina.goto("http://prova/impostazioni" + indirizzo)
        assert pagina.evaluate(IN_VISTA) == [atteso]
        assert pagina.locator(f"#{atteso} > h2 > .imp-ico svg").count() == 1
        browser.close()


def test_aprendo_non_si_muove_niente_e_scegliendo_un_gruppo_si(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, 1440, 900)
        pagina.add_init_script(SEGNA_LE_ANIMAZIONI)
        pagina.goto("http://prova/impostazioni")
        pagina.wait_for_selector(".imp-a.pronta")
        pagina.wait_for_timeout(300)
        assert pagina.evaluate(IN_VISTA) == ["aspetto"]
        assert pagina.evaluate("() => window.animate_qui") == []
        pagina.locator("#indice a[href='#c3']").click()
        pagina.wait_for_timeout(300)
        assert pagina.evaluate(IN_VISTA) == ["c3"]
        assert pagina.evaluate("() => window.animate_qui") == ["c3"]
        assert not errori, errori
        browser.close()


VOCE = "#indice a[href='#programma']"


def test_la_voce_il_programma_c_e_subito_dopo_il_primo_collegamento(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, _ = _apri(p, cliente, 1440, 900)
        pagina.goto("http://prova/impostazioni")
        pagina.wait_for_selector(".imp-a.pronta")
        assert not pagina.locator(VOCE).is_visible()
        pagina.evaluate("""() => {
            window.pywebview = { api: new Proxy({}, { get: () => async () => null }) };
            window.dispatchEvent(new Event("pywebviewready"));
        }""")
        sync_api.expect(pagina.locator(VOCE)).to_be_visible()

        pagina.route(lambda u: "/statici/js/programma.js" in u or "impostazioni_versioni.js" in u,
                     lambda strada: strada.abort())
        pagina.goto("http://prova/")
        pagina.goto("http://prova/impostazioni")
        assert pagina.locator(VOCE).is_visible()
        assert pagina.evaluate(IN_VISTA) == ["aspetto"]
        pagina.goto("http://prova/")
        pagina.goto("http://prova/impostazioni#programma")
        assert pagina.evaluate(IN_VISTA) == ["programma"]
        browser.close()
