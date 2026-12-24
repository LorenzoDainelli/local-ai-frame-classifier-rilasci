from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from officina.errori import ErroreOfficina
from officina.immagini import fotogrammi
from officina.ritocco import segui
from officina.web import (
    cede_il_passo,
    in_disparte,
    lavori,
    perche_in_pausa,
    prova_sul_video,
    ritocco,
)

QUANTI = 40
TRATTI = [segui.Tratto(0, 1, 9), segui.Tratto(10, 11, 19), segui.Tratto(20, 21, 39)]


class SceglitoreFinto:

    def __init__(self, cartella):
        self.clic: list[bool] = []
        self.giri: list[tuple] = []

    def ha_la_scheda(self):
        return True

    def spegni(self):
        pass

    def segui(self, chiave, video, scelte, pezzi, scheda, al_fotogramma, al_passo, fermati,
              salvati, opzioni=None):
        self.giri.append(([t.da for t in pezzi], dict(opzioni or {})))
        for tratto in pezzi:
            for f in range(tratto.inizio, tratto.fine + 1):
                if fermati():
                    return {}
                time.sleep(0.01)
                al_fotogramma(f, tratto.da, f"{tratto.da}:{f}".encode(), 0.9)
        return {}

    def scegli(self, chiave, foto, punti, riquadro, scheda, **altro):
        self.clic.append(scheda)
        return SimpleNamespace(maschera=b"x", punteggio=1.0, larghezza=1, altezza=1,
                               dove="scheda" if scheda else "processore")


ritocco.SceglitoreDiProva = SceglitoreFinto


@pytest.fixture
def banco(monkeypatch, archivio_pieno):
    turno = lavori.TurnoDellaScheda()
    monkeypatch.setattr(lavori, "turno", turno)
    monkeypatch.setattr(in_disparte, "A_PARTE", False)
    monkeypatch.setattr(ritocco, "_i_salvati", lambda chiave: None)
    monkeypatch.setattr(cede_il_passo, "CALMA", 0.2)
    al_clic = ritocco.AlClic("officina.web.ritocco:SceglitoreDiProva")
    prova = prova_sul_video.ProvaSulVideo(archivio_pieno, turno=turno, al_clic=al_clic)
    yield SimpleNamespace(turno=turno, al_clic=al_clic, prova=prova)
    al_clic.chiudi()


def _clic(banco):
    return banco.al_clic.scegli(Path("c"), "foto", Path("foto.jpg"), [], None)


def _in_un_filo(fai):
    esito: dict = {}

    def dentro():
        try:
            esito["dato"] = fai()
        except (ErroreOfficina, RuntimeError, prova_sul_video.Fermata, cede_il_passo.Rinuncia) as errore:
            esito["errore"] = errore

    filo = threading.Thread(target=dentro, daemon=True)
    filo.start()
    return filo, esito


def _segui(banco):
    banco.prova._precedenza().prendi()
    trovate: dict = {}
    banco.prova._segui(Path("c"), "video", Path("v.mp4"), {}, TRATTI, None, lambda voci: None,
                       lambda _da, fin_qui, _soglie: trovate.update(fin_qui))
    return trovate


def test_un_clic_mette_in_pausa_la_prova_e_i_risultati_sono_gli_stessi(banco):
    atteso = _segui(banco)
    banco.al_clic._in_casa.giri.clear()
    filo, esito = _in_un_filo(lambda: _segui(banco))
    time.sleep(0.15)
    assert _clic(banco)["dove"] == "scheda"
    filo.join(10)
    assert esito["dato"] == atteso and len(atteso) == 37
    giri = banco.al_clic._in_casa.giri
    assert giri[0] == ([0, 10, 20], {})
    assert len(giri) == 2 and giri[1][0] in ([10, 20], [0, 10, 20])
    assert giri[1][1] == {segui.DA_CAPO: True}
    assert banco.turno.chi is banco.prova.lavoro
    righe = list(banco.prova.lavoro.righe)
    assert righe.index(cede_il_passo.IN_PAUSA) < righe.index(cede_il_passo.RIPARTE)


def test_tanti_clic_di_fila_e_la_prova_finisce_lo_stesso(banco):
    atteso = _segui(banco)
    filo, esito = _in_un_filo(lambda: _segui(banco))
    for _ in range(6):
        time.sleep(0.07)
        assert _clic(banco)["dove"] == "scheda"
    filo.join(15)
    assert esito["dato"] == atteso


def test_mentre_studia_la_scheda_e_libera_per_le_sagome(banco):
    assert banco.turno.chi is None
    assert _clic(banco)["dove"] == "scheda"
    filo, esito = _in_un_filo(lambda: _segui(banco))
    filo.join(10)
    assert len(esito["dato"]) == 37


def test_col_descrittore_acceso_si_spegne_prima_di_dare_la_scheda(banco):
    storia: list[str] = []

    class Descrittore:
        def apri(self):
            storia.append("apri")

        def chiudi(self):
            storia.append("chiudi")

    prova = banco.prova
    prova._leggi = lambda riga: time.sleep(0.02) or riga
    visti: list[int] = []

    def studia():
        for numero, _ in prova._impronte(Descrittore(), None, list(range(30))):
            visti.append(numero)

    filo, esito = _in_un_filo(studia)
    time.sleep(0.2)
    vero = banco.al_clic._accendi

    def accendi(cartella):
        vero(cartella)
        casa = banco.al_clic._in_casa
        scegli = casa.scegli

        def segna(*argomenti, **altro):
            storia.append("clic")
            return scegli(*argomenti, **altro)

        casa.scegli = segna

    banco.al_clic._accendi = accendi
    assert _clic(banco)["dove"] == "scheda"
    filo.join(10)
    assert "errore" not in esito
    assert visti == list(range(30))
    assert storia == ["apri", "chiudi", "clic", "apri", "chiudi"]
    assert banco.turno.chi is None


def test_i_dettagli_dicono_perche_la_prova_e_in_pausa(banco):
    segue = threading.Event()
    segue.set()
    passo = banco.prova._precedenza()
    passo.seguono = segue.is_set
    filo, esito = _in_un_filo(lambda: _segui(banco))
    time.sleep(0.15)
    _clic(banco)
    time.sleep(1.5)
    aperta = perche_in_pausa.resoconto(passo.diario, banco.al_clic, banco.turno)
    assert "ancora aperta" in aperta and perche_in_pausa.SEGUE in aperta
    assert "scheda di ritocco" in aperta and "cosa fanno i fili" in aperta
    segue.clear()
    filo.join(10)
    assert len(esito["dato"]) == 37
    chiusa = perche_in_pausa.resoconto(passo.diario, banco.al_clic, banco.turno)
    assert "ancora aperta" not in chiusa and "finita" in chiusa
    assert perche_in_pausa.SEGUE in chiusa and "cosa fanno i fili" not in chiusa


def test_si_vede_quale_richiesta_e_in_mano_e_poi_si_toglie(banco):
    visti: list = []
    vero = banco.al_clic._dentro
    banco.al_clic._dentro = lambda *dati: visti.append(banco.al_clic.in_mano()) or vero(*dati)
    _clic(banco)
    assert [tipo for tipo, _ in visti[0]] == ["scegli"]
    assert banco.al_clic.in_mano() == []


def test_ferma_durante_la_pausa_ferma_davvero(banco):
    banco.prova._precedenza().calma = 30.0
    filo, esito = _in_un_filo(lambda: _segui(banco))
    time.sleep(0.15)
    _clic(banco)
    time.sleep(0.2)
    banco.prova.ferma()
    filo.join(5)
    assert not filo.is_alive()
    assert isinstance(esito["errore"], (prova_sul_video.Fermata, cede_il_passo.Rinuncia))


def test_non_riparte_mentre_le_sagome_seguono(banco):
    segue = threading.Event()
    segue.set()
    banco.prova._precedenza().seguono = segue.is_set
    filo, esito = _in_un_filo(lambda: _segui(banco))
    time.sleep(0.15)
    _clic(banco)
    time.sleep(1.0)
    assert banco.turno.chi is banco.al_clic.lavoro
    segue.clear()
    filo.join(10)
    assert len(esito["dato"]) == 37


def test_preparare_un_video_non_toglie_la_scheda_alla_prova(banco):
    banco.prova._precedenza().prendi()
    with pytest.raises(ErroreOfficina):
        banco.al_clic._chiedi(Path("c"), "prepara", scheda=False)
    assert banco.turno.chi is banco.prova.lavoro


def test_si_riprende_dal_primo_tratto_della_stessa_partenza():
    tratti = [segui.Tratto(0, 1, 9), segui.Tratto(10, 11, 19), segui.Tratto(10, 5, 9),
              segui.Tratto(20, 21, 30)]
    assert prova_sul_video.da_dove_riprendere(tratti, None) == tratti
    assert prova_sul_video.da_dove_riprendere(tratti, 10) == tratti[1:]
    assert prova_sul_video.da_dove_riprendere(tratti, 20) == tratti[3:]


def test_da_capo_dimentica_le_riprese(monkeypatch):
    seguitore = segui.Seguitore(Path("c"))
    seguitore._riprese["x"] = {}
    monkeypatch.setattr(seguitore, "_segui", lambda *argomenti: len(seguitore._riprese))
    assert seguitore.segui(None, {}, [], None) == 1
    assert seguitore.segui(None, {}, [], None, opzioni={segui.DA_CAPO: True}) == 0


@pytest.fixture(scope="module")
def filmato(tmp_path_factory):
    av = pytest.importorskip("av")
    numpy = pytest.importorskip("numpy")
    percorso = tmp_path_factory.mktemp("video") / "prova.mp4"
    with av.open(str(percorso), "w") as contenitore:
        traccia = contenitore.add_stream("libx264", rate=30)
        traccia.width, traccia.height, traccia.pix_fmt = 320, 180, "yuv420p"
        traccia.options = {"g": "50", "bf": "3"}
        for f in range(400):
            tela = numpy.full((180, 320, 3), f % 200, dtype=numpy.uint8)
            tela[f % 180, :] = 255
            for pacco in traccia.encode(av.VideoFrame.from_ndarray(tela, format="rgb24")):
                contenitore.mux(pacco)
        for pacco in traccia.encode():
            contenitore.mux(pacco)
    return percorso


@pytest.mark.parametrize("quali", [
    range(400), range(0, 400, 7), [0, 1, 2, 250, 251, 399], [399], [0], [3, 390]])
def test_in_ordine_da_gli_stessi_fotogrammi_letti_uno_per_uno(filmato, quali):
    richieste = [(f, round(f * 1000 / 30)) for f in quali]
    letti = dict(fotogrammi.in_ordine(filmato, reversed(richieste), 160))
    assert sorted(letti) == sorted(quali)
    for f, istante in richieste[::5] or richieste:
        assert letti[f].tobytes() == fotogrammi.uno(filmato, f, istante, 160).tobytes()
