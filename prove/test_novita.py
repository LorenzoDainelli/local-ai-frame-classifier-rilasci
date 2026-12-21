from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def carta_pulita():
    from officina.programma import carta

    prima = carta.leggi()
    tutta = dict(prima)
    for chiave in ("novita_lette", "cartella_dati", "aspetto"):
        tutta.pop(chiave, None)
    carta.scrivi(tutta)
    yield carta
    carta.scrivi(prima)


@pytest.fixture
def cliente(archivio, carta_pulita, tmp_path):
    from officina.web import server

    carta_pulita.aggiorna(cartella_dati=str(tmp_path))
    return TestClient(server.app, client=("127.0.0.1", 51000))


def test_il_file_delle_novita_e_in_ordine():
    from officina.programma import novita

    voci = novita.tutte()
    numeri = [voce["numero"] for voce in voci]
    assert numeri == sorted(set(numeri), reverse=True), "numeri unici, dal più nuovo"
    assert sum(1 for voce in voci if not voce["versione"]) <= 1, (
        "senza versione può restare solo quella che si sta costruendo")
    icone = open("officina/web/templates/_icone.html", encoding="utf-8").read()
    for voce in voci:
        assert voce["titolo"] and voce["semplice"] and voce["tecnico"], voce["numero"]
        for quale, testo in voce["semplice"]:
            assert f'"{quale}":' in icone, quale
            assert len(re.sub(r"<[^>]+>", "", testo)) < 260, testo


def test_alla_prima_installazione_non_compare_niente(carta_pulita):
    from officina.programma import novita

    assert novita.da_leggere() == []
    carta_pulita.comincia_da_zero()
    assert novita.lette() == novita.ultima()
    assert novita.da_leggere() == []


def test_chi_aveva_gia_il_programma_legge_le_ultime(carta_pulita, tmp_path):
    from officina.programma import novita

    carta_pulita.aggiorna(cartella_dati=str(tmp_path))
    nuove = novita.da_leggere()
    assert nuove and all(voce["numero"] > novita.PRIMA_DELLE_NOVITA for voce in nuove)
    novita.segna_lette()
    assert novita.da_leggere() == []


def test_il_nome_della_versione():
    from officina.programma import novita

    assert novita.nome_della_versione({"versione": "2.0.0-beta.28"}) == "beta 28"
    assert novita.nome_della_versione({"versione": "2.0.3"}) == "2.0.3"


def _velo_aperto(pagina: str) -> bool:
    velo = re.search(r'<div class="velo-novita" id="velo-novita"([^>]*)>', pagina)
    return bool(velo) and "hidden" not in velo.group(1) and 'data-da-sola="1"' in velo.group(1)


def test_la_fotina_si_presenta_su_ogni_pagina_finche_non_la_chiudi(cliente):
    prima = cliente.get("/").text
    assert _velo_aperto(prima)
    assert "Ciao! Da quando ci siamo visti" in prima

    for strada in ("/stato", "/impostazioni", "/", "/novita"):
        assert _velo_aperto(cliente.get(strada).text), strada
    assert "novita-carta" in cliente.get("/stato").text

    assert cliente.post("/api/novita/lette").json() == {"fatto": True}
    for strada in ("/", "/stato", "/impostazioni"):
        finita = cliente.get(strada).text
        assert 'id="velo-novita"' not in finita, strada
        assert "novita-carta" not in finita, strada


def test_la_fotina_si_apre_anche_sul_portatile_dopo_il_fisso(cliente):
    from fastapi.testclient import TestClient

    from officina.web import server

    dal_fisso = cliente.get("/").text
    dal_portatile = TestClient(server.app, client=("127.0.0.1", 51001)).get("/stato").text
    assert _velo_aperto(dal_fisso) and _velo_aperto(dal_portatile)


def test_non_resta_nessuna_memoria_di_novita_aperte_nel_processo():
    from officina.web.strade import base

    assert not hasattr(base, "_novita_aperte")


def test_la_voce_senza_versione_e_sempre_la_piu_nuova():
    from officina.programma import novita

    senza = [voce["numero"] for voce in novita.tutte() if not voce["versione"]]
    assert senza in ([], [novita.ultima()])


def test_la_pagina_delle_novita_le_tiene_tutte(cliente):
    from officina.programma import novita

    pagina = cliente.get("/novita").text
    for voce in novita.tutte():
        assert voce["titolo"].replace("'", "&#39;") in pagina
    assert 'href="/novita"' in cliente.get("/impostazioni").text
