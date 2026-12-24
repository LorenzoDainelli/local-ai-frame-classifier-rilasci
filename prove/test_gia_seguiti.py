from __future__ import annotations

import hashlib
import random

import numpy
import pytest

from officina.ritocco import gia_seguiti, memoria_lunga, segui, visti
from officina.web import prova_sul_video as prova

torch = pytest.importorskip("torch")
LATO = 24
PRIMA_DI_LUI = 16


class Film:

    larghezza = altezza = LATO

    def __init__(self, quanti):
        self.quanti = quanti

    def quadro(self, indice):
        return int(indice)


class Descrittore:

    def apri(self):
        pass

    def descrivi(self, quadri):
        return [numpy.random.default_rng(int(f)).random(8).astype("float32") for f in quadri]

    def chiudi(self):
        pass


def _impasta(*cose) -> int:
    return int.from_bytes(hashlib.sha256(repr(cose).encode()).digest()[:7], "big")


class Modello:

    def __init__(self):
        self.max_cond_frames_in_attn = 4
        self.lavorati = 0

    def init_state(self, video_height, video_width, num_frames):
        return {"quanti": num_frames, "output_dict": {
            "cond_frame_outputs": {}, "non_cond_frame_outputs": {}}, "output_dict_per_obj": {}}

    def add_new_masks(self, inference_state, frame_idx, obj_ids, masks, reconditioning=False):
        uscite = inference_state["output_dict"]
        prima = uscite["non_cond_frame_outputs"].pop(frame_idx, None)
        uscite["cond_frame_outputs"][frame_idx] = _impasta(
            "tua", frame_idx, masks.numpy().tobytes(), prima)

    def propagate_in_video_preflight(self, stato, run_mem_encoder):
        pass

    def _get_orig_video_res_output(self, stato, bassa):
        return bassa, bassa

    def propagate_in_video(self, stato, start_frame_idx, max_frame_num_to_track, reverse,
                           tqdm_disable):
        passo = -1 if reverse else 1
        tue = stato["output_dict"]["cond_frame_outputs"]
        sue = stato["output_dict"]["non_cond_frame_outputs"]
        for n in range(max_frame_num_to_track + 1):
            f = start_frame_idx + passo * n
            if not 0 <= f < stato["quanti"]:
                return
            if f in tue:
                valore = tue[f]
            else:
                self.lavorati += 1
                vicine = sorted(tue, key=lambda t: (abs(t - f), t))[:self.max_cond_frames_in_attn]
                valore = sue[f] = _impasta(
                    f, reverse, sorted((t, tue[t]) for t in vicine),
                    [(k, sue.get(f - passo * k)) for k in range(1, PRIMA_DI_LUI)])
            seme = torch.Generator().manual_seed(valore)
            bassa = torch.rand(1, 1, 3, 3, generator=seme).sub(0.4).mul(9)
            bassa = bassa.repeat_interleave(8, -1).repeat_interleave(8, -2)
            yield f, [1], bassa, bassa, torch.full((1, 1), 3.0 if valore % 5 else -3.0)


def _maschera(seme: int):
    fuori = numpy.zeros((LATO, LATO), dtype=bool)
    fuori[seme % 9:seme % 9 + 8, 3:15] = True
    return fuori


MODI = {
    prova.VECCHIA: {segui.SOGLIE_IN_PIU: prova.SOGLIE},
    prova.LONTANE: {memoria_lunga.DESCRITTORE: "finto", memoria_lunga.LONTANE: True},
    prova.AVANTI: {},
    prova.FUTURO: {segui.GUIDA_DAVANTI: True},
    prova.LONTANE_FUTURO: {memoria_lunga.DESCRITTORE: "finto", memoria_lunga.LONTANE: True,
                           segui.GUIDA_DAVANTI: True}}


def _tutti_i_modi(cartella, quanti, tenute, nascoste, ricorda, si_ferma=0):
    modello = Modello()
    chi = segui.Seguitore(cartella)
    chi._modello, chi._dispositivo = modello, "cpu"
    chi.apri_descrittore = lambda nome: (Descrittore(), None)
    chi.libera = lambda: 6 * 1024 ** 3
    if not ricorda:
        chi._si_ricorda = lambda *_: False
    scelte = {f: _maschera(f) if dati else None for f, dati in tenute.items()}
    tratti = prova.tratti_per(tenute, nascoste, quanti)
    avanti = prova.tratti_in_avanti(tenute, nascoste, quanti)
    fuori = {}
    for modo, opzioni in MODI.items():
        suoi = avanti if modo == prova.AVANTI else tratti
        oltre = gia_seguiti.oltre(avanti) if modo == prova.VECCHIA else ()
        arrivati: dict = {}
        chiesti = [0]

        def fermati(chiesti=chiesti):
            chiesti[0] += 1
            return bool(si_ferma) and chiesti[0] == si_ferma

        restano, da_capo = list(suoi), {}
        while True:
            fermo = [False]

            def ferma(fermati=fermati, fermo=fermo):
                fermo[0] = fermo[0] or fermati()
                return fermo[0]

            ultimo = []

            def arriva(f, da, *altro, arrivati=arrivati, ultimo=ultimo):
                arrivati[f, da] = altro
                ultimo.append(da)

            chi.segui(Film(quanti), scelte, restano, arriva, ferma, "video",
                      {**opzioni, **da_capo, visti.VISTI: visti.opzione(0, tenute, oltre)})
            if not fermo[0]:
                break
            restano = prova.da_dove_riprendere(restano, ultimo[-1] if ultimo else None)
            da_capo = {segui.DA_CAPO: True}
        fuori[modo] = arrivati
    return fuori, modello.lavorati, chi._gia.ripresi


def _un_caso(seme: int):
    caso = random.Random(seme)
    quanti = caso.choice((60, 150, 400))
    risposte = sorted(caso.sample(range(quanti), caso.randint(6, 24)))
    ogni = caso.choice((15, 40, 100))
    tenute_, nascoste = prova.nascondi(risposte, ogni)
    tenute = {f: (b"" if caso.random() < 0.2 else b"x") for f in tenute_}
    return quanti, tenute, nascoste


@pytest.mark.parametrize("seme", range(60))
def test_i_risultati_sono_identici_e_si_lavora_al_massimo_uguale(tmp_path, seme):
    quanti, tenute, nascoste = _un_caso(seme)
    prima, tanti, _ = _tutti_i_modi(tmp_path, quanti, tenute, nascoste, False)
    dopo, meno, _ = _tutti_i_modi(tmp_path, quanti, tenute, nascoste, True)
    assert dopo == prima
    assert meno <= tanti


@pytest.mark.parametrize("seme", range(20))
@pytest.mark.parametrize("si_ferma", [3, 25, 90])
def test_anche_se_la_prova_va_in_pausa_i_risultati_sono_identici(tmp_path, seme, si_ferma):
    quanti, tenute, nascoste = _un_caso(seme)
    prima = _tutti_i_modi(tmp_path, quanti, tenute, nascoste, False, si_ferma)[0]
    assert _tutti_i_modi(tmp_path, quanti, tenute, nascoste, True, si_ferma)[0] == prima


def test_su_un_video_lungo_si_risparmia_davvero(tmp_path):
    risposte = [round(n * 999 / 39) for n in range(40)]
    tenute_, nascoste = prova.nascondi(risposte)
    tenute = dict.fromkeys(tenute_, b"x")
    prima, tanti, _ = _tutti_i_modi(tmp_path, 1000, tenute, nascoste, False)
    dopo, meno, ripresi = _tutti_i_modi(tmp_path, 1000, tenute, nascoste, True)
    assert dopo == prima and ripresi > 0
    assert meno < tanti * 0.9


def test_il_seguito_normale_non_tiene_pezzi(tmp_path):
    chi = segui.Seguitore(tmp_path)
    chi._modello, chi._dispositivo = Modello(), "cpu"
    for _ in range(2):
        chi.segui(Film(40), {5: _maschera(5)}, [segui.Tratto(5, 6, 30)], lambda *_: None,
                  chiave="video")
    assert chi._modello.lavorati == 50 and not chi._gia._strade


def test_dopo_la_prova_le_sagome_ripartono_senza_i_pezzi_riusati(tmp_path):
    chi = segui.Seguitore(tmp_path)
    chi._modello, chi._dispositivo = Modello(), "cpu"
    scelte, tratto = {5: _maschera(5)}, segui.Tratto(5, 6, 30)
    for _ in range(2):
        chi.segui(Film(60), scelte, [tratto], lambda *_: None, chiave="video",
                  opzioni={visti.VISTI: visti.opzione(0, (5,))})
    assert chi._modello.lavorati == 25 and chi._gia.ripresi == 25
    arrivati = []
    chi.segui(Film(60), scelte, [segui.Tratto(5, 31, 40)], lambda f, *_: arrivati.append(f),
              chiave="video")
    assert arrivati == list(range(31, 41))


def test_la_copia_dello_stato_non_tocca_quello_vero():
    peso = torch.zeros(2)
    dentro = {"a": peso}
    stato = {"uno": dentro, "due": dentro, "lista": [1, {2}], "altro": (peso,)}
    copia = gia_seguiti.copia_lo_stato(stato)
    copia["uno"]["b"] = 1
    copia["lista"][1].add(3)
    assert copia["due"] is copia["uno"] and copia["uno"]["a"] is peso
    assert stato["uno"] == {"a": peso} and stato["lista"] == [1, {2}]
