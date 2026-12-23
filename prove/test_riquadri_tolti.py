from __future__ import annotations

import pytest

from officina import descrittori
from officina.apprendimento import proposte
from officina.descrittori import sgombero
from officina.impronte import motore as motore_impronte
from officina.modello import impronte as magazzino
from officina.programma import carta

DINO = descrittori.scheda("dinov3")
RADIO = descrittori.scheda("radio4")
CASELLE = [f"griglia_r{r:02d}c{c:02d}" for r in range(2) for c in range(3)]


def _metti(connessione, scatto, scheda, quali, fotogramma=0):
    for quale in quali:
        magazzino.scrivi(connessione, scatto, None, scheda.nome, scheda.versione, quale,
                         "griglia", (0.0, 0.0, 0.5, 0.5), [0.5] * 8, fotogramma=fotogramma)


def _quante(archivio, nome, riquadri):
    with archivio.lettura() as c:
        return c.execute("SELECT count(*) FROM impronte WHERE descrittore = ? "
                         "AND (inquadratura GLOB 'griglia_*') = ?", (nome, riquadri)).fetchone()[0]


@pytest.fixture
def mondo(archivio_pieno, monkeypatch):
    prima = carta.leggi()
    pulita = dict(prima)
    pulita.pop(sgombero.CHIAVE_CARTA, None)
    pulita.pop(sgombero.CHIAVE_DA_COMPATTARE, None)
    carta.scrivi(pulita)
    in_casa = {"dinov3": True}
    vero = descrittori.in_casa
    monkeypatch.setattr(descrittori, "in_casa",
                        lambda nome, dove: in_casa.get(nome, vero(nome, dove)))
    monkeypatch.setattr(sgombero, "RIQUADRI_ALLA_VOLTA", 4)
    with archivio_pieno.scrittura() as c:
        c.execute("DELETE FROM impronte")
        scatti = [riga[0] for riga in c.execute("SELECT id FROM scatti ORDER BY id").fetchall()]
        for scatto in scatti:
            for fotogramma in (0, 1):
                for scheda in (DINO, RADIO):
                    _metti(c, scatto, scheda, ["intera", "persona", "stretto", *CASELLE], fotogramma)
    yield archivio_pieno, scatti, in_casa
    carta.scrivi(prima)


def _togli(archivio, **altro):
    return sgombero.togli_i_riquadri(archivio, archivio.dove.modelli, **altro)


def test_si_tolgono_solo_i_riquadri_che_nessuno_usa(mondo):
    archivio, scatti, _ = mondo
    prima = {nome: _quante(archivio, nome, False) for nome in ("dinov3", "radio4")}
    dino = _quante(archivio, "dinov3", True)
    assert _togli(archivio) == len(scatti) * 2 * len(CASELLE)
    assert _quante(archivio, "radio4", True) == 0
    assert _quante(archivio, "dinov3", True) == dino
    assert {nome: _quante(archivio, nome, False) for nome in prima} == prima
    with archivio.lettura() as c:
        assert magazzino.quanti_da_fare(c, "radio4", RADIO.versione) == 0
        assert proposte.scegli_descrittore(c) == ("dinov3", DINO.versione)
    assert "riquadri" in sgombero.da_dire_superate(sgombero.RIQUADRI)
    assert carta.leggi()[sgombero.CHIAVE_DA_COMPATTARE] == [sgombero.RIQUADRI]
    assert _togli(archivio) == 0


def test_se_dinov3_manca_o_non_ha_finito_non_si_tocca_niente(mondo):
    archivio, scatti, in_casa = mondo
    tutti = _quante(archivio, "radio4", True)
    in_casa["dinov3"] = False
    assert _togli(archivio) == 0
    in_casa["dinov3"] = True
    with archivio.scrittura() as c:
        c.execute("DELETE FROM impronte WHERE descrittore = 'dinov3' AND scatto_id = ?", (scatti[0],))
    assert _togli(archivio) == 0
    assert _quante(archivio, "radio4", True) == tutti


def test_lo_scatto_senza_i_riquadri_di_dinov3_tiene_i_suoi(mondo):
    archivio, scatti, _ = mondo
    with archivio.scrittura() as c:
        c.execute("DELETE FROM impronte WHERE descrittore = 'dinov3' AND scatto_id = ? "
                  "AND inquadratura GLOB 'griglia_*'", (scatti[0],))
    _togli(archivio)
    assert _quante(archivio, "radio4", True) == 2 * len(CASELLE)


def test_se_si_ferma_a_meta_la_volta_dopo_finisce(mondo):
    archivio, scatti, _ = mondo
    volte = iter([False] * 3)
    tolte = _togli(archivio, fermata=lambda: next(volte, True))
    assert tolte == 12
    assert tolte + _togli(archivio) == len(scatti) * 2 * len(CASELLE)
    assert f"{len(scatti) * 2 * len(CASELLE)} impronte" in sgombero.da_dire_superate("riquadri")


def test_le_impronte_nuove_non_fanno_piu_i_riquadri_inutili(mondo):
    archivio, _, in_casa = mondo
    archivio.imposta("impronte_a_griglia", True)
    assert motore_impronte.Passata(archivio, "dinov3").a_griglia
    assert not motore_impronte.Passata(archivio, "radio4").a_griglia
    in_casa["dinov3"] = False
    assert motore_impronte.Passata(archivio, "radio4").a_griglia
