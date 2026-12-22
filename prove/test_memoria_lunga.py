from __future__ import annotations

import math

import numpy
import pytest

from officina.ritocco import memoria_lunga as ml
from officina.ritocco import segui


def _vettore(angolo: float) -> numpy.ndarray:
    return numpy.asarray([math.cos(angolo), math.sin(angolo)], dtype=numpy.float32)


def test_il_costo_di_una_guida_viene_dalla_griglia_di_sam_e_dai_suoi_canali():
    caselle = (ml.LATO_DI_SAM // ml.PASSO_DI_SAM) ** 2
    assert caselle == 72 * 72
    assert ml.costo_di_una_guida() == caselle * ml.CANALI * (
        ml.TENUTI_PER_GUIDA + ml.DI_PASSAGGIO_PER_GUIDA) * ml.BYTE_AL_PEGGIO
    assert ml.riagganci_al_massimo() == math.ceil(ml.BLOCCO / ml.TENUTI)
    assert ml.fotogrammi_dello_stato() == (2 * ml.TENUTI + 2 + ml.GUIDE_VICINE + 1
                                           + ml.riagganci_al_massimo())
    assert ml.riserva(2) - ml.riserva(1) == ml.fotogrammi_dello_stato() * \
        ml.tenuta_di_un_fotogramma()


def test_il_numero_di_guide_lontane_si_calcola_dalla_memoria_libera_della_scheda():
    for oggetti in (1, 2, 3):
        costo = ml.costo_di_una_guida() * oggetti
        base = ml.riserva(oggetti)
        assert ml.quante_ci_stanno(base + 3 * costo, oggetti) == 3
        assert ml.quante_ci_stanno(base + 3 * costo - 1, oggetti) == 2
        assert ml.quante_ci_stanno(base, oggetti) == 0
        assert ml.quante_ci_stanno(base - 1, oggetti) == 0
    assert ml.quante_ci_stanno(None, 1) == 0
    assert ml.quante_ci_stanno(0, 1) == 0
    dodici_giga = 12 * 1024 ** 3
    assert ml.quante_ci_stanno(dodici_giga, 2) < ml.quante_ci_stanno(dodici_giga, 1)


def test_le_lontane_non_sono_mai_le_guide_vicine_ne_dentro_il_tratto():
    fotogrammi = [0, 10, 40, 120, 150, 151, 300, 500, 900]
    scelte = ml.candidate(fotogrammi, da=150, inizio=151, fine=260, vicine=[120])
    assert 150 not in scelte and 151 not in scelte and 120 not in scelte
    assert all(abs(f - 150) > ml.FINESTRA for f in scelte)
    assert not any(151 <= f <= 260 for f in scelte)
    assert scelte == [0, 10, 40, 300, 500, 900]


def test_si_scelgono_per_somiglianza_col_punto_dove_si_arriva_e_ben_distanziate():
    impronte = {100: _vettore(0.0), 400: _vettore(1.2)}
    candidati = []
    for f, angolo in ((700, 1.19), (703, 1.18), (720, 1.1), (900, -0.5), (950, 1.205)):
        impronte[f] = _vettore(angolo)
        candidati.append(f)
    prese = ml.scegli_lontane(impronte, da=100, punto=400, candidati=candidati, quante=3)
    assert prese == [950, 700, 720]
    assert 703 not in prese
    assert 900 not in prese
    assert ml.scegli_lontane(impronte, 100, 400, candidati, 0) == []
    assert ml.scegli_lontane(impronte, 100, 400, candidati, 1) == [950]


def test_una_lontana_meno_simile_della_partenza_non_si_usa():
    impronte = {0: _vettore(1.0), 300: _vettore(1.0), 900: _vettore(0.0)}
    assert ml.scegli_lontane(impronte, 0, 300, [900], 5) == []


class Quadri:

    def __init__(self, angoli: dict[int, float]):
        self.angoli = angoli
        self.chiesti: list[int] = []

    def quadro(self, indice):
        self.chiesti.append(int(indice))
        return int(indice)


class DescrittoreDiAngoli:

    def __init__(self, filmato):
        self.filmato = filmato
        self.aperto = self.chiuso = 0

    def apri(self):
        self.aperto += 1

    def chiudi(self):
        self.chiuso += 1

    def descrivi(self, quadri):
        return [list(_vettore(self.filmato.angoli.get(int(q), 0.0))) for q in quadri]


def _aiuto(angoli, libera, opzioni=None):
    filmato = Quadri(angoli)
    descrittore = DescrittoreDiAngoli(filmato)
    aperti = []

    def apri(nome):
        aperti.append(nome)
        return descrittore, None

    aiuto = ml.Aiuto(filmato, opzioni if opzioni is not None else
                     {ml.LONTANE: True, ml.DESCRITTORE: "disegnato"}, apri, lambda: libera)
    return aiuto, descrittore, aperti


def test_l_aiuto_da_le_lontane_con_i_loro_oggetti_e_ne_mette_quante_ci_stanno():
    angoli = {0: 0.0, 160: 1.0, 600: 0.98, 610: 0.97, 700: 0.99, 900: 0.1, 130: 1.0}
    maschera = numpy.ones((4, 4), dtype=bool)
    scelte = {f: maschera for f in angoli}
    scelte[610] = None
    libera = ml.riserva(1) + 2 * ml.costo_di_una_guida()
    aiuto, descrittore, aperti = _aiuto(angoli, libera)
    prese = aiuto.lontane({segui.OGGETTO: scelte}, da=0, inizio=1, fine=160, indietro=False,
                          vicine=[130])
    assert [(o, f) for o, f, _ in prese] == [(segui.OGGETTO, 600), (segui.OGGETTO, 700)]
    assert aiuto.lontane_date == 2 and aperti == ["disegnato"] and descrittore.aperto == 1
    aiuto.chiudi()
    assert descrittore.chiuso == 1


def test_senza_memoria_libera_o_spento_non_da_lontane():
    angoli = {0: 0.0, 160: 1.0, 700: 0.99}
    scelte = {f: numpy.ones((2, 2), dtype=bool) for f in angoli}
    aiuto, _, _ = _aiuto(angoli, ml.riserva(1))
    assert aiuto.lontane({1: scelte}, 0, 1, 160, False, []) == []
    spento, _, aperti_spento = _aiuto(angoli, 10 ** 12, {ml.LONTANE: True})
    assert not spento.acceso()
    assert spento.lontane({1: scelte}, 0, 1, 160, False, []) == []
    assert aperti_spento == []


def test_ci_vuole_il_modello_imparato_solo_quando_sam_perde_l_oggetto_o_la_misura():
    imparato = {"pesi": b"\x00" * 8, "soglia": 0.5, "larga": 0.2, "alta": 0.2}
    aiuto, _, _ = _aiuto({}, None, {ml.DESCRITTORE: "disegnato", ml.IMPARATI: {1: imparato}})
    assert aiuto.con_imparati and not aiuto.con_lontane
    giusta = numpy.zeros((100, 100), dtype=bool)
    giusta[10:30, 10:30] = True
    assert not aiuto.serve(1, giusta, 0.9)
    assert aiuto.serve(1, giusta, 0.2)
    assert aiuto.serve(1, numpy.zeros((100, 100), dtype=bool), 0.9)
    enorme = numpy.ones((100, 100), dtype=bool)
    assert aiuto.serve(1, enorme, 0.9)
    assert not aiuto.serve(2, giusta, 0.1)


def test_un_modello_imparato_rovinato_non_si_usa():
    for voce in ({"pesi": b"x", "soglia": 1.5}, {"pesi": "x", "soglia": 0.5},
                 {"pesi": b"x", "soglia": 0.5, "larga": 0.2}, {"soglia": 0.5}, None,
                 {"pesi": b"x", "soglia": 0.5, "larga": 2.0, "alta": 0.1}):
        assert ml.imparato_da(voce) is None
    assert ml.imparato_da({"pesi": b"x", "soglia": 0.5}) == ml.Imparato(b"x", 0.5)


def test_il_riquadro_resta_dentro_la_foto_e_si_riaggancia_solo_lontano_dalle_guide():
    assert ml.in_angoli((-0.1, 0.5, 0.3, 0.7)) == pytest.approx((0.0, 0.5, 0.2, 1.0))
    assert ml.in_angoli((1.2, 0.0, 0.1, 0.1)) is None
    assert ml.lontano_da(100, [0, 200])
    assert not ml.lontano_da(100, [100 - ml.TENUTI])


def test_il_segno_cambia_con_le_opzioni_cosi_un_seguito_vecchio_non_si_riprende():
    voce = {"pesi": b"\x00" * 8, "soglia": 0.5}
    uno, _, _ = _aiuto({}, None, {ml.DESCRITTORE: "d", ml.LONTANE: True})
    altro, _, _ = _aiuto({}, None, {ml.DESCRITTORE: "d", ml.LONTANE: True, ml.IMPARATI: {1: voce}})
    assert uno.segno() != altro.segno()
    assert uno.segno() == _aiuto({}, None, {ml.DESCRITTORE: "d", ml.LONTANE: True})[0].segno()


class Modello:

    def __init__(self, cond: int = 4):
        self.max_cond_frames_in_attn = cond
        self.giri: list[tuple] = []

    def init_state(self, video_height, video_width, num_frames):
        return {"output_dict": {"cond_frame_outputs": {}}}

    def propagate_in_video_preflight(self, stato, run_mem_encoder=True):
        pass

    def propagate_in_video(self, stato, start_frame_idx, max_frame_num_to_track, reverse,
                           tqdm_disable):
        self.giri.append((start_frame_idx, max_frame_num_to_track, reverse))
        return (giro for giro in ())


class Filmato:
    quanti = 2000
    larghezza = 8
    altezza = 8


def _seguitore_finto(monkeypatch, tmp_path, modello):
    seguitore = segui.Seguitore(tmp_path)
    seguitore._modello = modello
    messi: list[tuple] = []
    monkeypatch.setattr(seguitore, "_aggiungi",
                        lambda stato, f, pezzi, riaggancia: messi.append(
                            (int(f), sorted(int(o) for o, _ in pezzi), riaggancia))
                        if pezzi else None)
    return seguitore, messi


def test_le_guide_vicine_dell_utente_entrano_sempre_prima_delle_lontane(monkeypatch,
                                                                        tmp_path):
    seguitore, messi = _seguitore_finto(monkeypatch, tmp_path, Modello())
    maschera = numpy.ones((8, 8), dtype=bool)
    guide = [(1, 90, maschera), (1, 95, maschera)]
    lontane = [(1, 600, maschera), (1, 95, maschera), (1, 800, maschera)]
    pronto = seguitore._nuovo_stato(Filmato(), 100, [(1, maschera)], "cpu", guide, False,
                                    lontane)
    assert [f for f, _, _ in messi] == [90, 95, 100, 600, 800]
    assert messi[0][2] is False and all(riagg for _, _, riagg in messi[1:])
    assert pronto["fissi"] == {90, 95, 100, 600, 800}
    seguitore2, messi2 = _seguitore_finto(monkeypatch, tmp_path, Modello())
    seguitore2._nuovo_stato(Filmato(), 100, [(1, maschera)], "cpu", guide, False, None)
    assert [f for f, _, _ in messi2] == [90, 95, 100]


def test_sam_tiene_in_attenzione_tutte_le_guide_e_poi_torna_come_prima(tmp_path):
    modello = Modello(cond=4)
    seguitore = segui.Seguitore(tmp_path)
    seguitore._modello = modello
    stato = {"output_dict": {"cond_frame_outputs": dict.fromkeys(range(7))}}
    seguitore._guide_in_attenzione(stato, None)
    assert modello.max_cond_frames_in_attn == 4
    seguitore._guide_in_attenzione(stato, False)
    assert modello.max_cond_frames_in_attn == 4
    seguitore._guide_in_attenzione(stato, True)
    assert modello.max_cond_frames_in_attn == 7
    seguitore._rimetti_le_guide()
    seguitore._guide_in_attenzione(stato, object())
    assert modello.max_cond_frames_in_attn == 7
    seguitore._rimetti_le_guide()
    assert modello.max_cond_frames_in_attn == 4
    pochi = {"output_dict": {"cond_frame_outputs": {1: None}}}
    seguitore._guide_in_attenzione(pochi, object())
    assert modello.max_cond_frames_in_attn == 4


def test_con_tutto_spento_il_seguito_passa_gli_stessi_argomenti_di_prima(monkeypatch,
                                                                         tmp_path):
    seguitore = segui.Seguitore(tmp_path)
    chiamate: list[dict] = []

    def propaga(filmato, chiave, da, scelte, inizio, fine, emetti, fermati, chi=None,
                vuoti=None, guide=None, lontane=None, aiuto=None, pulita=None,
                davanti=False):
        chiamate.append({"da": da, "inizio": inizio, "fine": fine, "guide": guide,
                         "lontane": lontane, "aiuto": aiuto, "vuoti": vuoti,
                         "pulita": pulita, "davanti": davanti})
        return fine - inizio + 1

    monkeypatch.setattr(seguitore, "_propaga", propaga)
    monkeypatch.setattr(seguitore, "_apri_il_descrittore",
                        lambda nome: pytest.fail("con tutto spento non si apre niente"))
    maschera = numpy.ones((8, 8), dtype=bool)
    scelte = {10: maschera, 40: maschera}
    tratti = [segui.Tratto(10, 0, 25, ()), segui.Tratto(40, 26, 60, (10,))]
    for opzioni in (None, {}, {ml.LONTANE: True}, {ml.IMPARATI: {1: {"pesi": b"x",
                                                                     "soglia": 0.5}}}):
        chiamate.clear()
        fatti = seguitore.segui(Filmato(), scelte, tratti, lambda *a: None, chiave="k",
                                opzioni=opzioni)
        assert fatti == 26 + 35
        assert [c["lontane"] for c in chiamate] == [[], []]
        assert all(c["aiuto"] is None for c in chiamate)
        assert all(c["pulita"] is None for c in chiamate)
        assert not any(c["davanti"] for c in chiamate)
        assert chiamate[1]["guide"] == [(segui.OGGETTO, 10, maschera)]
    assert seguitore._aiuto(Filmato(), "k", None) is None


def test_il_modello_imparato_da_a_sam_un_riquadro_della_misura_giusta_dove_sta_l_oggetto():
    from prove.test_oggetti_imparati import ALTA, LARGA, LATO, Carta, Descrittore, _dove
    from prove.test_oggetti_imparati import _immagine as immagine_con_quadrato

    class Video:
        def quadro(self, indice):
            return immagine_con_quadrato(indice)

    descrittore = Descrittore()
    pesi = numpy.asarray([40.0, 0.0, 0.0, 0.0, -4.0], dtype="<f8").tobytes()
    larga, alta = LATO / LARGA, LATO / ALTA
    voce = {"pesi": pesi, "soglia": 0.5, "larga": larga, "alta": alta}
    aiuto = ml.Aiuto(Video(), {ml.DESCRITTORE: "disegnato", ml.IMPARATI: {1: voce}},
                     lambda nome: (descrittore, Carta), lambda: None)
    x, y = _dove(7)
    riquadro = aiuto.riquadro(1, 7)
    assert riquadro is not None
    x1, y1, x2, y2 = riquadro
    assert x2 - x1 == pytest.approx(larga, abs=1e-6) and y2 - y1 == pytest.approx(alta, abs=1e-6)
    centro_x, centro_y = (x1 + x2) / 2, (y1 + y2) / 2
    assert abs(centro_x - (x + LATO / 2) / LARGA) <= larga
    assert abs(centro_y - (y + LATO / 2) / ALTA) <= alta
    assert aiuto.riquadro(2, 7) is None
    spenta = {"pesi": numpy.asarray([0.0, 0.0, 0.0, 0.0, -9.0], dtype="<f8").tobytes(),
              "soglia": 0.5}
    niente = ml.Aiuto(Video(), {ml.DESCRITTORE: "disegnato", ml.IMPARATI: {1: spenta}},
                      lambda nome: (descrittore, Carta), lambda: None)
    assert niente.riquadro(1, 7) is None
    aiuto.chiudi()
    assert descrittore.chiuso == 1
