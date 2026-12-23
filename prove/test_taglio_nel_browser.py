from __future__ import annotations

from pathlib import Path

import numpy
import pytest
from fastapi.testclient import TestClient

from officina.archivio.database import uno
from prove.test_ritocca_nel_browser import _apri

sync_api = pytest.importorskip("playwright.sync_api")

AL_SECONDO = 10
QUANTI = 60


def _webm(dove: Path, largo: int = 96, alto: int = 64) -> Path:
    av = pytest.importorskip("av")
    dove.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(dove), "w") as fuori:
        traccia = fuori.add_stream("libvpx-vp9", rate=AL_SECONDO)
        traccia.width, traccia.height, traccia.pix_fmt = largo, alto, "yuv420p"
        traccia.options = {"g": "10", "keyint_min": "10", "lag-in-frames": "0"}
        for numero in range(QUANTI):
            tela = numpy.full((alto, largo, 3), (numero * 4) % 256, dtype=numpy.uint8)
            for pacchetto in traccia.encode(av.VideoFrame.from_ndarray(tela, format="rgb24")):
                fuori.mux(pacchetto)
        for pacchetto in traccia.encode():
            fuori.mux(pacchetto)
    return dove


def _con(archivio, tmp_path, monkeypatch, largo: int = 96, alto: int = 64):
    from officina.archivio import accesso
    from officina.importazione.motore import Motore
    from officina.web.server import app

    cartella = tmp_path / "foto"
    _webm(cartella / "giro.webm", largo, alto)
    motore = Motore(archivio)
    motore.prepara([cartella])
    motore.esegui()
    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    with archivio.lettura() as connessione:
        scatto = uno(connessione, "SELECT id FROM scatti WHERE genere = 'video'")["id"]
    return TestClient(app, client=("127.0.0.1", 51000)), scatto, cartella


@pytest.fixture
def con_un_video(archivio, tmp_path, monkeypatch):
    return _con(archivio, tmp_path, monkeypatch)


def _vai(pagina, secondi: float) -> None:
    pagina.evaluate(f"""() => new Promise((fatto) => {{
        const video = document.getElementById('tg-video');
        video.addEventListener('seeked', () => fatto(), {{ once: true }});
        video.currentTime = {secondi};
    }})""")


@pytest.fixture
def cestino(monkeypatch, tmp_path):
    from officina.ritocco import tagli
    from prove.test_tagli_editor import CestinoFinto

    finto = CestinoFinto(tmp_path / "cestino")
    monkeypatch.setattr(tagli, "_cestino", lambda: finto)
    return finto


def _pronta(pagina) -> None:
    pagina.wait_for_function(
        "() => document.getElementById('tg-video').readyState >= 1 "
        "&& document.getElementById('tg-stato').hidden")


def test_dallo_scatto_si_taglia_si_salva_in_tutti_e_due_i_modi_e_si_annulla(
        con_un_video, archivio, cestino):
    cliente, scatto, cartella = con_un_video
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto(f"http://prova/scatto/{scatto}")
        pagina.locator("[data-apri-altro]").click()
        pagina.locator("[data-apri-taglia]").click()
        pagina.wait_for_url(f"**/taglio/{scatto}")
        _pronta(pagina)
        assert pagina.locator("#tg-chiavi .tg-k, #tg-chiavi > *").count() >= 6
        assert pagina.locator("#tg-apri-salva").is_disabled()

        pagina.locator("#tg-fine").click()
        assert "Prima scegli" in pagina.locator("#tg-errore").inner_text()

        _vai(pagina, 1.2)
        pagina.keyboard.press("i")
        _vai(pagina, 2.3)
        pagina.keyboard.press("o")
        _vai(pagina, 4.2)
        pagina.locator("#tg-inizio").click()
        _vai(pagina, 5.0)
        pagina.locator("#tg-fine").click()
        righe = pagina.locator("#tg-elenco .tg-pz")
        assert righe.count() == 2
        assert righe.nth(0).locator(".tg-q").inner_text() == "00:00:01 → 00:00:03"
        assert righe.nth(1).locator(".tg-q").inner_text() == "00:00:04 → 00:00:05"

        pagina.locator("#tg-apri-salva").click()
        pagina.wait_for_selector("#tg-velo-salva:not([hidden])")
        assert pagina.locator("#tg-nomi").inner_text().count("giro (") == 3
        pagina.locator("#tg-salva").click()
        pagina.wait_for_selector("#tg-ultimo:not([hidden])")
        assert "giro (3).webm" in pagina.locator("#tg-ultimo").inner_text()
        assert pagina.locator("#tg-elenco .tg-gia").count() == 2
        for numero in (1, 2, 3):
            assert (cartella / f"giro ({numero}).webm").is_file()

        pagina.locator("#tg-annulla-salvataggio").click()
        pagina.wait_for_function(
            "() => document.getElementById('tg-errore').textContent.startsWith('Annullato')")
        assert pagina.locator("#tg-ultimo").is_hidden()
        assert pagina.locator("#tg-elenco .tg-pz").count() == 2

        pagina.keyboard.press("Escape")
        pagina.wait_for_url(f"**/scatto/{scatto}")
        assert not errori, errori
        browser.close()
    assert sorted(cestino.buttati) == [f"giro ({n}).webm" for n in (1, 2, 3)]
    with archivio.lettura() as connessione:
        assert uno(connessione, "SELECT count(*) AS n FROM tagli")["n"] == 0
        assert uno(connessione, "SELECT pezzi FROM tagli_salvataggi")["pezzi"] == (
            "[[1.0, 3.0], [4.0, 5.0]]")


def test_un_video_che_non_c_e_lo_dice_nella_pagina(con_un_video):
    cliente, scatto, cartella = con_un_video
    (cartella / "giro.webm").unlink()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto(f"http://prova/taglio/{scatto}")
        pagina.wait_for_function(
            "() => !document.getElementById('tg-stato').hidden "
            "&& document.getElementById('tg-stato').textContent.length > 0 "
            "&& !document.getElementById('tg-stato').textContent.startsWith('Preparo')")
        assert not errori, errori
        browser.close()


def test_tra_i_pezzi_si_sceglie_la_dissolvenza_e_si_vede_quanto_si_ricomprime(con_un_video):
    cliente, scatto, _ = con_un_video
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto(f"http://prova/taglio/{scatto}")
        _pronta(pagina)
        _vai(pagina, 1.2)
        pagina.keyboard.press("i")
        _vai(pagina, 2.3)
        pagina.keyboard.press("o")
        _vai(pagina, 4.2)
        pagina.keyboard.press("i")
        _vai(pagina, 5.0)
        pagina.keyboard.press("o")
        giunta = pagina.locator("#tg-elenco .tg-giunta")
        assert giunta.count() == 1
        assert giunta.locator("button[aria-pressed='true']").inner_text() == "Stacco netto"
        assert giunta.locator(".tg-costo").count() == 0
        assert "nemmeno un bit" in pagina.locator("#tg-sicuro-testo").inner_text()

        giunta.locator(".tg-sfuma").click()
        giunta = pagina.locator("#tg-elenco .tg-giunta")
        assert giunta.locator(".tg-sfuma").get_attribute("aria-pressed") == "true"
        costo = giunta.locator(".tg-costo").inner_text()
        assert "dissolvenza di 0,75 s" in costo
        assert "si ricomprimono circa 1,25 s" in costo
        assert "nemmeno un bit" not in pagina.locator("#tg-sicuro-testo").inner_text()

        pagina.locator("#tg-apri-salva").click()
        pagina.wait_for_selector("#tg-velo-salva:not([hidden])")
        pagina.locator("input[name='tg-come'][value='unico']").check()
        assert "unico con dissolvenza" in pagina.locator("#tg-nomi").inner_text()
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector("#tg-velo-salva", state="hidden")

        pagina.locator("#tg-elenco .tg-giunta button:not(.tg-sfuma)").click()
        assert pagina.locator("#tg-elenco .tg-giunta .tg-costo").count() == 0
        assert "nemmeno un bit" in pagina.locator("#tg-sicuro-testo").inner_text()
        assert not errori, errori
        browser.close()


@pytest.mark.parametrize("misura", [(72, 128), (128, 72), (40, 160)])
def test_il_video_si_vede_intero_anche_se_e_verticale(archivio, tmp_path, monkeypatch, misura):
    cliente, scatto, _ = _con(archivio, tmp_path, monkeypatch, *misura)
    with sync_api.sync_playwright() as p:
        browser, pagina, _ = _apri(p, cliente)
        pagina.goto(f"http://prova/taglio/{scatto}")
        _pronta(pagina)
        for largo, alto in ((1440, 900), (1920, 1080), (1280, 640)):
            pagina.set_viewport_size({"width": largo, "height": alto})
            video, palco = pagina.evaluate("""() => ['#tg-video', '.tg-palco'].map((quale) => {
                const r = document.querySelector(quale).getBoundingClientRect();
                return [r.left, r.top, r.right, r.bottom];
            })""")
            assert video == pytest.approx(palco, abs=1), (largo, alto)
        browser.close()
