from __future__ import annotations

from pathlib import Path

import pytest

from officina.miglioria import coda, ricomincia, scambio
from prove.miglioria_finta import _fatta_solo_da_seedvr2
from prove.test_miglioria import _riga, cartella, importato

pytest.importorskip("av")

__all__ = ["cartella", "importato"]


def _approvata(archivio):
    riga = _fatta_solo_da_seedvr2(archivio)
    scambio.approva(archivio, riga["id"])
    [fatta] = _riga(archivio, coda.APPROVATA)
    return fatta


def test_una_migliorata_cambiata_dopo_l_approvazione_resta_com_e(importato):
    fatta = _approvata(importato)
    migliorata = Path(fatta["percorso_migliorata"])
    migliorata.write_bytes(b"ritoccata a mano")
    assert ricomincia._una(importato, fatta) == "la versione migliorata è stata cambiata"
    assert migliorata.read_bytes() == b"ritoccata a mano"
    assert Path(fatta["percorso_spostato"]).is_file()
    assert _riga(importato, coda.APPROVATA)


def test_senza_l_originale_in_originali_non_si_tocca_niente(importato):
    fatta = _approvata(importato)
    Path(fatta["percorso_spostato"]).unlink()
    migliorata = Path(fatta["percorso_migliorata"])
    prima = migliorata.read_bytes()
    assert ricomincia._una(importato, fatta) == "l'originale non è in «Originali»"
    assert migliorata.read_bytes() == prima


def test_un_approvata_torna_in_coda_con_l_originale_al_suo_posto(importato):
    fatta = _approvata(importato)
    assert ricomincia._una(importato, fatta) is None
    [rimessa] = _riga(importato, coda.IN_CODA)
    assert rimessa["id"] == fatta["id"]
    assert Path(fatta["percorso_originale"]).is_file()
