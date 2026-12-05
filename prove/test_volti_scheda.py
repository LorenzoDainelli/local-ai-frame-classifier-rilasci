from __future__ import annotations

import json
import sys
import types

import pytest

from officina.volti import insight
from officina.volti import scheda as scheda_mod
from officina.volti.rilevatore import Faccia


def _faccia(spostata=0.0, impronta=None):
    return Faccia((0.1 + spostata, 0.2, 0.3, 0.4), 0.9, 10.0,
                  impronta or [1.0, 0.0, 0.0])


def test_uguali_se_tutto_coincide_entro_gli_scarti():
    assert scheda_mod.perche_diverse([_faccia()], [_faccia(0.001)]) is None
    assert scheda_mod.perche_diverse([], []) is None


@pytest.mark.parametrize("dopo,motivo", [
    ([], "quanti"),
    ([_faccia(0.01)], "riquadro"),
    ([Faccia((0.1, 0.2, 0.3, 0.4), 0.8, 10.0, [1.0, 0.0, 0.0])], "sicurezza"),
    ([Faccia((0.1, 0.2, 0.3, 0.4), 0.9, 11.0, [1.0, 0.0, 0.0])], "nitidezza"),
    ([_faccia(impronta=[0.99, 0.14, 0.0])], "impronta"),
])
def test_diverse_dice_perche(dopo, motivo):
    assert scheda_mod.perche_diverse([_faccia()], dopo) == motivo


def test_la_somiglianza_minima_sposta_ogni_confronto_al_massimo_di_un_centesimo():
    distanza = (2 * (1 - scheda_mod.SOMIGLIANZA_MINIMA)) ** 0.5
    assert distanza <= 0.01 + 1e-12


def test_la_scheda_si_sceglie_solo_se_uguale_e_piu_veloce(tmp_path):
    posto = tmp_path / scheda_mod.FILE
    prova = scheda_mod.Prova(posto, "k")
    for _ in range(scheda_mod.PROVE + 1):
        assert not prova.decisa
        prova.segna([_faccia()], [_faccia()], 2.0, 1.0)
    assert prova.esito == scheda_mod.SCHEDA
    assert json.loads(posto.read_text())["esito"] == scheda_mod.SCHEDA
    assert scheda_mod.Prova(posto, "k").esito == scheda_mod.SCHEDA
    assert scheda_mod.Prova(posto, "altra").esito is None


def test_la_scheda_piu_lenta_non_si_usa(tmp_path):
    prova = scheda_mod.Prova(tmp_path / scheda_mod.FILE, "k")
    for _ in range(scheda_mod.PROVE + 1):
        prova.segna([_faccia()], [_faccia()], 1.0, 2.0)
    assert prova.esito == scheda_mod.PROCESSORE


def test_una_sola_differenza_basta_per_restare_sul_processore(tmp_path):
    prova = scheda_mod.Prova(tmp_path / scheda_mod.FILE, "k")
    prova.segna([_faccia()], [_faccia()], 2.0, 1.0)
    prova.segna([_faccia()], [], 2.0, 1.0)
    assert prova.esito == scheda_mod.PROCESSORE


class _Sessione:
    def __init__(self, fornitore, sposta):
        self.fornitore = fornitore
        self.sposta = sposta


def _motore_finto(monkeypatch, fornitori):
    finto = types.SimpleNamespace(
        __version__="1.24.1",
        get_available_providers=lambda: fornitori,
        SessionOptions=lambda: types.SimpleNamespace(),
        ExecutionMode=types.SimpleNamespace(ORT_SEQUENTIAL=1),
        InferenceSession=lambda posto, sess_options, providers: _Sessione(providers[0], 0.0))
    monkeypatch.setitem(sys.modules, "onnxruntime", finto)
    monkeypatch.setattr(insight, "cosa_manca", lambda _c: "")
    monkeypatch.setattr(scheda_mod, "chiave", lambda *a, **k: "k")
    return finto


def _rilevatore(tmp_path, monkeypatch, fornitori, scheda_diversa=False, scheda_rotta=False,
                solo_processore=False):
    _motore_finto(monkeypatch, fornitori)
    ril = insight.Rilevatore(tmp_path, solo_processore=solo_processore)
    ril.chi = []

    def guarda(immagine):
        sulla = ril._trova.fornitore == scheda_mod.FORNITORE
        ril.chi.append("scheda" if sulla else "processore")
        if sulla and scheda_rotta:
            raise RuntimeError("rotta")
        ril.conteggio.immagini += 1
        return [_faccia(0.05 if sulla and scheda_diversa else 0.0)]

    monkeypatch.setattr(ril, "_guarda", guarda)
    return ril


def test_senza_scheda_resta_tutto_sul_processore(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, ["CPUExecutionProvider"])
    ril.guarda(object())
    assert ril.chi == ["processore"] and not ril.sulla_scheda


def test_solo_processore_non_prova_neanche_la_scheda(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"],
                      solo_processore=True)
    for _ in range(3):
        ril.guarda(object())
    assert ril.chi == ["processore"] * 3 and not ril.sulla_scheda
    assert ril._prova is None and ril._sulla_scheda is None
    assert not (ril.casa / scheda_mod.FILE).exists()


def _orologio(monkeypatch, processore, scheda):
    passi = []
    for _ in range(1000):
        passi += [0.0, processore, 0.0, scheda]
    tempi = iter(passi)
    monkeypatch.setattr(insight.time, "perf_counter", lambda: next(tempi))


@pytest.mark.parametrize("processore,scheda,dopo", [(2.0, 1.0, "scheda"),
                                                    (1.0, 2.0, "processore")])
def test_durante_la_prova_si_tiene_il_processore_e_poi_decide_il_tempo(
        tmp_path, monkeypatch, processore, scheda, dopo):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"])
    _orologio(monkeypatch, processore, scheda)
    for _ in range(scheda_mod.PROVE + 1):
        assert ril.guarda(object())[0].riquadro[0] == pytest.approx(0.1)
    assert ril.conteggio.immagini == scheda_mod.PROVE + 1
    assert ril.chi[:2] == ["processore", "scheda"]
    assert json.loads((ril.casa / scheda_mod.FILE).read_text())["esito"] == dopo
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == [dopo]
    ril.spegni()
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == [dopo]


def test_risultati_diversi_tengono_il_processore_per_sempre(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"],
                      scheda_diversa=True)
    risposta = ril.guarda(object())
    assert risposta[0].riquadro[0] == pytest.approx(0.1)
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == ["processore"]
    ril.spegni()
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == ["processore"]


def test_una_scheda_che_si_rompe_lascia_il_lavoro_al_processore(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"],
                      scheda_rotta=True)
    assert len(ril.guarda(object())) == 1
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == ["processore"]
