from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "strumenti"))

import gara_volti_persi as gara


def _volto(x, y, l, a, **altro):
    return {"x": x, "y": y, "l": l, "a": a, "sfocato": 0, "espressione": 0, "luce": 0,
            "non_valido": 0, "coperto": 0, "di_lato": 0, **altro}


@pytest.mark.parametrize("gradi", gara.GIRATE)
def test_il_volto_girato_resta_sopra_il_volto(gradi):
    import numpy
    from PIL import Image

    larga, alta = 300, 200
    volto = _volto(40, 30, 50, 70)
    pixel = numpy.zeros((alta, larga), numpy.uint8)
    pixel[30:100, 40:90] = 255
    girata = numpy.asarray(gara.gira(Image.fromarray(pixel), gradi))
    nuovo = gara.girato(volto, larga, alta, gradi)
    assert girata.shape[::-1] == gara.misure_girate(larga, alta, gradi)
    righe, colonne = numpy.nonzero(girata)
    assert (colonne.min(), righe.min(), colonne.max() + 1 - colonne.min(),
            righe.max() + 1 - righe.min()) == (nuovo["x"], nuovo["y"], nuovo["l"], nuovo["a"])


def test_la_finestra_vicina_tiene_il_volto_della_misura_chiesta_e_sta_nella_foto():
    volto = _volto(900, 100, 200, 240)
    finestra = gara.finestra(volto, 1200, 1000, 0.6)
    sinistra, sopra, lato, altezza = finestra
    assert lato == round(200 / 0.6) and altezza == round(lato * 4 / 3)
    assert sinistra + lato <= 1200 and sopra >= 0 and sopra + altezza <= 1000
    assert sinistra <= 900 and 900 + 200 <= sinistra + lato
    assert gara.finestra(volto, 300, 300, 0.4) is None


def test_i_volti_tagliati_dal_bordo_non_contano_ma_non_diventano_falsi():
    finestra = (100, 100, 200, 200)
    dentro, mezzo, fuori = gara.ritagliati(
        [_volto(150, 150, 50, 50), _volto(80, 150, 50, 50), _volto(250, 250, 40, 100)],
        finestra)
    assert (dentro["x"], dentro["y"], dentro["non_valido"]) == (50, 50, 0)
    assert (mezzo["x"], mezzo["l"], mezzo["non_valido"]) == (0, 30, 0)
    assert fuori["non_valido"] == 1
    assert len(gara.ritagliati([_volto(0, 0, 10, 10)], finestra)) == 0


def test_il_volto_piu_grande_deve_essere_abbastanza_grande():
    assert gara.il_piu_grande([_volto(0, 0, 100, 100)]) is None
    grande = _volto(0, 0, 300, 300)
    assert gara.il_piu_grande([_volto(0, 0, 200, 200), grande,
                               _volto(0, 0, 900, 900, non_valido=1)]) is grande


def test_il_motivo_e_quello_dello_scarto_che_copre_il_volto():
    vero = (0.1, 0.1, 0.2, 0.2)
    scartate = [((0.5, 0.5, 0.2, 0.2), 0.9, "piccolo"),
                ((0.11, 0.1, 0.2, 0.2), 0.5, "sicurezza")]
    assert gara.perche_perso(vero, scartate) == "sicurezza"
    assert gara.perche_perso(vero, scartate[:1]) == gara.NON_LO_VEDE


class _Faccia:
    def __init__(self, riquadro, sicurezza):
        self.riquadro = riquadro
        self.sicurezza = sicurezza


def test_si_contano_i_persi_e_quelli_che_il_rimedio_ritrova():
    caso = gara.nuovo_caso()
    veri = [((0.1, 0.1, 0.3, 0.3), {"facili", "tutti"}),
            ((0.6, 0.1, 0.3, 0.3), {"facili", "tutti"}),
            ((0.1, 0.6, 0.3, 0.3), {"facili", "tutti"})]
    facce = [_Faccia((0.1, 0.1, 0.3, 0.3), 0.9)]
    scartate = [((0.6, 0.1, 0.3, 0.3), 0.7, "conferma")]
    girate = [(0.1, 0.1, 0.3, 0.3), (0.1, 0.6, 0.3, 0.3), (0.65, 0.65, 0.2, 0.2)]
    primo, secondo = (nome for nome, _q in gara.RIMEDI)
    gara.segna(caso, veri, facce, scartate, {primo: None, secondo: girate}, 1.0)
    assert caso["conti"]["facili"] == [1, 3]
    assert caso["persi"]["facili"]["conferma"] == 1
    assert caso["persi"]["facili"][gara.NON_LO_VEDE] == 1
    assert caso["rimedio"][secondo]["ritrovati"]["facili"] == 1
    assert caso["rimedio"][secondo]["falsi"] == 1
    assert caso["rimedio"][secondo]["girate"] == 1
    assert caso["rimedio"][primo]["girate"] == 0


@pytest.mark.parametrize("gradi", gara.GIRATE)
def test_un_volto_trovato_nella_foto_girata_torna_al_suo_posto(gradi):
    larga, alta = 300, 200
    volto = _volto(40, 30, 50, 70)
    l2, a2 = gara.misure_girate(larga, alta, gradi)
    nella_girata = gara.girato(volto, larga, alta, gradi)
    normale = (nella_girata["x"] / l2, nella_girata["y"] / a2,
               nella_girata["l"] / l2, nella_girata["a"] / a2)
    tornato = gara.indietro(normale, l2, a2, gradi)
    assert [round(v, 6) for v in tornato] == [round(v, 6) for v in
                                              (40 / 300, 30 / 200, 50 / 300, 70 / 200)]


def test_la_foto_si_gira_solo_se_trova_pochi_volti():
    class Finto:
        scartate = None

        def guarda(self, immagine):
            return []

    from PIL import Image

    foto = Image.new("RGB", (40, 30))
    tanti = [_Faccia((0, 0, 0.1, 0.1), 0.9)] * 2
    assert set(gara.rimedi_di(Finto(), foto, tanti).values()) == {None}
    uno = gara.rimedi_di(Finto(), foto, tanti[:1])
    primo, secondo = (nome for nome, _q in gara.RIMEDI)
    assert uno[primo] is None and uno[secondo] == []


def test_i_pezzi_si_dividono_le_foto_senza_doppioni():
    nomi = [f"{n}.jpg" for n in range(101)]
    pezzi = [gara.ordine(nomi, p, 4) for p in range(1, 5)]
    assert sorted(n for pezzo in pezzi for n in pezzo) == sorted(nomi)


def test_i_pezzi_si_sommano_e_il_resoconto_li_mostra():
    uno = {"pezzo": 1, "foto": 2, "previste": 3, "casi": {"come sono": gara.nuovo_caso()}}
    due = {"pezzo": 2, "foto": 1, "previste": 3, "casi": {"come sono": gara.nuovo_caso(),
                                                         "buio": gara.nuovo_caso()}}
    uno["casi"]["come sono"]["conti"]["facili"] = [2, 3]
    due["casi"]["come sono"]["conti"]["facili"] = [1, 1]
    due["casi"]["come sono"]["persi"]["facili"]["conferma"] = 2
    tutto = gara.unisci([uno, due])
    assert tutto["foto"] == 3 and tutto["previste"] == 6
    assert tutto["casi"]["come sono"]["conti"]["facili"] == [3, 4]
    assert set(tutto["casi"]) == {"come sono", "buio"}
    testo = gara.resoconto(tutto)
    assert "75.0% (3/4)" in testo and "| come sono | 0 | 0 | 2 | 0 | 0 |" in testo
