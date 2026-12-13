from __future__ import annotations

import threading

from PIL import Image

from officina.web import lavori, seguire_sagome
from officina.web import ritocco as ritocco_web
from officina.web.strade import sagome as strade
from prove import test_ritocco_lavoro as base

_aspetta = base._aspetta
cartella = base.cartella
sam3 = base.sam3
strumento = base.strumento
turno_pulito = base.turno_pulito


def _acceso(strumento, sam3, cartella):
    al_clic = strumento()
    foto = cartella / "una.jpg"
    Image.new("RGB", (base.FOTO_LARGA, base.FOTO_ALTA), (10, 20, 30)).save(foto)
    assert al_clic.guarda(sam3, "foto", foto)["dove"] == "scheda"
    assert lavori.turno.chi is al_clic.lavoro
    return al_clic


def test_lasciare_la_pagina_libera_subito_la_scheda(strumento, sam3, cartella):
    al_clic = _acceso(strumento, sam3, cartella)
    assert al_clic.lascia_se_fermo()
    assert lavori.turno.chi is None and not al_clic.acceso
    assert not al_clic.lascia_se_fermo()


def test_mentre_segue_non_lascia_la_scheda(strumento, sam3, cartella):
    al_clic = _acceso(strumento, sam3, cartella)
    al_clic._seguendo = True
    try:
        assert not al_clic.lascia_se_fermo()
        assert lavori.turno.chi is al_clic.lavoro
    finally:
        al_clic._seguendo = False


def test_se_qualcuno_aspetta_e_sam_e_fermo_cede_la_scheda(strumento, sam3, cartella,
                                                         monkeypatch):
    monkeypatch.setattr(ritocco_web, "CEDE_SE_ASPETTANO", 0.3)
    monkeypatch.setattr(ritocco_web, "OGNI_QUANTO", 0.05)
    al_clic = _acceso(strumento, sam3, cartella)
    al_clic._sorveglia()
    miglioramento = lavori.Lavoro("miglioramento", scheda=True)
    presa = []
    attesa = threading.Thread(
        target=lambda: presa.append(lavori.turno.prendi(miglioramento, "miglioramento")))
    attesa.start()
    attesa.join(timeout=20)
    assert presa == [True] and lavori.turno.chi is miglioramento
    assert not al_clic.acceso
    lavori.turno.lascia(miglioramento)


def test_se_nessuno_aspetta_sam_tiene_la_scheda(strumento, sam3, cartella, monkeypatch):
    monkeypatch.setattr(ritocco_web, "CEDE_SE_ASPETTANO", 0.1)
    monkeypatch.setattr(ritocco_web, "OGNI_QUANTO", 0.05)
    al_clic = _acceso(strumento, sam3, cartella)
    al_clic._sorveglia()
    assert not _aspetta(lambda: not al_clic.acceso, entro=0.8)
    assert lavori.turno.chi is al_clic.lavoro


def test_la_strada_non_libera_mentre_le_sagome_si_seguono(monkeypatch):
    chiesto = []
    monkeypatch.setattr(ritocco_web.al_clic, "lascia_se_fermo", lambda: chiesto.append(1) or True)
    monkeypatch.setattr(seguire_sagome.seguitore, "sta_girando", lambda: True)
    assert strade._lascia_la_scheda() == {"lasciata": False} and not chiesto
    monkeypatch.setattr(seguire_sagome.seguitore, "sta_girando", lambda: False)
    assert strade._lascia_la_scheda() == {"lasciata": True} and chiesto == [1]
