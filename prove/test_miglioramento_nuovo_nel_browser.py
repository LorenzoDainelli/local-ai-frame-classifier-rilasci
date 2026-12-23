from __future__ import annotations

import pytest

from prove.test_miglioramento_leggero import grande
from prove.test_qualita import cliente

sync_api = pytest.importorskip("playwright.sync_api")

__all__ = ["cliente", "grande"]


def _apri(p, cliente):
    from prove.test_miglioramento_leggero import _apri_veloce

    browser, pagina, errori = _apri_veloce(p, cliente)
    pagina.goto("http://prova/miglioramento")
    pagina.wait_for_selector(".qa-scheda")
    return browser, pagina, errori


def test_dettagli_tecnici_diventa_copiati_e_poi_torna(grande):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, grande)
        pagina.evaluate("""() => {
            Object.defineProperty(navigator, "clipboard", {
                value: { writeText: async (testo) => { window.copiato = testo; } },
            });
        }""")
        tasto = pagina.locator("[data-mg-copia]")
        prima = tasto.bounding_box()["height"]
        tasto.click()
        sync_api.expect(tasto).to_have_class("tasto-linea mg-tecnici copiati")
        assert "dettagli tecnici" in pagina.evaluate("window.copiato")
        assert tasto.bounding_box()["height"] == prima
        pagina.wait_for_timeout(2000)
        assert "copiati" in tasto.get_attribute("class")
        sync_api.expect(tasto).to_have_class("tasto-linea mg-tecnici")
        assert pagina.locator("[data-mg-riserva]").is_hidden()
        assert not errori, errori
        browser.close()


def test_se_non_si_copia_il_testo_resta_a_portata(grande):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, grande)
        pagina.locator("[data-mg-copia]").click()
        sync_api.expect(pagina.locator("[data-mg-riserva]")).to_be_visible()
        assert "dettagli tecnici" in pagina.locator("[data-mg-resoconto]").inner_text()
        assert not errori, errori
        browser.close()


def test_le_schede_si_cambiano_e_restano_quelle_scelte(grande):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, grande)
        assert pagina.locator("[data-mg-scheda]").count() == 4
        assert pagina.locator("[data-mg-pannello]:visible").count() == 1
        pagina.locator('[data-mg-scheda="rive"]').click()
        assert pagina.locator("#mg-rive").is_visible()
        pagina.keyboard.press("ArrowRight")
        assert pagina.locator("#mg-rotte").is_visible()
        pagina.reload()
        sync_api.expect(pagina.locator("#mg-rotte")).to_be_visible()
        avvia = pagina.locator('form[action="/miglioramento/avvia"] button').bounding_box()
        assert avvia["height"] == pagina.locator("[data-mg-copia]").bounding_box()["height"]
        assert not errori, errori
        browser.close()


def test_senza_lavoro_non_ci_sono_schede_ne_collegamenti_tolti(cliente):
    testo = cliente.get("/miglioramento").text
    assert "data-mg-scheda" not in testo
    assert 'href="/stampa"' not in testo and "/banco-prove#gare" not in testo
    assert cliente.get("/stampa").status_code == 200
