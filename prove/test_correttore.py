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
