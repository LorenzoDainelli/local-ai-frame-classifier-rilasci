import cv2
import numpy
import pytest
from PIL import Image, ImageFilter

from officina.ritocco import maschere
from officina.web import causa_dell_errore as causa
from officina.web import giudice_sagome as giudice
from officina.web import prova_sul_video
from prove.test_causa_dell_errore import _corri, ogni_venti  # noqa: F401
from prove.test_prova_sul_video import CON_SAGOMA, _bravi, _prova, pronto  # noqa: F401

LARGA, ALTA = 640, 480


def _ellisse(cx, cy, a, b):
    y, x = numpy.mgrid[:ALTA, :LARGA]
    return ((x - cx) / a) ** 2 + ((y - cy) / b) ** 2 <= 1


def _dati(maschera):
    return maschere.comprimi(maschera, (0, 0), LARGA, ALTA)


def _scena(seme, vera, rumore=12.0, sfocata=0.0, buia=1.0, vicino=None, stacca=None):
    caso = numpy.random.default_rng(seme)
    macchie = cv2.resize(caso.normal(0, 14, (12, 16, 3)), (LARGA, ALTA))
    fondo, oggetto = caso.uniform(60, 190, 3), caso.uniform(60, 190, 3)
    while numpy.abs(fondo - oggetto).max() < 45:
        oggetto = caso.uniform(60, 190, 3)
    piena = fondo + macchie
    if vicino is not None:
        altro = caso.uniform(60, 190, 3)
        while stacca and numpy.abs(altro - oggetto).max() < stacca:
            altro = caso.uniform(60, 190, 3)
        piena[vicino] = (altro if stacca else oggetto) + macchie[vicino]
    piena[vera] = oggetto + macchie[vera]
    piena = (piena + caso.normal(0, rumore, piena.shape)) * buia
    immagine = Image.fromarray(numpy.clip(piena, 0, 255).astype(numpy.uint8))
    return immagine.filter(ImageFilter.GaussianBlur(sfocata)) if sfocata else immagine


CASI = {"facile": {}, "rumore": {"rumore": 30.0}, "sfocata": {"sfocata": 3.0},
        "buia": {"buia": 0.3, "rumore": 18.0}}


def _voti(caso, risposta, trovata, vera, quanti=12, **altro):
    return [giudice.giudica(_scena(seme, vera, **CASI[caso], **altro), _dati(risposta),
                            _dati(trovata))["chi"] for seme in range(quanti)]


@pytest.mark.parametrize("caso", CASI)
@pytest.mark.parametrize("prima", [True, False])
def test_dice_chi_ha_ragione_senza_favorire_nessuno(caso, prima):
    vera, stretta, larga = (_ellisse(320, 240, 90 * k, 130 * k) for k in (1.0, 0.85, 1.15))
    altra, giusta, sbagliata = ((stretta, giudice.TROVATA, giudice.TUA) if prima
                                else (larga, giudice.TROVATA, giudice.TUA))
    for risposta, trovata, bene, male in ((altra, vera, giusta, sbagliata),
                                          (vera, altra, sbagliata, giusta)):
        voti = _voti(caso, risposta, trovata, vera)
        assert voti.count(male) <= 1, voti
        assert voti.count(bene) >= 7, voti


def test_una_cosa_vicina_presa_per_sbaglio_non_diventa_oggetto():
    vera = _ellisse(320, 280, 80, 100)
    vicino = _ellisse(320, 150, 60, 50) & ~vera
    voti = _voti("facile", vera, vera | vicino, vera, quanti=24, vicino=vicino, stacca=45)
    assert giudice.TROVATA not in voti, voti


def test_limite_noto_una_cosa_vicina_dello_stesso_colore_inganna_il_giudice():
    vera = _ellisse(320, 280, 80, 100)
    vicino = _ellisse(320, 150, 60, 50) & ~vera
    voti = _voti("facile", vera, vera | vicino, vera, vicino=vicino)
    assert giudice.TUA not in voti


def test_se_i_colori_sono_uguali_non_decide():
    caso = numpy.random.default_rng(3)
    uguale = Image.fromarray(caso.integers(100, 140, (ALTA, LARGA, 3)).astype(numpy.uint8))
    voto = giudice.giudica(uguale, _dati(_ellisse(320, 240, 70, 100)),
                           _dati(_ellisse(320, 240, 90, 130)))
    assert voto["chi"] == giudice.INCERTO


def test_lo_specchio_dice_se_ci_si_puo_fidare():
    vera = _ellisse(320, 240, 90, 130)
    buoni = [v for seme in range(15) for v in giudice.allo_specchio(
        giudice.prepara(_scena(seme, vera)), _dati(vera))]
    assert giudice.affidabile(giudice.conta_lo_specchio(buoni))
    assert not giudice.affidabile({"giusti": 12, "sbagliati": 12, "incerti": 0})
    assert not giudice.affidabile({"giusti": 5, "sbagliati": 0, "incerti": 100})


def test_si_parte_dalle_sagome_di_sam_piu_vicine_senza_usarle_due_volte():
    risposte = dict.fromkeys([0, 2, 5, 40, 41, 300], b"x")
    assert causa.partenze_di_sam({0, 5, 300}, risposte, {0: b"x", 5: b"x", 300: b"x"}) == {
        0: 2, 5: 40}


def test_con_le_tue_strette_la_prova_guarda_l_immagine_e_riparte_da_sam(
        pronto, monkeypatch, ogni_venti):  # noqa: F811
    prova, al_clic = _prova(pronto, _bravi(), monkeypatch, causa=True)
    quali = [f for f in CON_SAGOMA if f % 8]
    with pronto["archivio"].scrittura() as connessione:
        origine = connessione.execute(
            "SELECT id FROM sagome WHERE fotogramma = 0").fetchone()[0]
        connessione.executemany(
            "UPDATE sagome SET come = 'seguita', controllata = 1, origine_id = ? "
            "WHERE fotogramma = ?", [(origine, f) for f in quali])
        intera = maschere.apri(connessione.execute(
            "SELECT maschera FROM sagome WHERE fotogramma = 8").fetchone()[0])
        meta = maschere.intera(intera)
        meta[:intera.y + intera.maschera.shape[0] // 2] = False
        connessione.execute(
            "UPDATE sagome SET maschera = ? WHERE fotogramma = 8",
            (maschere.comprimi(meta, (0, 0), intera.larghezza, intera.altezza),))
    trovata = _corri(prova, pronto)["causa"]
    assert trovata["da_sam"]["cambi"] and trovata["giudice"]["conti"] is not None
    assert trovata["senza"]["senza le tue strette"]
    testo = "\n".join(causa.dettagli(trovata))
    assert "giudice sull'immagine" in testo and "partendo da sagome di sam" in testo
    al_clic.chiamate.clear()
    assert _corri(prova, pronto)["causa"] == trovata and not al_clic.chiamate
    assert prova_sul_video.VERSIONE == "11"
