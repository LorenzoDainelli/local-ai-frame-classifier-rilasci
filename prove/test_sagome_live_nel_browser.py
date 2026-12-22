from __future__ import annotations

import os

import pytest

from officina.archivio.database import tutti, uno
from officina.modello import etichette, nodi
from officina.web import live_sagome
from prove.test_ritocco_video import (  # noqa: F401
    _live,
    apri,
    cartella,
    importato,
    sam3,
    turno_pulito,
)
from prove.test_sagome_nel_browser import SCHERMI, _apri, _punto
from prove.test_sagome_video_nel_browser import seguitore_nuovo  # noqa: F401

sync_api = pytest.importorskip("playwright.sync_api")
FATTO = "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')"


@pytest.fixture
def live(importato, cartella, monkeypatch):  # noqa: F811
    chieste = []
    monkeypatch.setattr(live_sagome.riportatore, "chiedi", lambda *dati: chieste.append(dati))
    foto_id, _ = _live(importato, cartella)
    with importato.scrittura() as connessione:
        scatto_id = uno(connessione, "SELECT scatto_id FROM file_media WHERE id = ?",
                        foto_id)["scatto_id"]
        nodo_id = nodi.crea(connessione, "cosa_finta")
        etichette.metti(connessione, scatto_id, nodo_id)
    return {"archivio": importato, "foto": foto_id, "scatto": scatto_id, "chieste": chieste}


@pytest.mark.parametrize("larga,alta", SCHERMI)
def test_foto_e_movimento_nella_stessa_schermata(apri, live, larga, alta):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={live['scatto']}")
        pagina.locator("#pallino-sagome").click()
        pagina.wait_for_selector("#sg-live-striscia .sg-fg")
        assert "della Live" not in pagina.locator(".sg-testa").inner_text()
        quanti = pagina.locator(".sg-fg").count()
        assert pagina.locator(".sg-la-foto.qui").count() == 1
        assert pagina.locator(".sg-scheda").bounding_box()["height"] <= alta
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.wait_for_function(FATTO)
        _scatta(pagina, f"foto{larga}")
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg.qui")
        assert pagina.locator(".sg-velo").count() == 1
        assert pagina.locator("#sg-qui").inner_text().startswith(f"1 di {quanti}")
        _scatta(pagina, f"movimento{larga}")
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function(
            "() => document.querySelector('#sg-qui').textContent.startsWith('2 di')")
        pagina.mouse.click(*_punto(pagina, 0.5, 0.5))
        pagina.wait_for_function(FATTO)
        pagina.locator('[data-sg="alla-foto"]').click()
        pagina.wait_for_selector("#sg-live-striscia .sg-fg.utente")
        pagina.wait_for_function("() => document.querySelector('#sg-stato')"
                                 ".textContent.startsWith('Questa è la sagoma salvata')")
        pagina.locator("#sg-live-striscia .sg-fg").nth(2).click()
        pagina.wait_for_function(
            "() => (document.querySelector('#sg-qui') || {textContent: ''})"
            ".textContent.startsWith('3 di')")
        pagina.evaluate("""() => {
            for (const tipo of ["mousedown", "mouseup"]) {
                document.body.dispatchEvent(new MouseEvent(tipo, { button: 3, bubbles: true, cancelable: true }));
            }
        }""")
        pagina.wait_for_function(
            "() => document.querySelector('#sg-qui').textContent.startsWith('2 di')")
        pagina.keyboard.press("ArrowLeft")
        pagina.wait_for_function(
            "() => document.querySelector('#sg-qui').textContent.startsWith('1 di')")
        pagina.keyboard.press("ArrowLeft")
        pagina.wait_for_selector("#sg-live-foto")
        pagina.keyboard.press("ArrowLeft")
        assert pagina.locator("#sg-live-foto").count() == 1
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        assert not errori, errori
        browser.close()
    with live["archivio"].lettura() as connessione:
        righe = [dict(r) for r in tutti(
            connessione, "SELECT file_id, fotogramma FROM sagome WHERE origine_id IS NULL")]
    assert {"file_id": live["foto"], "fotogramma": -1} in righe
    assert [r["fotogramma"] for r in righe if r["file_id"] != live["foto"]] == [1]
    assert len(live["chieste"]) == 1


def _scatta(pagina, nome: str) -> None:
    dove = os.environ.get("SCATTI_DELLE_PROVE")
    if dove:
        pagina.screenshot(path=f"{dove}/{nome}.png")
