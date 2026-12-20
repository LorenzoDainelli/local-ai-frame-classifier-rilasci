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
    for sezione in ('id="gare"', 'id="misura"'):
        assert sezione in testo, sezione
    for traccia in ('href="/gara-motori"', 'id="lm-confronto"',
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


def test_il_miglioramento_porta_al_banco_senza_la_sfida(cliente):
    testo = cliente.get("/miglioramento", headers={"accept": "text/html"}).text
    assert 'id="riquadro-sfida"' not in testo and "/miglioramento/sfida" not in testo
    assert 'href="/banco-prove#gare"' in testo
    assert 'href="/gara-motori"' not in testo


_CONTI = {"persone": 0, "luoghi": 0, "da_guardare": 0, "senza_etichetta": 0, "da_rivedere": 0}


def test_nel_menu_il_banco_prove_sta_sotto_lo_stato(monkeypatch):
    from officina.web.strade import base

    assert base._DOVE_STA["banco-prove"] == "archivio"
    monkeypatch.setattr(base, "laboratorio_visibile", lambda: True)
    stanze = next(s for s in base.barra_di_navigazione("stato", 0, _CONTI) if s["chiave"] == "archivio")["stanze"]
    dove = [st["dove"] for st in stanze]
    assert dove.index("/banco-prove") == dove.index("/stato") + 1
    monkeypatch.setattr(base, "laboratorio_visibile", lambda: False)
    stanze = next(s for s in base.barra_di_navigazione("stato", 0, _CONTI) if s["chiave"] == "archivio")["stanze"]
    assert "/banco-prove" not in [st["dove"] for st in stanze]
    assert base.torna_a("/banco-prove#misura", "/") == "/banco-prove#misura"


def test_pesa_tutto_il_database_in_sottofondo(cliente):
    import time

    testo = cliente.get("/banco-prove", headers={"accept": "text/html"}).text
    assert 'id="peso-pesa"' in testo and 'id="peso-copia"' in testo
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
