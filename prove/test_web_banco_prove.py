from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def test_il_banco_prove_raccoglie_gare_e_misura(cliente):
    from officina.archivio import accesso

    gara_motori = accesso.aperto().dove.modelli / "gara-motori"
    senza = cliente.get("/banco-prove", headers={"accept": "text/html"}).text
    assert 'href="/gara-motori"' not in senza
    gara_motori.mkdir(parents=True, exist_ok=True)
    pagina = cliente.get("/banco-prove", headers={"accept": "text/html"})
    assert pagina.status_code == 200
    testo = pagina.text
    assert 'id="misura"' not in testo and "laboratorio di misura" not in testo.lower()
    for sezione in ('id="gare"',):
        assert sezione in testo, sezione
    for traccia in ('href="/gara-motori"',
                    'type="module" src="/statici/js/gara_video.js'):
        assert traccia in testo, traccia
    for tolta in ('id="velocita"', 'href="/gara-120"', "data-gara-120", "data-prova-veloce",
                  "prova_veloce.js", "gara dei 120", 'id="sfida"', "data-sfida-al-banco",
                  "SeedVR2 contro LucidFlux", "/miglioramento/sfida"):
        assert tolta not in testo, tolta
    assert not re.search(r'(src|href)=["\']https?://', testo)


def test_le_impostazioni_tengono_solo_le_scelte(cliente):
    testo = cliente.get("/impostazioni", headers={"accept": "text/html"}).text
    for via in ("data-gara-120", "data-gara-pelle", "data-gara-video", "data-prova-veloce",
                'src="/statici/js/gara_video.js', 'src="/statici/js/prova_veloce.js'):
        assert via not in testo, via
    assert 'data-chiave="miglioria_120_motore"' in testo or "miglioria_120_motore" in testo
    assert "gara dei 120" not in testo and "come dice la gara" not in testo
    assert 'href="/banco-prove"' in testo


def test_il_miglioramento_non_porta_al_banco_ne_alla_sfida(cliente):
    testo = cliente.get("/miglioramento", headers={"accept": "text/html"}).text
    assert 'id="riquadro-sfida"' not in testo and "/miglioramento/sfida" not in testo
    assert 'href="/banco-prove#gare"' not in testo
    assert 'href="/gara-motori"' not in testo


_CONTI = {"persone": 0, "luoghi": 0, "da_guardare": 0, "senza_etichetta": 0, "da_rivedere": 0}


def test_nel_menu_il_banco_prove_sta_sotto_l_albero(monkeypatch):
    from officina.web.strade import base

    assert base._DOVE_STA["banco-prove"] == "archivio"
    monkeypatch.setattr(base, "laboratorio_visibile", lambda: True)
    stanze = next(s for s in base.barra_di_navigazione("albero", 0, _CONTI) if s["chiave"] == "archivio")["stanze"]
    dove = [st["dove"] for st in stanze]
    assert dove.index("/banco-prove") == dove.index("/albero") + 1
    assert "/stato" not in dove
    monkeypatch.setattr(base, "laboratorio_visibile", lambda: False)
    stanze = next(s for s in base.barra_di_navigazione("albero", 0, _CONTI) if s["chiave"] == "archivio")["stanze"]
    assert "/banco-prove" not in [st["dove"] for st in stanze]
    assert base.torna_a("/banco-prove#misura", "/") == "/"


def test_pesa_tutto_il_database_in_sottofondo(cliente):
    import time

    testo = cliente.get("/banco-prove", headers={"accept": "text/html"}).text
    assert not any(f'id="{nome}"' in testo for nome in ("peso-pesa", "compatta-vai", "copie-vai"))
    partito = cliente.post("/api/peso-database").json()
    assert partito["stato"] in ("in corso", "fatto")
    scade = time.monotonic() + 30
    stato = partito
    while stato["stato"] != "fatto" and time.monotonic() < scade:
        time.sleep(0.05)
        stato = cliente.get("/api/peso-database").json()
    assert stato["stato"] == "fatto"
    assert stato["testo"].startswith("Peso di tutto il database")
    assert "letto per intero in" in stato["testo"]


def test_la_pesatura_non_cade_se_il_programma_si_chiude(monkeypatch):
    from officina.errori import ArchivioChiuso
    from officina.web.strade import banco_prove

    def chiuso(_archivio):
        raise ArchivioChiuso("chiuso")

    monkeypatch.setattr(banco_prove.peso_archivio, "pesa_tutto", chiuso)
    monkeypatch.setattr(banco_prove.accesso, "aperto", lambda: None)
    banco_prove._pesa()
    stato = banco_prove._stato_del_peso()
    assert stato["stato"] == "fatto"
    assert "si è chiuso" in stato["testo"]


def test_da_sistemare_si_misura_a_pezzi_dal_fisso_e_dallo_schermo(cliente):
    from officina.web import tempi

    tempi.azzera()
    pagina = cliente.get("/sistemare", headers={"accept": "text/html"})
    assert pagina.status_code == 200
    assert 'src="/statici/js/misura_pagina.js' in pagina.text and 'data-misura="sistemare"' in pagina.text
    misura = {"pagina": "sistemare", "caricata_ms": 1800, "blocchi_ms": 950, "blocchi": 7,
              "blocco_piu_lungo_ms": 400, "immagini": 312}
    assert cliente.post("/api/tempi/pagina", json=misura).json() == {"fatto": True}
    assert cliente.post("/api/tempi/pagina", json={**misura, "pagina": "altro"}).json() == {
        "fatto": False}
    assert cliente.post("/api/tempi/pagina", json={**misura, "blocchi": -1}).status_code == 422
    testo = tempi.resoconto("prova", quante=99)
    for pezzo in ("dentro da sistemare: copie, modelli e spazio", "dentro da sistemare: menu",
                  "dentro da sistemare: controlli da fare a mano",
                  "dentro da sistemare: pagina scritta",
                  "schermo da sistemare: caricata con 312 immagini · 1 · 1800",
                  "schermo da sistemare: disegno bloccato, 7 volte · 1 · 950",
                  "schermo da sistemare: il blocco più lungo · 1 · 400"):
        assert pezzo in testo, pezzo


def test_la_galleria_e_il_lavoro_si_misurano_a_pezzi(cliente):
    from officina.web import tempi

    tempi.azzera()
    assert cliente.get("/?ordine=data_giu", headers={"accept": "text/html"}).status_code == 200
    assert cliente.get("/lavoro", headers={"accept": "text/html"}).status_code == 200
    testo = tempi.resoconto("prova", quante=99)
    for pezzo in ("dentro galleria: conta degli scatti", "dentro galleria: primi scatti e doppioni",
                  "dentro galleria: voci dei nodi", "dentro galleria: voci delle persone",
                  "dentro galleria: gruppi", "dentro galleria: parti comuni",
                  "dentro galleria: pagina scritta",
                  "dentro lavoro: parti comuni", "dentro lavoro: conti della barra",
                  "dentro lavoro: quanti mancano all'intelligenza", "dentro lavoro: modelli in casa",
                  "dentro lavoro: tappe", "dentro lavoro: pagina scritta"):
        assert pezzo in testo, pezzo


def test_compatta_chiede_prima_la_stima_e_poi_dice_quanto_si_libera(cliente, monkeypatch):
    from officina.web.strade import banco_prove

    monkeypatch.setattr(banco_prove, "_compatta", {"stato": "mai", "testo": "", "si_puo": False})
    assert cliente.get("/api/compatta").json()["stato"] == "mai"
    prima = cliente.post("/api/compatta").json()
    assert prima["stato"] == "mai" and "Quanto si libera" in prima["testo"]
    stima = cliente.post("/api/compatta/stima").json()
    assert stima["stato"] == "stimato" and stima["testo"]
    assert cliente.get("/api/compatta").json() == stima
