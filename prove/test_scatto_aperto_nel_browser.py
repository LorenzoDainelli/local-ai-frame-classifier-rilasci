from __future__ import annotations

import pytest

from prove.test_ritocca_nel_browser import _apri
from prove.test_ritocco_lavoro import _file_di
from prove.test_ritocco_strumento import _scatto_di
from prove.test_ritocco_video import (  # noqa: F401
    apri, cartella, importato, sam3, turno_pulito)

sync_api = pytest.importorskip("playwright.sync_api")

CONTA_IL_VIDEO = """
() => {
    window.giri = [];
    HTMLMediaElement.prototype.play = function () { window.giri.push("play"); return Promise.resolve(); };
    HTMLMediaElement.prototype.pause = function () { window.giri.push("pause"); };
    Object.defineProperty(HTMLMediaElement.prototype, "paused", {
        configurable: true,
        get() { return !window.giri.length || window.giri[window.giri.length - 1] === "pause"; },
    });
}
"""


def _pagina_del_video(p, apri, importato):  # noqa: F811
    cliente = apri()
    file_id = _file_di(importato, "giro.mp4")
    browser, pagina, errori = _apri(p, cliente)
    pagina.add_init_script(f"({CONTA_IL_VIDEO})()")
    pagina.goto(f"http://prova/scatto/{_scatto_di(importato, file_id)}")
    pagina.wait_for_selector("#lastra-video")
    return browser, pagina, errori


def test_i_comandi_stanno_in_alto_e_in_basso_non_resta_niente(apri, importato):  # noqa: F811
    cliente = apri()
    file_id = _file_di(importato, "giro.mp4")
    testo = cliente.get(f"/scatto/{_scatto_di(importato, file_id)}").text
    assert 'class="ft-barra"' in testo
    assert "ft-tasti" not in testo and "striscia-contesto" not in testo
    assert "Galleria" in testo
    assert "autoplay muted" in testo
    for segno in ("data-cuore", "data-apri-info", "data-apri-nodi", "data-apri-nota",
                  "data-apri-altro", "ft-modifica"):
        assert segno in testo, segno
    assert testo.index("data-cuore") < testo.index("data-apri-info") < testo.index("ft-modifica")


def test_spazio_mette_in_pausa_e_fa_ripartire_il_video(apri, importato):  # noqa: F811
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _pagina_del_video(p, apri, importato)
        pagina.evaluate("() => { document.getElementById('lastra-video').hidden = false; window.giri = []; }")
        pagina.locator("body").click(position={"x": 5, "y": 5})
        pagina.keyboard.press(" ")
        pagina.keyboard.press(" ")
        pagina.keyboard.press(" ")
        assert pagina.evaluate("() => window.giri") == ["play", "pause", "play"]
        assert pagina.evaluate("() => window.scrollY") == 0
        assert not errori, errori
        browser.close()


def test_spazio_dopo_un_tasto_non_ripreme_quel_tasto(apri, importato):  # noqa: F811
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _pagina_del_video(p, apri, importato)
        pagina.evaluate("() => { document.getElementById('lastra-video').hidden = false; window.giri = []; }")
        pagina.locator("[data-apri-info]").click()
        aperta = pagina.locator("#ft-info").is_visible()
        pagina.keyboard.press(" ")
        assert pagina.locator("#ft-info").is_visible() == aperta
        assert pagina.evaluate("() => window.giri") == ["play"]
        assert not errori, errori
        browser.close()
