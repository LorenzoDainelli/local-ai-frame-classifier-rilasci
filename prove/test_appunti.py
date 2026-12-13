from __future__ import annotations

import pytest

from officina.programma import appunti, ponti


def test_fuori_da_windows_non_finge_di_aver_copiato(monkeypatch):
    monkeypatch.setattr(appunti.sys, "platform", "linux")
    with pytest.raises(appunti.AppuntiOccupati):
        appunti.copia("ciao")


@pytest.mark.parametrize("cattivo", [None, 3, b"byte", "x" * (appunti.MASSIMO + 1)])
def test_rifiuta_quello_che_non_e_testo_o_e_troppo(cattivo):
    with pytest.raises(ValueError):
        appunti.copia(cattivo)


def test_il_ponte_dice_se_ha_copiato(monkeypatch):
    scritti = []
    monkeypatch.setattr(appunti, "copia", scritti.append)
    ponte = ponti.PontePrincipale(object())
    assert ponte.copia_negli_appunti("Tempi delle pagine") == {"copiato": True}
    assert scritti == ["Tempi delle pagine"]


@pytest.mark.parametrize("guasto", [appunti.AppuntiOccupati, ValueError, OSError])
def test_il_ponte_dice_quando_non_ce_l_ha_fatta(monkeypatch, guasto):
    def rompi(testo):
        raise guasto
    monkeypatch.setattr(appunti, "copia", rompi)
    assert ponti.PontePrincipale(object()).copia_negli_appunti("x") == {"copiato": False}
