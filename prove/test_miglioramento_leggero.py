from __future__ import annotations

import html

import pytest
from fastapi.testclient import TestClient

from officina.miglioria import coda, preparazione, qualita
from officina.web import miglioramento as miglioramento_web

QUANTE_VOCI = 5000
QUANTE_IN_CODA = 450
QUANTE_FALLITE = 100
QUANTE_FERME = 100


def _riga_finta(n: int, stato: str) -> dict:
    return {"id": n, "file_id": n, "scatto_id": n, "stato": stato,
            "nome": f"finta-{n}.jpg", "genere": "foto", "prima": "640 × 480",
            "dopo": "3840 × 2880", "durata": "", "guasto": "non si apre",
            "motori": ""}


def _righe_finte(connessione, stato: str, quante: int) -> list[dict]:
    totali = {coda.IN_CODA: QUANTE_IN_CODA, coda.FALLITA: QUANTE_FALLITE,
              coda.IN_SCAMBIO: QUANTE_FERME, coda.DA_RIVEDERE: 30}
    base = {coda.IN_CODA: 1, coda.FALLITA: 10_001, coda.IN_SCAMBIO: 20_001,
            coda.DA_RIVEDERE: 30_001}
    if stato not in totali:
        return []
    return [_riga_finta(base[stato] + i, stato) for i in range(min(quante, totali[stato]))]


def _conti_finti(connessione) -> dict:
    return {coda.IN_CODA: QUANTE_IN_CODA, coda.IN_LAVORO: 0, coda.DA_RIVEDERE: 30,
            coda.IN_SCAMBIO: QUANTE_FERME, coda.APPROVATA: 0, coda.RIFIUTATA: 0,
            coda.FALLITA: QUANTE_FALLITE}


def _voci_finte(quante: int) -> list:
    fonti = list(qualita.NOMI_DELLE_FONTI)
    voti = list(qualita.NOMI_DEI_VOTI)
    generi = ["foto", "foto", "foto", qualita.SOLO_VIDEO, "live"]
    return [qualita.Voce(scatto_id=n, file_id=n, fonte=fonti[n % len(fonti)],
                         voto=voti[(n // 7) % len(voti)], lato=480 + n % 1700,
                         genere=generi[n % len(generi)]) for n in range(1, quante + 1)]


@pytest.fixture
def grande(archivio_pieno, monkeypatch):
    from officina.web import server

    voci = _voci_finte(QUANTE_VOCI)
    monkeypatch.setattr(preparazione, "e_pronto", lambda *argomenti: True)
    monkeypatch.setattr(miglioramento_web, "righe", _righe_finte)
    monkeypatch.setattr(coda, "conteggi", _conti_finti)
    monkeypatch.setattr(coda, "ultima_in_coda", lambda connessione: QUANTE_IN_CODA)
    monkeypatch.setattr(qualita, "tutte", lambda connessione: voci)
    monkeypatch.setattr(qualita, "quanti_nella_galleria", lambda connessione: len(voci))
    monkeypatch.setattr(qualita, "misura_chi_manca", lambda archivio, secondi=0.5: 0)
    monkeypatch.setattr(miglioramento_web, "quanto_manca", lambda archivio, connessione: None)
    return TestClient(server.app, client=("127.0.0.1", 51000))


ELEMENTI_PRIMA = 44049
TETTO_ALL_APERTURA = 2500


def _conta(pagina) -> int:
    return pagina.evaluate("document.querySelectorAll('*').length")


def _schede(pagina) -> int:
    return pagina.locator(".qa-scheda").count()


def _apri_veloce(p, cliente):
    from prove.test_ritocca_nel_browser import _apri

    browser, pagina, errori = _apri(p, cliente)
    pagina.route("http://prova/miniatura/**", lambda rotta: rotta.fulfill(status=404))
    return browser, pagina, errori


def _scorri_fino_in_fondo(pagina, quante, conta) -> int:
    fermo = 0
    for _ in range(3000):
        prima = conta()
        if prima >= quante or fermo > 20:
            break
        in_fondo = pagina.evaluate("""() => {
            const zona = document.querySelector('.zona-principale');
            zona.scrollTop += zona.clientHeight;
            return zona.scrollTop + zona.clientHeight >= zona.scrollHeight - 1;
        }""")
        pagina.wait_for_timeout(30)
        fermo = fermo + 1 if in_fondo and conta() == prima else 0
    return conta()


@pytest.fixture
def navigatore(grande):
    sync_api = pytest.importorskip("playwright.sync_api")

    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri_veloce(p, grande)
        pagina.goto("http://prova/miglioramento")
        pagina.wait_for_selector(".qa-scheda")
        pagina.wait_for_timeout(200)
        yield pagina, errori
        browser.close()


def test_la_pagina_html_ha_ancora_tutte_le_righe(grande):
    testo = html.unescape(grande.get("/miglioramento").text)
    for n in range(QUANTE_FALLITE):
        assert f"finta-{10_001 + n}.jpg" in testo
    for n in range(QUANTE_FERME):
        assert f"finta-{20_001 + n}.jpg" in testo
    for n in range(miglioramento_web.QUANTI_IN_CODA):
        assert f'action="/miglioramento/{1 + n}/togli"' in testo
    assert testo.count("<template data-a-pezzi>") == 3


def test_all_apertura_si_disegna_solo_quello_che_si_vede(navigatore):
    pagina, errori = navigatore
    elementi = _conta(pagina)
    assert elementi <= TETTO_ALL_APERTURA < ELEMENTI_PRIMA
    assert 0 < _schede(pagina) < QUANTE_VOCI // 10
    assert pagina.locator(".righe-coda li").count() < 60
    assert pagina.locator("[data-quanti]").inner_text() == "5.000 scatti con questi filtri"
    assert not errori, errori


def test_scorrendo_arrivano_tutte_le_schede_e_tutte_le_righe(navigatore):
    pagina, errori = navigatore
    assert _scorri_fino_in_fondo(pagina, QUANTE_VOCI, lambda: _schede(pagina)) == QUANTE_VOCI
    ultime = pagina.evaluate(
        "[...document.querySelectorAll('.qa-scheda')].slice(-2).map((s) => s.dataset.scatto)")
    assert ultime == [str(QUANTE_VOCI - 1), str(QUANTE_VOCI)]
    pagina.locator('[data-mg-scheda="rotte"]').click()
    pagina.evaluate("document.querySelector('.zona-principale').scrollTop = 0")
    fallite = pagina.locator('form[action^="/miglioramento/1"][action$="/rimetti"]')
    assert _scorri_fino_in_fondo(pagina, QUANTE_FALLITE, fallite.count) == QUANTE_FALLITE
    ferme = pagina.locator("#mg-ferme li")
    assert _scorri_fino_in_fondo(pagina, QUANTE_FERME, ferme.count) == QUANTE_FERME
    assert pagina.locator("template[data-a-pezzi]").count() == 1
    assert not errori, errori


def test_la_scheda_in_coda_mostra_tutte_le_righe(navigatore):
    pagina, errori = navigatore
    togli = pagina.locator('form[action$="/togli"]')
    assert togli.count() < 60
    pagina.locator('[data-mg-scheda="coda"]').click()
    quante = miglioramento_web.QUANTI_IN_CODA
    assert _scorri_fino_in_fondo(pagina, quante, togli.count) == quante
    assert "e altri 250" in pagina.locator("#mg-coda").inner_text()
    assert not errori, errori


def test_seleziona_tutti_vale_anche_per_le_schede_non_ancora_disegnate(navigatore):
    pagina, errori = navigatore
    pagina.locator("[data-tutti]").click()
    assert pagina.locator("[data-scelti]").inner_text() == "5.000 scelti"
    assert pagina.locator("[data-tutti]").inner_text() == "Togli la scelta"
    _scorri_fino_in_fondo(pagina, 600, lambda: _schede(pagina))
    assert pagina.locator(".qa-scheda.scelta-attiva").count() == _schede(pagina)
    assert pagina.locator('.qa-scheda .qa-spunta[aria-pressed="false"]').count() == 0
    pagina.locator("[data-tutti]").click()
    assert pagina.locator(".qa-scheda.scelta-attiva").count() == 0
    assert not errori, errori


def test_cambiare_filtro_ridisegna_dall_inizio_e_conta_giusto(navigatore):
    pagina, errori = navigatore
    _scorri_fino_in_fondo(pagina, 800, lambda: _schede(pagina))
    pagina.locator('[data-tipo="video"]').click()
    attesi = sum(1 for n in range(1, QUANTE_VOCI + 1) if n % 5 == 3)
    detto = f"{attesi:,} scatti con questi filtri".replace(",", ".")
    pagina.wait_for_function(
        "(detto) => document.querySelector('[data-quanti]').textContent === detto", arg=detto)
    assert 0 < _schede(pagina) < 800
    assert pagina.locator(".qa-scheda .qa-video").count() == _schede(pagina)
    assert pagina.locator(".qa-scheda").first.get_attribute("data-scatto") == "3"
    assert not errori, errori


def test_mentre_misura_la_griglia_non_torna_in_cima(grande, monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    from prove.test_ritocca_nel_browser import _apri

    monkeypatch.setattr(qualita, "quanti_nella_galleria", lambda connessione: QUANTE_VOCI + 10)
    monkeypatch.setattr(qualita, "misura_chi_manca", lambda archivio, secondi=0.5: 1)
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, grande)
        pagina.goto("http://prova/miglioramento")
        pagina.wait_for_selector(".qa-scheda")
        arrivate = _scorri_fino_in_fondo(pagina, 700, lambda: _schede(pagina))
        cima = pagina.evaluate("document.querySelector('.zona-principale').scrollTop")
        pagina.wait_for_timeout(1500)
        assert _schede(pagina) >= arrivate
        assert pagina.evaluate("document.querySelector('.zona-principale').scrollTop") >= cima - 1
        assert not errori, errori
        browser.close()
