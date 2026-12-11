from __future__ import annotations

from pathlib import Path

import pytest

from officina.miglioria import coda, ricomincia, scambio, sfida
from prove.test_miglioria import _riga, cartella, importato
from prove.test_miglioria_sfida import _fatta_solo_da_seedvr2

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
    esito = ricomincia.tutte(importato)
    assert esito.rimesse == 0 and len(esito.saltate) == 1
    assert migliorata.read_bytes() == b"ritoccata a mano"
    assert Path(fatta["percorso_spostato"]).is_file()
    assert _riga(importato, coda.APPROVATA)


def test_senza_l_originale_in_originali_non_si_tocca_niente(importato):
    fatta = _approvata(importato)
    Path(fatta["percorso_spostato"]).unlink()
    migliorata = Path(fatta["percorso_migliorata"])
    prima = migliorata.read_bytes()
    esito = ricomincia.tutte(importato)
    assert esito.rimesse == 0 and esito.saltate
    assert migliorata.read_bytes() == prima


def test_a_sfida_chiusa_non_si_ricomincia(importato):
    _approvata(importato)
    with importato.scrittura() as connessione:
        sfida.scrivi_impostazione(connessione, sfida.CHIUSA, {"principale": "seedvr2"})
    with importato.lettura() as connessione:
        assert ricomincia.quante(connessione) == 0
    assert ricomincia.tutte(importato).rimesse == 0


def test_la_pagina_conta_le_foto_da_ricominciare(importato):
    from officina.web import miglioramento as miglioramento_web

    _approvata(importato)
    assert miglioramento_web.la_sfida(importato, True)["da_ricominciare"] == 1
    assert miglioramento_web.la_sfida(importato, False) is None
