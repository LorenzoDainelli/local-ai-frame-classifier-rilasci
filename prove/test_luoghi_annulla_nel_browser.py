from __future__ import annotations

import pytest

from prove.test_luoghi_nel_browser import apri, apri_la_voce, prepara

sync_api = pytest.importorskip("playwright.sync_api")


def _dove(archivio, scatto):
    return sorted(r[0] for r in archivio.connessione.execute(
        "SELECT n.posto_id FROM posti_negli_scatti n JOIN posti p ON p.id = n.posto_id "
        "WHERE n.scatto_id = ? AND p.stato = 'attivo'", (scatto,)))


def _unisci_bagno_in_cucina(pagina, p):
    pagina.goto(f"http://prova/luoghi/{p['bagno']}")
    pagina.wait_for_function("() => document.querySelector('#lg-nome').textContent === 'Bagno'")
    apri_la_voce(pagina, "#lg-cambia")
    pagina.locator('[data-azione="unisci"]').click()
    pagina.fill("#lu-pannello-campo", "Paese finto › Casa finta › Piano terra › Cucina")
    pagina.locator("#lu-pannello-si").click()
    pagina.wait_for_function("() => document.querySelector('#lu-pannello-si').textContent === 'Sì, unisci'")
    assert "annullare" in pagina.locator("#lu-pannello-testo").inner_text()
    with pagina.expect_navigation():
        pagina.locator("#lu-pannello-si").click()
    pagina.wait_for_function("() => document.querySelector('#lg-nome').textContent === 'Cucina'")


@pytest.mark.parametrize("misura", [(1920, 1080), (1440, 900)])
def test_unione_annullata_subito_e_dalla_pagina(archivio_pieno, misura):
    p = prepara(archivio_pieno)
    archivio_pieno.connessione.execute(
        "INSERT OR IGNORE INTO posti_negli_scatti (scatto_id, posto_id, messo_il) "
        "SELECT id, ?, '2024-01-01T00:00:00Z' FROM scatti ORDER BY id DESC LIMIT 1", (p["bagno"],))
    archivio_pieno.connessione.commit()
    gestore, browser, pagina, errori = apri(archivio_pieno, *misura)
    try:
        _unisci_bagno_in_cucina(pagina, p)
        annulla = pagina.locator("#lu-esito [data-annulla]")
        annulla.wait_for()
        assert pagina.locator("#lg-unioni .lg-unione").count() == 1
        apri_la_voce(pagina, "#lg-unioni")
        sync_api.expect(pagina.locator("#lg-unioni")).to_contain_text("Bagno")
        with pagina.expect_navigation():
            annulla.click()
        pagina.wait_for_function("() => document.querySelector('#lg-nome').textContent === 'Bagno'")
        pagina.wait_for_function("() => document.querySelector('#lu-esito').textContent.includes('tornat')")

        _unisci_bagno_in_cucina(pagina, p)
        apri_la_voce(pagina, "#lg-unioni")
        tasto = pagina.locator("#lg-unioni [data-annulla-unione]")
        tasto.click()
        assert tasto.inner_text() == "Sì, annulla l'unione"
        with pagina.expect_navigation():
            tasto.click()
        pagina.wait_for_function("() => document.querySelector('#lg-nome').textContent === 'Bagno'")
        assert pagina.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errori, errori
    finally:
        browser.close()
        gestore.stop()


@pytest.mark.parametrize("misura", [(1920, 1080), (1440, 900)])
def test_togliere_le_foto_da_un_luogo_e_annullare(archivio_pieno, misura):
    p = prepara(archivio_pieno)
    gestore, browser, pagina, errori = apri(archivio_pieno, *misura)
    try:
        pagina.goto("http://prova/luoghi")
        assert "3 foto" in pagina.locator(f'.lu-tessera[data-id="{p["paese"]}"]').inner_text()
        pagina.locator(f'.lu-tessera[data-id="{p["paese"]}"]').click()
        pagina.wait_for_url(f"**/luoghi/{p['paese']}")
        assert pagina.locator("#lg-nome").inner_text() == "Paese finto"
        assert pagina.locator("#lg-altro").evaluate("d => !d.open")
        foto = pagina.locator(".lg-foto")
        sync_api.expect(foto).to_have_count(3)
        assert pagina.locator("#lg-scelte").is_hidden()
        casa = pagina.locator(f'#lg-figli [data-id="{p["casa"]}"]')
        assert "2 foto" in casa.inner_text()
        nella_casa = [r[0] for r in archivio_pieno.connessione.execute(
            "SELECT scatto_id FROM posti_negli_scatti WHERE posto_id = ?", (p["cucina"],))]
        for numero in nella_casa:
            pagina.locator(f'.lg-foto[data-scatto="{numero}"] .lg-tocca').click()
        togli = pagina.locator("#lg-togli")
        assert togli.inner_text() == "Togli da qui (2)"
        pagina.keyboard.press("Escape")
        assert pagina.locator("#lg-scelte").is_hidden() and pagina.locator("#lg-nome").count() == 1
        for numero in nella_casa:
            pagina.locator(f'.lg-foto[data-scatto="{numero}"] .lg-tocca').click()
        togli.click()
        sync_api.expect(foto).to_have_count(1)
        esito = pagina.locator("#lu-esito")
        sync_api.expect(esito).to_contain_text("2 foto tolte da «Paese finto»")
        assert pagina.locator("#lg-quante").inner_text() == "1 foto"
        assert "0 foto" in casa.inner_text()
        assert all(_dove(archivio_pieno, n) == [] for n in nella_casa)
        esito.locator("[data-annulla]").click()
        sync_api.expect(foto).to_have_count(3)
        sync_api.expect(esito).to_contain_text("tornati com'erano")
        assert "2 foto" in casa.inner_text()
        assert all(_dove(archivio_pieno, n) == [p["cucina"]] for n in nella_casa)
        apri_la_voce(pagina, "#lg-riassunto")
        sync_api.expect(pagina.locator("#lg-riassunto-dentro")).to_contain_text("La prima volta")
        assert pagina.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        prima = foto.first
        prima.hover()
        with pagina.expect_navigation():
            prima.locator(".lg-apri").click()
        assert "/scatto/" in pagina.url and f"luogo={p['paese']}" in pagina.url
        assert not errori, errori
    finally:
        browser.close()
        gestore.stop()


def test_un_luogo_con_tante_foto_le_mostra_un_po_alla_volta(archivio_pieno, monkeypatch):
    from officina.web.strade import luoghi

    monkeypatch.setattr(luoghi, "FOTO_PER_VOLTA", 5)
    p = prepara(archivio_pieno)
    c = archivio_pieno.connessione
    c.execute("INSERT OR IGNORE INTO posti_negli_scatti (scatto_id, posto_id, messo_il) "
              "SELECT id, ?, 'x' FROM scatti WHERE fuori_archivio = 0", (p["piazza"],))
    c.commit()
    quante = c.execute("SELECT count(*) FROM scatti WHERE fuori_archivio = 0").fetchone()[0]
    gestore, browser, pagina, errori = apri(archivio_pieno, 1440, 900)
    try:
        pagina.goto(f"http://prova/luoghi/{p['piazza']}")
        for _ in range(quante // 5 + 1):
            tasto = pagina.locator("#lg-altre")
            if tasto.is_visible():
                tasto.scroll_into_view_if_needed()
                tasto.click()
            pagina.wait_for_timeout(120)
        sync_api.expect(pagina.locator(".lg-foto")).to_have_count(quante)
        numeri = pagina.locator(".lg-foto").evaluate_all("tutte => tutte.map(f => f.dataset.scatto)")
        assert len(set(numeri)) == quante
        assert pagina.locator("#lg-altre").is_hidden()
        assert not errori, errori
    finally:
        browser.close()
        gestore.stop()


@pytest.mark.parametrize("misura", [(1920, 1080), (1440, 900)])
def test_annullare_i_collegamenti_uno_alla_volta_e_tutti(archivio_pieno, misura):
    from officina.modello import mosse_dei_luoghi as mosse

    p = prepara(archivio_pieno)
    c = archivio_pieno.connessione
    scatti = [r[0] for r in c.execute("SELECT id FROM scatti ORDER BY id LIMIT 12 OFFSET 3")]
    mosse.metti_tanti(c, scatti[:10], p["piazza"])
    mosse.metti_tanti(c, scatti[8:], p["cucina"])
    mosse.metti_tanti(c, scatti[:1], p["bagno"])
    c.commit()
    gestore, browser, pagina, errori = apri(archivio_pieno, *misura)
    try:
        pagina.goto("http://prova/luoghi")
        apri_la_voce(pagina, "#lu-fatti")
        righe = pagina.locator("#lu-fatti-elenco .lu-fatto")
        sync_api.expect(righe).to_have_count(3)
        assert "10 scatti in «Piazza»" in righe.nth(2).inner_text()
        righe.nth(0).locator("button").click()
        sync_api.expect(righe).to_have_count(2)
        assert _dove(archivio_pieno, scatti[0]) == [p["piazza"]]
        tutti = pagina.locator("[data-annulla-tutti]")
        tutti.click()
        assert "Tocca 12 scatti" in pagina.locator("#lu-fatti-conto").inner_text()
        assert _dove(archivio_pieno, scatti[0]) == [p["piazza"]], "prima si conferma"
        pagina.locator("[data-lascia-tutti]").click()
        assert tutti.inner_text() == "Annulla tutti"
        tutti.click()
        tutti.click()
        sync_api.expect(righe).to_have_count(0)
        sync_api.expect(pagina.locator("#lu-esito")).to_contain_text("12 scatti sono tornati com'erano")
        assert all(_dove(archivio_pieno, n) == [] for n in scatti)
        assert "3 foto" in pagina.locator(f'.lu-tessera[data-id="{p["paese"]}"]').inner_text()
        assert pagina.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errori, errori
    finally:
        browser.close()
        gestore.stop()


def test_dalla_galleria_un_luogo_a_scatti_di_giorni_diversi(archivio_pieno):
    p = prepara(archivio_pieno)
    gestore, browser, pagina, errori = apri(archivio_pieno, 1920, 1080)
    try:
        pagina.goto("http://prova/")
        pagina.wait_for_selector(".scheda .scelta")
        scelte = pagina.locator(".scheda .scelta")
        numeri = [int(pagina.locator(".scheda").nth(i).get_attribute("data-id")) for i in (5, 9)]
        scelte.nth(5).click()
        scelte.nth(9).click()
        pagina.locator('[data-scheda="scatto"]').click()
        barra = pagina.locator("#barra-selezione")
        barra.locator("[data-luogo-cerca]").fill("Piazz")
        barra.locator("[data-luogo-trovati] .trovato", has_text="Piazza").click()
        assert barra.locator("[data-metti-luogo]").inner_text() == "Metti in Piazza"
        with pagina.expect_navigation():
            barra.locator("[data-metti-luogo]").click()
        pagina.wait_for_function("() => document.querySelector('#avviso-blocco').textContent.includes('messi in')")
        assert barra.is_visible()
        assert pagina.locator(".scheda.scelta-attiva").count() == 2
        assert all(_dove(archivio_pieno, n) == [p["piazza"]] for n in numeri)
        with pagina.expect_navigation():
            pagina.locator("#avviso-blocco button", has_text="Annulla").click()
        pagina.wait_for_function("() => document.querySelector('#avviso-blocco').textContent.includes('Annullato')")
        assert all(p["piazza"] not in _dove(archivio_pieno, n) for n in numeri)
        assert not errori, errori
    finally:
        browser.close()
        gestore.stop()
