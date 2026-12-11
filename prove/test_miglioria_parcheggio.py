from __future__ import annotations


import pytest

from officina.miglioria import motori

QUI = "prove.test_miglioria_parcheggio"


class Volti:

    creati = 0
    pesa = 400

    def __init__(self, **_opzioni) -> None:
        type(self).creati += 1
        self.parcheggiato = 0
        self.spento = 0

    def parcheggia(self) -> int:
        self.parcheggiato += 1
        return self.pesa

    def spegni(self) -> None:
        self.spento += 1


class Rotto(Volti):

    def parcheggia(self) -> int:
        raise RuntimeError("niente RAM")


class Semplice:

    def __init__(self, **_opzioni) -> None:
        self.spento = 0

    def spegni(self) -> None:
        self.spento += 1


ELENCO = {"volti": f"{QUI}:Volti", "rotto": f"{QUI}:Rotto", "semplice": f"{QUI}:Semplice"}


@pytest.fixture
def accesi(monkeypatch):
    monkeypatch.setattr(motori, "_accesi", {})
    monkeypatch.setattr(motori, "_parcheggiati", {})
    monkeypatch.setattr(Volti, "creati", 0)
    monkeypatch.setattr(Rotto, "creati", 0)


def test_senza_l_idea_si_ricarica_ogni_volta(accesi):
    primo = motori.apri(ELENCO, "volti")
    secondo = motori.apri(ELENCO, "volti")
    assert primo is not secondo and Volti.creati == 2
    primo.spegni()
    assert primo.spento == 1 and primo.parcheggiato == 0
    assert motori.parcheggiati() == 0


def test_con_l_idea_resta_parcheggiato_e_torna_lo_stesso(accesi):
    primo = motori.apri(ELENCO, "volti", tieni=True)
    primo.spegni()
    assert motori.vero(primo).parcheggiato == 1 and motori.vero(primo).spento == 0
    assert motori.parcheggiati() == 400
    secondo = motori.apri(ELENCO, "volti", tieni=True)
    assert secondo is primo and Volti.creati == 1
    assert motori.parcheggiati() == 0


def test_fuori_dalla_stanza_accesa_non_si_parcheggia(monkeypatch):
    monkeypatch.setattr(motori, "_accesi", None)
    monkeypatch.setattr(motori, "_parcheggiati", {})
    motore = motori.apri(ELENCO, "volti", tieni=True)
    assert isinstance(motore, Volti)
    motore.spegni()
    assert motore.spento == 1 and motori.parcheggiati() == 0


def test_chi_non_sa_parcheggiarsi_si_spegne_come_prima(accesi):
    motore = motori.apri(ELENCO, "semplice", tieni=True)
    assert isinstance(motore, Semplice)
    motore.spegni()
    assert motore.spento == 1


def test_se_serve_ram_i_parcheggiati_si_spengono_davvero(accesi, monkeypatch):
    from officina.miglioria import seedvr2_blocchi

    monkeypatch.setattr(seedvr2_blocchi, "ram_libera", lambda: 900)
    motore = motori.apri(ELENCO, "volti", tieni=True)
    motore.spegni()
    assert motori.libera_per(500, 600) == 600
    assert motori.vero(motore).spento == 0
    assert motori.libera_per(500, None) is None
    assert motori.libera_per(700, 600) == 900
    assert motori.vero(motore).spento == 1 and motori.parcheggiati() == 0
    assert motori._accesi == {}
    nuovo = motori.apri(ELENCO, "volti", tieni=True)
    assert nuovo is not motore and Volti.creati == 2


def test_senza_parcheggiati_la_ram_resta_quella(accesi):
    assert motori.libera_per(700, 600) == 600


def test_un_parcheggio_che_si_rompe_spegne_il_motore(accesi):
    motore = motori.apri(ELENCO, "rotto", tieni=True)
    motore.spegni()
    assert motori.vero(motore).spento == 1
    assert motori.parcheggiati() == 0 and motori._accesi == {}


def test_spegni_tutti_spegne_anche_i_parcheggiati(accesi):
    motore = motori.apri(ELENCO, "volti", tieni=True)
    motore.spegni()
    motori.spegni_tutti()
    assert motori.vero(motore).spento == 1 and motori.parcheggiati() == 0
