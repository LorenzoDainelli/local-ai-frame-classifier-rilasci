from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from officina import schermo, tasti

WEB = Path(__file__).resolve().parent.parent / "officina" / "web"


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


@pytest.mark.parametrize("scritto, atteso", [
    ("Ctrl+z", "Ctrl+Z"),
    ("Alt+Ctrl+K", "Ctrl+Alt+K"),
    ("Shift+a", "Shift+A"),
    ("Shift+?", "?"),
    ("Ctrl+Shift+]", "Ctrl+]"),
    ("+", "+"),
    ("Ctrl++", "Ctrl++"),
    ("Shift+ArrowLeft", "Shift+ArrowLeft"),
    ("Mouse4", "Mouse4"),
    ("è", "È"),
])
def test_ogni_combinazione_si_scrive_in_un_modo_solo(scritto, atteso):
    assert tasti.normalizza(scritto) == atteso


@pytest.mark.parametrize("scritto", ["", "Ctrl", "Ctrl+", "Super+A", "Ctrl+Ctrl+A", "A B", "x" * 80])
def test_le_combinazioni_strane_non_passano(scritto):
    with pytest.raises(tasti.TastoNonValido):
        tasti.normalizza(scritto)


def test_i_tasti_di_partenza_non_si_pestano_i_piedi():
    for zona in tasti.ZONE:
        usati = Counter(t for c in tasti.COMANDI if c.zona == zona for t in c.tasti)
        assert [t for t, n in usati.items() if n > 1] == [], zona
    for comando in tasti.COMANDI:
        assert comando.zona in tasti.ZONE
        assert [tasti.normalizza(t) for t in comando.tasti] == list(comando.tasti), comando.id


def test_ogni_comando_e_usato_dalle_pagine_e_le_pagine_usano_solo_comandi_veri():
    scritto = "\n".join(p.read_text(encoding="utf-8")
                        for p in [*WEB.glob("statici/js/*.js"), *WEB.glob("templates/*.html"),
                                  WEB / "strade" / "base.py"])
    zone = "|".join(tasti.ZONE)
    citati = set(re.findall(rf'"((?:{zone})\.[a-z_0-9]+)"', scritto))
    assert citati - set(tasti.PER_ID) == set()
    da_usare = {c.id for c in tasti.COMANDI if not c.fisso}
    assert da_usare - citati == set()


def test_nella_stessa_pagina_un_tasto_fa_una_cosa_sola():
    cambiati = tasti.cambia({}, "sagome.dopo", ["D", "Mouse5"])
    with pytest.raises(tasti.TastoNonValido, match="Fotogramma dopo"):
        tasti.cambia(cambiati, "sagome.prima", ["ArrowLeft", "D"])
    tolto = tasti.cambia(cambiati, "sagome.prima", ["ArrowLeft", "D"], togli_dagli_altri=True)
    assert tolto["sagome.dopo"] == ["Mouse5"]
    assert tolto["sagome.prima"] == ["ArrowLeft", "D"]
    assert tasti.cambia(cambiati, "etichetta.cuore", ["D"])["etichetta.cuore"] == ["D"]


def test_esc_e_i_comandi_fissi_non_si_toccano():
    with pytest.raises(tasti.TastoNonValido, match="riservato"):
        tasti.cambia({}, "sagome.dopo", ["Escape"])
    with pytest.raises(tasti.TastoNonValido, match="non si cambia"):
        tasti.cambia({}, "etichetta.numeri", ["X"])
    with pytest.raises(tasti.TastoNonValido, match="Mette o toglie il nodo con quel numero"):
        tasti.cambia({}, "etichetta.cuore", ["1"], togli_dagli_altri=True)


def test_tornare_ai_tasti_di_partenza_non_ruba_il_tasto_a_un_altro_senza_chiedere():
    cambiati = tasti.cambia({}, "sagome.dopo", ["ArrowLeft"], togli_dagli_altri=True)
    with pytest.raises(tasti.TastoNonValido, match="Fotogramma dopo"):
        tasti.cambia(cambiati, "sagome.prima", None)
    rimesso = tasti.cambia(cambiati, "sagome.prima", None, togli_dagli_altri=True)
    assert "sagome.prima" not in rimesso and rimesso["sagome.dopo"] == []


def test_tornare_ai_tasti_di_partenza_non_lascia_tracce():
    cambiati = tasti.cambia({}, "sagome.dopo", ["D"])
    assert tasti.cambia(cambiati, "sagome.dopo", None) == {}
    assert tasti.cambia({}, "sagome.dopo", ["ArrowRight", "Mouse5"]) == {}


def test_un_salvataggio_rovinato_non_rompe_niente():
    assert tasti.leggi_cambiati("non json") == {}
    assert tasti.leggi_cambiati('{"sagome.dopo": ["D", "Super+X"], "inventato": ["A"], '
                                '"etichetta.numeri": ["X"]}') == {"sagome.dopo": ["D"]}


def test_da_partenza_i_tasti_laterali_del_mouse_scorrono_le_sagome():
    assert tasti.MOUSE_INDIETRO in tasti.PER_ID["sagome.prima"].tasti
    assert tasti.MOUSE_AVANTI in tasti.PER_ID["sagome.dopo"].tasti


def test_cambiare_un_tasto_lo_salva_e_le_pagine_lo_ricevono(cliente, archivio_pieno):
    risposta = cliente.post("/api/tasti", json={"id": "sagome.dopo", "tasti": ["D"]})
    assert risposta.status_code == 200
    assert risposta.json()["tasti"]["sagome.dopo"] == ["D"]
    assert risposta.json()["cambiati"] == ["sagome.dopo"]
    pagina = cliente.get("/impostazioni").text
    assert '"sagome.dopo": ["D"]' in pagina
    assert 'id="dati-tasti-pagina"' in pagina


def test_un_conflitto_si_rifiuta_e_si_risolve_solo_se_chiesto(cliente):
    rifiutato = cliente.post("/api/tasti", json={"id": "sagome.dopo", "tasti": ["ArrowLeft"]},
                             headers={"Accept": "application/json"})
    assert rifiutato.status_code >= 400
    assert "Fotogramma prima" in rifiutato.json()["messaggio"]
    fatto = cliente.post("/api/tasti", json={"id": "sagome.dopo", "tasti": ["ArrowLeft"],
                                             "togli_dagli_altri": True})
    assert fatto.json()["tasti"]["sagome.prima"] == ["Mouse4"]
    da_capo = cliente.post("/api/tasti", json={"tutti_da_capo": True})
    assert da_capo.json()["cambiati"] == []
    assert da_capo.json()["tasti"]["sagome.prima"] == ["ArrowLeft", "Mouse4"]


@pytest.mark.parametrize("corpo", [
    {"id": "sagome.dopo", "tasti": "D"},
    {"id": "sagome.dopo", "tasti": [1]},
    {"id": "inventato", "tasti": ["D"]},
    ["sagome.dopo"],
])
def test_le_richieste_storte_non_scrivono_niente(cliente, archivio_pieno, corpo):
    assert cliente.post("/api/tasti", json=corpo).status_code >= 400
    assert archivio_pieno.impostazione("tasti_fisso") == ""


def test_i_tasti_non_si_scrivono_dalla_porta_delle_impostazioni(cliente):
    risposta = cliente.post("/api/impostazione", data={"chiave": "tasti_fisso", "valore": "{}"})
    assert risposta.status_code >= 400


def test_fisso_e_portatile_hanno_ciascuno_i_suoi(archivio_pieno):
    from officina.web.strade import base

    archivio_pieno.imposta("tasti_portatile", tasti.scrivi_cambiati({"sagome.dopo": ["D"]}))
    assert base.tasti_di_qui()["sagome.dopo"] == ["ArrowRight", "Mouse5"]
    segno = schermo.segna_dal_portatile(True)
    try:
        assert base.tasti_di_qui()["sagome.dopo"] == ["D"]
    finally:
        schermo.smetti(segno)
