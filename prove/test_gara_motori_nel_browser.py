from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def navigatore():
    with sync_api.sync_playwright() as p:
        pronto = Path("/opt/pw-browsers/chromium")
        try:
            browser = p.chromium.launch(
                executable_path=str(pronto) if pronto.exists() else None)
        except sync_api.Error as guasto:
            pytest.skip(f"niente browser: {guasto}")
        yield browser
        browser.close()


@pytest.fixture
def pagina(navigatore, archivio, monkeypatch):
    from officina.web import server
    from officina.web.strade import gara_motori as strada

    monkeypatch.setattr(strada, "_gara", None)
    cliente = TestClient(server.app, client=("127.0.0.1", 51000))
    chieste: list[str] = []
    errori: list[str] = []

    def passa(rotta):
        richiesta = rotta.request
        indirizzo = richiesta.url.replace("http://prova", "")
        chieste.append(indirizzo)
        risposta = cliente.request(richiesta.method, indirizzo,
                                   content=richiesta.post_data_buffer,
                                   headers={k: v.replace("http://prova", "http://testserver")
                                            for k, v in richiesta.headers.items()
                                            if k != "host"},
                                   follow_redirects=False)
        rotta.fulfill(status=risposta.status_code, body=risposta.content,
                      headers={k: v for k, v in risposta.headers.items()
                               if k.lower() not in ("content-length", "content-encoding")})

    contesto = navigatore.new_context(viewport={"width": 1440, "height": 900})
    aperta = contesto.new_page()
    aperta.on("pageerror", lambda e: errori.append(f"js: {e}"))
    aperta.route("http://prova/**", passa)
    aperta.goto("http://prova/gara-motori", wait_until="load")
    aperta.wait_for_timeout(300)
    aperta.chieste = chieste
    aperta.errori = errori
    yield aperta
    contesto.close()


def _resoconti(pagina) -> int:
    return sum(1 for c in pagina.chieste if c.startswith("/api/gara-motori/resoconto"))


def _stati(pagina) -> int:
    return sum(1 for c in pagina.chieste if c == "/api/gara-motori")


def test_il_resoconto_chiuso_non_si_chiede_a_ogni_giro(pagina):
    pagina.wait_for_timeout(8600)
    assert _stati(pagina) >= 3
    assert _resoconti(pagina) == 0
    assert pagina.errori == []


def test_aperto_si_chiede_una_volta_e_poi_solo_se_cambia_qualcosa(pagina):
    pagina.locator("details.gm-claude summary").click()
    pagina.wait_for_function(
        "() => document.getElementById('gm-resoconto').textContent.length > 0")
    pagina.wait_for_timeout(8600)
    assert _resoconti(pagina) == 1
    assert pagina.locator("#gm-resoconto").inner_text().startswith(
        "Gara dei motori · dettagli tecnici")
    assert pagina.errori == []


def test_copia_prende_il_resoconto_fresco(pagina):
    pagina.locator("#gm-copia").click()
    pagina.wait_for_function(
        "() => document.getElementById('gm-resoconto').textContent.length > 0")
    assert _resoconti(pagina) == 1
    assert pagina.locator("#gm-resoconto").text_content().startswith(
        "Gara dei motori · dettagli tecnici")
    assert pagina.errori == []


def test_a_pagina_nascosta_non_chiede_niente(pagina):
    pagina.evaluate("""() => {
        Object.defineProperty(document, 'hidden', {get: () => true, configurable: true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    prima = len(pagina.chieste)
    pagina.wait_for_timeout(8600)
    assert len(pagina.chieste) == prima
    pagina.evaluate("""() => {
        Object.defineProperty(document, 'hidden', {get: () => false, configurable: true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    pagina.wait_for_timeout(300)
    assert _stati(pagina) > 0 and len(pagina.chieste) > prima


def test_si_vede_quale_motore_e_quale_foto_e_quanto_manca(pagina, monkeypatch):
    import time

    from officina.web.strade import gara_motori as strada

    stato = {"sta_lavorando": True, "righe": ["SeedVR2 7B, il 3B e LucidFlux su tutte le foto"],
             "foto": [], "pronta": True, "voto": {"domande": 0, "votate": 0},
             "unita": "pezzi", "tutto": 41, "manca": 3 * 3600 + 25 * 60,
             "manca_almeno": ["Kandinsky"],
             "dentro": {"chi": "LucidFlux", "foto": 6, "di": 15, "quota": 0.3,
                        "da": time.time() - 34 * 60}}
    monkeypatch.setattr(strada, "_stato", lambda: stato)
    pagina.reload(wait_until="load")
    pagina.wait_for_function("() => !document.getElementById('gm-dentro').hidden")
    dentro = pagina.locator("#gm-dentro").text_content()
    assert dentro == "Ora: LucidFlux · foto 6 di 15 · 30% di questa foto · da 34 min"
    adesso = pagina.locator("#gm-adesso").text_content()
    assert "(41% · manca almeno 3 h 25 min, senza Kandinsky che non ha ancora tempi misurati)" in adesso
    assert not pagina.errori
