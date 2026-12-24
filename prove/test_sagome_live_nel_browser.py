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
        pagina.locator("#apri-sagome").click()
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


GUARDA = """() => {
    const visti = window.__visti = [];
    const inizio = performance.now();
    const giro = () => {
        const veli = [...document.querySelectorAll(".sg-velo")];
        const velo = veli[veli.length - 1];
        const palco = velo.querySelector(".sg-palco").getBoundingClientRect();
        const intere = [...velo.querySelectorAll(".sg-quadro img")].filter((i) => {
            const r = i.getBoundingClientRect();
            const sopra = i.closest(".sg-prima");
            return i.complete && i.naturalWidth && r.width > 50 && r.left >= palco.left - 1
                && r.right <= palco.right + 1 && r.bottom <= palco.bottom + 1
                && (!sopra || getComputedStyle(sopra).opacity > 0.98 || velo.querySelector("#sg-foto").naturalWidth);
        });
        visti.push({ quando: performance.now() - inizio, veli: veli.length, foto: intere.length,
            palco: [palco.x, palco.y, palco.width, palco.height].map(Math.round).join(),
            striscia: velo.querySelectorAll(".sg-striscia .sg-fg").length,
            prima: velo.querySelectorAll(".sg-prima").length,
            nuovo: velo.querySelector("#sg-video") ? "movimento" : "foto" });
        window.__giro = requestAnimationFrame(giro);
    };
    giro();
}"""
FERMO = "() => { cancelAnimationFrame(window.__giro); return window.__visti; }"


@pytest.mark.parametrize("larga,alta", SCHERMI)
def test_fra_foto_e_movimento_la_finestra_non_si_svuota_e_non_salta(
        apri, live, larga, alta):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={live['scatto']}")
        pagina.locator("#apri-sagome").click()
        pagina.wait_for_selector("#sg-live-striscia .sg-fg")
        pagina.wait_for_load_state("networkidle")
        for tasto, arrivo in (("ArrowRight", "#sg-video .sg-fg.qui"),
                              ("ArrowLeft", "#sg-live-foto")) * 2:
            pagina.evaluate(GUARDA)
            pagina.keyboard.press(tasto)
            pagina.wait_for_selector(arrivo)
            pagina.wait_for_selector(".sg-prima", state="detached")
            pagina.wait_for_timeout(100)
            visti = pagina.evaluate(FERMO)
            assert {v["veli"] for v in visti} == {1}
            assert len({v["palco"] for v in visti}) == 1, {v["palco"] for v in visti}
            assert all(v["foto"] >= 1 for v in visti), [v for v in visti if not v["foto"]][:3]
            assert all(v["striscia"] for v in visti)
            assert any(v["prima"] for v in visti)
            passati = [v["quando"] for v in visti if v["prima"]]
            print(tasto, round(passati[-1] - passati[0]), "ms")
        pagina.keyboard.press("ArrowRight")
        pagina.keyboard.press("ArrowLeft")
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_timeout(1500)
        assert pagina.locator(".sg-velo").count() == 1
        assert pagina.locator(".sg-prima").count() == 0
        assert not errori, errori
        browser.close()
