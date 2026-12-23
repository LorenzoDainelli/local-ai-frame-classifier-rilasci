from __future__ import annotations

import pytest

from officina.archivio.database import tutti, uno
from officina.modello import persone
from prove.test_luoghi_nel_browser import apri
from prove.test_persona_scatti_nel_browser import _foto
from prove.test_scegli_il_volto import _volto

sync_api = pytest.importorskip("playwright.sync_api")


def test_la_lente_mostra_la_faccia_e_il_tasto_la_toglie(archivio_pieno):
    c = archivio_pieno.connessione
    file = uno(c, "SELECT id, scatto_id FROM file_media WHERE scatto_id IS NOT NULL "
               "AND genere != 'video' ORDER BY id LIMIT 1")
    gruppo, altro = persone.crea(c), persone.crea(c)
    volti = [_volto(c, file["scatto_id"], chi) for chi in (gruppo, gruppo, altro)]
    for volto, dove in zip(volti, ("[0.1,0.1,0.2,0.2]", "[0.5,0.4,0.2,0.3]", "[0.3,0.3,0.1,0.1]"),
                           strict=True):
        c.execute("UPDATE volti SET file_id = ?, riquadro = ? WHERE id = ?",
                  (file["id"], dove, volto))
    c.execute("INSERT INTO forse_stessa_persona (una_id, altra_id, somiglianza, nata_il) "
              "VALUES (?, ?, 0.5, '2026-01-01')",
              (gruppo, altro))
    c.commit()
    gestore, browser, pagina, errori = apri(archivio_pieno, 1440, 900)
    try:
        for indirizzo in ("/persone/cassetto", "/persone/mazzo", f"/persone/{gruppo}"):
            pagina.goto(f"http://prova{indirizzo}")
            pagina.click(f'[data-volto-intero="{volti[1]}"]')
            pagina.wait_for_selector("#volto-intero .vo-riquadro", state="visible")
            nome = indirizzo.strip("/").replace("/", "-")
            pagina.wait_for_timeout(700)
            _foto(pagina, f"{nome}-lente.png")
            foto = pagina.locator("#volto-intero img").bounding_box()
            segno = pagina.locator("#volto-intero .vo-riquadro").bounding_box()
            assert (segno["x"] - foto["x"]) / foto["width"] == pytest.approx(0.5, abs=0.01)
            assert (segno["y"] - foto["y"]) / foto["height"] == pytest.approx(0.4, abs=0.01)
            assert segno["width"] / foto["width"] == pytest.approx(0.2, abs=0.01)
            assert segno["height"] / foto["height"] == pytest.approx(0.3, abs=0.01)
            pagina.keyboard.press("Escape")
            pagina.wait_for_selector("#volto-intero", state="hidden")
            assert pagina.locator("[data-volto]:checked").count() == 0
            _foto(pagina, f"{nome}.png")
        tasto = pagina.locator("#non-e-un-volto")
        assert tasto.is_disabled()
        pagina.locator(".mz-f").nth(1).click()
        assert tasto.inner_text().split() == ["Non", "è", "un", "volto", "·", "1"]
        tasto.click()
        sync_api.expect(pagina.locator("[data-volto]")).to_have_count(1)
        pagina.locator(".mz-f").click()
        tasto.click()
        pagina.wait_for_url("**/persone")
        pagina.locator(".vo-tolti summary").click()
        pagina.wait_for_timeout(500)
        _foto(pagina, "tolti.png")
        pagina.locator("[data-rimetti-volto]").first.click()
        sync_api.expect(pagina.locator("[data-rimetti-volto]")).to_have_count(1)
        assert len(tutti(c, "SELECT id FROM volti")) == 2
        assert errori == []
    finally:
        browser.close()
        gestore.stop()


def test_una_faccia_spuntata_prima_che_la_pagina_sia_pronta_conta(archivio_pieno):
    c = archivio_pieno.connessione
    file = uno(c, "SELECT id, scatto_id FROM file_media WHERE scatto_id IS NOT NULL "
               "AND genere != 'video' ORDER BY id LIMIT 1")
    chi = persone.crea(c)
    c.execute("UPDATE volti SET file_id = ?, riquadro = '[0.1,0.1,0.2,0.2]' WHERE id = ?",
              (file["id"], _volto(c, file["scatto_id"], chi)))
    c.commit()
    gestore, browser, pagina, errori = apri(archivio_pieno, 1440, 900)
    try:
        ferme = []
        pagina.route("**/statici/js/volti.js*", lambda strada: ferme.append(strada))
        pagina.goto(f"http://prova/persone/{chi}", wait_until="commit")
        pagina.locator(".mz-f").first.click()
        assert pagina.locator("#non-e-un-volto").is_disabled()
        while not ferme:
            pagina.wait_for_timeout(50)
        ferme[0].fallback()
        sync_api.expect(pagina.locator("#non-e-un-volto")).to_be_enabled()
        assert errori == []
    finally:
        browser.close()
        gestore.stop()
