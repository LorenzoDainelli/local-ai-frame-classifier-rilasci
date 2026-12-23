from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from officina.archivio import accesso
from officina.modello import sagome
from officina.web import esiti_tenuti, prova_sul_video
from prove.test_prova_sul_video import (  # noqa: F401
    CON_SAGOMA,
    _bravi,
    _giusta,
    _modo,
    _prova,
    pronto,
    solo_facili,
)

RITOCCO = Path(prova_sul_video.__file__).parent.parent / "ritocco"
CODICE_CHE_MISURA = "c1b6accc13172367"


def _esito(pronto):  # noqa: F811
    return prova_sul_video.esiti_salvati(pronto["archivio"])[
        f"{pronto['file_id']}:{pronto['chiave']}"]


def _corri(prova, pronto):  # noqa: F811
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])


def test_rifatta_uguale_non_chiama_sam_e_i_numeri_sono_identici(pronto, monkeypatch):  # noqa: F811
    prova, al_clic = _prova(pronto, _bravi(futuro=solo_facili), monkeypatch)
    _corri(prova, pronto)
    prima, quanti = _esito(pronto), len(al_clic.chiamate)
    assert prima["ripresi"] == 0 and quanti == len(prova_sul_video.MODI)
    _corri(prova, pronto)
    dopo = _esito(pronto)
    assert len(al_clic.chiamate) == quanti
    assert dopo.pop("ripresi") == quanti and prima.pop("ripresi") == 0
    assert dopo == prima


def test_se_si_ferma_a_meta_riparte_dal_modo_che_manca(pronto, monkeypatch):  # noqa: F811
    prova, al_clic = _prova(pronto, _bravi(), monkeypatch)
    vero = al_clic.segui

    def cade(*argomenti, **altro):
        if len(al_clic.chiamate) == 3:
            raise RuntimeError("fermata")
        return vero(*argomenti, **altro)

    al_clic.segui = cade
    with pytest.raises(RuntimeError):
        _corri(prova, pronto)
    al_clic.segui = vero
    al_clic.chiamate.clear()
    _corri(prova, pronto)
    assert [_modo(c["opzioni"]) for c in al_clic.chiamate] == list(prova_sul_video.MODI)[3:]


def test_se_cambia_una_tua_sagoma_si_rifa_tutto(pronto, monkeypatch):  # noqa: F811
    prova, al_clic = _prova(pronto, _bravi(), monkeypatch, imparato=None)
    _corri(prova, pronto)
    quanti = len(al_clic.chiamate)
    archivio = pronto["archivio"]
    with archivio.scrittura() as connessione:
        scatto = connessione.execute("SELECT scatto_id FROM sagome WHERE file_id = ?",
                                     (pronto["file_id"],)).fetchone()[0]
        sagome.salva(connessione, scatto_id=scatto, file_id=pronto["file_id"],
                     nodo_id=pronto["chiave"], maschera=_giusta(CON_SAGOMA[1] + 1),
                     come=sagome.MANO, fotogramma=CON_SAGOMA[1])
    _corri(prova, pronto)
    assert len(al_clic.chiamate) == 2 * quanti


def test_i_numeri_dei_fotogrammi_non_pesano_sulle_pagine(pronto, monkeypatch):  # noqa: F811
    prova, _ = _prova(pronto, _bravi(), monkeypatch)
    _corri(prova, pronto)
    archivio = pronto["archivio"]
    assert archivio.impostazione(esiti_tenuti._chiave(pronto["file_id"], pronto["chiave"],
                                                      "vecchia"))
    assert not any(k.startswith(accesso.SOLO_NUMERI_DELLE_PROVE)
                   for k in archivio.tutte_le_impostazioni())


def test_una_scritta_rovinata_o_di_un_altra_misura_non_si_usa(pronto):  # noqa: F811
    archivio = pronto["archivio"]
    esiti = {0: {"c_e": True, "iou": 0.1234, "trovato": False, "troppo": 2.5001, "manca": 0.3},
             1: {"c_e": False, "inventato": True}}
    esiti_tenuti.tieni(archivio, 1, 2, "x", "segno", esiti)
    assert esiti_tenuti.prendi(archivio, 1, 2, "x", "segno", 2) == (esiti, {})
    assert esiti_tenuti.prendi(archivio, 1, 2, "x", "altro", 2) is None
    assert esiti_tenuti.prendi(archivio, 1, 2, "x", "segno", 3) is None
    archivio.imposta(esiti_tenuti._chiave(1, 2, "x"), "rovinata")
    assert esiti_tenuti.prendi(archivio, 1, 2, "x", "segno", 2) is None


def test_se_cambia_il_seguito_si_decide_se_i_numeri_tenuti_valgono_ancora():
    letti = "".join((RITOCCO / nome).read_text(encoding="utf-8")
                    for nome in ("segui.py", "memoria_lunga.py", "sam31.py"))
    assert hashlib.sha256(letti.encode("utf-8")).hexdigest()[:16] == CODICE_CHE_MISURA, (
        "Il codice che segue è cambiato: se cambia i risultati alza esiti_tenuti.MISURA, "
        "poi aggiorna qui l'impronta.")
