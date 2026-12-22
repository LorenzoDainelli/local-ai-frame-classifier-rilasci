from __future__ import annotations

import sys
import types

import numpy
import pytest

from officina.ritocco import memoria_pulita as mp
from officina.ritocco import segui
from prove.test_sagome_insieme import (
    ALTA,
    LARGA,
    _ModelloFinto,
    _piena,
    _seguitore,
    _torcia_finta,
)


def _quadrato(x: int, lato: int = 40) -> numpy.ndarray:
    fuori = numpy.zeros((mp.LATO, mp.LATO), dtype=bool)
    fuori[50:50 + lato, x:x + lato] = True
    return fuori


def test_i_limiti_crescono_con_la_distanza_e_servono_abbastanza_coppie():
    video = {f: _quadrato(20 + f) for f in range(30)}
    limiti = mp.limiti([video], piu_lontane=15)
    assert limiti[mp.TROPPO][:3] == [0.025, 0.05, 0.075]
    assert limiti[mp.TROPPO] == sorted(limiti[mp.TROPPO])
    assert limiti[mp.TROPPO][14] == limiti[mp.TROPPO][9] and limiti[mp.COPPIE][14] == 0
    assert mp.limiti([{f: video[f] for f in range(20)}]) is None
    assert mp.limiti([{f: video[f] for f in range(0, 30, 3)}]) is None
    assert mp.limiti([]) is None


def test_il_filtro_tiene_i_cambi_normali_e_scarta_i_salti():
    limiti = mp.limiti([{f: _quadrato(20 + f) for f in range(30)}])
    filtro = mp.Filtro(limiti, 0, _quadrato(20))
    assert filtro.entra(1, _quadrato(21))
    assert not filtro.entra(2, _quadrato(90))
    assert not filtro.entra(3, numpy.zeros((mp.LATO, mp.LATO), dtype=bool))
    assert filtro.entra(4, _quadrato(24))
    assert (filtro.tenute, filtro.tolte) == (2, 2)


def test_la_guida_davanti_e_la_prima_tua_sagoma_dopo_il_tratto():
    m, vuota = numpy.ones((4, 4), dtype=bool), numpy.zeros((4, 4), dtype=bool)
    scelte = {0: m, 10: m, 15: None, 20: m, 30: m}
    assert [f for _, f, _ in segui.guida_davanti(scelte, segui.Tratto(10, 11, 18))] == [20]
    assert [f for _, f, _ in segui.guida_davanti(scelte, segui.Tratto(20, 12, 19))] == [10]
    assert segui.guida_davanti(scelte, segui.Tratto(30, 31, 40)) == []
    assert segui.guida_davanti({10: m, 20: vuota}, segui.Tratto(10, 11, 18)) == []


class _ConLaMemoria(_ModelloFinto):

    max_cond_frames_in_attn = 4

    def __init__(self, salta=()):
        super().__init__()
        self.salta = set(salta)
        self.stato = None

    def init_state(self, *argomenti, **altro):
        self.stato = super().init_state(*argomenti, **altro)
        self.stato["output_dict_per_obj"] = {0: {"non_cond_frame_outputs": {}}}
        return self.stato

    def propagate_in_video(self, stato, **altro):
        for indice, visti, bassa, piena, punteggi in super().propagate_in_video(stato, **altro):
            for uscite in (stato["output_dict"], stato["output_dict_per_obj"][0]):
                uscite["non_cond_frame_outputs"][indice] = {}
            if indice in self.salta:
                bassa = numpy.roll(bassa, 20, axis=-1)
            yield indice, visti, bassa, bassa, punteggi


@pytest.fixture
def film(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    return types.SimpleNamespace(larghezza=LARGA, altezza=ALTA, quanti=60)


LIMITI = {mp.TROPPO: [0.2] * 32, mp.MANCA: [0.2] * 32}


def test_i_fotogrammi_sbagliati_escono_dalla_memoria_ma_restano_nel_risultato(tmp_path, film):
    modello = _ConLaMemoria(salta={8, 9, 14})
    arrivati = []
    _seguitore(tmp_path, modello).segui(
        film, {5: _piena(2)}, [segui.Tratto(5, 6, 20)], lambda f, *_: arrivati.append(f),
        opzioni={segui.MEMORIA_PULITA: LIMITI})
    assert arrivati == list(range(6, 21))
    for uscite in (modello.stato["output_dict"], modello.stato["output_dict_per_obj"][0]):
        assert not {8, 9, 14} & set(uscite["non_cond_frame_outputs"])
        assert {7, 10, 13, 15, 20} <= set(uscite["non_cond_frame_outputs"])


def test_a_blocchi_il_filtro_riparte_da_dove_era_arrivato(tmp_path, film, monkeypatch):
    nati = []
    vero = mp.Filtro

    def conta(*argomenti):
        nati.append(argomenti[1])
        return vero(*argomenti)

    monkeypatch.setattr(mp, "Filtro", conta)
    chi = _seguitore(tmp_path, _ConLaMemoria())
    for tratto in (segui.Tratto(5, 6, 20), segui.Tratto(5, 21, 40)):
        chi.segui(film, {5: _piena(2)}, [tratto], lambda *_: None, chiave="v",
                  opzioni={segui.MEMORIA_PULITA: LIMITI})
    assert nati == [5]


def test_la_guida_dal_futuro_arriva_a_sam_prima_di_partire_e_poi_torna_tutto_come_prima(
        tmp_path, film):
    modello = _ConLaMemoria()
    arrivati = []
    scelte = {5: _piena(2), 30: _piena(4), 50: _piena(6)}
    _seguitore(tmp_path, modello).segui(
        film, scelte, [segui.Tratto(5, 6, 20)], lambda f, *_: arrivati.append(f),
        opzioni={segui.GUIDA_DAVANTI: True})
    assert [a[0] for a in modello.aggiunte] == [5]
    assert [r[0] for r in modello.riagganci] == [30]
    assert modello.giri == [(30, 0, False), (5, 15, False)]
    assert arrivati == list(range(6, 21))
    assert modello.max_cond_frames_in_attn == 4
