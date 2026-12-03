from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from officina.programma import finestre
from prove.test_ritocca_nel_browser import _apri

sync_api = pytest.importorskip("playwright.sync_api")

PREMI = """([tasto, control, shift]) => {
    const evento = new KeyboardEvent("keydown", {key: tasto, ctrlKey: control, shiftKey: shift,
                                                 bubbles: true, cancelable: true});
    document.body.dispatchEvent(evento);
    return evento.defaultPrevented;
}"""


@pytest.fixture
def cliente(archivio_pieno):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def test_i_tasti_del_browser_non_fanno_il_browser_ma_cerca_e_copia_restano(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/impostazioni")
        pagina.wait_for_load_state("load")
        for tasto, control, shift in (("F5", False, False), ("r", True, False), ("R", True, True),
                                      ("p", True, False), ("s", True, False), ("u", True, False),
                                      ("j", True, False), ("+", True, False), ("-", True, False),
                                      ("0", True, False), ("F7", False, False)):
            assert pagina.evaluate(PREMI, [tasto, control, shift]), tasto
        for tasto, control, shift in (("f", True, False), ("c", True, False), ("v", True, False),
                                      ("x", True, False), ("z", True, False), ("a", True, False),
                                      ("g", True, False), ("F3", False, False)):
            assert not pagina.evaluate(PREMI, [tasto, control, shift]), tasto
        assert not errori, errori
        browser.close()


def test_immagini_e_collegamenti_non_si_trascinano_fuori(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/")
        pagina.wait_for_selector(".griglia img", state="attached")
        trascinati = pagina.evaluate("""() => {
            const prova = (el) => {
                const evento = new DragEvent("dragstart", {bubbles: true, cancelable: true});
                el.dispatchEvent(evento);
                return evento.defaultPrevented;
            };
            const libero = document.createElement("div");
            libero.draggable = true;
            const dentro = document.createElement("img");
            libero.append(dentro);
            document.body.append(libero);
            return [prova(document.querySelector(".griglia img")), prova(document.querySelector("a[href]")),
                    prova(dentro), prova(document.body)];
        }""")
        assert trascinati == [True, True, False, False]
        assert not errori, errori
        browser.close()


def test_control_clic_su_un_collegamento_resta_nella_finestra(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/impostazioni")
        pagina.wait_for_load_state("load")
        pagina.evaluate("""() => {
            const a = document.createElement("a");
            a.href = "/stato";
            a.id = "prova-link";
            a.textContent = "vai";
            a.style.cssText = "position:fixed;top:10px;left:10px;z-index:99999";
            document.body.append(a);
        }""")
        nuove = []
        pagina.context.on("page", lambda nuova: nuove.append(nuova))
        pagina.click("#prova-link", modifiers=["Control"])
        pagina.wait_for_url(re.compile(r"/stato$"))
        pagina.evaluate("""() => {
            const a = document.createElement("a");
            a.href = "/impostazioni";
            a.id = "prova-due";
            a.textContent = "vai";
            a.style.cssText = "position:fixed;top:10px;left:10px;z-index:99999";
            document.body.append(a);
        }""")
        pagina.click("#prova-due", button="middle")
        pagina.wait_for_timeout(500)
        assert nuove == []
        assert pagina.url.endswith("/stato")
        assert not errori, errori
        browser.close()


def test_i_tasti_restano_selezionabili_solo_dove_si_legge(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/impostazioni")
        pagina.wait_for_load_state("load")
        assert pagina.evaluate("getComputedStyle(document.querySelector('button')).userSelect") == "none"
        assert pagina.evaluate("getComputedStyle(document.querySelector('main p')).userSelect") != "none"
        browser.close()


def _esito(riuscita, stato="CannotConnect", codice=0):
    return SimpleNamespace(IsSuccess=riuscita, WebErrorStatus=stato, HttpStatusCode=codice)


def test_si_mostra_la_pagina_nostra_solo_quando_il_programma_non_risponde():
    prova = finestre.Finestre.da_riprovare
    assert prova(None, _esito(False), "http://127.0.0.1:5000/stato")
    assert prova(None, _esito(False, "ConnectionReset"), "http://127.0.0.1:5000/")
    assert not prova(None, _esito(True), "http://127.0.0.1:5000/")
    assert not prova(None, _esito(False, codice=404), "http://127.0.0.1:5000/x")
    assert not prova(None, _esito(False, codice=500), "http://127.0.0.1:5000/x")
    assert not prova(None, _esito(False, "OperationCanceled"), "http://127.0.0.1:5000/")
    assert not prova(None, _esito(False), "about:blank")
    assert not prova(None, _esito(False), "data:text/html,x")


def test_la_pagina_nostra_dice_che_non_risponde_e_che_riprova():
    from officina.programma import pagine

    testo = pagine.attesa(finestre.NON_RISPONDE, finestre.RIPROVO, fotina="ferma")
    assert finestre.NON_RISPONDE in testo and finestre.RIPROVO in testo
