from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sync_api = pytest.importorskip("playwright.sync_api")


def prepara(archivio) -> dict:
    from officina.modello import posti
    from prove.test_luoghi_ad_albero import _casa

    c = archivio.connessione
    p = _casa(c)
    scatti = [r[0] for r in c.execute("SELECT id FROM scatti ORDER BY id").fetchall()]
    giorni = ["2019-06-02", "2021-08-14", "2023-12-24", "2024-04-01"]
    for numero, scatto in enumerate(scatti):
        c.execute("UPDATE scatti SET giorno = ? WHERE id = ?", (giorni[numero % len(giorni)], scatto))
    for scatto in scatti[:2]:
        posti.metti(c, scatto, p["cucina"])
    if len(scatti) > 2:
        posti.metti(c, scatti[2], p["piazza"])
    posti.metti_coordinate(c, p["casa"], 43.77, 11.25)
    c.commit()
    return p


def apri(archivio, larghezza, altezza):
    from officina.web.server import app

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    gestore = sync_api.sync_playwright().start()
    pronto = Path("/opt/pw-browsers/chromium")
    try:
        browser = gestore.chromium.launch(executable_path=str(pronto) if pronto.exists() else None)
    except sync_api.Error as guasto:
        gestore.stop()
        pytest.skip(f"niente browser: {guasto}")
    pagina = browser.new_page(viewport={"width": larghezza, "height": altezza})
    errori: list[str] = []
    pagina.on("pageerror", lambda errore: errori.append(str(errore)))
    pagina.on("console", lambda messaggio: errori.append(messaggio.text) if messaggio.type == "error" else None)

    def passa(rotta):
        richiesta = rotta.request
        risposta = cliente.request(richiesta.method, richiesta.url.replace("http://prova", ""),
                                   content=richiesta.post_data_buffer,
                                   headers={k: v.replace("http://prova", "http://testserver")
                                            for k, v in richiesta.headers.items() if k != "host"})
        rotta.fulfill(status=risposta.status_code, body=risposta.content,
                      headers={k: v for k, v in risposta.headers.items()
                               if k.lower() not in ("content-length", "content-encoding")})

    pagina.route("http://prova/**", passa)
    return gestore, browser, pagina, errori


def apri_la_voce(pagina, quale):
    fuori = "#lu-altro" if quale.startswith("#lu-") else "#lg-altro"
    for dettaglio in (fuori, quale):
        if not pagina.locator(dettaglio).evaluate("d => d.open"):
            pagina.locator(f"{dettaglio} > summary").click()


@pytest.mark.parametrize("misura", [(1920, 1080), (1440, 900)])
def test_la_pagina_dei_luoghi_funziona_nel_browser(archivio_pieno, misura):
    p = prepara(archivio_pieno)
    gestore, browser, pagina, errori = apri(archivio_pieno, *misura)
    try:
        pagina.goto("http://prova/luoghi")
        pagina.wait_for_selector(f'.lu-tessera[data-id="{p["paese"]}"]')
        assert pagina.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert pagina.locator(f'.lu-tessera[data-id="{p["cucina"]}"]').count() == 0, "in cima solo i primi"
        assert pagina.locator("#lu-altro").evaluate("d => !d.open")
        assert "Paese finto" in pagina.locator(".lu-tessera").first.inner_text()

        pagina.fill("#lu-cerca", "cuc")
        pagina.wait_for_selector(f'.lu-tessera[data-id="{p["cucina"]}"]')
        assert pagina.locator(".lu-tessera").count() == 1
        assert "Piano terra" in pagina.locator(".lu-tessera").inner_text()
        pagina.fill("#lu-cerca", "ca")
        sync_api.expect(pagina.locator(".lu-tessera")).to_have_count(6)
        assert pagina.locator(".lu-tessera > b").all_inner_texts() == [
            "Camera", "Casa finta", "Bagno", "Cucina", "Piano terra", "Primo piano"]
        pagina.fill("#lu-cerca", "")

        pagina.goto("about:blank")
        pagina.goto(f"http://prova/luoghi#luogo-{p['casa']}")
        pagina.wait_for_url(f"**/luoghi/{p['casa']}")
        assert pagina.locator("#lg-nome").inner_text() == "Casa finta"
        assert "luogo=" in pagina.locator("#lg-galleria").get_attribute("href")
        assert "Paese finto" in pagina.locator(".lg-catena").inner_text()
        assert pagina.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

        apri_la_voce(pagina, "#lg-cambia")
        pagina.locator('[data-azione="dentro"]').click()
        pagina.fill("#lu-pannello-campo", "Soffitta finta")
        with pagina.expect_navigation():
            pagina.locator("#lu-pannello-si").click()
        pagina.wait_for_function("() => document.querySelector('#lg-nome').textContent === 'Soffitta finta'")
        assert "Aggiunto" in pagina.locator("#lu-esito").inner_text()
        assert "Casa finta" in pagina.locator(".lg-catena").inner_text()

        pagina.goto(f"http://prova/luoghi/{p['bagno']}")
        apri_la_voce(pagina, "#lg-cambia")
        pagina.locator('[data-azione="unisci"]').click()
        pagina.fill("#lu-pannello-campo", "Paese finto › Casa finta › Piano terra › Cucina")
        pagina.locator("#lu-pannello-si").click()
        pagina.wait_for_function("() => document.querySelector('#lu-pannello-si').textContent === 'Sì, unisci'")
        with pagina.expect_navigation():
            pagina.locator("#lu-pannello-si").click()
        pagina.wait_for_function("() => document.querySelector('#lg-nome').textContent === 'Cucina'")
        assert pagina.locator("#lu-esito [data-annulla]").count() == 1

        pagina.goto("http://prova/luoghi")
        apri_la_voce(pagina, "#lu-albero")
        pagina.wait_for_selector("#pl-albero-mondo .nodo[data-nodo]")
        apri_la_voce(pagina, "#lu-dove")
        sync_api.expect(pagina.locator("#lu-dove-stato")).to_contain_text("Tocca una foto fatta lì")
        assert pagina.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errori, errori
    finally:
        browser.close()
        gestore.stop()


def test_il_luogo_si_sceglie_e_si_legge_per_intero(archivio_pieno):
    from officina.modello import posti

    p = prepara(archivio_pieno)
    c = archivio_pieno.connessione
    padre = p["casa"]
    for nome in ("Appartamento dei nonni al secondo piano", "Camera da letto matrimoniale",
                 "Angolo della finestra sul cortile"):
        padre = posti.crea(c, nome, padre)
    c.commit()
    intero = ("Paese finto › Casa finta › Appartamento dei nonni al secondo piano › "
              "Camera da letto matrimoniale › Angolo della finestra sul cortile")
    gestore, browser, pagina, errori = apri(archivio_pieno, 1440, 900)
    try:
        pagina.goto("http://prova/luoghi")
        pagina.locator(".lu-testa [data-nuovo-luogo]").click()
        modulo = pagina.locator("#lu-nuovo")
        modulo.locator("input[name=nome]").fill("Mensola")
        campo = modulo.locator("input[name=dentro]")
        campo.click()
        assert pagina.locator(".lu-scelta [role=option]").count() == 11
        campo.fill("cucina")
        campo.press("ArrowDown")
        campo.press("Enter")
        assert campo.input_value().endswith("Piano terra › Cucina")
        campo.fill("angolo cortile")
        voce = pagina.locator(".lu-scelta [role=option]")
        assert voce.count() == 1
        assert voce.evaluate("v => [...v.children].every(f => f.scrollWidth <= f.clientWidth)")
        dentro = pagina.locator(".lu-scelta").bounding_box()
        assert dentro["x"] >= 0 and dentro["x"] + dentro["width"] <= 1440
        assert dentro["y"] >= 0 and dentro["y"] + dentro["height"] <= 900
        voce.click()
        assert campo.input_value() == intero
        scelto = modulo.locator(".lu-scelto")
        assert intero in scelto.inner_text()
        assert scelto.evaluate("s => s.scrollWidth <= s.clientWidth")
        assert not pagina.locator(".lu-scelta").is_visible()
        modulo.locator("button[type=submit]").click()
        sync_api.expect(pagina.locator("#lu-esito")).to_contain_text("Aggiunto «Mensola» dentro «Angolo della finestra")
        assert modulo.is_hidden()

        pagina.goto(f"http://prova/luoghi/{p['bagno']}")
        apri_la_voce(pagina, "#lg-cambia")
        pagina.locator('[data-azione="sposta"]').click()
        pagina.fill("#lu-pannello-campo", "piazz")
        pagina.locator(".lu-scelta [role=option]").click()
        assert pagina.input_value("#lu-pannello-campo") == "Paese finto › Piazza"
        pagina.fill("#lu-pannello-campo", "piaz")
        pagina.keyboard.press("Escape")
        assert pagina.locator("#lg-finestra").is_visible()
        assert not pagina.locator(".lu-scelta").is_visible()
        assert not errori, errori
    finally:
        browser.close()
        gestore.stop()
