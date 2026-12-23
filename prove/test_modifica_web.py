from __future__ import annotations

from pathlib import Path

import pytest

from officina.archivio.database import tutti, uno
from officina.ritocco import coda, elenco, seguiti, taglio
from officina.web import coda_ritocco
from officina.web.strade import taglio as taglio_web
from prove import test_ritocco_video as nel_video
from prove.test_modifica import (
    DUE,
    _coperto,
    _pronte,
    _quadri,
    _video,
    cestino,
)
from prove.test_ritocco_lavoro import _file_di
from prove.test_ritocco_video import _aspetta, _pronto, _scegli, _seguito_tutto

apri = nel_video.apri
importato = nel_video.importato
sam3 = nel_video.sam3
turno_pulito = nel_video.turno_pulito
__all__ = ["cestino"]

PEZZI = [list(pezzo) for pezzo in DUE]


@pytest.fixture
def cartella(tmp_path) -> Path:
    dove = tmp_path / "foto"
    _video(dove / "IMG_0200.MP4")
    return dove


def _scatto(archivio) -> int:
    with archivio.lettura() as connessione:
        return uno(connessione, "SELECT id FROM scatti WHERE genere = 'video'")["id"]


def _parti(seguito: int) -> list[dict]:
    return [{"seguito": seguito, "cosa": elenco.VOLTO, "quadretto": 12}]


def _tutti_da_rivedere(archivio, quali) -> bool:
    with archivio.lettura() as connessione:
        return all(coda.per_id(connessione, quale)["stato"] == coda.DA_RIVEDERE
                   for quale in quali)


def test_chi_taglia_soltanto_non_accende_niente(apri, importato, sam3, monkeypatch):
    cliente = apri()
    monkeypatch.setattr(coda_ritocco, "avvia", lambda archivio: pytest.fail("non serve"))
    scatto = _scatto(importato)
    assert cliente.get(f"/taglio/{scatto}").status_code == 200
    assert cliente.get(f"/api/taglio/{scatto}").json()["coperte"] == []
    esito = cliente.post(f"/api/taglio/{scatto}", json={"pezzi": PEZZI, "come": "entrambi"})
    assert esito.status_code == 200 and "coperte" not in esito.json()
    assert list(sam3.iterdir()) == []
    with importato.lettura() as connessione:
        assert not tutti(connessione, "SELECT 1 FROM seguiti")


def test_dal_clic_nel_video_ai_tagli_coperti_da_rivedere(apri, importato, cartella):
    cliente = apri()
    scatto, file_id = _scatto(importato), _file_di(importato, "IMG_0200.MP4")
    _pronto(cliente, file_id)
    seguito = _scegli(cliente, file_id)["seguito"]["id"]
    assert _seguito_tutto(cliente, seguito)

    risposta = cliente.post(f"/api/taglio/{scatto}", json={
        "pezzi": PEZZI, "come": "entrambi", "parti": _parti(seguito)})

    assert risposta.status_code == 200, risposta.text
    lavori = risposta.json()["coperte"]["lavori"]
    assert len(lavori) == 3
    assert _aspetta(lambda: _tutti_da_rivedere(importato, lavori), 60)
    pronte = _pronte(importato, lavori)
    _coperto(pronte["IMG_0200 (2).MP4"], range(30, 40))
    _coperto(pronte["IMG_0200 (3).MP4"], [*range(10, 20), *range(30, 40)])
    assert [len(_quadri(cartella / nome)) for nome in pronte] == [10, 10, 20]
    primo = risposta.json()["fatti"][0]
    [voce] = cliente.get(f"/api/taglio/{primo}").json()["coperte"]
    assert voce == {"cosa": elenco.VOLTO, "genere": elenco.PIXELA, "stato": coda.DA_RIVEDERE}


def test_mentre_l_ia_segue_non_si_salva_e_lo_si_dice(apri, importato, cartella):
    cliente = apri("Lentissimo")
    scatto, file_id = _scatto(importato), _file_di(importato, "IMG_0200.MP4")
    _pronto(cliente, file_id)
    seguito = _scegli(cliente, file_id)["seguito"]["id"]
    risposta = cliente.post(f"/api/taglio/{scatto}", headers={"accept": "application/json"},
                            json={"pezzi": PEZZI, "parti": _parti(seguito)})
    assert risposta.status_code == 400
    assert "non ha ancora finito" in risposta.json()["messaggio"]
    assert [p.name for p in cartella.iterdir()] == ["IMG_0200.MP4"]


def test_annulla_mentre_la_coda_lavora_toglie_tutto(apri, importato, cartella, cestino):
    cliente = apri()
    scatto, file_id = _scatto(importato), _file_di(importato, "IMG_0200.MP4")
    _pronto(cliente, file_id)
    seguito = _scegli(cliente, file_id)["seguito"]["id"]
    assert _seguito_tutto(cliente, seguito)
    esito = cliente.post(f"/api/taglio/{scatto}", json={
        "pezzi": PEZZI, "come": "separati", "parti": _parti(seguito)}).json()

    annullato = cliente.post(f"/api/taglio/salvataggi/{esito['salvataggio']}/annulla", json={})

    assert annullato.status_code == 200, annullato.text
    with importato.lettura() as connessione:
        assert not tutti(connessione, "SELECT 1 FROM ritocchi_lavori")
        assert not tutti(connessione, "SELECT 1 FROM tagli")
        assert seguiti.per_id(connessione, seguito) is not None
    assert sorted(p.name for p in cartella.iterdir() if p.is_file()) == ["IMG_0200.MP4"]


@pytest.mark.parametrize("rotte", [
    [{"seguito": "uno", "cosa": "volto"}], [{"seguito": 1, "cosa": "luna"}], {"seguito": 1}])
def test_le_parti_scritte_male_non_salvano_niente(apri, importato, cartella, rotte):
    cliente = apri()
    risposta = cliente.post(f"/api/taglio/{_scatto(importato)}",
                            headers={"accept": "application/json"},
                            json={"pezzi": PEZZI, "parti": rotte})
    assert risposta.status_code == 400
    assert [p.name for p in cartella.iterdir()] == ["IMG_0200.MP4"]


def test_la_pagina_dice_cosa_non_si_puo_fare(apri, importato, monkeypatch):
    cliente = apri()
    scatto = _scatto(importato)
    pagina = cliente.get(f"/taglio/{scatto}").text
    assert taglio_web.NON_SI_TAGLIA_QUESTO not in pagina
    assert taglio_web.NON_SI_COPRE_QUESTO not in pagina
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE file_media SET formato = 'webm'")
    pagina = cliente.get(f"/taglio/{scatto}")
    assert pagina.status_code == 200 and "solo i video .mov, .mp4 e .m4v" in pagina.text
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE file_media SET formato = 'mp4'")
    monkeypatch.setattr(taglio, "si_puo_tagliare", lambda riga: False)
    pagina = cliente.get(f"/taglio/{scatto}")
    assert pagina.status_code == 200 and "qui puoi solo coprire" in pagina.text
