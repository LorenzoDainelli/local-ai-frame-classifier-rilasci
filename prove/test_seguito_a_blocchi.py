from __future__ import annotations

import sys
import types

from officina.ritocco import segui
from prove.test_sagome_insieme import _ModelloFinto, _piena, _seguitore, _torcia_finta

LARGA, ALTA = 40, 20
VECCHIA = "2026-01-01T10:00:00Z"
NUOVA = "2026-01-01T11:00:00Z"


def _manuale(numero: int, quando: str = VECCHIA) -> dict:
    return {"id": numero, "manuale": True, "cambiata_il": quando}


def _buona(numero: int) -> dict:
    return {"id": 1000 + numero, "manuale": False, "cambiata_il": NUOVA}


def _seguita(numero: int, origine: int, **altro) -> dict:
    return {"id": 5000 + numero, "origine_id": origine, "cambiata_il": VECCHIA,
            "controllata": 0, "buona": 1, **altro}


def test_la_prima_volta_segue_solo_cento_fotogrammi_dopo_la_sagoma():
    fatto = segui.piano({1: _manuale(1)}, {}, 300, dove=1)
    assert fatto.tratti == (segui.Tratto(1, 2, 100), segui.Tratto(1, 0, 0))
    assert fatto.da_scrivere == frozenset({0, *range(2, 101)})
    assert fatto.mancano == 299 - 100 and fatto.prossimo == 101
    assert fatto.da_togliere == ()


def test_corretto_il_21_si_rifa_solo_dal_22_e_le_buone_restano():
    ancore = {1: _manuale(1), **{f: _buona(f) for f in range(2, 21)}, 21: _manuale(21, NUOVA)}
    fatte = {0: _seguita(0, 1), **{f: _seguita(f, 1) for f in range(22, 300)}}
    fatto = segui.piano(ancore, fatte, 300, dove=21)
    assert fatto.tratti == (segui.Tratto(21, 22, 121, (1, 9, 15)),)
    assert fatto.da_scrivere == frozenset(range(22, 122))
    assert set(fatto.da_togliere) == {5000 + f for f in range(22, 300)}
    assert fatto.mancano == 278 - 100 and fatto.prossimo == 122


def test_le_buone_in_mezzo_non_fanno_rifare_niente():
    ancore = {1: _manuale(1), 10: _buona(10)}
    fatte = {0: _seguita(0, 1), **{f: _seguita(f, 1) for f in range(2, 50) if f != 10}}
    fatto = segui.piano(ancore, fatte, 50, dove=10)
    assert fatto.tratti == () and fatto.mancano == 0 and fatto.prossimo is None


def test_la_sagoma_cambiata_dopo_fa_rifare_le_sue_seguite():
    fatte = {f: _seguita(f, 1) for f in range(2, 10)}
    fatto = segui.piano({1: _manuale(1, NUOVA)}, fatte, 10, dove=1)
    assert fatto.tratti == (segui.Tratto(1, 2, 9), segui.Tratto(1, 0, 0))
    assert set(fatto.da_togliere) == {5000 + f for f in range(2, 10)}


def test_una_non_buona_si_rifa_all_indietro_dalla_sagoma_dopo():
    ancore = {1: _manuale(1), 30: _manuale(30)}
    fatte = {0: _seguita(0, 1), **{f: _seguita(f, 1) for f in range(2, 30)},
             **{f: _seguita(f, 30) for f in range(31, 40)}}
    fatte[15] = _seguita(15, 1, controllata=1, buona=0)
    fatto = segui.piano(ancore, fatte, 40, dove=15)
    assert fatto.tratti == (segui.Tratto(30, 15, 15),)
    assert fatto.da_togliere == (5015,)


def test_una_non_buona_venuta_da_dopo_non_rimbalza_avanti():
    ancore = {1: _manuale(1), 30: _manuale(30)}
    fatte = {0: _seguita(0, 1), **{f: _seguita(f, 1) for f in range(2, 20)},
             **{f: _seguita(f, 30) for f in range(20, 30)},
             **{f: _seguita(f, 30) for f in range(31, 40)}}
    fatte[25] = _seguita(25, 30, controllata=1, buona=0)
    assert segui.piano(ancore, fatte, 40, dove=25).tratti == ()


def test_dove_la_sagoma_sparisce_non_si_rifa_all_infinito():
    fatte = {f: _seguita(f, 1) for f in range(2, 10)}
    fatte[5] = {"id": None, "origine_id": 1, "cambiata_il": VECCHIA}
    fatte[0] = {"id": None, "origine_id": 1, "cambiata_il": VECCHIA}
    assert segui.piano({1: _manuale(1)}, fatte, 10, dove=1).tratti == ()
    rifatto = segui.piano({1: _manuale(1, NUOVA)}, fatte, 10, dove=1)
    assert 5 in rifatto.da_scrivere and None not in rifatto.da_togliere


def test_fino_in_fondo_prende_tutto():
    fatto = segui.piano({1: _manuale(1)}, {}, 300, dove=1, blocco=None)
    assert fatto.da_scrivere == frozenset(range(300)) - {1}
    assert fatto.mancano == 0 and fatto.prossimo is None


def test_piu_avanti_nel_video_scrive_anche_quelli_che_deve_attraversare():
    fatto = segui.piano({1: _manuale(1)}, {}, 300, dove=250)
    assert fatto.tratti == (segui.Tratto(1, 2, 299),)
    assert fatto.mancano == 1 and fatto.prossimo == 0


def test_dalla_tua_sagoma_si_rifanno_prima_le_vicine_da_tutte_e_due_le_parti():
    ancore = {1: _manuale(1), **{f: _buona(f) for f in range(2, 21)}, 30: _manuale(30, NUOVA)}
    fatte = {f: _seguita(f, 100) for f in range(21, 30)}
    fatte.update({f: _seguita(f, 1) for f in range(31, 600)})
    ancore[100] = _manuale(100)
    fatto = segui.piano(ancore, fatte, 600, dove=30)
    assert set(range(21, 30)) <= fatto.da_scrivere
    assert set(range(31, 60)) <= fatto.da_scrivere


def test_i_passaggi_insieme_tengono_separati_avanti_e_indietro():
    scelte = {7: {5: _piena(2)}, 9: {5: _piena(20)}}
    tratti = {7: [segui.Tratto(5, 6, 10), segui.Tratto(5, 0, 4)], 9: [segui.Tratto(5, 6, 8)]}
    piani = segui.passaggi_dei_tratti(tratti, scelte)
    assert [(p.da, p.inizio, p.fine, sorted(p.tratti)) for p in piani] == [
        (5, 6, 10, [7, 9]), (5, 0, 4, [7])]


def _film(quanti: int = 300) -> types.SimpleNamespace:
    return types.SimpleNamespace(larghezza=LARGA, altezza=ALTA, quanti=quanti)


def _segui(chi, film, scelte, tratti, chiave="v") -> list[int]:
    arrivati: list[int] = []
    chi.segui(film, scelte, tratti, lambda indice, *_: arrivati.append(indice), chiave=chiave)
    return arrivati


def test_il_blocco_dopo_riparte_da_dove_era_arrivato(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    modello = _ModelloFinto()
    chi, film, scelte = _seguitore(tmp_path, modello), _film(), {1: _piena(2)}
    assert _segui(chi, film, scelte, [segui.Tratto(1, 2, 101)]) == list(range(2, 102))
    assert _segui(chi, film, scelte, [segui.Tratto(1, 102, 201)]) == list(range(102, 202))
    assert len(modello.aggiunte) == 1
    assert modello.giri == [(1, 100, False), (102, 99, False)]


def test_all_indietro_riparte_anche_lui(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    modello = _ModelloFinto()
    chi, film, scelte = _seguitore(tmp_path, modello), _film(), {100: _piena(2)}
    assert _segui(chi, film, scelte, [segui.Tratto(100, 50, 99)]) == list(range(99, 49, -1))
    assert _segui(chi, film, scelte, [segui.Tratto(100, 0, 49)]) == list(range(49, -1, -1))
    assert modello.giri == [(100, 50, True), (49, 49, True)] and len(modello.aggiunte) == 1


def test_avanti_e_indietro_dalla_stessa_sagoma_usano_lo_stesso_stato(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    modello = _ModelloFinto()
    chi, film, scelte = _seguitore(tmp_path, modello), _film(), {10: _piena(2)}
    _segui(chi, film, scelte, [segui.Tratto(10, 11, 20)])
    assert _segui(chi, film, scelte, [segui.Tratto(10, 0, 9)]) == list(range(9, -1, -1))
    assert len(modello.aggiunte) == 1
    assert modello.giri == [(10, 10, False), (10, 10, True)]


def test_senza_chiave_o_con_sagoma_diversa_si_riparte_da_capo(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    modello = _ModelloFinto()
    chi, film = _seguitore(tmp_path, modello), _film()
    _segui(chi, film, {1: _piena(2)}, [segui.Tratto(1, 2, 101)], chiave=None)
    _segui(chi, film, {1: _piena(2)}, [segui.Tratto(1, 102, 201)], chiave=None)
    _segui(chi, film, {1: _piena(2)}, [segui.Tratto(1, 2, 11)])
    _segui(chi, film, {1: _piena(3)}, [segui.Tratto(1, 12, 21)])
    assert len(modello.aggiunte) == 4
    assert [giro[0] for giro in modello.giri] == [1, 1, 1, 1]


def test_rifare_fotogrammi_gia_passati_riparte_da_capo(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    modello = _ModelloFinto()
    chi, film, scelte = _seguitore(tmp_path, modello), _film(), {1: _piena(2)}
    _segui(chi, film, scelte, [segui.Tratto(1, 2, 101)])
    assert _segui(chi, film, scelte, [segui.Tratto(1, 50, 60)]) == list(range(50, 61))
    assert len(modello.aggiunte) == 2


def test_spegnere_dimentica_le_riprese(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    modello = _ModelloFinto()
    chi, film, scelte = _seguitore(tmp_path, modello), _film(), {1: _piena(2)}
    _segui(chi, film, scelte, [segui.Tratto(1, 2, 11)])
    assert chi._riprese
    chi._modello = None
    chi.spegni()
    assert chi._riprese == {}


def test_le_riprese_tenute_sono_poche(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    chi, film = _seguitore(tmp_path, _ModelloFinto()), _film()
    for x in range(segui.RIPRESE + 3):
        _segui(chi, film, {1: _piena(x)}, [segui.Tratto(1, 2, 5)])
    assert len(chi._riprese) == segui.RIPRESE


def test_la_pagina_segue_a_blocchi_grandi_come_il_fisso():
    import re
    from pathlib import Path

    testo = (Path(__file__).resolve().parents[1] / "officina" / "web" / "statici" / "js" / "sagoma.js").read_text(encoding="utf-8")
    trovato = re.search(r"^const BLOCCO_DEL_SEGUITO = (\d+);$", testo, re.MULTILINE)
    assert trovato and int(trovato.group(1)) == segui.BLOCCO


def test_le_guide_sono_prima_le_correzioni_tue_poi_le_buone_ben_distanziate():
    ancore = {1: _manuale(1), **{f: _buona(f) for f in range(2, 21)}, 21: _manuale(21),
              40: _manuale(40)}
    assert segui.scegli_guide(ancore, 21, False) == (1, 9, 15)
    assert segui.scegli_guide(ancore, 21, True) == (40,)
    assert segui.scegli_guide({5: _manuale(5)}, 5, False) == ()
    vicine = {f: _buona(f) for f in range(10, 14)}
    assert segui.scegli_guide({**vicine, 20: _manuale(20)}, 20, False) == (13,)


def test_le_guide_non_usano_i_non_c_e():
    ancore = {20: _manuale(20), 30: {"id": None, "assente": True, "manuale": True,
                                     "maschera": b""}, 60: _manuale(60)}
    assert segui.scegli_guide(ancore, 60, False) == (20,)


def test_le_guide_stanno_solo_dietro_e_entro_mezzo_blocco():
    ancore = {f: _manuale(f) for f in (100, 140, 151, 170, 200)}
    assert segui.scegli_guide(ancore, 150, False) == (100, 140)
    assert segui.scegli_guide(ancore, 150, True) == (170, 200)
    assert segui.scegli_guide(ancore, 149, False) == (100, 140)
    assert segui.scegli_guide({**ancore, 99: _manuale(99)}, 150, False) == (100, 140)


def test_senza_puntini_toglie_le_stelline_e_chiude_i_buchini(monkeypatch):
    import numpy

    from prove.test_sagome_insieme import _Tensore

    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    bassa = numpy.full((1, 1, 32, 32), -5.0, dtype=numpy.float32)
    bassa[0, 0, 4:20, 4:20] = 5.0
    bassa[0, 0, 10, 10] = -5.0
    bassa[0, 0, 28, 28] = 5.0
    bassa[0, 0, 2:4, 26:28] = 5.0
    pulita = numpy.asarray(segui.senza_puntini(bassa.view(_Tensore)))
    sopra = pulita[0, 0] > 0
    assert sopra[4:20, 4:20].all()
    assert not sopra[28, 28] and not sopra[2:4, 26:28].any()
    assert sopra.sum() == 16 * 16


def test_senza_puntini_lascia_stare_un_oggetto_piccolo_da_solo(monkeypatch):
    import numpy

    from prove.test_sagome_insieme import _Tensore

    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    bassa = numpy.full((1, 1, 32, 32), -5.0, dtype=numpy.float32)
    bassa[0, 0, 5:7, 5:7] = 5.0
    pulita = numpy.asarray(segui.senza_puntini(bassa.view(_Tensore)))
    assert (pulita[0, 0] > 0).sum() == 4
