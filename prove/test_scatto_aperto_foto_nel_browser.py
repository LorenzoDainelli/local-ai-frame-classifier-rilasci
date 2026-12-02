from __future__ import annotations

import pytest

from officina.modello import etichette, file_media, nodi
from prove.test_ritocca_nel_browser import _apri
from prove.test_ritocco_lavoro import _file_di
from prove.test_ritocco_strumento import (  # noqa: F401
    _con_una_live, _scatto_di, cartella, cliente, importato, turno_pulito)

sync_api = pytest.importorskip("playwright.sync_api")


def test_spazio_su_una_live_parte_in_giro_e_poi_si_ferma(
        cliente, importato, cartella):
    foto_id, video_id = _con_una_live(importato, cartella)
    scatto = _scatto_di(importato, foto_id)
    with importato.scrittura() as connessione:
        file_media.collega_a_scatto(connessione, video_id, scatto, "movimento")
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.route("http://prova/live/**", lambda rotta: None)
        pagina.goto(f"http://prova/scatto/{scatto}")
        live = pagina.locator("#accendi-la-live")
        cuore = pagina.locator("[data-cuore]")
        assert live.bounding_box()["x"] < cuore.bounding_box()["x"]
        pagina.locator("body").click(position={"x": 5, "y": 5})
        pagina.keyboard.press(" ")
        pagina.wait_for_selector('#accendi-la-live[aria-pressed="true"]')
        pagina.wait_for_selector(".lastra video.live-al-passaggio", state="attached")
        assert pagina.evaluate("() => document.querySelector('.lastra video.live-al-passaggio').loop")
        pagina.keyboard.press(" ")
        pagina.wait_for_selector('#accendi-la-live[aria-pressed="false"]')
        pagina.wait_for_selector(".lastra video.live-al-passaggio", state="detached")
        assert pagina.locator("#lastra-principale").is_visible()
        assert not errori, errori
        browser.close()


def test_il_cuore_si_accende_e_si_spegne(cliente, importato):
    scatto = _scatto_di(importato, _file_di(importato, "piccola.jpg"))
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto(f"http://prova/scatto/{scatto}")
        cuore = pagina.locator("[data-cuore]")
        assert cuore.get_attribute("aria-pressed") == "false"
        cuore.click()
        pagina.wait_for_selector('[data-cuore][aria-pressed="true"]:not([disabled])')
        assert 'aria-pressed="true"' in cliente.get(f"/scatto/{scatto}").text.split("data-cuore")[1][:120]
        cuore.click()
        pagina.wait_for_selector('[data-cuore][aria-pressed="false"]:not([disabled])')
        assert 'aria-pressed="false"' in cliente.get(f"/scatto/{scatto}").text.split("data-cuore")[1][:120]
        assert not errori, errori
        browser.close()


def test_il_menu_altro_si_apre_e_si_chiude(cliente, importato):
    scatto = _scatto_di(importato, _file_di(importato, "piccola.jpg"))
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto(f"http://prova/scatto/{scatto}")
        tasto = pagina.locator("[data-apri-altro]")
        menu = pagina.locator("[data-menu-altro]")
        assert menu.is_hidden()
        tasto.click()
        assert menu.is_visible() and tasto.get_attribute("aria-expanded") == "true"
        pagina.keyboard.press("Escape")
        assert menu.is_hidden()
        assert pagina.url.endswith(f"/scatto/{scatto}")
        tasto.click()
        pagina.locator("body").click(position={"x": 5, "y": 5})
        assert menu.is_hidden()
        assert not errori, errori
        browser.close()


def test_i_nodi_si_vedono_divisi_e_modifica_apre_etichettatura(cliente, importato):
    scatto = _scatto_di(importato, _file_di(importato, "piccola.jpg"))
    with importato.scrittura() as connessione:
        mare = nodi.crea(connessione, "Mare finto")
        etichette.metti(connessione, scatto, nodi.crea(connessione, "Spiaggia finta", mare))
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.add_init_script("() => { try { localStorage.removeItem('ft.nodi'); } catch (e) {} }")
        pagina.goto(f"http://prova/scatto/{scatto}")
        pagina.wait_for_selector("[data-apri-nodi][data-pronto]")
        pagina.locator("[data-apri-nodi]").click()
        pagina.wait_for_selector(".fn-parte")
        nomi = pagina.locator(".fn-parte-nome").all_inner_texts()
        assert [n.split("\n")[0].strip().lower() for n in nomi] == ["tipologia", "persone", "luogo"]
        assert "Spiaggia finta" in pagina.locator(".fn-parte").first.inner_text()
        assert pagina.evaluate(
            "() => [...document.querySelectorAll('link[rel=prefetch]')].some(l => l.href.includes('da=scatto'))")
        pagina.locator("[data-modifica-nodi]").click()
        pagina.wait_for_url(f"**/officina?scatto={scatto}&da=scatto")
        indietro = pagina.locator("#et-indietro")
        assert indietro.get_attribute("href") == f"/scatto/{scatto}"
        assert indietro.get_attribute("aria-label") == "Indietro allo scatto"
        assert not errori, errori
        browser.close()


def test_etichettatura_senza_da_torna_a_lavoro(cliente, importato):
    scatto = _scatto_di(importato, _file_di(importato, "piccola.jpg"))
    testo = cliente.get(f"/officina?scatto={scatto}").text
    assert 'id="et-indietro" href="/lavoro"' in testo


def test_le_frecce_ai_lati_e_la_tastiera_portano_allo_scatto_vicino(cliente, importato, cartella):
    foto_id, video_id = _con_una_live(importato, cartella)
    primo, secondo = _scatto_di(importato, foto_id), _scatto_di(importato, video_id)
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto(f"http://prova/scatto/{primo}")
        frecce = pagina.locator(".ft-freccia")
        assert frecce.count() == 1
        altro = frecce.first.get_attribute("href").split("?")[0]
        assert altro == f"/scatto/{secondo}"
        verso = "ArrowRight" if "ft-freccia-dopo" in frecce.first.get_attribute("class") else "ArrowLeft"
        pagina.locator("body").click(position={"x": 5, "y": 5})
        pagina.keyboard.press(verso)
        pagina.wait_for_url(f"**/scatto/{secondo}**")
        assert not errori, errori
        browser.close()


def test_le_pagine_pronte_si_buttano_dopo_un_cambio_ma_non_dopo_sei_qui(cliente, importato):
    scatto = _scatto_di(importato, _file_di(importato, "piccola.jpg"))
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto(f"http://prova/scatto/{scatto}")
        pagina.wait_for_function("() => window.fetch.name === ''")
        regole = pagina.evaluate("() => JSON.parse(document.querySelector('script[type=speculationrules]').textContent)")
        assert "prerender" in regole and "prefetch" not in regole
        pagina.evaluate("() => { window.__vecchia = document.querySelector('script[type=speculationrules]'); }")
        pagina.evaluate("() => fetch('/api/sei-qui', {method: 'POST'}).catch(() => null)")
        assert pagina.evaluate("() => window.__vecchia.isConnected")
        pagina.evaluate("() => fetch('/api/conteggi').catch(() => null)")
        assert pagina.evaluate("() => window.__vecchia.isConnected")
        pagina.evaluate("() => fetch('/api/nessuna-strada', {method: 'POST'}).catch(() => null)")
        assert not pagina.evaluate("() => window.__vecchia.isConnected")
        assert pagina.evaluate("() => document.querySelectorAll('script[type=speculationrules]').length") == 1
        assert not errori, errori
        browser.close()
