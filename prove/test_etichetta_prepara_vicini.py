from __future__ import annotations

import threading
import types

import pytest

sync_api = pytest.importorskip("playwright.sync_api")


def _un_video_con_uno_dopo(cliente, partenza: int) -> tuple[dict, dict]:
    quale = partenza
    for _ in range(200):
        if quale is None:
            break
        pezzo = cliente.get(f"/api/officina/{quale}").json()
        dopo = pezzo["vicini"].get("dopo")
        if pezzo["scatto"]["genere"] == "video" and pezzo["scatto"]["principale"] is not None and dopo is not None:
            return pezzo, cliente.get(f"/api/officina/{dopo}").json()
        quale = dopo
    pytest.skip("nell'archivio di prova non c'è un video con uno scatto dopo")


def _un_video_che_il_browser_legge(dove) -> bytes:
    av = pytest.importorskip("av")
    import numpy as np

    with av.open(str(dove), "w", format="webm") as contenitore:
        traccia = contenitore.add_stream("libvpx", rate=25)
        traccia.width, traccia.height, traccia.pix_fmt = 320, 240, "yuv420p"
        for indice in range(50):
            dati = np.zeros((240, 320, 3), np.uint8)
            dati[:, : (indice * 6) % 320 + 1, 1] = 255
            for pacchetto in traccia.encode(av.VideoFrame.from_ndarray(dati, format="rgb24")):
                contenitore.mux(pacchetto)
        for pacchetto in traccia.encode():
            contenitore.mux(pacchetto)
    return dove.read_bytes()


def test_lo_scatto_vicino_si_prepara_prima_e_il_video_pronto_si_usa(archivio_pieno, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from officina.web.server import app
    from officina.web.strade import base
    from prove.test_etichetta_dove_eri import _apri, _partenza, _SubitoFatto

    monkeypatch.setattr(base, "threading", types.SimpleNamespace(
        Thread=_SubitoFatto, Lock=threading.Lock, Event=threading.Event))
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    video, dopo = _un_video_con_uno_dopo(cliente, _partenza(cliente))
    filmato = video["scatto"]["principale"]
    assert dopo["vicini"]["prima"] == video["scatto"]["id"]
    leggibile = _un_video_che_il_browser_legge(tmp_path / "prova.webm")

    with sync_api.sync_playwright() as p:
        browser, pagina, errori, _ = _apri(p, cliente)
        chieste = []
        pagina.route(f"http://prova/originale/{filmato}",
                     lambda rotta: rotta.fulfill(status=200, body=leggibile,
                                                 headers={"Content-Type": "video/webm", "Cache-Control": "no-store"}))
        pagina.on("request", lambda richiesta: chieste.append(richiesta.url.replace("http://prova", "")))
        pagina.add_init_script("""
            window.videoCreati = [];
            const crea = Document.prototype.createElement;
            Document.prototype.createElement = function (nome, ...resto) {
                const fatto = crea.call(this, nome, ...resto);
                if (String(nome).toLowerCase() === "video") window.videoCreati.push(fatto);
                return fatto;
            };
        """)
        pagina.goto(f"http://prova/officina?scatto={dopo['scatto']['id']}")
        pagina.wait_for_selector("#media", state="attached")
        pagina.wait_for_function(
            f"() => window.videoCreati.some((v) => v.getAttribute('src') === '/originale/{filmato}')")
        pagina.wait_for_timeout(500)
        preparate = list(chieste)
        gia_creati = pagina.evaluate("() => window.videoCreati.length")
        pagina.keyboard.press("ArrowLeft")
        pagina.wait_for_function(
            f"() => document.getElementById('media')?.getAttribute('src') === '/originale/{filmato}'")
        indice = pagina.evaluate(
            "() => window.videoCreati.indexOf(document.getElementById('media'))")
        pagina.wait_for_function("() => document.getElementById('media').readyState >= 2")
        assert not errori, errori
        browser.close()

    assert f"/originale/{filmato}" in preparate
    assert any(indirizzo.startswith(f"/fotogramma/{filmato}?") for indirizzo in preparate)
    assert 0 <= indice < gia_creati
