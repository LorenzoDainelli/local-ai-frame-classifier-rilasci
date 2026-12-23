from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from prove.test_sagome_nel_browser import _apri

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _riga(pagina, comando):
    return pagina.locator(f'.tk-riga[data-comando="{comando}"]')


def _tasti(pagina, comando):
    return pagina.locator(f'.tk-riga[data-comando="{comando}"] .tk-tasto kbd').all_text_contents()


@pytest.mark.parametrize("larga,alta", [(1920, 1080), (1366, 768)])
def test_si_sceglie_un_tasto_premendolo_e_i_conflitti_si_chiedono(cliente, larga, alta):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto("http://prova/impostazioni#tasti")
        pagina.wait_for_selector('.tk-riga[data-comando="sagome.dopo"]')
        assert _tasti(pagina, "sagome.dopo") == ["→", "Mouse avanti"]
        assert _riga(pagina, "etichetta.numeri").get_by_text("non si cambia").count() == 1

        _riga(pagina, "sagome.dopo").get_by_role("button", name="Aggiungi tasto").click()
        pagina.keyboard.press("Shift")
        pagina.keyboard.press("d")
        pagina.wait_for_function("() => document.querySelector('[data-tasti-detto]').textContent === 'Salvato.'")
        assert _tasti(pagina, "sagome.dopo") == ["→", "Mouse avanti", "D"]

        _riga(pagina, "sagome.dopo").get_by_role("button", name="Aggiungi tasto").click()
        pagina.keyboard.press("ArrowLeft")
        domanda = _riga(pagina, "sagome.dopo").locator(".tk-domanda")
        assert "Fotogramma prima" in domanda.text_content()
        domanda.get_by_role("button", name="Usalo qui e toglilo da là").click()
        pagina.wait_for_function("() => document.querySelector('[data-tasti-detto]').textContent === 'Salvato.'")
        assert _tasti(pagina, "sagome.prima") == ["Mouse indietro"]
        assert "←" in _tasti(pagina, "sagome.dopo")

        _riga(pagina, "sagome.prima").get_by_role("button", name="Aggiungi tasto").click()
        pagina.evaluate("""() => {
            for (const tipo of ["mousedown", "mouseup"]) {
                document.body.dispatchEvent(new MouseEvent(tipo, { button: 3, bubbles: true, cancelable: true }));
            }
        }""")
        pagina.wait_for_function("() => document.querySelector('[data-tasti-detto]').textContent.includes('c\\'è già')")

        _riga(pagina, "etichetta.cuore").get_by_role("button", name="Aggiungi tasto").click()
        pagina.keyboard.press("Escape")
        assert _riga(pagina, "etichetta.cuore").get_by_role("button", name="Aggiungi tasto").count() == 1
        assert _tasti(pagina, "etichetta.cuore") == ["C"]

        pagina.reload()
        pagina.wait_for_selector('.tk-riga[data-comando="sagome.dopo"]')
        assert _tasti(pagina, "sagome.prima") == ["Mouse indietro"]
        _riga(pagina, "sagome.prima").get_by_role("button", name="Di partenza").click()
        domanda = _riga(pagina, "sagome.prima").locator(".tk-domanda")
        assert "Fotogramma dopo" in domanda.text_content()
        domanda.get_by_role("button", name="Usalo qui e toglilo da là").click()
        pagina.wait_for_function("() => document.querySelector('[data-tasti-detto]').textContent === 'Salvato.'")
        assert _tasti(pagina, "sagome.prima") == ["←", "Mouse indietro"]
        assert "←" not in _tasti(pagina, "sagome.dopo")

        pagina.get_by_role("button", name="Rimetti tutti i tasti di partenza").click()
        pagina.wait_for_function("() => document.querySelector('[data-tasti-detto]').textContent.startsWith('Tutti')")
        assert _tasti(pagina, "sagome.dopo") == ["→", "Mouse avanti"]
        assert pagina.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errori, errori
        browser.close()


def test_un_tasto_cambiato_funziona_nella_pagina_e_cambia_la_scritta(cliente, archivio_pieno):
    from officina import tasti

    archivio_pieno.imposta("tasti_fisso", tasti.scrivi_cambiati({"ovunque.albero_cose": ["Z"]}))
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, 1920, 1080)
        pagina.goto("http://prova/")
        pagina.wait_for_load_state("networkidle")
        segno = pagina.locator('[data-tasto-di="ovunque.albero_cose"]').first
        assert segno.text_content() == "Z"
        assert pagina.locator("nav a.voce kbd").count() == 0
        scorre = """() => [...document.querySelectorAll('html, body, main, .pagina, .zona-principale > *, .nav-a')]
            .filter((x) => /auto|scroll/.test(getComputedStyle(x).overflowY))
            .map((x) => getComputedStyle(x).scrollbarWidth)"""
        for dove in ("/luoghi", "/impostazioni", "/miglioramento", "/"):
            pagina.goto(f"http://prova{dove}")
            pagina.wait_for_load_state("networkidle")
            barre = pagina.evaluate(scorre)
            assert barre and set(barre) == {"none"}, (dove, barre)
        pagina.keyboard.press("a")
        pagina.wait_for_timeout(300)
        assert not pagina.evaluate("document.body.classList.contains('con-albero-sopra')")
        pagina.keyboard.press("z")
        pagina.wait_for_function("() => document.body.classList.contains('con-albero-sopra')")
        assert not errori, errori
        browser.close()


LATERALE = """quale => {
    for (const tipo of ["mousedown", "mouseup"]) {
        document.body.dispatchEvent(new MouseEvent(tipo, { button: quale, bubbles: true, cancelable: true }));
    }
}"""
ASCOLTA = """() => {
    window.__sentiti = [];
    for (const tipo of ["keydown", "keyup"]) {
        window.addEventListener(tipo, (e) => window.__sentiti.push(`${tipo} ${e.key}`), true);
    }
}"""


def _scatti(archivio):
    from officina.archivio.database import tutti

    with archivio.lettura() as connessione:
        return [r["id"] for r in tutti(connessione, "SELECT id FROM scatti ORDER BY id")]


@pytest.mark.parametrize("dove", ["/", "/officina", "/scatto/{scatto}"])
def test_i_tasti_laterali_fanno_da_frecce_dove_non_servono_ad_altro(cliente, archivio_pieno, dove):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, 1920, 1080)
        pagina.goto("http://prova" + dove.format(scatto=_scatti(archivio_pieno)[0]))
        pagina.wait_for_load_state("networkidle")
        pagina.evaluate(ASCOLTA)
        pagina.evaluate("window.addEventListener('keydown', (e) => e.stopImmediatePropagation(), true)")
        pagina.evaluate(LATERALE, 4)
        pagina.evaluate(LATERALE, 3)
        assert pagina.evaluate("window.__sentiti") == [
            "keydown Mouse5", "keydown ArrowRight", "keyup ArrowRight",
            "keydown Mouse4", "keydown ArrowLeft", "keyup ArrowLeft"]
        assert not errori, errori
        browser.close()


def test_il_tasto_laterale_passa_allo_scatto_dopo_e_torna(cliente, archivio_pieno):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, 1920, 1080)
        for scatto in _scatti(archivio_pieno):
            pagina.goto(f"http://prova/scatto/{scatto}")
            pagina.wait_for_load_state("networkidle")
            pagina.evaluate(LATERALE, 4)
            pagina.wait_for_timeout(500)
            if not pagina.url.split("?")[0].endswith(f"/scatto/{scatto}"):
                break
        else:
            pytest.fail("nessuno scatto ha un vicino")
        pagina.wait_for_load_state("networkidle")
        pagina.evaluate(LATERALE, 3)
        pagina.wait_for_url(f"**/scatto/{scatto}**")
        assert not errori, errori
        browser.close()


def test_un_tasto_laterale_scelto_per_altro_non_fa_anche_la_freccia(cliente, archivio_pieno):
    from officina import tasti

    archivio_pieno.imposta("tasti_fisso", tasti.scrivi_cambiati({"etichetta.cuore": ["Mouse5"]}))
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, 1920, 1080)
        pagina.goto("http://prova/officina")
        pagina.wait_for_load_state("networkidle")
        pagina.evaluate(ASCOLTA)
        pagina.evaluate(LATERALE, 4)
        assert pagina.evaluate("window.__sentiti") == ["keydown Mouse5", "keyup Mouse5"]
        assert not errori, errori
        browser.close()
