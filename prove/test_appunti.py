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


class _Finto:
    def __init__(self, apre=True, metti=True):
        self.fatto: list = []
        self.apre, self.metti = apre, metti
        self.memoria = None

    def CreateWindowExW(self, *argomenti):
        self.fatto.append(("crea", argomenti[1]))
        return 77

    def DestroyWindow(self, finestra):
        self.fatto.append(("distruggi", finestra))
        return True

    def OpenClipboard(self, finestra):
        self.fatto.append(("apri", finestra))
        return self.apre

    def EmptyClipboard(self):
        return True

    def SetClipboardData(self, formato, blocco):
        self.fatto.append(("metti", formato))
        return blocco if self.metti else 0

    def CloseClipboard(self):
        self.fatto.append(("chiudi",))
        return True

    def GlobalAlloc(self, modo, misura):
        self.memoria = bytearray(misura)
        return 5

    def GlobalLock(self, blocco):
        return 9

    def GlobalUnlock(self, blocco):
        return True

    def GlobalFree(self, blocco):
        return 0


class _Ctypes:
    def __init__(self, finto):
        self.finto = finto

    def memmove(self, dove, dati, misura):
        self.finto.memoria[:misura] = dati


def _su_windows(monkeypatch, finto):
    monkeypatch.setattr(appunti.sys, "platform", "win32")
    monkeypatch.setattr(appunti, "_funzioni", lambda: (_Ctypes(finto), finto, finto))
    monkeypatch.setattr(appunti, "ATTESA", 0)


def test_apre_gli_appunti_con_una_finestra_sua_e_poi_la_chiude(monkeypatch):
    finto = _Finto()
    _su_windows(monkeypatch, finto)
    appunti.copia("Tempi")
    assert finto.fatto == [("crea", "STATIC"), ("apri", 77), ("metti", appunti.TESTO_UNICODE),
                           ("chiudi",), ("distruggi", 77)]
    assert bytes(finto.memoria) == "Tempi\0".encode("utf-16-le")


@pytest.mark.parametrize("finto", [_Finto(apre=False), _Finto(metti=False)])
def test_se_windows_rifiuta_lo_dice_e_chiude_la_finestra(monkeypatch, finto):
    _su_windows(monkeypatch, finto)
    with pytest.raises(appunti.AppuntiOccupati):
        appunti.copia("Tempi")
    assert finto.fatto[-1] == ("distruggi", 77)
