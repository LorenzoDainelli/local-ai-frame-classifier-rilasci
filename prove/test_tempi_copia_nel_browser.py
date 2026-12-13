from __future__ import annotations

from pathlib import Path

import pytest

from prove.test_tempi_delle_pagine import cliente

sync_api = pytest.importorskip("playwright.sync_api")

__all__ = ["cliente"]
CASA = "http://localhost:8765"


def _apri(p, cliente, permessi):
    pronto = Path("/opt/pw-browsers/chromium")
    try:
        browser = p.chromium.launch(executable_path=str(pronto) if pronto.exists() else None)
    except sync_api.Error as guasto:
        pytest.skip(f"niente browser: {guasto}")
    contesto = browser.new_context(viewport={"width": 1280, "height": 860}, bypass_csp=True)
    if permessi:
        contesto.grant_permissions(["clipboard-read", "clipboard-write"], origin=CASA)
    pagina = contesto.new_page()
    errori = []
    pagina.on("pageerror", lambda e: errori.append(str(e)))

    def passa(rotta):
        richiesta = rotta.request
        risposta = cliente.request(richiesta.method, richiesta.url.replace(CASA, ""),
                                   content=richiesta.post_data_buffer,
                                   headers={k: v for k, v in richiesta.headers.items()
                                            if k != "host"})
        rotta.fulfill(status=risposta.status_code, body=risposta.content,
                      headers={k: v for k, v in risposta.headers.items()
                               if k.lower() not in ("content-length", "content-encoding")})

    pagina.route(CASA + "/**", passa)
    return browser, pagina, errori


def _premi(pagina):
    pagina.goto(CASA + "/banco-prove")
    pagina.click("#tempi-copia")
    pagina.wait_for_function(
        "document.getElementById('tempi-copia').textContent !== 'Copia i tempi'",
        timeout=10000)
    return pagina.text_content("#tempi-copia"), pagina.text_content("#tempi-testo")


def test_copia_i_tempi_mette_il_testo_negli_appunti(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, permessi=True)
        try:
            stato, testo = _premi(pagina)
            assert not errori, errori
            assert stato == "Copiato"
            assert testo.startswith("Tempi delle pagine")
            assert pagina.evaluate("navigator.clipboard.readText()") == testo
        finally:
            browser.close()


def test_senza_appunti_il_testo_resta_selezionato(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, permessi=False)
        try:
            pagina.add_init_script("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
            stato, testo = _premi(pagina)
            assert not errori, errori
            assert stato == "Selezionato: premi Ctrl+C"
            assert pagina.evaluate("String(window.getSelection())") == testo
        finally:
            browser.close()


PONTE_FINTO = """
window.copiati = [];
window.pywebview = {};
setTimeout(() => {
    const copia = async (t) => { window.copiati.push(t); return { copiato: true }; };
    window.pywebview.api = new Proxy({}, { get: (_, nome) => nome === "copia_negli_appunti" ? copia : async () => ({}) });
    window.dispatchEvent(new Event("pywebviewready"));
}, 300);
Object.defineProperty(navigator, "clipboard", { value: undefined });
"""


def test_nella_finestra_del_programma_copia_il_programma(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, permessi=False)
        try:
            pagina.add_init_script(PONTE_FINTO)
            stato, testo = _premi(pagina)
            assert not errori, errori
            assert stato == "Copiato"
            assert pagina.evaluate("window.copiati") == [testo]
        finally:
            browser.close()


def test_se_il_programma_non_riesce_resta_selezionato(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, permessi=False)
        try:
            pagina.add_init_script(PONTE_FINTO.replace("copiato: true", "copiato: false"))
            stato, testo = _premi(pagina)
            assert not errori, errori
            assert stato == "Selezionato: premi Ctrl+C"
            assert pagina.evaluate("String(window.getSelection())") == testo
        finally:
            browser.close()
