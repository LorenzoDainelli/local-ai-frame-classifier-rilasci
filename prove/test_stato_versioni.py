from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def cliente(archivio_misurabile):
    from officina.programma import carta
    from officina.web.server import app

    def pulisci():
        tutta = carta.leggi()
        tutta.pop("aspetto", None)
        carta.scrivi(tutta)

    pulisci()
    yield TestClient(app, client=("127.0.0.1", 51000))
    pulisci()


def test_i_dettagli_tecnici_hanno_tutto_quello_che_stava_in_stato(cliente):
    import time

    scade = time.monotonic() + 20
    while "Ricalcola" not in (pagina := cliente.get("/impostazioni/dettagli")).text and time.monotonic() < scade:
        time.sleep(0.05)
    assert pagina.status_code == 200
    for punto in ('id="pagella"', 'id="salute"', 'id="guasto-modelli"', "Le copie del database",
                  'data-linguetta="albero"', 'data-linguetta="modelli"', 'data-linguetta="archivio"',
                  'class="st-tessere"', 'id="st-nodi-tutti"', 'id="ar-spazio"', "Tutti i numeri dell'archivio",
                  "La macchina", 'action="/archivio/ricalcola-spazio"', 'action="/impostazioni/copia"',
                  "st-semaforo", "In corso"):
        assert punto in pagina.text, punto
    for via in ("Laboratorio di misura", 'id="misura"', 'id="st-sistemare"', "Da sistemare ·"):
        assert via not in pagina.text, via


def test_stato_porta_ai_dettagli_tecnici_coi_suoi_parametri(cliente):
    risposta = cliente.get("/stato", follow_redirects=False)
    assert (risposta.status_code, risposta.headers["location"]) == (303, "/impostazioni?dettagli=1")
    risposta = cliente.get("/stato?liberati=3+GB", follow_redirects=False)
    assert risposta.headers["location"] == "/impostazioni?dettagli=1&liberati=3+GB"


def test_nel_menu_non_c_e_piu_stato_e_la_sezione_resta_chiusa(cliente):
    pagina = cliente.get("/impostazioni").text
    assert 'href="/stato"' not in pagina
    assert 'href="#dettagli"' in pagina
    assert '<details class="imp-dettagli" id="dettagli-tecnici">' in pagina
    assert 'id="pagella"' not in pagina


def test_da_sistemare_trova_quello_che_serve_e_niente_di_piu():
    from officina.web import stato_a_parole as parole

    sana = {
        "modelli": [{"titolo": "Uno", "in_casa": True, "a_cosa_serve": "x"}],
        "scaricamento": {"guasto": "", "sta_lavorando": False},
        "numeri": [("Scatti", 10), ("File non trovati sul disco", 0)],
        "copie": [{"quando": "ieri", "motivo": "chiusura", "peso": "1 MB"}],
        "capacita": [("Legge gli HEIC", True, "n"), ("Scrive gli AVIF", True, "n"), ("Scrive i WebP", False, "n")],
        "scritte": {"lavoro": {"guasto": ""}},
    }
    assert parole.da_sistemare(sana) == []

    malata = {**sana,
              "modelli": [{"titolo": f"M{i}", "in_casa": False, "a_cosa_serve": "x"} for i in range(5)],
              "numeri": [("Scatti", 10), ("File non trovati sul disco", 3)],
              "copie": [],
              "capacita": [("Legge gli HEIC", False, "senza, le foto dell'iPhone non si aprono")]}
    titoli = [cosa["titolo"] for cosa in parole.da_sistemare(malata)]
    assert titoli == ["Cinque modelli non sono in casa", "3 file non si trovano più sul disco",
                      "Non c'è ancora nessuna copia dell'archivio", "Questa macchina non legge gli HEIC"]
    assert "e altri due" in parole.da_sistemare(malata)[0]["testo"]
