from __future__ import annotations

from pathlib import Path

import pytest

from officina import descrittori
from officina.descrittori.grandi import Radio4


@pytest.fixture
def casa(monkeypatch):
    presenti = {"dinov3", "siglip2", "radio4"}
    monkeypatch.setitem(descrittori.SCHEDE, "radio4", Radio4.scheda)
    monkeypatch.setattr(descrittori, "in_casa", lambda nome, _: nome in presenti
                        or nome == "disegnato")
    return presenti


def test_con_radio4_in_casa_siglip2_non_fa_piu_impronte(casa):
    assert descrittori.superato_da("siglip2", Path(".")) == "radio4"
    assert "siglip2" not in descrittori.pronti(Path("."))
    assert "radio4" in descrittori.pronti(Path("."))


def test_senza_radio4_siglip2_resta_pronto(casa):
    casa.discard("radio4")
    assert descrittori.superato_da("siglip2", Path(".")) is None
    assert "siglip2" in descrittori.pronti(Path("."))


def test_radio4_sconosciuto_non_supera(monkeypatch):
    monkeypatch.delitem(descrittori.SCHEDE, "radio4", raising=False)
    monkeypatch.setattr(descrittori, "in_casa", lambda nome, _: True)
    assert descrittori.superato_da("siglip2", Path(".")) is None


def test_con_dinov3_in_casa_disegnato_non_fa_piu_impronte(casa):
    assert descrittori.superato_da("disegnato", Path(".")) == "dinov3"
    assert "disegnato" not in descrittori.pronti(Path("."))
    assert "dinov3" in descrittori.pronti(Path("."))


def test_senza_dinov3_disegnato_torna(casa):
    casa.discard("dinov3")
    assert descrittori.superato_da("disegnato", Path(".")) is None
    assert "disegnato" in descrittori.pronti(Path("."))


def test_di_disegnato_tolto_si_dice_che_torna_se_serve():
    from officina.descrittori import sgombero

    detto = sgombero.superate_a_parole("disegnato", {"impronte": 5, "da": "dinov3"})
    assert "DINOv3" in detto and "torna da solo" in detto and "vestiti" not in detto
