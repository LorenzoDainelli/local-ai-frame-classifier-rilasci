from __future__ import annotations

import io
import threading

from PIL import Image

from officina.immagini import consegna


def _file_di(archivio, genere: str) -> tuple[int, int]:
    with archivio.lettura() as connessione:
        riga = connessione.execute(
            "SELECT f.id, f.scatto_id FROM file_media f JOIN scatti s ON s.id = f.scatto_id "
            "WHERE f.ruolo = 'principale' AND f.genere = ? ORDER BY f.id LIMIT 1",
            (genere,)).fetchone()
        return riga["id"], riga["scatto_id"]


def _cliente():
    from fastapi.testclient import TestClient

    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _lato(risposta) -> int:
    return max(Image.open(io.BytesIO(risposta.content)).size)


def test_il_lato_dello_schermo_va_a_gradini_e_ha_un_tetto():
    assert consegna.lato_dello_schermo(1) == consegna.PASSO_DELLO_SCHERMO
    assert consegna.lato_dello_schermo(1920) == 2048
    assert consegna.lato_dello_schermo(2048) == 2048
    assert consegna.lato_dello_schermo(2049) == 2304
    assert consegna.lato_dello_schermo(10 ** 6) == consegna.LATO_MASSIMO_DELLO_SCHERMO


def test_la_foto_arriva_a_misura_di_schermo_e_intera_per_lo_zoom(archivio_misurabile, monkeypatch):
    chiesti = []
    vera = consegna.con_la_luce

    def conta(percorso, lato):
        chiesti.append(lato)
        return vera(percorso, lato)

    monkeypatch.setattr(consegna, "con_la_luce", conta)
    file_id, _ = _file_di(archivio_misurabile, "immagine")
    cliente = _cliente()
    intera = cliente.get(f"/immagine/{file_id}?intera=1")
    assert intera.status_code == 200
    piccola = cliente.get(f"/immagine/{file_id}?lato=200&luce=1")
    assert piccola.status_code == 200
    assert chiesti == [None, consegna.PASSO_DELLO_SCHERMO]
    assert _lato(piccola) == min(consegna.PASSO_DELLO_SCHERMO, _lato(intera))


def test_la_foto_gia_preparata_non_si_rifa(archivio_misurabile, monkeypatch):
    chiesti = []
    vera = consegna.con_la_luce

    def conta(percorso, lato):
        chiesti.append(lato)
        return vera(percorso, lato)

    monkeypatch.setattr(consegna, "con_la_luce", conta)
    file_id, _ = _file_di(archivio_misurabile, "immagine")
    cliente = _cliente()
    prima = cliente.get(f"/immagine/{file_id}?lato=1000&luce=1")
    dopo = cliente.get(f"/immagine/{file_id}?lato=1000&luce=1")
    assert prima.content == dopo.content
    assert chiesti == [1024]


def test_due_richieste_insieme_preparano_la_foto_una_volta_sola():
    deposito = consegna.InMemoria(1024)
    entrata, via = threading.Event(), threading.Event()
    fatte = []

    def lenta():
        fatte.append(1)
        entrata.set()
        via.wait(5)
        return b"foto", "image/jpeg"

    risposte = []
    prima = threading.Thread(target=lambda: risposte.append(consegna.preparata(deposito, "k", lenta)))
    prima.start()
    assert entrata.wait(5)
    seconda = threading.Thread(target=lambda: risposte.append(consegna.preparata(deposito, "k", lenta)))
    seconda.start()
    via.set()
    prima.join(5)
    seconda.join(5)
    assert fatte == [1]
    assert risposte == [(b"foto", "image/jpeg")] * 2


def test_la_pagina_chiede_la_foto_a_misura_di_schermo_e_prepara_le_vicine(archivio_misurabile):
    file_id, scatto_id = _file_di(archivio_misurabile, "immagine")
    cliente = _cliente()
    senza = cliente.get(f"/scatto/{scatto_id}").text
    assert f'<img id="lastra-principale" fetchpriority="high" src="/immagine/{file_id}" alt="">' in senza
    cliente.cookies.set("lato_schermo", "1900")
    pagina = cliente.get(f"/scatto/{scatto_id}").text
    assert (f'src="/immagine/{file_id}?lato=2048&amp;luce=1" '
            f'data-intera="/immagine/{file_id}?intera=1"') in pagina
    with archivio_misurabile.lettura() as connessione:
        foto = {riga["id"] for riga in connessione.execute(
            "SELECT f.id FROM file_media f JOIN scatti s ON s.id = f.scatto_id "
            "WHERE f.ruolo = 'principale' AND s.genere != 'video'")}
    vicine = [int(numero) for numero in __import__("re").findall(
        r'data-prepara="/immagine/(\d+)\?lato=2048&amp;luce=1"', pagina)]
    assert vicine and set(vicine) <= foto - {file_id}


def test_un_biscotto_sbagliato_non_cambia_niente(archivio_misurabile):
    file_id, scatto_id = _file_di(archivio_misurabile, "immagine")
    cliente = _cliente()
    cliente.cookies.set("lato_schermo", "tanto")
    pagina = cliente.get(f"/scatto/{scatto_id}").text
    assert f'<img id="lastra-principale" fetchpriority="high" src="/immagine/{file_id}" alt="">' in pagina
    assert "lato=" not in "".join(__import__("re").findall(r'data-prepara="[^"]*"', pagina))


def test_nel_browser_la_foto_e_a_misura_le_vicine_si_preparano_e_lo_zoom_porta_l_intera(archivio_misurabile):
    import pytest

    sync_api = pytest.importorskip("playwright.sync_api")
    from prove.test_ritocca_nel_browser import _apri

    file_id, scatto_id = _file_di(archivio_misurabile, "immagine")
    cliente = _cliente()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        try:
            pagina.goto("http://prova/")
            lato = pagina.evaluate("Math.ceil(Math.max(screen.width, screen.height) * (devicePixelRatio || 1))")
            atteso = consegna.lato_dello_schermo(lato)
            pagina.goto(f"http://prova/scatto/{scatto_id}")
            pagina.wait_for_load_state("load")
            foto = pagina.locator("#lastra-principale")
            assert foto.get_attribute("src") == f"/immagine/{file_id}?lato={atteso}&luce=1"
            vicine = [s.get_attribute("data-prepara") for s in pagina.locator("[data-prepara]").all()]
            assert vicine
            pagina.wait_for_function(
                "(vicine) => vicine.every((v) => performance.getEntriesByType('resource').some((r) => r.name.endsWith(v)))",
                arg=vicine)
            foto.dblclick()
            pagina.wait_for_function(
                "(atteso) => document.getElementById('lastra-principale').getAttribute('src') === atteso",
                arg=f"/immagine/{file_id}?intera=1")
            assert errori == []
        finally:
            browser.close()


def test_dal_portatile_senza_misura_la_foto_non_arriva_intera(archivio_misurabile, monkeypatch):
    from officina import schermo
    from officina.modello import file_media
    from officina.web.strade import scatto as strada_scatto

    chiesti = []
    vera = consegna.con_la_luce

    def conta(percorso, lato):
        chiesti.append(lato)
        return vera(percorso, lato)

    monkeypatch.setattr(consegna, "con_la_luce", conta)
    file_id, _ = _file_di(archivio_misurabile, "immagine")
    with archivio_misurabile.lettura() as connessione:
        percorso = file_media.percorso_migliore(connessione, file_id)
    dal_fisso = strada_scatto._chiave_della_foto("abc", None, False, False)
    segno = schermo.segna_dal_portatile(True)
    try:
        strada_scatto._foto_per_browser(percorso, None)
        dal_portatile = strada_scatto._chiave_della_foto("abc", None, False, False)
    finally:
        schermo.smetti(segno)
    assert chiesti == [consegna.LATO_PER_GUARDARE]
    assert dal_portatile == dal_fisso


def test_senza_biscotto_la_pagina_si_corregge_alla_misura_dello_schermo(archivio_misurabile):
    import pytest

    sync_api = pytest.importorskip("playwright.sync_api")
    from prove.test_ritocca_nel_browser import _apri

    file_id, scatto_id = _file_di(archivio_misurabile, "immagine")
    cliente = _cliente()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        try:
            pagina.context.clear_cookies()
            pagina.goto(f"http://prova/scatto/{scatto_id}")
            pagina.wait_for_load_state("load")
            lato = pagina.evaluate("Math.ceil(Math.max(screen.width, screen.height) * (devicePixelRatio || 1))")
            assert pagina.locator("#lastra-principale").get_attribute("src") == f"/immagine/{file_id}?lato={lato}&luce=1"
            assert errori == []
        finally:
            browser.close()
