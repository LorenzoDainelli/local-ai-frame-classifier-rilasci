from __future__ import annotations

import sys
import types

import numpy
import pytest

from officina.ritocco import correttore, segui, visti
from prove.test_sagome_insieme import (
    ALTA,
    LARGA,
    _ModelloFinto,
    _piena,
    _seguitore,
    _torcia_finta,
)

QUANTI = 12
SCELTE = {0: _piena(2), 6: _piena(4), 11: None}


def _filmato():
    return types.SimpleNamespace(larghezza=LARGA, altezza=ALTA, quanti=QUANTI)


def _segui(seguitore, opzioni, chiave="video", fermati=lambda: False) -> int:
    return seguitore.segui(_filmato(), dict(SCELTE), [segui.Tratto(0, 1, 5)],
                           lambda *_: None, fermati, chiave, opzioni)


@pytest.fixture
def giro(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    seguitore = _seguitore(tmp_path, _ModelloFinto())
    impara, agganci = [], []

    def finto(modello, stato, scelte, fermati):
        impara.append(sorted(scelte))
        return "imparato"

    monkeypatch.setattr(correttore, "impara", finto)
    monkeypatch.setattr(correttore, "aggancia", lambda modello, quale: agganci.append(quale))
    return seguitore, impara, agganci


def test_impara_solo_dalle_sagome_piene_e_al_massimo_da_quante_servono():
    piene = {f: _piena(1) for f in range(200)}
    scelte = correttore.scegli({**piene, 200: None, 201: numpy.zeros((ALTA, LARGA), dtype=bool)})
    assert len(scelte) == correttore.AL_MASSIMO and scelte[0] == 0 and scelte[-1] == 199
    assert correttore.scegli(SCELTE) == [0, 6]


def test_il_segno_cambia_se_cambia_una_sagoma():
    uguale = correttore.segno({f: None if m is None else m.copy() for f, m in SCELTE.items()})
    assert uguale == correttore.segno(SCELTE)
    assert correttore.segno({**SCELTE, 6: _piena(5)}) != uguale


def test_si_accende_solo_quando_serve_e_si_toglie_sempre(giro):
    seguitore, impara, agganci = giro
    assert _segui(seguitore, None) == 5
    assert impara == [] and agganci == []
    assert _segui(seguitore, {correttore.CORRETTORE: True}) == 5
    assert impara == [[0, 6, 11]] and agganci == ["imparato", None]
    assert seguitore._corregge is None
    assert _segui(seguitore, {correttore.CORRETTORE: True}) == 5
    assert len(impara) == 1


def test_non_riusa_un_seguito_fatto_senza_correttore(giro):
    seguitore, _, _ = giro
    con = {visti.VISTI: visti.opzione(0, [0, 6])}
    _segui(seguitore, con)
    prima = set(seguitore._riprese)
    _segui(seguitore, {**con, correttore.CORRETTORE: True})
    assert len(set(seguitore._riprese) - prima) == 1


def test_si_toglie_anche_se_il_seguito_si_guasta_o_si_ferma(giro, monkeypatch):
    seguitore, _, agganci = giro

    def guasto(*_, **__):
        raise RuntimeError("guasto")

    monkeypatch.setattr(seguitore, "_segui", guasto)
    with pytest.raises(RuntimeError):
        _segui(seguitore, {correttore.CORRETTORE: True})
    assert agganci == ["imparato", None] and seguitore._corregge is None
    assert _segui(seguitore, {correttore.CORRETTORE: True}, "altro", lambda: True) == 0
    assert agganci == ["imparato", None] and "altro" not in {c for c, _ in seguitore._correttori}


def test_il_prudente_taglia_solo_pezzi_spessi_e_non_lima_il_contorno():
    taglio = numpy.zeros((80, 80), dtype=bool)
    taglio[0:20, 20:60] = True
    taglio[20:70, 20] = True
    resta = correttore.solo_spessi(taglio, 60 * 60)
    assert resta[3:17, 23:57].all() and not resta[25:70].any()
    assert not (resta & ~taglio).any()


def test_il_prudente_da_un_taglio_per_ogni_prudenza_e_poi_si_toglie(giro, monkeypatch):
    seguitore, _, agganci = giro
    imparati, messi, arrivati = [], [], []
    prudente = correttore.Prudente([], (0.0, 2.0, 4.0))

    def impara_prudente(modello, stato, scelte, fermati, prudenze):
        imparati.append(prudenze)
        return prudente

    monkeypatch.setattr(correttore, "impara_prudente", impara_prudente)
    monkeypatch.setattr(correttore, "aggancia_prudente", lambda _, quale: messi.append(quale))
    monkeypatch.setattr(segui, "_ritagliate", lambda *_: (b"poco", b"medio", b"tanto"))
    opzioni = {correttore.PRUDENTE: (0.0, 2.0, 4.0)}
    fatti = seguitore.segui(_filmato(), dict(SCELTE), [segui.Tratto(0, 1, 5)],
                            lambda *voce: arrivati.append(voce), lambda: False, "video", opzioni)
    assert fatti == 5 and imparati == [(0.0, 2.0, 4.0)] and messi == [prudente]
    assert {voce[2] for voce in arrivati} == {b"medio"}
    assert {voce[4] for voce in arrivati} == {(b"poco", b"medio", b"tanto")}
    assert agganci == [None] and seguitore._prudente is None and seguitore._corregge is None


def test_il_prudente_dentro_corregge_sam_e_da_una_sagoma_sola(giro, monkeypatch):
    seguitore, _, agganci = giro
    imparati, arrivati = [], []
    prudente = correttore.Prudente([], (2.0,))

    def impara_prudente(modello, stato, scelte, fermati, prudenze):
        imparati.append(prudenze)
        return prudente

    monkeypatch.setattr(correttore, "impara_prudente", impara_prudente)
    monkeypatch.setattr(correttore, "aggancia_prudente", lambda *_: agganci.append("fuori"))
    fatti = seguitore.segui(_filmato(), dict(SCELTE), [segui.Tratto(0, 1, 5)],
                            lambda *voce: arrivati.append(voce), lambda: False, "video",
                            {correttore.DENTRO: 2.0})
    assert fatti == 5 and imparati == [(2.0,)] and agganci == [prudente, None]
    assert {len(voce) for voce in arrivati} == {4}
    assert seguitore._prudente is None and seguitore._corregge is None
