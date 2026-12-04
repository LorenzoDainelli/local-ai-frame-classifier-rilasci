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


def test_lo_stato_si_apre_con_tutto_dentro(cliente):
    pagina = cliente.get("/stato")
    assert pagina.status_code == 200
    for punto in ('id="pagella"', 'id="misura"', 'id="salute"', 'id="guasto-modelli"',
                  "Le copie del database", 'data-linguetta="albero"', 'class="st-tessere"',
                  'id="st-nodi-tutti"'):
        assert punto in pagina.text, punto
    for vecchio in ('class="st-b-lettera"', 'class="st-c-griglia"'):
        assert vecchio not in pagina.text, vecchio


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
