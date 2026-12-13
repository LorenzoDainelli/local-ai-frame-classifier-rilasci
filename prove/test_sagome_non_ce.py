from __future__ import annotations

import sys

import numpy
import pytest

from officina.archivio.database import tutti
from officina.modello import nodi, sagome, sposta_sagome
from officina.ritocco import segui
from officina.web import seguire_sagome
from prove import sceglitore_finto
from prove import test_ritocco_video as nel_video
from prove import test_sagome_video as sv
from prove.test_sagome import _maschera
from prove.test_sagome_insieme import _ModelloFinto, _piena, _seguitore, _torcia_finta
from prove.test_seguito_a_blocchi import NUOVA, _film, _manuale, _seguita

apri = nel_video.apri
cartella = nel_video.cartella
importato = nel_video.importato
sam3 = nel_video.sam3
turno_pulito = nel_video.turno_pulito
pronto = sv.pronto
seguitore_nuovo = sv.seguitore_nuovo
JSON = sv.JSON
_nel_video = sv._nel_video
_preparato = sv._preparato
_sagoma = sv._sagoma
_aspetta = nel_video._aspetta


def _assente(quando: str = NUOVA) -> dict:
    return {"id": None, "assente": True, "manuale": True, "cambiata_il": quando}


def test_un_non_c_e_non_fa_da_partenza():
    assert segui.piano({5: _assente()}, {}, 20, dove=5).tratti == ()
    fatto = segui.piano({0: _manuale(0), 5: _assente()}, {}, 20, dove=0)
    assert all(tratto.da == 0 for tratto in fatto.tratti)
    assert 5 not in fatto.da_scrivere
    assert set(range(1, 20)) - {5} <= fatto.da_scrivere


def test_dopo_il_non_c_e_mancano_quelli_dopo_e_si_rifanno_da_soli():
    fatte = {f: _seguita(f, 0) for f in range(1, 5)}
    fatto = segui.piano({0: _manuale(0), 5: _assente()}, fatte, 20, dove=5)
    assert set(range(6, 20)) <= fatto.da_scrivere
    assert not set(range(1, 5)) & fatto.da_scrivere


def test_sam_riceve_una_maschera_vuota_dove_non_c_e(tmp_path, monkeypatch):
    finta = _torcia_finta()
    finta.zeros = lambda forma, dtype=None: numpy.zeros(forma, dtype=bool)
    finta.bool = bool
    monkeypatch.setitem(sys.modules, "torch", finta)

    modello = _ModelloFinto()
    scelte = {1: _piena(2), 6: None, 40: None}
    arrivati: list = []
    _seguitore(tmp_path, modello).segui(
        _film(), scelte, [segui.Tratto(1, 2, 20)],
        lambda indice, da, maschera, sicurezza: arrivati.append((indice, bool(maschera))),
        chiave="v")
    assert len(modello.aggiunte) == 1
    assert modello.riagganci == [(6, [1], False)]
    assert modello.giri == [(1, 5, False), (7, 13, False)]
    assert [indice for indice, _ in arrivati] == [2, 3, 4, 5, *range(7, 21)]
    assert all(c_e for indice, c_e in arrivati if indice < 6)
    assert not any(c_e for indice, c_e in arrivati if indice > 6)


def test_il_non_c_e_si_segna_toglie_la_sagoma_e_si_toglie(pronto):
    with pronto["archivio"].scrittura() as connessione:
        sagome.salva(connessione, scatto_id=pronto["scatto_id"], file_id=pronto["file_id"],
                     nodo_id=pronto["nodo"], maschera=_maschera(2, 2, 8, 8), come=sagome.SEGUITA,
                     fotogramma=3)
        sagome.segna_assente(connessione, scatto_id=pronto["scatto_id"],
                             file_id=pronto["file_id"], nodo_id=pronto["nodo"], fotogramma=3)
        assert not tutti(connessione, "SELECT id FROM sagome WHERE fotogramma = 3")
        assert list(sagome.assenti(connessione, pronto["file_id"], pronto["nodo"])) == [3]
        sagome.salva(connessione, scatto_id=pronto["scatto_id"], file_id=pronto["file_id"],
                     nodo_id=pronto["nodo"], maschera=_maschera(2, 2, 8, 8), come=sagome.MANO,
                     fotogramma=3)
        assert sagome.assenti(connessione, pronto["file_id"], pronto["nodo"]) == {}
        sagome.segna_assente(connessione, scatto_id=pronto["scatto_id"],
                             file_id=pronto["file_id"], nodo_id=pronto["nodo"], fotogramma=4)
        assert sagome.togli_assente(connessione, pronto["file_id"], 4, pronto["nodo"])
        assert not sagome.togli_assente(connessione, pronto["file_id"], 4, pronto["nodo"])
        with pytest.raises(sagome.SagomaSbagliata):
            sagome.segna_assente(connessione, scatto_id=pronto["scatto_id"],
                                 file_id=pronto["file_id"], nodo_id=pronto["nodo"],
                                 fotogramma=-1)


def test_lo_spostamento_porta_anche_il_non_c_e(pronto):
    with pronto["archivio"].scrittura() as connessione:
        altro = nodi.crea(connessione, "altro_finto")
        sagome.salva(connessione, scatto_id=pronto["scatto_id"], file_id=pronto["file_id"],
                     nodo_id=pronto["nodo"], maschera=_maschera(2, 2, 8, 8), come=sagome.MANO,
                     fotogramma=0)
        sagome.segna_assente(connessione, scatto_id=pronto["scatto_id"],
                             file_id=pronto["file_id"], nodo_id=pronto["nodo"], fotogramma=2)
        sagome.salva(connessione, scatto_id=pronto["scatto_id"], file_id=pronto["file_id"],
                     nodo_id=altro, maschera=_maschera(20, 2, 28, 8), come=sagome.MANO, fotogramma=2)
        assert sposta_sagome.sposta(connessione, pronto["scatto_id"], pronto["nodo"],
                                    altro) == 2
        assert list(sagome.assenti(connessione, pronto["file_id"], altro)) == [2]
        assert sagome.assenti(connessione, pronto["file_id"], pronto["nodo"]) == {}
        assert [r["fotogramma"] for r in tutti(
            connessione, "SELECT fotogramma FROM sagome WHERE chiave = ?", altro)] == [0]


def _corpo(dati, fotogramma) -> dict:
    return {"scatto_id": dati["scatto_id"], "file_id": dati["file_id"],
            "nodo_id": dati["nodo"], "fotogramma": fotogramma}


def test_dalla_pagina_il_non_c_e_si_segna_e_sam_lo_riceve(apri, pronto, sam3):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    quanti = preparato["quanti"]
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 0), headers=JSON)
    assert _aspetta_seguita(cliente, pronto)
    dati = cliente.post("/api/sagome/assente", json=_corpo(pronto, 2), headers=JSON).json()
    assert dati["assenti"] == [2]
    assert 2 not in {r["fotogramma"] for r in dati["fotogrammi"]}
    assert _aspetta_seguita(cliente, pronto)
    visto = _nel_video(cliente, pronto)
    assert visto["assenti"] == [2]
    assert 2 not in {r["fotogramma"] for r in visto["fotogrammi"]}
    giri = sceglitore_finto.seguiti(sam3)
    assert giri[-1]["vuoti"] == [2]
    assert {r["fotogramma"] for r in visto["fotogrammi"]} == set(range(quanti)) - {2}
    tolto = cliente.post("/api/sagome/assente/togli", json={**_corpo(pronto, 2), "segui": False},
                         headers=JSON).json()
    assert tolto["assenti"] == []
    sbagliato = cliente.post("/api/sagome/assente", json=_corpo(pronto, quanti), headers=JSON)
    assert sbagliato.status_code >= 400


def _aspetta_seguita(cliente, dati) -> bool:
    return _aspetta(lambda: _nel_video(cliente, dati)["seguita"]["stato"]
                    == seguire_sagome.SEGUITA)


def test_con_le_guide_sam_ripercorre_le_buone_e_si_riaggancia(tmp_path, monkeypatch):
    _con_la_torcia(monkeypatch)
    modello = _ModelloFinto()
    scelte = {1: _piena(2), 9: _piena(3), 15: _piena(4), 21: _piena(5)}
    arrivati: list[int] = []
    chi = _seguitore(tmp_path, modello)
    chi.segui(_film(), scelte, [segui.Tratto(21, 22, 40, (1, 9, 15))],
              lambda indice, *_: arrivati.append(indice), chiave="v")
    assert [a[0] for a in modello.aggiunte] == [1]
    assert [r[0] for r in modello.riagganci] == [9, 15, 21]
    assert arrivati == list(range(22, 41))


def test_all_indietro_con_le_guide_parte_dalla_piu_lontana_dopo(tmp_path, monkeypatch):
    _con_la_torcia(monkeypatch)
    modello = _ModelloFinto()
    scelte = {30: _piena(2), 40: _piena(3), 70: _piena(4)}
    arrivati: list[int] = []
    _seguitore(tmp_path, modello).segui(
        _film(), scelte, [segui.Tratto(30, 20, 29, (40, 70))],
        lambda indice, *_: arrivati.append(indice), chiave="v")
    assert [a[0] for a in modello.aggiunte] == [70]
    assert [r[0] for r in modello.riagganci] == [40, 30]
    assert arrivati == list(range(29, 19, -1))


def _con_la_torcia(monkeypatch) -> None:
    finta = _torcia_finta()
    finta.zeros = lambda forma, dtype=None: numpy.zeros(forma, dtype=bool)
    monkeypatch.setitem(sys.modules, "torch", finta)
