from __future__ import annotations

import json

from officina.ritocco import filmato, quadri_salvati
from officina.web import fotogrammi_in_ram, seguire
from officina.web import ritocco as ritocco_web
from prove.sceglitore_finto import PREPARATI
from prove.test_ritocco_coda import _video
from prove.test_ritocco_lavoro import _file_di
from prove.test_ritocco_video import (  # noqa: F401
    _aspetta,
    apri,
    cartella,
    importato,
    sam3,
    turno_pulito,
)


def _preparato(cliente, file_id) -> dict:
    assert cliente.post(f"/api/sagome/video/{file_id}/prepara").status_code == 200
    assert _aspetta(lambda: cliente.get(f"/api/sagome/video/{file_id}/pronto").json()["stato"]
                    == seguire.PRONTO)
    return cliente.get(f"/api/sagome/video/{file_id}/pronto").json()


def _da_dove(cartella_finta) -> list[str]:
    righe = (cartella_finta / PREPARATI).read_text(encoding="utf-8").splitlines()
    return [json.loads(riga)["da"] for riga in righe]


def _cartella_dei_salvati(archivio):
    return archivio.dove.miniature / quadri_salvati.CARTELLA


def test_il_pacco_si_rilegge_uguale():
    quadri = [b"uno", b"", b"tre" * 1000]
    dati = {"istanti": [0, 33, 66], "lato": 1008}
    assert quadri_salvati.spacchetta(quadri_salvati.impacchetta(dati, quadri)) == (dati, quadri)
    assert quadri_salvati.spacchetta(quadri_salvati.impacchetta(dati, quadri)[:-1]) is None
    assert quadri_salvati.spacchetta(b"altro") is None


def test_dopo_un_riavvio_il_video_si_prepara_dai_fotogrammi_salvati(apri, importato, sam3):  # noqa: F811
    file_id = _file_di(importato, "giro.mp4")
    primo = _preparato(apri(), file_id)
    assert _da_dove(sam3) == ["video"]
    assert any(_cartella_dei_salvati(importato).glob("sam-*.pacco"))

    ritocco_web.al_clic.chiudi()
    secondo = _preparato(apri(), file_id)

    assert _da_dove(sam3) == ["video", "salvati"]
    assert secondo == primo


def test_i_fotogrammi_salvati_sono_gli_stessi_del_video(importato, cartella):  # noqa: F811
    percorso = cartella / "2018" / "giro.mp4"
    letto = filmato.Filmato(percorso)
    rifatto = filmato.Filmato.da_salvati(percorso, *letto.da_salvare())
    assert rifatto.quanti == letto.quanti
    assert (rifatto.istanti, rifatto.inizio, rifatto.larghezza, rifatto.altezza, rifatto.lato) \
        == (letto.istanti, letto.inizio, letto.larghezza, letto.altezza, letto.lato)
    for indice in range(letto.quanti):
        assert rifatto.quadro(indice).tobytes() == letto.quadro(indice).tobytes()


def test_ho_finito_cancella_i_fotogrammi_salvati_di_quel_video(apri, importato, sam3):  # noqa: F811
    file_id = _file_di(importato, "giro.mp4")
    cliente = apri()
    _preparato(cliente, file_id)
    assert any(_cartella_dei_salvati(importato).glob("sam-*"))

    risposta = cliente.post(f"/api/sagome/video/{file_id}/finito")

    assert risposta.status_code == 200, risposta.text
    assert risposta.json()["buttati"] >= 1
    assert not any(_cartella_dei_salvati(importato).glob("*"))
    assert cliente.get(f"/api/sagome/video/{file_id}/pronto").json()["stato"] \
        == seguire.NON_PRONTO


def test_la_pagina_rilegge_i_fotogrammi_dal_deposito_senza_aprire_il_video(tmp_path):
    class Deposito:
        def __init__(self):
            self.tenuti = {}

        def carica(self, impronta, misura):
            return self.tenuti.get((impronta, misura))

        def salva(self, impronta, misura, istanti, quadri):
            self.tenuti[(impronta, misura)] = (istanti, quadri)

    deposito = Deposito()
    percorso = _video(tmp_path / "giro.mp4")
    primo = fotogrammi_in_ram.Magazzino(deposito=deposito, ogni_quanto=0.05)
    primo.riempi(percorso, "abc", 320)
    assert _aspetta(lambda: primo.stato()["finito"])
    quanti = primo.stato()["quanti"]
    assert deposito.tenuti[("abc", 320)][1] == [primo.prendi("abc", 320, i, None)
                                               for i in range(quanti)]

    secondo = fotogrammi_in_ram.Magazzino(deposito=deposito, ogni_quanto=0.05)
    secondo.riempi(tmp_path / "non_c_e.mp4", "abc", 320)
    assert _aspetta(lambda: secondo.stato()["finito"])
    assert secondo.stato()["quanti"] == quanti
    assert secondo.prendi("abc", 320, quanti - 1, None) == primo.prendi("abc", 320, quanti - 1,
                                                                        None)
    primo.svuota()
    secondo.svuota()
