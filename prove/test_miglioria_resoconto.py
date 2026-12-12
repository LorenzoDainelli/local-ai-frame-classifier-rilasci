from __future__ import annotations

from officina.miglioria import coda, diario, lavoro, resoconto
from prove.test_miglioria import SCELTI, _gira, _metti, cartella, importato

__all__ = ["cartella", "importato"]


def test_ogni_file_lascia_una_riga_di_soli_numeri(importato):
    _metti(importato, "piccola.jpg")
    _gira(importato)

    [voce] = diario.leggi(importato.dove.radice)
    assert voce["cosa"] == "immagine"
    assert voce["esito"] == coda.DA_RIVEDERE
    assert voce["larghezza_dopo"] > voce["larghezza_prima"]
    for fase in ("fase_apri", "fase_volti", "fase_salva", "fase_totale"):
        assert isinstance(voce[fase], (int, float)), fase
    assert voce["secondi"] >= voce["fase_totale"]
    testo = str(voce)
    assert "piccola" not in testo and str(importato.dove.radice) not in testo


def test_anche_un_guasto_lascia_la_sua_riga(importato):
    _metti(importato, "piccola.jpg")

    def lancia(lavoro_da_fare, al_passo, ricorda):
        return {"guasto": "memoria_scheda_finita", "tipo": "OutOfMemoryError"}

    miglioratore = lavoro.Miglioratore(importato, lancia=lancia, motori_scelti=SCELTI)
    miglioratore.parti()
    assert miglioratore.lavoro.aspetta_che_finisca(30)

    [voce] = diario.leggi(importato.dove.radice)
    assert voce["esito"] == coda.FALLITA
    assert voce["guasto"] == "memoria_scheda_finita"
    assert voce["tipo"] == "OutOfMemoryError"


def test_il_diario_tiene_solo_gli_ultimi(tmp_path):
    for numero in range(diario.QUANTI + 5):
        diario.annota(tmp_path, {"ora": "01/01 00:00", "cosa": "immagine", "n": numero})
    voci = diario.leggi(tmp_path)
    assert len(voci) == diario.QUANTI
    assert voci[-1]["n"] == diario.QUANTI + 4


def test_i_dettagli_tecnici_non_dicono_nomi(importato):
    _metti(importato, "piccola.jpg")
    _gira(importato)
    diario.annota(importato.dove.radice, {"ora": "01/01 00:00", "cosa": "immagine",
                                          "esito": "da_rivedere", "motori": "nome strano.jpg"})

    testo = resoconto.testo(importato, {"sta_lavorando": False}, SCELTI, True)
    assert "Miglioramento · dettagli tecnici" in testo
    assert "Diario (ultimi 2 file):" in testo
    assert "Medie foto riuscite: file 2" in testo
    assert "da_rivedere 1" in testo
    assert "piccola" not in testo and "strano" not in testo
    assert str(importato.dove.radice) not in testo


def test_la_pagina_ha_il_tasto_e_la_strada_risponde(archivio_pieno):
    from fastapi.testclient import TestClient

    from officina.web import server
    from prove.test_qualita import _pulisci_l_aspetto

    _pulisci_l_aspetto()
    try:
        cliente = TestClient(server.app, client=("127.0.0.1", 51000))
        pagina = cliente.get("/miglioramento")
        assert pagina.status_code == 200
        assert "data-mg-copia" in pagina.text
        risposta = cliente.get("/api/miglioramento/resoconto")
        assert risposta.status_code == 200
        assert risposta.headers["cache-control"] == "no-store"
        assert risposta.json()["testo"].startswith("Miglioramento · dettagli tecnici")
    finally:
        _pulisci_l_aspetto()
