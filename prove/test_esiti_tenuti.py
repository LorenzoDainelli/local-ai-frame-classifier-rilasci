from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from officina.archivio import accesso
from officina.modello import sagome
from officina.ritocco import segui, visti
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
CODICE_CHE_MISURA = "586c3feb793bb600"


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


def _con_pochi_posti(monkeypatch, quanti):
    monkeypatch.setattr(prova_sul_video, "quanti_insieme", lambda tenute: quanti)


@pytest.mark.parametrize("quanti", [1, 40])
def test_a_giri_i_numeri_sono_gli_stessi(pronto, monkeypatch, quanti):  # noqa: F811
    bravi = _bravi(futuro=solo_facili, vecchia=solo_facili)
    prova, al_clic = _prova(pronto, bravi, monkeypatch)
    _corri(prova, pronto)
    intera, chiamate = _esito(pronto), len(al_clic.chiamate)
    for modo in prova_sul_video.MODI:
        pronto["archivio"].imposta(
            esiti_tenuti._chiave(pronto["file_id"], pronto["chiave"], modo), "")
    al_clic.chiamate.clear()
    _con_pochi_posti(monkeypatch, quanti)
    _corri(prova, pronto)
    assert len(al_clic.chiamate) > chiamate
    assert _esito(pronto) == intera
    giri = [c["opzioni"][visti.VISTI]["gruppo"] for c in al_clic.chiamate]
    assert giri == sorted(giri) and len(set(giri)) > 1
    assert all(c["opzioni"][segui.DA_CAPO] for c in al_clic.chiamate)
    with pronto["archivio"].lettura() as connessione:
        assert not connessione.execute("SELECT count(*) FROM impostazioni WHERE "
                                       "instr(chiave, '#') > 0").fetchone()[0]


def test_a_giri_se_si_ferma_non_rifa_i_pezzi_gia_fatti(pronto, monkeypatch):  # noqa: F811
    prova, al_clic = _prova(pronto, _bravi(futuro=solo_facili, vecchia=solo_facili), monkeypatch)
    _corri(prova, pronto)
    intera = _esito(pronto)
    for modo in prova_sul_video.MODI:
        pronto["archivio"].imposta(
            esiti_tenuti._chiave(pronto["file_id"], pronto["chiave"], modo), "")
    _con_pochi_posti(monkeypatch, 1)
    al_clic.chiamate.clear()
    _corri(prova, pronto)
    tutte = len(al_clic.chiamate)
    for modo in prova_sul_video.MODI:
        pronto["archivio"].imposta(
            esiti_tenuti._chiave(pronto["file_id"], pronto["chiave"], modo), "")
    vero = al_clic.segui
    al_clic.chiamate.clear()

    def cade(*argomenti, **altro):
        if len(al_clic.chiamate) == tutte - 4:
            raise RuntimeError("fermata")
        return vero(*argomenti, **altro)

    al_clic.segui = cade
    with pytest.raises(RuntimeError):
        _corri(prova, pronto)
    al_clic.segui = vero
    al_clic.chiamate.clear()
    monkeypatch.setattr(prova_sul_video, "quanti_insieme", lambda tenute: 40)
    _corri(prova, pronto)
    assert 0 < len(al_clic.chiamate) <= 4
    dopo = _esito(pronto)
    dopo.pop("ripresi")
    intera.pop("ripresi")
    assert dopo == intera


def test_i_giri_coprono_ogni_tratto_una_volta_e_non_superano_i_posti():
    T = segui.Tratto
    percorsi = {"a": [T(0, 1, 90), T(200, 101, 199), T(200, 201, 300), T(400, 301, 399)],
                "b": [T(0, 1, 199), T(200, 201, 399)]}
    assert prova_sul_video.in_giri(percorsi, 0) == [percorsi]
    assert prova_sul_video.in_giri(percorsi, 5000) == [percorsi]
    assert prova_sul_video.in_giri({}, 100) == []
    giri = prova_sul_video.in_giri(percorsi, 320)
    assert len(giri) == 2
    for modo, tratti in percorsi.items():
        assert [t for giro in giri for t in giro.get(modo, [])] == tratti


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


def _una_partenza_alla_volta(al_clic, ferma_dopo=None):
    from officina.web.prova_sul_video import Fermata

    fatte = []

    def segui_(cartella, chiave, percorso, scelte, tratti, al_passo=None, **altro):
        for da, suoi in prova_sul_video.per_partenza(tratti).items():
            if len(fatte) == ferma_dopo:
                raise Fermata()
            type(al_clic).segui(al_clic, cartella, chiave, percorso, scelte, suoi, al_passo,
                                **altro)
            fatte.append((_modo(altro["opzioni"]), da))
        return {}

    al_clic.segui = segui_
    return fatte


@pytest.mark.parametrize("ferma_dopo", [2, 5, 9])
def test_chiudendo_a_meta_di_un_modo_si_rifa_al_massimo_una_partenza(
        pronto, monkeypatch, ferma_dopo):  # noqa: F811
    monkeypatch.setattr(prova_sul_video, "ogni_quanti", lambda: 12)
    bravi = _bravi(futuro=solo_facili, vecchia=solo_facili)
    prova, al_clic = _prova(pronto, bravi, monkeypatch)
    tutte = _una_partenza_alla_volta(al_clic)
    _corri(prova, pronto)
    intera = _esito(pronto)
    intera.pop("ripresi")
    with pronto["archivio"].scrittura() as connessione:
        connessione.execute("DELETE FROM impostazioni WHERE substr(chiave, 1, ?) = ?",
                            (len(accesso.SOLO_NUMERI_DELLE_PROVE),
                             accesso.SOLO_NUMERI_DELLE_PROVE))
    prova, al_clic = _prova(pronto, bravi, monkeypatch)
    prima = _una_partenza_alla_volta(al_clic, ferma_dopo)
    with pytest.raises(prova_sul_video.Fermata):
        _corri(prova, pronto)
    nuova, al_clic = _prova(pronto, bravi, monkeypatch)
    monkeypatch.setattr(nuova, "_in_ordine", lambda *_: pytest.fail("riguarda le nascoste"))
    dopo_ = _una_partenza_alla_volta(al_clic)
    percento = []
    vero = nuova.lavoro.a_che_punto_a_pezzi
    monkeypatch.setattr(nuova.lavoro, "a_che_punto_a_pezzi",
                        lambda fatti, attesi: (percento.append(fatti / attesi), vero(fatti, attesi)))
    _corri(nuova, pronto)
    assert len(tutte) > 9 and len(set(tutte)) == len(tutte)
    assert set(prima[:-1]).isdisjoint(dopo_) and set(prima) | set(dopo_) == set(tutte)
    assert percento[0] >= round((len(prima) - 1) / len(tutte) * 0.4, 4) and percento[-1] == 1.0
    esito = _esito(pronto)
    esito.pop("ripresi")
    assert esito == intera
    with pronto["archivio"].lettura() as connessione:
        assert not connessione.execute("SELECT count(*) FROM impostazioni WHERE "
                                       "instr(chiave, '#') > 0").fetchone()[0]


def test_lo_studio_delle_sagome_si_tiene_e_cambia_solo_con_le_sagome(pronto, monkeypatch):  # noqa: F811
    from prove.test_oggetti_imparati import Carta, Descrittore

    prova, _ = _prova(pronto, _bravi(), monkeypatch)
    monkeypatch.undo()
    guardate = []
    vero = prova._impronte
    prova._impronte = lambda *a: (guardate.append(1), vero(*a))[1]
    chi = (Descrittore(), Carta, pronto["file_id"], pronto["chiave"])
    tenute = set(CON_SAGOMA)
    primo = prova._oggetto_senza(*chi[:3], -chi[3], tenute)
    assert primo is not None and len(guardate) == 1 and not prova._studio_ripreso
    assert prova._oggetto_senza(*chi[:3], -chi[3], tenute) == primo
    assert len(guardate) == 1 and prova._studio_ripreso
    prova._oggetto_senza(*chi[:3], -chi[3], tenute - {CON_SAGOMA[0]})
    assert len(guardate) == 2 and not prova._studio_ripreso
