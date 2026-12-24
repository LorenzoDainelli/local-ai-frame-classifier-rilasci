from __future__ import annotations

import os

import pytest

from officina.archivio.database import uno
from officina.modello import etichette, sagome
from officina.web import live_sagome, proposte_sagome, seguire_sagome
from officina.web.strade import sagome as strada
from prove.test_ritocco_video import (  # noqa: F401
    apri,
    cartella,
    importato,
    sam3,
    turno_pulito,
)
from prove.test_sagome_live_nel_browser import FATTO, live  # noqa: F401
from prove.test_sagome_nel_browser import SCHERMI, _apri, _punto
from prove.test_sagome_sposta import _maschera
from prove.test_sagome_video_nel_browser import seguitore_nuovo  # noqa: F401

sync_api = pytest.importorskip("playwright.sync_api")


def _riempi(live) -> int:  # noqa: F811
    with live["archivio"].scrittura() as connessione:
        movimento = live_sagome.movimento_di(connessione, live["scatto"])
        nodo = etichette.di_scatto(connessione, live["scatto"])[0]["nodo_id"]
        for file_id, fotogramma in ((live["foto"], -1), (movimento, 0)):
            origine = sagome.salva(
                connessione, scatto_id=live["scatto"], file_id=file_id, nodo_id=nodo,
                maschera=_maschera(10, 10, 30, 30), come=sagome.MANO, fotogramma=fotogramma)
        for fotogramma in (1, 2):
            sagome.salva(connessione, scatto_id=live["scatto"], file_id=movimento, nodo_id=nodo,
                         maschera=_maschera(12, 10, 32, 30), come=sagome.SEGUITA,
                         fotogramma=fotogramma, origine_id=origine)
        sagome.segna_vuota(connessione, movimento, nodo, 3, origine)
        sagome.segna_assente(connessione, scatto_id=live["scatto"], file_id=movimento,
                             nodo_id=nodo, fotogramma=4)
    return movimento


def _conta(live, tabella: str) -> int:  # noqa: F811
    with live["archivio"].lettura() as connessione:
        return uno(connessione, f"SELECT count(*) AS n FROM {tabella}")["n"]


def test_toglie_foto_e_movimento_e_lascia_etichette_e_non_ce(live):  # noqa: F811
    _riempi(live)
    fuori = strada._togli_tutte(live["scatto"])
    assert fuori == {"tolte": 4, "sagome": []}
    assert _conta(live, "sagome") == _conta(live, "sagome_vuote") == 0
    assert _conta(live, "sagome_assenti") == 1
    with live["archivio"].lettura() as connessione:
        assert len(etichette.di_scatto(connessione, live["scatto"])) == 1
    assert strada._togli_tutte(live["scatto"])["tolte"] == 0


def test_se_il_seguito_non_si_ferma_non_toglie_niente(live, monkeypatch):  # noqa: F811
    movimento = _riempi(live)
    seguitore = seguire_sagome.SeguitoreDelleSagome()
    monkeypatch.setattr(seguire_sagome, "seguitore", seguitore)
    seguitore._chi = (movimento, 7)
    vera = seguitore.lascia_i_file
    monkeypatch.setattr(seguitore, "lascia_i_file", lambda quali: vera(quali, 0.1))
    with pytest.raises(strada.ErroreOfficina):
        strada._togli_tutte(live["scatto"])
    assert _conta(live, "sagome") == 4
    assert (movimento, 7) in seguitore._lasciati
    seguitore._chi = (movimento + 100, 7)
    assert vera([movimento], 0.1)
    assert (movimento + 100, 7) not in seguitore._lasciati


def test_una_sagoma_in_viaggio_dalla_foto_non_torna(monkeypatch):
    riportatore = live_sagome.Riportatore()
    monkeypatch.setattr(live_sagome, "QUIETE", 60.0)
    riportatore._richieste = {(1, 5): (2, "mano", b"", 0.0), (9, 5): (3, "mano", b"", 0.0)}
    riportatore.avvisa(20, 5, "prova")
    volta = riportatore.volta(1)
    riportatore.dimentica(1, 20)
    assert set(riportatore._richieste) == {(9, 5)}
    assert riportatore.volta(1) != volta and riportatore.volta(9) == 0
    assert riportatore.avviso(20, 5) is None


def test_lascia_anche_le_proposte(live, monkeypatch):  # noqa: F811
    lasciati = []
    monkeypatch.setattr(proposte_sagome.proponitore, "lascia_il_video", lasciati.append)
    movimento = _riempi(live)
    strada._togli_tutte(live["scatto"])
    assert set(lasciati) == {live["foto"], movimento}


@pytest.mark.parametrize("larga,alta", SCHERMI)
def test_il_tasto_chiede_e_poi_toglie(apri, live, larga, alta):  # noqa: F811
    cliente = apri()
    _riempi(live)
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={live['scatto']}")
        pagina.locator("#apri-sagome").click()
        pagina.wait_for_selector("#sg-live-striscia .sg-fg.utente")
        tasto = pagina.locator("#sg-togli-tutte")
        misure = tasto.bounding_box()
        assert misure["y"] + misure["height"] <= alta
        tasto.click()
        pagina.wait_for_selector(".finestrina[open]")
        testo = pagina.locator(".finestrina").inner_text()
        assert "questa foto live" in testo and "Sono 4" in testo
        pagina.wait_for_timeout(400)
        if os.environ.get("SCATTI_DELLE_PROVE"):
            pagina.screenshot(path=f"{os.environ['SCATTI_DELLE_PROVE']}/tutte{larga}.png")
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".finestrina", state="detached")
        assert pagina.locator(".sg-velo").count() == 1
        assert _conta(live, "sagome") == 4
        tasto.click()
        pagina.wait_for_selector(".finestrina[open]")
        pagina.locator(".finestrina [data-si]").click(delay=1900)
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Tolte 4 sagome')")
        assert _conta(live, "sagome") == 0
        pagina.wait_for_function(
            "() => !document.querySelector('#sg-live-striscia .utente, #sg-live-striscia .sicura')")
        assert not pagina.locator("#sg-togli").is_visible()
        tasto.click()
        pagina.wait_for_function("() => document.querySelector('#sg-stato')"
                                 ".textContent.startsWith('In questo scatto non ci sono')")
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.wait_for_function(FATTO)
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg.qui")
        tasto = pagina.locator("#sg-togli-tutte")
        tasto.click()
        pagina.wait_for_selector(".finestrina[open]")
        assert "È una sola" in pagina.locator(".finestrina").inner_text()
        pagina.locator(".finestrina [data-si]").click(delay=1900)
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Tolta una')")
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        assert not errori, errori
        browser.close()
    assert _conta(live, "sagome") == 0
