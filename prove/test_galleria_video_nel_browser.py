from __future__ import annotations

from pathlib import Path

import numpy
import pytest
from fastapi.testclient import TestClient

from officina.importazione.motore import Motore
from officina.modello import etichette, nodi
from prove.test_sagome_nel_browser import _apri

av = pytest.importorskip("av")
sync_api = pytest.importorskip("playwright.sync_api")

if "libx264" not in av.codecs_available:
    pytest.skip("manca il codificatore H.264", allow_module_level=True)

QUANTI = 22


def _video(dove: Path, seme: int) -> None:
    dove.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(dove), "w") as fuori:
        traccia = fuori.add_stream("libx264", rate=12)
        traccia.width, traccia.height, traccia.pix_fmt = 160, 120, "yuv420p"
        for numero in range(36):
            tela = numpy.full((120, 160, 3), 20 + seme * 9, dtype=numpy.uint8)
            tela[30:90, numero * 3:numero * 3 + 20] = (220, 120, seme * 10)
            for pacchetto in traccia.encode(av.VideoFrame.from_ndarray(tela, format="rgb24")):
                fuori.mux(pacchetto)
        for pacchetto in traccia.encode():
            fuori.mux(pacchetto)


@pytest.fixture(scope="module")
def cartella_video(tmp_path_factory) -> Path:
    cartella = tmp_path_factory.mktemp("video-al-passaggio")
    for numero in range(QUANTI):
        _video(cartella / "2019" / f"v{numero:02d}.mp4", numero)
    return cartella


@pytest.fixture
def importato(archivio, cartella_video):
    motore = Motore(archivio)
    motore.prepara([cartella_video])
    motore.esegui()
    return archivio


@pytest.fixture
def cliente(importato, monkeypatch):
    from officina.archivio import accesso
    from officina.web.server import app

    monkeypatch.setattr(accesso, "aperto", lambda: importato)
    return TestClient(app, client=("127.0.0.1", 51000))


def _galleria(p, cliente, meno_movimento: bool = False, indirizzo: str = "http://prova/"):
    browser, pagina, errori = _apri(p, cliente, 1440, 900)
    if meno_movimento:
        pagina.emulate_media(reduced_motion="reduce")
    pagina.add_init_script(
        "localStorage.setItem('officina.griglia.galleria', '110')")
    chieste: list[str] = []
    pagina.on("request", lambda r: chieste.append(r.url) if "/originale/" in r.url else None)
    pagina.goto(indirizzo)
    pagina.wait_for_selector(".scheda img.arrivata")
    pagina.wait_for_timeout(900)
    return browser, pagina, errori, chieste


def _centri(pagina) -> list[list[float]]:
    return pagina.evaluate("""() => [...document.querySelectorAll('.griglia .scheda .immagine')]
        .map((z) => z.getBoundingClientRect())
        .filter((r) => r.top >= 0 && r.bottom <= innerHeight)
        .map((r) => [r.x + r.width / 2, r.y + r.height / 2])""")


def _parte_un_video(pagina) -> None:
    pagina.wait_for_selector(".griglia video.pronta", state="attached", timeout=15000)


def _niente_per(pagina, chieste, quanto: int = 700) -> None:
    pagina.wait_for_timeout(quanto)
    assert chieste == []
    assert pagina.locator(".griglia video").count() == 0


def test_sotto_le_foto_non_c_e_nessun_nome_neanche_col_filtro(cliente, importato):
    numeri = [s["id"] for s in cliente.get("/api/griglia").json()["scatti"]]
    with importato.scrittura() as connessione:
        nodo = nodi.crea(connessione, "Mare finto")
        etichette.metti(connessione, numeri[0], nodo)
    with sync_api.sync_playwright() as p:
        browser, pagina, errori, _ = _galleria(p, cliente)
        for indirizzo in ("http://prova/", f"http://prova/?nodo={nodo}"):
            pagina.goto(indirizzo)
            pagina.wait_for_selector(".scheda img.arrivata")
            assert pagina.locator(".griglia .didascalia, .griglia .pillola").count() == 0
            assert "Mare finto" not in pagina.locator(".griglia").inner_text()
            scheda = pagina.locator(f'.scheda[data-id="{numeri[0]}"]')
            assert "Mare finto" in scheda.locator("a.apri").get_attribute("aria-label")
            avanza = scheda.evaluate("""(s) => s.getBoundingClientRect().height
                - s.querySelector('.immagine').getBoundingClientRect().height""")
            assert avanza <= 2.5
        assert not errori, errori
        browser.close()


def test_passando_veloce_su_venti_video_non_si_chiede_niente(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori, chieste = _galleria(p, cliente)
        centri = _centri(pagina)
        assert len(centri) >= 20
        for x, y in centri[:20]:
            pagina.mouse.move(x, y)
            pagina.wait_for_timeout(50)
        pagina.mouse.move(5, 5)
        _niente_per(pagina, chieste)
        assert not errori, errori
        browser.close()


def test_fermandosi_parte_un_video_solo_muto_e_in_tondo(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori, chieste = _galleria(p, cliente)
        primo, secondo = _centri(pagina)[:2]
        pagina.mouse.move(*primo)
        pagina.wait_for_timeout(100)
        assert chieste == []
        _parte_un_video(pagina)
        pagina.wait_for_selector(".griglia video.pronta", state="attached")
        pagina.wait_for_timeout(400)
        stato = pagina.evaluate("""() => { const v = document.querySelector('.griglia video');
            return {tempo: v.currentTime, muto: v.muted, tondo: v.loop, da: v.getAttribute('src')}; }""")
        assert stato["tempo"] > 0 and stato["muto"] and stato["tondo"]
        assert stato["da"].startswith("/originale/") and stato["da"].endswith("?sfiora=1")
        prima_fonte = stato["da"]
        pagina.mouse.move(*secondo)
        pagina.wait_for_selector(f'.griglia video[src="{prima_fonte}"]', state="detached")
        _parte_un_video(pagina)
        assert pagina.locator(".griglia video").count() == 1
        pagina.mouse.move(5, 5)
        pagina.wait_for_selector(".griglia video", state="detached")
        assert not errori, errori
        browser.close()


def test_scorrendo_il_video_si_ferma(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori, _ = _galleria(p, cliente)
        pagina.set_viewport_size({"width": 1440, "height": 420})
        pagina.wait_for_timeout(600)
        pagina.mouse.move(*_centri(pagina)[0])
        _parte_un_video(pagina)
        pagina.evaluate("() => { document.querySelector('.griglia').scrollTop += 40; }")
        pagina.wait_for_selector(".griglia video", state="detached")
        assert not errori, errori
        browser.close()


def test_mentre_si_seleziona_non_parte_niente(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori, chieste = _galleria(p, cliente)
        pagina.locator(".scheda .scelta").first.evaluate("(tasto) => tasto.click()")
        centri = _centri(pagina)
        pagina.mouse.move(*centri[3])
        _niente_per(pagina, chieste)
        pagina.keyboard.press("Escape")
        pagina.mouse.move(5, 5)
        pagina.mouse.move(*centri[4])
        pagina.mouse.down()
        pagina.mouse.move(centri[4][0] + 6, centri[4][1])
        _niente_per(pagina, chieste)
        pagina.mouse.up()
        assert not errori, errori
        browser.close()


@pytest.mark.parametrize("come", ["sistema", "programma"])
def test_con_meno_movimento_non_parte_niente(cliente, come):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori, chieste = _galleria(p, cliente, meno_movimento=come == "sistema")
        if come == "programma":
            pagina.evaluate("() => document.body.classList.add('senza-movimento')")
        pagina.mouse.move(*_centri(pagina)[0])
        _niente_per(pagina, chieste)
        assert not errori, errori
        browser.close()


@pytest.mark.parametrize("stato, corpo", [(404, b""), (200, b"questo non e' un video" * 200)])
def test_se_non_si_legge_resta_la_miniatura(cliente, stato, corpo):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori, chieste = _galleria(p, cliente)
        pagina.route("http://prova/originale/**",
                     lambda rotta: rotta.fulfill(status=stato, body=corpo,
                                                 headers={"content-type": "video/mp4"}))
        pagina.mouse.move(*_centri(pagina)[0])
        pagina.wait_for_timeout(1500)
        assert chieste
        assert pagina.locator(".griglia video").count() == 0
        assert pagina.locator(".griglia .scheda img.arrivata").count() > 0
        quante = len(chieste)
        pagina.mouse.move(_centri(pagina)[0][0] + 5, _centri(pagina)[0][1] + 5)
        pagina.wait_for_timeout(600)
        assert len(chieste) == quante
        assert not [e for e in errori if "Failed to load resource" not in e], errori
        browser.close()


def test_tornando_indietro_la_galleria_e_dove_l_avevo_lasciata(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, 1440, 700)
        pagina.add_init_script(
            "localStorage.setItem('officina.griglia.galleria', '230')")
        pagina.goto("http://prova/")
        pagina.wait_for_selector(".scheda img.arrivata")
        pagina.wait_for_timeout(900)
        griglia = pagina.locator(".griglia")
        griglia.evaluate("(zona) => zona.scrollTo({ top: Math.round((zona.scrollHeight - zona.clientHeight) * 0.8), behavior: 'instant' })")
        pagina.wait_for_timeout(600)
        prima = griglia.evaluate("(zona) => zona.scrollTop")
        assert prima > griglia.evaluate("(zona) => zona.clientHeight")
        numero = griglia.evaluate("""(zona) => { const z = zona.getBoundingClientRect();
            return [...zona.querySelectorAll('.scheda')].find((s) => s.getBoundingClientRect().top > z.top + 4).dataset.id; }""")
        scheda = pagina.locator(f'.scheda[data-id="{numero}"]')
        dove = scheda.bounding_box()["y"]
        scheda.locator("a.apri").evaluate("(collegamento) => collegamento.click()")
        pagina.wait_for_url("**/scatto/**")
        pagina.go_back()
        pagina.wait_for_selector(".scheda img.arrivata")
        pagina.wait_for_timeout(2000)
        assert abs(griglia.evaluate("(zona) => zona.scrollTop") - prima) <= 1
        assert abs(scheda.bounding_box()["y"] - dove) <= 1
        assert not [e for e in errori if "Failed to load resource" not in e], errori
        browser.close()


def test_un_video_di_cui_si_sente_solo_l_audio_non_copre_la_miniatura(cliente, tmp_path):
    if "libx265" not in av.codecs_available:
        pytest.skip("manca il codificatore H.265")
    file = tmp_path / "hevc.mp4"
    with av.open(str(file), "w") as fuori:
        traccia = fuori.add_stream("libx265", rate=12)
        traccia.width, traccia.height, traccia.pix_fmt = 160, 120, "yuv420p"
        traccia.options = {"x265-params": "log-level=error"}
        suono = fuori.add_stream("aac", rate=48000)
        for _ in range(24):
            tela = numpy.full((120, 160, 3), 90, dtype=numpy.uint8)
            for pacchetto in traccia.encode(av.VideoFrame.from_ndarray(tela, format="rgb24")):
                fuori.mux(pacchetto)
        for numero in range(90):
            pezzo = av.AudioFrame.from_ndarray(
                numpy.zeros((1, 1024), dtype=numpy.float32), format="fltp", layout="mono")
            pezzo.sample_rate, pezzo.pts = 48000, numero * 1024
            for pacchetto in suono.encode(pezzo):
                fuori.mux(pacchetto)
        for flusso in (traccia, suono):
            for pacchetto in flusso.encode():
                fuori.mux(pacchetto)
    with sync_api.sync_playwright() as p:
        browser, pagina, errori, chieste = _galleria(p, cliente)
        if pagina.evaluate("() => document.createElement('video').canPlayType('video/mp4; codecs=\"hvc1\"')"):
            browser.close()
            pytest.skip("questo browser legge già l'H.265")
        pagina.route("http://prova/originale/**",
                     lambda rotta: rotta.fulfill(status=200, body=file.read_bytes(),
                                                 headers={"content-type": "video/mp4"}))
        pagina.mouse.move(*_centri(pagina)[0])
        pagina.wait_for_timeout(1500)
        assert chieste
        assert pagina.locator(".griglia video").count() == 0
        assert not [e for e in errori if "Failed to load resource" not in e], errori
        browser.close()
