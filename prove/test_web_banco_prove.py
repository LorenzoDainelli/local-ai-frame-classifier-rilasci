from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def test_il_banco_prove_raccoglie_gare_velocita_sfida_e_misura(cliente):
    from officina.archivio import accesso

    gara_motori = accesso.aperto().dove.modelli / "gara-motori"
    senza = cliente.get("/banco-prove", headers={"accept": "text/html"}).text
    assert 'href="/gara-motori"' not in senza
    gara_motori.mkdir(parents=True, exist_ok=True)
    pagina = cliente.get("/banco-prove", headers={"accept": "text/html"})
    assert pagina.status_code == 200
    testo = pagina.text
    for sezione in ('id="gare"', 'id="velocita"', 'id="sfida"', 'id="misura"'):
        assert sezione in testo, sezione
    for traccia in ('href="/gara-120"', 'href="/gara-motori"',
                    "data-prova-veloce-avvia", "data-sfida-al-banco", 'id="lm-confronto"',
                    'type="module" src="/statici/js/gara_video.js',
                    'type="module" src="/statici/js/prova_veloce.js'):
        assert traccia in testo, traccia
    assert not re.search(r'(src|href)=["\']https?://', testo)


def test_le_impostazioni_tengono_solo_le_scelte(cliente):
    testo = cliente.get("/impostazioni", headers={"accept": "text/html"}).text
    for via in ("data-gara-120", "data-gara-pelle", "data-gara-video", "data-prova-veloce",
                'src="/statici/js/gara_video.js', 'src="/statici/js/prova_veloce.js'):
        assert via not in testo, via
    assert 'data-chiave="miglioria_120_motore"' in testo or "miglioria_120_motore" in testo
    assert 'href="/banco-prove#gare"' in testo
    assert 'href="/banco-prove"' in testo


def test_il_miglioramento_tiene_la_sfida_e_porta_al_banco(cliente):
    testo = cliente.get("/miglioramento", headers={"accept": "text/html"}).text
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
