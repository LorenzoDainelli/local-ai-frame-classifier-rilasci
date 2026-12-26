import json

import pytest

from officina.ritocco import segui
from officina.web import causa_dell_errore as causa
from officina.web import prova_sul_video
from prove.test_prova_sul_video import (  # noqa: F401
    CON_SAGOMA,
    LONTANO,
    NON_C_E,
    _bravi,
    _giusta,
    _prova,
    pronto,
)


def _esito(troppo=0.0, manca=0.0, iou=0.9):
    return {"c_e": True, "iou": iou, "trovato": iou >= 0.5, "troppo": troppo, "manca": manca}


def test_le_sagome_in_piu_stanno_a_meta_e_mai_attaccate():
    assert causa.a_meta([0, 200, 400], range(1, 440)) == [100, 300, 419]
    assert causa.a_meta([0, 10], range(1, 10)) == []
    assert causa.a_meta([100], [5, 20, 40, 60]) == [60]


def test_andata_e_ritorno_coprono_gli_stessi_fotogrammi_da_sagome_diverse():
    andata, ritorno = causa.andata_e_ritorno({0: b"a", 20: b"b", 40: b""}, [4, 8, 16, 30])
    assert andata == [segui.Tratto(0, 1, 16, ())]
    assert ritorno == [segui.Tratto(20, 4, 19, ())]


def test_si_scelgono_i_fotogrammi_dove_sono_meno_d_accordo_e_lontani_fra_loro():
    accordo = {f: 0.9 for f in range(1, 200)} | {50: 0.1, 52: 0.2, 120: 0.3, 3: 0.0}
    assert causa.dove_non_sono_d_accordo(accordo, [0, 200], 2) == [50, 120]


def test_il_segnale_dice_quanto_errore_si_prende_guardando_i_piu_incerti():
    esiti = {f: _esito(troppo=0.5 if f < 10 else 0.0) for f in range(100)}
    buono = causa.segnale(esiti, {f: 0.1 if f < 10 else 0.9 for f in range(100)})
    cattivo = causa.segnale(esiti, {f: 0.9 if f < 10 else 0.1 for f in range(100)})
    assert buono["errore_preso"] == 1.0 == buono["al_massimo"]
    assert cattivo["errore_preso"] == 0.0


def test_i_salti_trovano_solo_le_sagome_che_cambiano_di_colpo():
    from prove.test_prova_sul_video import _rettangolo

    stessa, alta = _rettangolo(100, 200, 200, 300), _rettangolo(100, 150, 200, 300)
    fermi = causa.salti({f: stessa for f in range(6)})
    assert fermi["coppie"] == 5 and fermi["salti"] == 0
    salto = causa.salti({f: alta if f == 3 else stessa for f in range(6)})
    assert [voce[0] for voce in salto["dove"]] == [3, 4]
    assert salto["dove"][0][1] == pytest.approx(0.5, abs=0.02)
    assert causa.salti({0: stessa, 50: alta}) is None


def test_i_peggiori_non_sono_tutti_attaccati():
    esiti = {f: _esito(troppo=0.5 - f / 1000) for f in range(30)}
    assert [voce[0] for voce in causa.peggiori(esiti, {0: b"a"})] == [0, 6, 12, 18, 24]


def _solo_vicino(al_clic, quanto):
    vero = al_clic.segui

    def segui_(cartella, chiave, percorso, scelte, tratti, al_passo=None, **altro):
        ferme = [f for f, dati in scelte.items() if dati]

        def cambia(dati):
            al_passo({"fotogrammi": [
                (voce[0], voce[1], _giusta(voce[0]) if min(abs(voce[0] - f) for f in ferme)
                 <= quanto else LONTANO, *voce[3:]) for voce in dati["fotogrammi"]]})

        return vero(cartella, chiave, percorso, scelte, tratti, cambia, **altro)

    al_clic.segui = segui_


def _corri(prova, pronto):  # noqa: F811
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    return next(iter(prova_sul_video.esiti_salvati(pronto["archivio"]).values()))


@pytest.fixture
def ogni_venti(monkeypatch):
    monkeypatch.setattr(prova_sul_video, "ogni_quanti", lambda: 20)


def test_con_piu_sagome_l_errore_cala_e_si_misura_sugli_stessi_fotogrammi(
        pronto, monkeypatch, ogni_venti):  # noqa: F811
    prova, al_clic = _prova(pronto, _bravi(), monkeypatch, causa=True)
    _solo_vicino(al_clic, 4)
    trovata = _corri(prova, pronto)["causa"]
    confronto = trovata["confronto"]
    assert set(confronto) == {"lontane_futuro", "doppie", "scelte", "quadruple"}
    assert len({conto["con"] for conto in confronto.values()}) == 1
    assert confronto["quadruple"]["iou"] >= confronto["doppie"]["iou"] > (
        confronto["lontane_futuro"]["iou"])
    aggiunte = {f for dati in trovata["prove"].values() for f in dati["in_piu"]}
    assert aggiunte <= set(CON_SAGOMA) and not aggiunte & {0, 20, 40}
    assert trovata["peggiori"] and trovata["sagome"] and trovata["distanze"]


def test_le_risposte_da_misurare_non_arrivano_mai_a_sam(
        pronto, monkeypatch, ogni_venti):  # noqa: F811
    prova, al_clic = _prova(pronto, _bravi(), monkeypatch, causa=True)
    fatto = _corri(prova, pronto)
    giuste = {0, 20, 40} | {f for d in fatto["causa"]["prove"].values() for f in d["in_piu"]}
    for chiamata in al_clic.chiamate:
        assert set(chiamata["scelte"]) <= giuste
        assert all(t.da in chiamata["scelte"] for t in chiamata["tratti"])


def test_rifatta_uguale_non_richiama_sam(pronto, monkeypatch, ogni_venti):  # noqa: F811
    prova, al_clic = _prova(pronto, _bravi(), monkeypatch, causa=True)
    prima = _corri(prova, pronto)
    al_clic.chiamate.clear()
    dopo = _corri(prova, pronto)
    assert not al_clic.chiamate
    assert json.dumps(prima["causa"]) == json.dumps(dopo["causa"])


def test_se_l_errore_e_gia_basso_non_cerca(pronto, monkeypatch, ogni_venti):  # noqa: F811
    prova, al_clic = _prova(pronto, dict.fromkeys(prova_sul_video.MODI, lambda _: True),
                            monkeypatch, causa=True)
    fatto = _corri(prova, pronto)
    assert fatto["causa"]["non_serve"] and len(al_clic.chiamate) == len(prova_sul_video.MODI)


def test_se_si_ferma_restano_i_confronti_e_poi_riprende(
        pronto, monkeypatch, ogni_venti):  # noqa: F811
    prova, al_clic = _prova(pronto, _bravi(), monkeypatch, causa=True)
    vero, quanti = al_clic.segui, len(prova_sul_video.MODI)

    def cade(*argomenti, **altro):
        if len(al_clic.chiamate) == quanti + 1:
            raise RuntimeError("fermata")
        return vero(*argomenti, **altro)

    al_clic.segui = cade
    with pytest.raises(RuntimeError):
        _corri(prova, pronto)
    salvato = next(iter(prova_sul_video.esiti_salvati(pronto["archivio"]).values()))
    assert salvato["misure"] and set(salvato["causa"]["prove"]) == {"doppie"}
    al_clic.segui = vero
    al_clic.chiamate.clear()
    _corri(prova, pronto)
    assert len(al_clic.chiamate) == len(causa.PASSAGGI) - 1


def test_i_dettagli_hanno_solo_numeri_e_nomi_dei_modi(
        pronto, monkeypatch, ogni_venti):  # noqa: F811
    prova, _ = _prova(pronto, _bravi(), monkeypatch, causa=True)
    testo = "\n".join(causa.dettagli(_corri(prova, pronto)["causa"]))
    assert "stessi fotogrammi, quadruple" in testo and "peggiore" in testo
    assert "Telefono" not in testo and str(NON_C_E[0]) + " · area" not in testo
