from __future__ import annotations

from pathlib import Path

from officina.miglioria import coda, lavoro
from officina.miglioria import motori as motori_mg
from prove.test_miglioria import SCELTI, _metti, _riga


def _versione_finta(lavoro_da_fare, al_passo, ricorda):
    Path(lavoro_da_fare["uscita"]).write_bytes(f"versione di {motori_mg.SEEDVR2}".encode())
    return {"fatto": {"larghezza": 1663, "altezza": 1247,
                      "motori": [{"nome": motori_mg.SEEDVR2, "versione": "x"}]}}


def _gira(archivio, lancia, pronti: bool) -> lavoro.Miglioratore:
    miglioratore = lavoro.Miglioratore(archivio, lancia=lancia, motori_scelti=SCELTI)
    assert miglioratore.parti()
    assert miglioratore.lavoro.aspetta_che_finisca(60)
    assert not miglioratore.lavoro.guasto, miglioratore.lavoro.guasto
    return miglioratore


def _fatta_solo_da_seedvr2(archivio):
    _metti(archivio, "piccola.jpg")
    _gira(archivio, _versione_finta, pronti=False)
    [riga] = _riga(archivio, coda.DA_RIVEDERE)
    assert riga["in_revisione"] and riga["fedelta"]
    return riga
