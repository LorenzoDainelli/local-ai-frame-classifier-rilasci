from __future__ import annotations

from pathlib import Path

import numpy
import pytest
from fastapi.testclient import TestClient

from officina.archivio.database import uno
from officina.immagini import compatibile
from officina.importazione.motore import Motore
from prove.test_ritocco_lavoro import _file_di
from prove.test_sagome_nel_browser import _apri

av = pytest.importorskip("av")
sync_api = pytest.importorskip("playwright.sync_api")

if not compatibile.si_puo_fare() or "libx265" not in av.codecs_available:
    pytest.skip("mancano i codificatori H.264 e H.265", allow_module_level=True)


def _hevc(dove: Path) -> Path:
    dove.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(dove), "w") as fuori:
        traccia = fuori.add_stream("libx265", rate=12)
        traccia.width, traccia.height, traccia.pix_fmt = 320, 240, "yuv420p"
        traccia.options = {"x265-params": "log-level=error"}
        for numero in range(24):
            tela = numpy.full((240, 320, 3), 60, dtype=numpy.uint8)
            tela[80:160, numero * 10:numero * 10 + 40] = (220, 120, 40)
            for pacchetto in traccia.encode(av.VideoFrame.from_ndarray(tela, format="rgb24")):
                fuori.mux(pacchetto)
        for pacchetto in traccia.encode():
            fuori.mux(pacchetto)
    return dove


@pytest.fixture
def importato(archivio, tmp_path):
    cartella = tmp_path / "foto"
    _hevc(cartella / "2019" / "lontano.mp4")
    motore = Motore(archivio)
    motore.prepara([cartella])
    motore.esegui()
    return archivio


@pytest.fixture
def cliente(importato, monkeypatch):
    from officina.archivio import accesso
    from officina.web.server import app

    monkeypatch.setattr(accesso, "aperto", lambda: importato)
    return TestClient(app, client=("127.0.0.1", 51000))


def test_un_video_che_la_finestra_non_legge_diventa_guardabile_da_solo(cliente, importato):
    file_id = _file_di(importato, "lontano.mp4")
    with importato.lettura() as connessione:
        scatto_id = uno(connessione, "SELECT scatto_id FROM file_media WHERE id = ?",
                        file_id)["scatto_id"]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, 1440, 900)
        if pagina.evaluate("() => document.createElement('video').canPlayType('video/mp4; codecs=\"hvc1\"')"):
            browser.close()
            pytest.skip("questo browser legge già l'H.265: non c'è niente da convertire")
        pagina.goto(f"http://prova/officina?scatto={scatto_id}")
        pagina.wait_for_function(
            "() => { const v = document.querySelector('video#media');"
            " return v && v.videoWidth === 320 && v.readyState >= 2; }", timeout=60000)
        assert pagina.locator(".video-copia").count() == 0
        browser.close()
    assert not [e for e in errori if "copia" in e.lower()], errori
