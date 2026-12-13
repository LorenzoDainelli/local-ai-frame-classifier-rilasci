from __future__ import annotations

import base64
import contextlib
import io
import sys
import types

import numpy
import pytest
from PIL import Image

from officina.archivio.database import tutti, uno
from officina.modello import nodi, sagome
from officina.ritocco import maschere, segui
from officina.web import ritocco as ritocco_web
from officina.web import seguire, seguire_sagome
from officina.web.strade import sagome as sagome_strade
from prove import sceglitore_finto
from prove import test_ritocco_video as nel_video
from prove.test_ritocco_lavoro import _file_di

_aspetta = nel_video._aspetta
apri = nel_video.apri
cartella = nel_video.cartella
importato = nel_video.importato
sam3 = nel_video.sam3
turno_pulito = nel_video.turno_pulito

JSON = {"accept": "application/json"}
LARGA, ALTA, QUANTI = 40, 20, 20


def _piena(x: int, larga: int = 6) -> numpy.ndarray:
    fuori = numpy.zeros((ALTA, LARGA), dtype=bool)
    fuori[4:12, x:x + larga] = True
    return fuori


def test_i_nodi_staccati_sullo_stesso_fotogramma_vanno_in_un_passaggio_solo():
    piani = segui.passaggi({7: {5: _piena(2)}, 9: {5: _piena(20)}, 11: {5: _piena(30)}},
                           QUANTI)
    assert piani == [segui.Passaggio(5, 0, QUANTI - 1, {
        7: segui.Tratto(5, 0, 19), 9: segui.Tratto(5, 0, 19), 11: segui.Tratto(5, 0, 19)})]


def test_i_nodi_che_si_coprono_non_si_tagliano_a_vicenda():
    braccio, mano, palla = _piena(2, 20), _piena(10, 4), _piena(30)
    piani = segui.passaggi({1: {5: braccio}, 2: {5: mano}, 3: {5: palla}}, QUANTI)
    assert [sorted(piano.tratti) for piano in piani] == [[1, 3], [2]]
    assert all((piano.da, piano.inizio, piano.fine) == (5, 0, 19) for piano in piani)


def test_ogni_nodo_tiene_le_sue_scelte_e_i_suoi_tratti():
    piani = segui.passaggi({7: {5: _piena(2)}, 9: {5: _piena(20), 15: _piena(22)}}, QUANTI)
    assert piani == [
        segui.Passaggio(5, 0, 19, {7: segui.Tratto(5, 0, 19), 9: segui.Tratto(5, 0, 10)}),
        segui.Passaggio(15, 11, 19, {9: segui.Tratto(15, 11, 19)})]
    assert segui.passaggi({}, QUANTI) == []


class _Tensore(numpy.ndarray):

    def float(self):
        return self.astype(numpy.float32).view(_Tensore)

    def cpu(self):
        return self

    def numpy(self):
        return numpy.asarray(self)

    @property
    def device(self):
        return "cpu"

    def to(self, *_):
        return self


def _torcia_finta() -> types.ModuleType:
    finta = types.ModuleType("torch")
    finta.device = lambda nome: types.SimpleNamespace(type=str(nome))
    finta.inference_mode = contextlib.nullcontext
    finta.autocast = lambda *_, **__: contextlib.nullcontext()
    finta.bfloat16 = "bfloat16"
    finta.from_numpy = lambda dati: numpy.asarray(dati).view(_Tensore)
    finta.sigmoid = lambda valore: 1.0 / (1.0 + numpy.exp(-valore))
    return finta


class _ModelloFinto:

    def __init__(self, sparisce: int | None = None):
        self.aggiunte: list = []
        self.riagganci: list = []
        self.giri: list = []
        self.sparisce = sparisce

    def init_state(self, video_height, video_width, num_frames):
        return {"quanti": num_frames, "output_dict": {"non_cond_frame_outputs": {}},
                "output_dict_per_obj": {}}

    def add_new_masks(self, inference_state, frame_idx, obj_ids, masks, reconditioning=False):
        if "scelte" not in inference_state:
            assert not reconditioning
            self.aggiunte.append((frame_idx, list(obj_ids), tuple(masks.shape)))
            inference_state["oggetti"] = list(obj_ids)
            inference_state["scelte"] = numpy.asarray(masks)
            inference_state["tracciati"] = {frame_idx}
            return
        if frame_idx not in inference_state["tracciati"]:
            raise RuntimeError(f"No existing output found for frame {frame_idx}")
        if not reconditioning:
            assert not set(obj_ids) & set(inference_state["oggetti"])
            self.aggiunte.append((frame_idx, list(obj_ids), tuple(masks.shape)))
            inference_state["oggetti"] += list(obj_ids)
            inference_state["scelte"] = numpy.concatenate(
                [inference_state["scelte"], numpy.asarray(masks)])
            return
        assert set(obj_ids) <= set(inference_state["oggetti"])
        self.riagganci.append((frame_idx, list(obj_ids), bool(numpy.asarray(masks).any())))
        for oggetto, maschera in zip(obj_ids, numpy.asarray(masks)):
            inference_state["scelte"][inference_state["oggetti"].index(oggetto)] = maschera

    def _get_orig_video_res_output(self, stato, maschere_basse):
        return maschere_basse, maschere_basse

    def propagate_in_video_preflight(self, inference_state, run_mem_encoder):
        assert run_mem_encoder

    def propagate_in_video(self, stato, start_frame_idx, max_frame_num_to_track, reverse,
                           tqdm_disable):
        self.giri.append((start_frame_idx, max_frame_num_to_track, reverse))
        passo = -1 if reverse else 1

        def giro():
            for quanto in range(max_frame_num_to_track + 1):
                indice = start_frame_idx + passo * quanto
                if not 0 <= indice < stato["quanti"]:
                    return
                stato["tracciati"].add(indice)
                piena = numpy.where(stato["scelte"], 5.0, -5.0)[:, None].view(_Tensore)
                punteggi = numpy.array([[-4.0 if oggetto == self.sparisce else 4.0]
                                        for oggetto in stato["oggetti"]]).view(_Tensore)
                yield indice, list(stato["oggetti"]), piena, piena, punteggi

        return giro()


def _seguitore(tmp_path, modello) -> segui.Seguitore:
    chi = segui.Seguitore(tmp_path / "modelli" / "sam" / "sam3")
    chi._modello = modello
    chi._dispositivo = "cpu"
    return chi


def test_sam31_segue_piu_nodi_in_un_solo_stato(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    modello = _ModelloFinto()
    filmato = types.SimpleNamespace(larghezza=LARGA, altezza=ALTA, quanti=QUANTI)
    scelte_per = {7: {5: _piena(2)}, 9: {5: _piena(20), 15: _piena(22)}}
    piani = segui.passaggi(scelte_per, QUANTI)
    arrivati, conti = [], []
    fatti = _seguitore(tmp_path, modello).segui_insieme(
        filmato, scelte_per, piani, lambda *dati: arrivati.append(dati),
        al_conto=lambda fatti, attesi: conti.append((fatti, attesi)))
    assert [(da, ids, forma) for da, ids, forma in modello.aggiunte] == [
        (5, [1, 2], (2, ALTA, LARGA)), (15, [1], (1, ALTA, LARGA))]
    assert modello.giri == [(5, 14, False), (5, 5, True), (15, 4, False), (15, 4, True)]
    per_nodo: dict = {}
    for chi, indice, da, maschera, sicurezza in arrivati:
        per_nodo.setdefault(chi, {})[indice] = (da, maschera, sicurezza)
    assert sorted(per_nodo[7]) == list(range(QUANTI))
    assert {da for da, _, _ in per_nodo[7].values()} == {5}
    assert sorted(per_nodo[9]) == list(range(QUANTI))
    assert {per_nodo[9][i][0] for i in range(11)} == {5}
    assert {per_nodo[9][i][0] for i in range(11, QUANTI)} == {15}
    assert maschere.apri(per_nodo[7][3][1]).x == 2
    assert maschere.apri(per_nodo[9][3][1]).x == 20
    assert maschere.apri(per_nodo[9][17][1]).x == 22
    assert fatti == len(arrivati) == 2 * QUANTI
    assert conti[-1] == (QUANTI + 9, QUANTI + 9)


def test_un_nodo_che_sparisce_lascia_il_buco_solo_a_lui(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    modello = _ModelloFinto(sparisce=2)
    filmato = types.SimpleNamespace(larghezza=LARGA, altezza=ALTA, quanti=QUANTI)
    scelte_per = {"a": {0: _piena(2)}, "b": {0: _piena(20)}}
    arrivati = []
    _seguitore(tmp_path, modello).segui_insieme(
        filmato, scelte_per, segui.passaggi(scelte_per, QUANTI),
        lambda *dati: arrivati.append(dati))
    assert all(maschera for chi, _, _, maschera, _ in arrivati if chi == "a")
    assert all(maschera == b"" for chi, _, _, maschera, _ in arrivati if chi == "b")


def test_fermati_ferma_tutti_i_nodi_insieme(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", _torcia_finta())
    filmato = types.SimpleNamespace(larghezza=LARGA, altezza=ALTA, quanti=QUANTI)
    scelte_per = {1: {0: _piena(2)}, 2: {0: _piena(20)}}
    arrivati = []
    fatti = _seguitore(tmp_path, _ModelloFinto()).segui_insieme(
        filmato, scelte_per, segui.passaggi(scelte_per, QUANTI),
        lambda *dati: arrivati.append(dati), fermati=lambda: len(arrivati) >= 6)
    assert fatti == len(arrivati) == 6


@pytest.fixture(autouse=True)
def seguitore_nuovo(monkeypatch):
    nuovo = seguire_sagome.SeguitoreDelleSagome()
    monkeypatch.setattr(seguire_sagome, "seguitore", nuovo)
    yield nuovo
    nuovo.lascia_tutto()
    nuovo.lavoro.aspetta_che_finisca(5.0)


@pytest.fixture
def pronto(importato):
    file_id = _file_di(importato, "giro.mp4")
    with importato.scrittura() as connessione:
        scatto_id = uno(connessione, "SELECT scatto_id FROM file_media WHERE id = ?",
                        file_id)["scatto_id"]
        tre = [nodi.crea(connessione, nome) for nome in ("cosa_finta", "altra_finta",
                                                         "terza_finta")]
    return {"archivio": importato, "file_id": file_id, "scatto_id": scatto_id, "nodi": tre}


def _preparato(cliente, file_id) -> dict:
    assert cliente.post(f"/api/sagome/video/{file_id}/prepara").status_code == 200
    assert _aspetta(lambda: cliente.get(f"/api/sagome/video/{file_id}/pronto").json()["stato"]
                    == seguire.PRONTO)
    return cliente.get(f"/api/sagome/video/{file_id}/pronto").json()


def _png(pezzo) -> str:
    scritto = io.BytesIO()
    Image.fromarray(pezzo.astype(numpy.uint8) * 255, "L").save(scritto, "PNG")
    return base64.b64encode(scritto.getvalue()).decode("ascii")


def _sagoma(pronto, preparato, nodo, fotogramma, x, **altro) -> dict:
    pezzo = numpy.ones((8, 10), dtype=bool)
    return {"scatto_id": pronto["scatto_id"], "file_id": pronto["file_id"], "nodo_id": nodo,
            "come": sagome.MANO, "fotogramma": fotogramma,
            "larghezza": preparato["larghezza"], "altezza": preparato["altezza"],
            "x": x, "y": 4, "larga": 10, "alta": 8, "png": _png(pezzo), **altro}


def _insieme(cliente, pronto, quali) -> dict:
    elenco = ",".join(str(nodo) for nodo in quali)
    risposta = cliente.get(f"/api/sagome/insieme/{pronto['file_id']}?nodi={elenco}")
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


def test_tutti_i_nodi_si_seguono_con_un_solo_comando(apri, pronto, sam3):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    quanti = preparato["quanti"]
    uno_, due, tre = pronto["nodi"]
    for nodo, x in ((uno_, 4), (due, 40), (tre, 80)):
        dati = cliente.post("/api/sagome/salva", headers=JSON,
                            json=_sagoma(pronto, preparato, nodo, 1, x, segui=False)).json()
        assert "seguita" not in dati
    assert seguire_sagome.seguitore.stato(pronto["file_id"], uno_)["stato"] == \
        seguire_sagome.FERMA
    assert sceglitore_finto.seguiti(sam3) == []
    partito = cliente.post(f"/api/sagome/insieme/{pronto['file_id']}/segui", headers=JSON,
                           json={"nodi": [uno_, due, tre, due]})
    assert partito.status_code == 200, partito.text
    assert set(partito.json()["nodi"]) == {str(uno_), str(due), str(tre)}
    assert _aspetta(lambda: _insieme(cliente, pronto, [uno_, due, tre])["insieme"]["stato"]
                    == seguire_sagome.SEGUITA)
    fatto = _insieme(cliente, pronto, [uno_, due, tre])
    assert fatto["insieme"]["fatti"] == fatto["insieme"]["quanti"] == quanti - 1
    assert fatto["insieme"]["nodi"] == 3 and fatto["insieme"]["passaggi"] == 2
    for nodo in (uno_, due, tre):
        voce = fatto["nodi"][str(nodo)]
        assert voce["seguita"]["stato"] == seguire_sagome.SEGUITA
        assert [r["fotogramma"] for r in voce["fotogrammi"]] == list(range(quanti))
        assert [r["fotogramma"] for r in voce["fotogrammi"] if r["come"] != "seguita"] == [1]
    giri = sceglitore_finto.seguiti(sam3)
    assert len(giri) == 1 and giri[0]["insieme"]
    assert giri[0]["passaggi"] == [[1, 2, quanti - 1, sorted([uno_, due, tre])],
                                   [1, 0, 0, sorted([uno_, due, tre])]]
    with pronto["archivio"].lettura() as connessione:
        per_nodo = {r["nodo_id"]: r["q"] for r in tutti(
            connessione, "SELECT nodo_id, count(*) AS q FROM sagome WHERE come = 'seguita' "
            "GROUP BY nodo_id")}
        origini = {r["nodo_id"]: r["origine"] for r in tutti(
            connessione, "SELECT s.nodo_id, count(DISTINCT s.origine_id) AS origine FROM sagome s "
            "JOIN sagome u ON u.id = s.origine_id AND u.nodo_id = s.nodo_id "
            "WHERE s.come = 'seguita' GROUP BY s.nodo_id")}
    assert per_nodo == {uno_: quanti - 1, due: quanti - 1, tre: quanti - 1}
    assert origini == {uno_: 1, due: 1, tre: 1}


def test_chi_non_ha_ancora_la_sagoma_resta_fermo(apri, pronto):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    uno_, due, _ = pronto["nodi"]
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, uno_, 2, 4, segui=False))
    cliente.post(f"/api/sagome/insieme/{pronto['file_id']}/segui", json={"nodi": [uno_, due]})
    assert _aspetta(lambda: _insieme(cliente, pronto, [uno_, due])["insieme"]["stato"]
                    == seguire_sagome.SEGUITA)
    fatto = _insieme(cliente, pronto, [uno_, due])
    assert fatto["insieme"]["nodi"] == 1
    assert fatto["nodi"][str(due)]["seguita"]["stato"] == seguire_sagome.FERMA
    assert fatto["nodi"][str(due)]["fotogrammi"] == []
    assert len(fatto["nodi"][str(uno_)]["fotogrammi"]) == preparato["quanti"]


def test_due_nodi_che_si_coprono_fanno_due_passaggi(apri, pronto, sam3):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    uno_, due, _ = pronto["nodi"]
    for nodo in (uno_, due):
        cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, nodo, 0, 10,
                                                       segui=False))
    cliente.post(f"/api/sagome/insieme/{pronto['file_id']}/segui", json={"nodi": [uno_, due]})
    assert _aspetta(lambda: _insieme(cliente, pronto, [uno_, due])["insieme"]["stato"]
                    == seguire_sagome.SEGUITA)
    fatto = _insieme(cliente, pronto, [uno_, due])
    assert fatto["insieme"]["passaggi"] == 2
    assert fatto["insieme"]["quanti"] == 2 * (preparato["quanti"] - 1)
    giri = sceglitore_finto.seguiti(sam3)
    assert [voce[3] for voce in giri[-1]["passaggi"]] == [[uno_], [due]]


def test_senza_nessuna_sagoma_non_parte_e_lo_dice(apri, pronto):
    cliente = apri()
    _preparato(cliente, pronto["file_id"])
    risposta = cliente.post(f"/api/sagome/insieme/{pronto['file_id']}/segui", headers=JSON,
                            json={"nodi": pronto["nodi"][:2]})
    assert risposta.status_code == 400
    assert risposta.json()["messaggio"] == sagome_strade.NESSUNA_DA_SEGUIRE


@pytest.mark.parametrize("corpo", [{}, {"nodi": []}, {"nodi": [0]}, {"nodi": ["1"]},
                                   {"nodi": [True]}, {"nodi": list(range(1, 70))}])
def test_i_nodi_sbagliati_non_si_capiscono(apri, pronto, corpo):
    cliente = apri()
    risposta = cliente.post(f"/api/sagome/insieme/{pronto['file_id']}/segui", headers=JSON,
                            json=corpo)
    assert risposta.status_code == 400
    assert risposta.json()["messaggio"] == sagome_strade.NON_SI_CAPISCE
    assert cliente.get(f"/api/sagome/insieme/{pronto['file_id']}?nodi=a,b",
                       headers=JSON).status_code == 400
    assert cliente.post("/api/sagome/salva", headers=JSON,
                        json={"segui": "no"}).status_code == 400


def test_se_il_seguito_insieme_si_rompe_lo_dice_per_ogni_nodo(apri, pronto):
    cliente = apri("Rotta")
    preparato = _preparato(cliente, pronto["file_id"])
    uno_, due, _ = pronto["nodi"]
    for nodo, x in ((uno_, 4), (due, 60)):
        cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, nodo, 1, x,
                                                       segui=False))
    cliente.post(f"/api/sagome/insieme/{pronto['file_id']}/segui", json={"nodi": [uno_, due]})
    assert _aspetta(lambda: _insieme(cliente, pronto, [uno_, due])["insieme"]["stato"]
                    == seguire_sagome.GUASTA)
    fatto = _insieme(cliente, pronto, [uno_, due])
    for voce in (fatto["insieme"], *(fatto["nodi"][str(n)]["seguita"] for n in (uno_, due))):
        assert voce["stato"] == seguire_sagome.GUASTA
        assert voce["guasto"] == ritocco_web.NON_SEGUE
        assert "segreta" not in voce["dettaglio"]


def test_fermare_il_gruppo_ferma_tutti(apri, pronto):
    cliente = apri("Lentissimo")
    preparato = _preparato(cliente, pronto["file_id"])
    uno_, due, _ = pronto["nodi"]
    for nodo, x in ((uno_, 4), (due, 60)):
        cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, nodo, 1, x,
                                                       segui=False))
    cliente.post(f"/api/sagome/insieme/{pronto['file_id']}/segui", json={"nodi": [uno_, due]})
    assert _aspetta(lambda: _insieme(cliente, pronto, [uno_, due])["insieme"]["stato"]
                    == seguire_sagome.IN_LAVORO)
    fermato = cliente.post(f"/api/sagome/insieme/{pronto['file_id']}/ferma",
                           json={"nodi": [uno_, due]})
    assert fermato.status_code == 200
    assert _aspetta(lambda: _insieme(cliente, pronto, [uno_, due])["insieme"]["stato"]
                    == seguire_sagome.FERMATA)
    fatto = _insieme(cliente, pronto, [uno_, due])
    assert {fatto["nodi"][str(n)]["seguita"]["stato"] for n in (uno_, due)} == {
        seguire_sagome.FERMATA}


def test_seguire_di_nuovo_tutti_i_nodi_non_perde_i_voti(apri, pronto, sam3):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    uno_, due, _ = pronto["nodi"]
    for nodo, x in ((uno_, 4), (due, 40)):
        cliente.post("/api/sagome/salva", headers=JSON,
                     json=_sagoma(pronto, preparato, nodo, 1, x, segui=False))

    def segui_tutti(nuovo_giro: bool = True) -> dict:
        giri = len(sceglitore_finto.seguiti(sam3))
        cliente.post(f"/api/sagome/insieme/{pronto['file_id']}/segui", headers=JSON,
                     json={"nodi": [uno_, due]})
        assert _aspetta(lambda: (len(sceglitore_finto.seguiti(sam3)) > giri or not nuovo_giro)
                        and _insieme(cliente, pronto, [uno_, due])["insieme"]["stato"]
                        == seguire_sagome.SEGUITA)
        fatto = _insieme(cliente, pronto, [uno_, due])
        return {nodo: {r["fotogramma"]: r for r in fatto["nodi"][str(nodo)]["fotogrammi"]}
                for nodo in (uno_, due)}

    prima = segui_tutti()
    for nodo, fotogramma, buona in ((uno_, 0, True), (due, 2, False)):
        risposta = cliente.post(f"/api/sagome/{prima[nodo][fotogramma]['id']}/buona",
                                json={"buona": buona})
        assert risposta.status_code == 200
    dopo = segui_tutti(nuovo_giro=False)
    assert dopo[uno_][0]["controllata"] and dopo[uno_][0]["buona"]
    assert dopo[due][2]["controllata"] and not dopo[due][2]["buona"]
    assert not dopo[uno_][2]["controllata"] and not dopo[due][0]["controllata"]
    assert len(sceglitore_finto.seguiti(sam3)) == 1
    assert {nodo: [r["id"] for r in righe.values()] for nodo, righe in dopo.items()} == \
        {nodo: [r["id"] for r in righe.values()] for nodo, righe in prima.items()}
