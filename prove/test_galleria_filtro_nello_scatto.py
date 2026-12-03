from __future__ import annotations

import re

import pytest

from officina.modello import scatti
from officina.modello.scatti import Filtro
from prove.test_ritocca_nel_browser import _apri

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def cliente(archivio_pieno):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _cuori_a_salti(archivio) -> tuple[list[int], list[int]]:
    with archivio.scrittura() as connessione:
        tutti = scatti.soli_numeri(connessione, Filtro())
        if len(tutti) < 3:
            pytest.skip("servono almeno tre scatti")
        scelti = tutti[::2]
        for scatto_id in scelti:
            scatti.metti_cuore(connessione, scatto_id)
    return tutti, scelti


def test_dallo_scatto_filtrato_avanti_e_indietro_restano_nel_filtro(cliente, archivio_pieno):
    tutti, scelti = _cuori_a_salti(archivio_pieno)
    for posto, scatto_id in enumerate(scelti):
        pagina = cliente.get(f"/scatto/{scatto_id}?cuore=1").text
        frecce = {verso: (int(numero), coda) for numero, coda, verso
                  in re.findall(r'href="/scatto/(\d+)([^"]*)" data-sfoglia="(-1|1)"', pagina)}
        attesi = {}
        if posto > 0:
            attesi["-1"] = (scelti[posto - 1], "?cuore=1")
        if posto + 1 < len(scelti):
            attesi["1"] = (scelti[posto + 1], "?cuore=1")
        assert frecce == attesi
        for verso, vicino in (("prima", posto - 1), ("dopo", posto + 1)):
            if 0 <= vicino < len(scelti):
                assert f'const {verso} = "/scatto/{scelti[vicino]}?cuore=1";' in pagina


def test_dalla_galleria_filtrata_lo_scatto_si_apre_col_filtro(cliente, archivio_pieno):
    tutti, scelti = _cuori_a_salti(archivio_pieno)
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/?cuore=1")
        pagina.wait_for_selector(".griglia a.apri", state="attached")
        indirizzi = pagina.eval_on_selector_all(".griglia a.apri", "els => els.map(e => e.getAttribute('href'))")
        assert sorted(indirizzi) == sorted(f"/scatto/{n}?cuore=1" for n in scelti)
        pagina.locator(".griglia a.apri").first.click()
        pagina.wait_for_url(re.compile(r"/scatto/\d+\?cuore=1$"))
        if len(scelti) > 1:
            pagina.keyboard.press("ArrowRight" if pagina.locator(".ft-freccia-dopo").count() else "ArrowLeft")
            pagina.wait_for_url(re.compile(r"/scatto/\d+\?cuore=1$"))
            aperto = int(re.search(r"/scatto/(\d+)", pagina.url).group(1))
            assert aperto in scelti
        assert not errori, errori
        browser.close()
