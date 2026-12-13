from __future__ import annotations

import pytest

from officina.archivio.database import tutti, uno
from officina.modello import etichette, nodi, sagome
from officina.web import seguire_sagome
from prove import test_ritocco_video as nel_video
from prove.test_ritocco_lavoro import _file_di
from prove.test_sagome_nel_browser import SCHERMI, _apri, _pennellata

sync_api = pytest.importorskip("playwright.sync_api")

apri = nel_video.apri
cartella = nel_video.cartella
importato = nel_video.importato
sam3 = nel_video.sam3
turno_pulito = nel_video.turno_pulito


@pytest.fixture(autouse=True)
def seguitore_nuovo(monkeypatch):
    nuovo = seguire_sagome.SeguitoreDelleSagome()
    monkeypatch.setattr(seguire_sagome, "seguitore", nuovo)
    yield nuovo
    nuovo.lascia_tutto()
    nuovo.lavoro.aspetta_che_finisca(5.0)


@pytest.fixture
def pronto(importato):
    file_id = _file_di(importato, "giro.mp4")
    with importato.scrittura() as connessione:
        scatto_id = uno(connessione, "SELECT scatto_id FROM file_media WHERE id = ?",
                        file_id)["scatto_id"]
        nodo_id = nodi.crea(connessione, "cosa_finta")
        etichette.metti(connessione, scatto_id, nodo_id)
    return {"archivio": importato, "file_id": file_id, "scatto_id": scatto_id, "nodo": nodo_id}


def _qui(pagina) -> str:
    return pagina.locator("#sg-qui").text_content()


def _lascia_passare(cliente, rotta):
    richiesta = rotta.request
    risposta = cliente.request(richiesta.method, richiesta.url.replace("http://prova", ""),
                               content=richiesta.post_data_buffer,
                               headers={k: v.replace("http://prova", "http://testserver")
                                        for k, v in richiesta.headers.items() if k != "host"})
    rotta.fulfill(status=risposta.status_code, body=risposta.content,
                  headers={k: v for k, v in risposta.headers.items()
                           if k.lower() not in ("content-length", "content-encoding")})


@pytest.mark.parametrize("larga,alta", SCHERMI[:1])
def test_il_fotogramma_dopo_si_vede_senza_aspettare_il_salvataggio(apri, pronto, sam3,
                                                                   larga, alta):
    cliente = apri("Finto")
    trattenute = []
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.route("http://prova/api/sagome/salva", lambda rotta: trattenute.append(rotta))
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        assert _qui(pagina).startswith("1 di ")
        pagina.keyboard.press("b")
        _pennellata(pagina, (0.3, 0.3), (0.5, 0.5))

        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function(
            "() => document.querySelector('#sg-qui').textContent.startsWith('2 di ')",
            timeout=2000)
        assert len(trattenute) == 1
        with pronto["archivio"].lettura() as connessione:
            assert tutti(connessione, "SELECT id FROM sagome") == []

        pagina.keyboard.press("ArrowLeft")
        pagina.wait_for_function(
            "() => document.querySelector('#sg-qui').textContent.startsWith('1 di ')",
            timeout=2000)
        _pennellata(pagina, (0.6, 0.6), (0.7, 0.7))
        assert "Salvo la sagoma di prima" in pagina.locator("#sg-stato").text_content()

        _lascia_passare(cliente, trattenute.pop())
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent"
            ".startsWith('Salvata da sola')", timeout=10000)
        pagina.wait_for_selector(".sg-fg.utente")
        assert not errori, errori
        browser.close()
    with pronto["archivio"].lettura() as connessione:
        righe = [dict(r) for r in tutti(connessione, "SELECT fotogramma, come FROM sagome "
                                                     "WHERE come != ?", sagome.SEGUITA)]
    assert righe == [{"fotogramma": 0, "come": righe[0]["come"]}]


@pytest.mark.parametrize("larga,alta", SCHERMI[:1])
def test_x_segna_non_c_e_e_il_pulsante_lo_toglie(apri, pronto, sam3, larga, alta):
    cliente = apri("Finto")
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function(
            "() => document.querySelector('#sg-qui').textContent.startsWith('2 di ')")
        pagina.keyboard.press("x")
        pagina.wait_for_selector('.sg-fg.assente[data-fg="1"]')
        pagina.wait_for_function(
            "() => document.querySelector('#sg-qui').textContent.includes(\"non c'è\")")
        assert pagina.locator("#sg-non-ce").text_content() == "C'è"
        with pronto["archivio"].lettura() as connessione:
            assert list(sagome.assenti(connessione, pronto["file_id"], pronto["nodo"])) == [1]
        pagina.locator("#sg-non-ce").click()
        pagina.wait_for_function(
            "() => !document.querySelector('.sg-fg.assente')")
        assert pagina.locator("#sg-non-ce").text_content() == "Non c'è"
        assert not errori, errori
        browser.close()
    with pronto["archivio"].lettura() as connessione:
        assert sagome.assenti(connessione, pronto["file_id"], pronto["nodo"]) == {}
