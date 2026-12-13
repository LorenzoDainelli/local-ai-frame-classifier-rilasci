from __future__ import annotations

import numpy
import pytest

from officina.archivio.database import tutti, uno
from officina.modello import etichette, sagome
from officina.ritocco import maschere
from prove import test_sagome_insieme_nel_browser as insieme
from prove.test_sagome_nel_browser import SCHERMI, _apri

sync_api = pytest.importorskip("playwright.sync_api")

apri = insieme.apri
cartella = insieme.cartella
importato = insieme.importato
pronto = insieme.pronto
sam3 = insieme.sam3
seguitore_nuovo = insieme.seguitore_nuovo
turno_pulito = insieme.turno_pulito


def _una_sagoma(pronto, nodo_id, fotogramma):
    with pronto["archivio"].scrittura() as connessione:
        misure = uno(connessione, "SELECT larghezza, altezza FROM file_media WHERE id = ?",
                     pronto["file_id"])
        larga, alta = int(misure["larghezza"]), int(misure["altezza"])
        piena = numpy.zeros((alta, larga), dtype=bool)
        piena[alta // 4:alta // 2, larga // 4:larga // 2] = True
        sagome.salva(connessione, scatto_id=pronto["scatto_id"], file_id=pronto["file_id"],
                     nodo_id=nodo_id, maschera=maschere.comprimi(piena, (0, 0), larga, alta),
                     come=sagome.MANO, fotogramma=fotogramma)


@pytest.mark.parametrize("larga,alta", SCHERMI)
def test_le_sagome_si_spostano_su_un_altro_nodo(apri, pronto, larga, alta):
    cliente = apri("Lentissimo")
    primo, secondo = pronto["nodi"]
    _una_sagoma(pronto, primo, 0)
    _una_sagoma(pronto, secondo, 0)
    _una_sagoma(pronto, secondo, 1)
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator("#pallino-sagome").click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        assert pagina.locator(".sg-riga-nodo").count() == 2
        assert pagina.locator("#sg-sposta").is_hidden()

        pagina.locator(f'[data-sg="sposta"][data-sg-nodo="{primo}"]').click()
        pagina.wait_for_selector("#sg-sposta:not([hidden])")
        assert "cosa_finta" in pagina.locator("#sg-sposta .sg-etichetta").text_content()
        pagina.wait_for_selector(f'[data-sg="sposta-su"][data-sg-nodo="{secondo}"]')
        assert pagina.locator(f'[data-sg="sposta-su"][data-sg-nodo="{primo}"]').count() == 0
        pagina.locator("#sg-sposta-cerca").fill("niente_di_simile")
        pagina.wait_for_selector(".sg-sposta-vuoto")
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector("#sg-sposta", state="hidden")
        assert pagina.locator(".sg-velo").count() == 1

        pagina.locator(f'[data-sg="sposta"][data-sg-nodo="{primo}"]').click()
        pagina.locator("#sg-sposta-cerca").fill("ALTRA")
        pagina.wait_for_selector(f'[data-sg="sposta-su"][data-sg-nodo="{secondo}"]')
        pagina.locator(f'[data-sg="sposta-su"][data-sg-nodo="{secondo}"]').click()
        domanda = pagina.locator(".sg-sposta-domanda").text_content()
        assert "«cosa_finta» su «altra_finta»" in domanda and "solo in questo scatto" in domanda
        pagina.locator('[data-sg="sposta-conferma"]').click()

        pagina.wait_for_function(
            "() => document.querySelectorAll('.sg-riga-nodo').length === 1"
            " && document.querySelector('#sg-nome').textContent === 'altra_finta'")
        assert pagina.locator(f'[data-sg="attiva-nodo"][data-sg-nodo="{primo}"]').count() == 0
        assert not errori, errori
        browser.close()

    with pronto["archivio"].lettura() as connessione:
        righe = sorted((r["chiave"], r["fotogramma"]) for r in tutti(
            connessione, "SELECT chiave, fotogramma FROM sagome WHERE scatto_id = ?",
            pronto["scatto_id"]))
        rimasti = {v["nodo_id"] for v in etichette.di_scatto(connessione, pronto["scatto_id"])}
    assert righe == [(secondo, 0), (secondo, 1)]
    assert rimasti == {secondo}
