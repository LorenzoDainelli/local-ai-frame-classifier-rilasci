from __future__ import annotations

import json
import pathlib
import sys
import types

import numpy
import pytest

from officina.volti import insight
from officina.volti import scheda as scheda_mod
from officina.volti.rilevatore import Faccia


def _faccia(spostata=0.0, impronta=None):
    return Faccia((0.1 + spostata, 0.2, 0.3, 0.4), 0.9, 10.0,
                  impronta or [1.0, 0.0, 0.0])


def test_uguali_se_tutto_coincide_entro_gli_scarti():
    assert scheda_mod.perche_diverse([_faccia()], [_faccia(0.001)]) is None
    assert scheda_mod.perche_diverse([], []) is None


@pytest.mark.parametrize("dopo,motivo", [
    ([], "quanti"),
    ([_faccia(0.01)], "riquadro"),
    ([Faccia((0.1, 0.2, 0.3, 0.4), 0.8, 10.0, [1.0, 0.0, 0.0])], "sicurezza"),
    ([Faccia((0.1, 0.2, 0.3, 0.4), 0.9, 11.0, [1.0, 0.0, 0.0])], "nitidezza"),
    ([_faccia(impronta=[0.99, 0.14, 0.0])], "impronta"),
])
def test_diverse_dice_perche(dopo, motivo):
    assert scheda_mod.perche_diverse([_faccia()], dopo) == motivo


def test_la_somiglianza_minima_sposta_ogni_confronto_al_massimo_di_un_centesimo():
    distanza = (2 * (1 - scheda_mod.SOMIGLIANZA_MINIMA)) ** 0.5
    assert distanza <= 0.01 + 1e-12


def test_la_scheda_si_sceglie_solo_se_uguale_e_piu_veloce(tmp_path):
    posto = tmp_path / scheda_mod.FILE
    prova = scheda_mod.Prova(posto, "k")
    for _ in range(scheda_mod.PROVE + 1):
        assert not prova.decisa
        prova.segna([_faccia()], [_faccia()], 2.0, 1.0)
    assert prova.esito == scheda_mod.SCHEDA
    assert json.loads(posto.read_text())["esito"] == scheda_mod.SCHEDA
    assert scheda_mod.Prova(posto, "k").esito == scheda_mod.SCHEDA
    assert scheda_mod.Prova(posto, "altra").esito is None


def test_la_scheda_piu_lenta_non_si_usa(tmp_path):
    prova = scheda_mod.Prova(tmp_path / scheda_mod.FILE, "k")
    for _ in range(scheda_mod.PROVE + 1):
        prova.segna([_faccia()], [_faccia()], 1.0, 2.0)
    assert prova.esito == scheda_mod.PROCESSORE


def test_una_sola_differenza_basta_per_restare_sul_processore(tmp_path):
    prova = scheda_mod.Prova(tmp_path / scheda_mod.FILE, "k")
    prova.segna([_faccia()], [_faccia()], 2.0, 1.0)
    prova.segna([_faccia()], [], 2.0, 1.0)
    assert prova.esito == scheda_mod.PROCESSORE


class _Sessione:
    def __init__(self, fornitore, sposta):
        self.fornitore = fornitore
        self.sposta = sposta
        self.giri = 0

    def get_inputs(self):
        return [types.SimpleNamespace(name="x")]

    def run(self, uscite, ingressi):
        self.giri += 1
        return []


def _motore_finto(monkeypatch, fornitori):
    finto = types.SimpleNamespace(
        __version__="1.24.1",
        get_available_providers=lambda: fornitori,
        SessionOptions=lambda: types.SimpleNamespace(
            add_free_dimension_override_by_name=lambda nome, valore: None),
        ExecutionMode=types.SimpleNamespace(ORT_SEQUENTIAL=1),
        InferenceSession=lambda posto, sess_options, providers: _Sessione(providers[0], 0.0))
    monkeypatch.setitem(sys.modules, "onnxruntime", finto)
    monkeypatch.setattr(insight, "cosa_manca", lambda _c: "")
    monkeypatch.setattr(scheda_mod, "chiave", lambda *a, **k: "k")
    return finto


def _rilevatore(tmp_path, monkeypatch, fornitori, scheda_diversa=False, scheda_rotta=False,
                solo_processore=False):
    _motore_finto(monkeypatch, fornitori)
    ril = insight.Rilevatore(tmp_path, solo_processore=solo_processore)
    ril.chi = []

    def guarda(immagine):
        sulla = ril._trova.fornitore == scheda_mod.FORNITORE
        ril.chi.append("scheda" if sulla else "processore")
        if sulla and scheda_rotta:
            raise RuntimeError("rotta")
        ril.conteggio.immagini += 1
        return [_faccia(0.05 if sulla and scheda_diversa else 0.0)]

    monkeypatch.setattr(ril, "_guarda", guarda)
    return ril


def test_senza_scheda_resta_tutto_sul_processore(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, ["CPUExecutionProvider"])
    ril.guarda(object())
    assert ril.chi == ["processore"] and not ril.sulla_scheda


def test_solo_processore_non_prova_neanche_la_scheda(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"],
                      solo_processore=True)
    for _ in range(3):
        ril.guarda(object())
    assert ril.chi == ["processore"] * 3 and not ril.sulla_scheda
    assert ril._prova is None and ril._sulla_scheda is None
    assert not (ril.casa / scheda_mod.FILE).exists()


def _orologio(monkeypatch, processore, scheda):
    passi = []
    for _ in range(1000):
        passi += [0.0, processore, 0.0, scheda]
    tempi = iter(passi)
    monkeypatch.setattr(insight.time, "perf_counter", lambda: next(tempi))


@pytest.mark.parametrize("processore,scheda,dopo", [(2.0, 1.0, "scheda"),
                                                    (1.0, 2.0, "processore")])
def test_durante_la_prova_si_tiene_il_processore_e_poi_decide_il_tempo(
        tmp_path, monkeypatch, processore, scheda, dopo):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"])
    _orologio(monkeypatch, processore, scheda)
    for _ in range(scheda_mod.PROVE + 1):
        assert ril.guarda(object())[0].riquadro[0] == pytest.approx(0.1)
    assert ril.conteggio.immagini == scheda_mod.PROVE + 1
    assert ril.chi[:2] == ["processore", "scheda"]
    assert json.loads((ril.casa / scheda_mod.FILE).read_text())["esito"] == dopo
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == [dopo]
    ril.spegni()
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == [dopo]


def test_risultati_diversi_tengono_il_processore_per_sempre(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"],
                      scheda_diversa=True)
    risposta = ril.guarda(object())
    assert risposta[0].riquadro[0] == pytest.approx(0.1)
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == ["processore"]
    ril.spegni()
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == ["processore"]


def test_una_scheda_che_si_rompe_lascia_il_lavoro_al_processore(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"],
                      scheda_rotta=True)
    assert len(ril.guarda(object())) == 1
    ril.chi.clear()
    ril.guarda(object())
    assert ril.chi == ["processore"]


@pytest.mark.parametrize("scritto, atteso", [
    ({"esito": "scheda", "motivo": "uguali_e_piu_veloce", "secondi_processore": 9.0,
      "secondi_scheda": 3.0}, "Sulla scheda video: stessi volti del processore, 3,0 volte più veloce."),
    ({"esito": "processore", "motivo": "uguali_ma_non_piu_veloce"},
     "Sul processore: la scheda video trova gli stessi volti ma non è più veloce."),
    ({"esito": "processore", "motivo": "impronta"},
     "Sul processore: la scheda video non trovava esattamente gli stessi volti."),
    ({"esito": "processore", "motivo": "guasto"},
     "Sul processore: la scheda video si è rotta durante la prova."),
])
def test_si_vede_chi_ha_vinto_la_prova(tmp_path, scritto, atteso):
    posto = tmp_path / scheda_mod.FILE
    posto.write_text(json.dumps(scritto), encoding="utf-8")
    assert scheda_mod.da_mostrare(posto) == atteso


def test_senza_prova_non_si_dice_niente(tmp_path):
    assert scheda_mod.da_mostrare(tmp_path / scheda_mod.FILE) is None
    (tmp_path / scheda_mod.FILE).write_text("rotto", encoding="utf-8")
    assert scheda_mod.da_mostrare(tmp_path / scheda_mod.FILE) is None


def test_la_prova_scrive_quello_che_poi_si_mostra(tmp_path):
    posto = tmp_path / scheda_mod.FILE
    prova = scheda_mod.Prova(posto, "chiave")
    prova._decidi(scheda_mod.SCHEDA, "uguali_e_piu_veloce")
    assert scheda_mod.da_mostrare(posto).startswith("Sulla scheda video")


def test_durante_la_prova_si_vede_a_che_punto_e(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"])
    _orologio(monkeypatch, 2.0, 1.0)
    ril.accendi()
    posto = ril.casa / scheda_mod.FILE
    assert scheda_mod.da_mostrare(posto).startswith(
        f"Prova della scheda video: 0 di {scheda_mod.PROVE} foto")
    for _ in range(6):
        ril.guarda(object())
    assert scheda_mod.da_mostrare(posto).startswith(
        f"Prova della scheda video: 5 di {scheda_mod.PROVE} foto")
    di_nuovo = scheda_mod.Prova(posto, "k")
    assert not di_nuovo.decisa


def test_senza_scheda_su_windows_lo_dice_e_poi_riprova(tmp_path, monkeypatch):
    monkeypatch.setattr(insight.sys, "platform", "win32")
    ril = _rilevatore(tmp_path, monkeypatch, ["CPUExecutionProvider"])
    ril.guarda(object())
    posto = ril.casa / scheda_mod.FILE
    assert scheda_mod.da_mostrare(posto) == \
        "Sul processore: il programma non trova la scheda video per i volti."
    assert not scheda_mod.Prova(posto, "k").decisa
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"])
    ril.guarda(object())
    assert ril._prova is not None


def test_scheda_che_non_parte_lo_dice(tmp_path, monkeypatch):
    finto = _motore_finto(monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"])

    def sessione(posto, sess_options, providers):
        if providers[0] == scheda_mod.FORNITORE:
            raise RuntimeError("niente")
        return _Sessione(providers[0], 0.0)

    finto.InferenceSession = sessione
    ril = insight.Rilevatore(tmp_path)
    ril.accendi()
    assert not ril.sulla_scheda
    assert scheda_mod.da_mostrare(ril.casa / scheda_mod.FILE) == (
        "Sul processore: la scheda video si è rotta durante la prova, dopo 0 foto con "
        "volti uguali. Dettaglio tecnico: RuntimeError. Rotta 1 volta su 3: la prova si "
        "rifà al prossimo avvio dei volti.")


def test_la_scheda_si_scalda_prima_della_prova(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"])
    ril.accendi()
    trova, riconosce = ril._sulla_scheda
    assert all(sessione.giri == 1 for sessione in trova.sessioni.values())
    assert riconosce.giri == 1
    assert ril._sul_processore[0].giri == 0
    assert ril.chi == []


def test_se_si_rompe_scaldandosi_resta_il_processore_e_lo_dice(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"])

    def rotto(uscite, ingressi):
        raise RuntimeError("Non-zero status code returned while running Reshape node. "
                           "80070057 The parameter is incorrect.")

    vera = insight._scalda

    def scalda_rotto(trova, riconosce):
        riconosce.run = rotto
        vera(trova, riconosce)

    monkeypatch.setattr(insight, "_scalda", scalda_rotto)
    ril.guarda(object())
    assert ril.chi == ["processore"] and not ril.sulla_scheda
    scritto = json.loads((ril.casa / scheda_mod.FILE).read_text())
    assert scritto["dettaglio"] == "RuntimeError Reshape 80070057"


def test_il_dettaglio_del_guasto_tiene_solo_tipo_nodo_e_codici():
    class Fail(RuntimeError):
        pass

    guasto = Fail("[ONNXRuntimeError] : 1 : FAIL : Non-zero status code returned while "
                  "running Conv node. Name:'Conv_12' Status Message: "
                  r"C:\Users\Qualcuno\Foto\x.jpg D:\a\_work\1\s\dml\DmlCommandRecorder.cpp(372)"
                  "\\onnxruntime_pybind11_state.pyd!00007FFB1234ABCD: (caller: 00007FFB) "
                  "Exception(1) tid(1a2b) 887A0005 The GPU device instance has been suspended.")
    dettaglio = scheda_mod.dettaglio_del_guasto(guasto)
    assert dettaglio == "Fail Conv 887A0005"
    assert "Qualcuno" not in dettaglio and "Foto" not in dettaglio


def test_la_scheda_rotta_dice_dopo_quante_e_perche(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"],
                      scheda_rotta=True)
    ril.guarda(object())
    scritto = json.loads((ril.casa / scheda_mod.FILE).read_text())
    assert scritto["dettaglio"] == "RuntimeError"
    assert scheda_mod.da_mostrare(ril.casa / scheda_mod.FILE) == (
        "Sul processore: la scheda video si è rotta durante la prova, dopo 0 foto con "
        "volti uguali. Dettaglio tecnico: RuntimeError. Rotta 1 volta su 3: la prova si "
        "rifà al prossimo avvio dei volti.")


def test_dopo_tre_rotture_resta_sul_processore(tmp_path, monkeypatch):
    for volta in range(1, scheda_mod.ROTTURE_MASSIME + 1):
        ril = _rilevatore(tmp_path, monkeypatch,
                          [scheda_mod.FORNITORE, "CPUExecutionProvider"], scheda_rotta=True)
        assert len(ril.guarda(object())) == 1
        assert ril.chi == ["processore", "scheda"]
        scritto = json.loads((ril.casa / scheda_mod.FILE).read_text())
        assert scritto["rotture"] == volta
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"],
                      scheda_rotta=True)
    ril.guarda(object())
    assert ril.chi == ["processore"]
    assert scheda_mod.da_mostrare(ril.casa / scheda_mod.FILE).endswith(
        "Dettaglio tecnico: RuntimeError.")


def test_se_dopo_una_rottura_va_bene_decide_come_sempre(tmp_path, monkeypatch):
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"],
                      scheda_rotta=True)
    ril.guarda(object())
    ril = _rilevatore(tmp_path, monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"])
    _orologio(monkeypatch, 2.0, 1.0)
    for _ in range(scheda_mod.PROVE + 1):
        ril.guarda(object())
    scritto = json.loads((ril.casa / scheda_mod.FILE).read_text())
    assert scritto["esito"] == "scheda" and scritto["rotture"] == 1


def test_una_prova_vecchia_si_rifa_con_la_prova_nuova(tmp_path):
    posto = tmp_path / scheda_mod.FILE
    vecchia = "1.24.1|2-scrfd-adaface|591.44|NVIDIA GeForce RTX 3060"
    posto.write_text(json.dumps({"chiave": vecchia, "esito": "processore",
                                 "motivo": "guasto"}), encoding="utf-8")
    esame = types.SimpleNamespace(driver="591.44",
                                  schede=[types.SimpleNamespace(nome="NVIDIA GeForce RTX 3060")])
    nuova = scheda_mod.chiave("1.24.1", "2-scrfd-adaface", esame)
    assert nuova != vecchia and nuova.startswith(vecchia)
    assert not scheda_mod.Prova(posto, nuova).decisa


def test_sulla_scheda_ogni_lato_ha_la_sua_misura_fissa(tmp_path, monkeypatch):
    finto = _motore_finto(monkeypatch, [scheda_mod.FORNITORE, "CPUExecutionProvider"])
    fatte = []

    class Opzioni(types.SimpleNamespace):
        def __init__(self):
            super().__init__(fisse={})

        def add_free_dimension_override_by_name(self, nome, valore):
            self.fisse[nome] = valore

    class Sessione:
        def __init__(self, posto, sess_options, providers):
            self.nome = pathlib.Path(posto).name
            self.fisse = dict(sess_options.fisse)
            fatte.append((self.nome, self.fisse))

        def run(self, uscite, ingressi):
            return [self.fisse]

    finto.SessionOptions = Opzioni
    finto.InferenceSession = Sessione
    ril = insight.Rilevatore(tmp_path)
    trova, riconosce = ril._sessioni(finto, [scheda_mod.FORNITORE], sulla_scheda=True)
    assert sorted(trova.sessioni) == sorted((*insight.LATI_DEL_QUADRATO,
                                             insight.LATO_PER_I_VOLTI_GRANDI))
    for lato in trova.sessioni:
        ingresso = numpy.zeros((1, 3, lato, lato), dtype=numpy.float32)
        assert trova.run(None, {"x": ingresso}) == [{"?": lato}]
    with pytest.raises(ValueError):
        trova.run(None, {"x": numpy.zeros((1, 3, 640, 320), dtype=numpy.float32)})
    assert riconosce.fisse == {"batch_size": 1}
    processore = ril._sessioni(finto, ["CPUExecutionProvider"])
    assert [s.fisse for s in processore] == [{}, {}]
