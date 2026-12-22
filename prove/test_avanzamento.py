from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from officina.web import avanzamento
from officina.web.lavori import Lavoro, TurnoDellaScheda

JS = Path(__file__).resolve().parent.parent / "officina" / "web" / "statici" / "js"
NODE = shutil.which("node")


class Orologio:

    def __init__(self) -> None:
        self.ora = 0.0

    def __call__(self) -> float:
        return self.ora


def _avanti(orologio, stima, secondi, fatti, totale):
    orologio.ora += secondi
    stima.passo(fatti, totale)


def test_senza_fasi_non_dice_niente():
    assert avanzamento.Avanzamento(Orologio()).numeri() == {}


def test_la_quota_conta_tutte_le_fasi_coi_pesi():
    orologio = Orologio()
    stima = avanzamento.Avanzamento(orologio)
    stima.fasi({"scarico": 10, "corsa": 90})
    stima.fase("scarico")
    stima.passo(5, 10)
    assert stima.numeri()["tutto"] == 5
    stima.fase("corsa")
    stima.passo(50, 100)
    assert stima.numeri()["tutto"] == 55


def test_mai_cento_prima_della_fine_e_mai_zero():
    stima = avanzamento.Avanzamento(Orologio())
    stima.fasi({"corsa": 1})
    stima.fase("corsa")
    assert stima.numeri()["tutto"] == 1
    stima.passo(100, 100)
    assert stima.numeri()["tutto"] == 99


def test_prima_stima_e_poi_dice_quanto_manca():
    orologio = Orologio()
    stima = avanzamento.Avanzamento(orologio)
    stima.fasi({"corsa": 1})
    stima.fase("corsa")
    _avanti(orologio, stima, 10, 1, 100)
    assert stima.numeri()["manca"] is None
    for passo in range(2, 31):
        _avanti(orologio, stima, 10, passo, 100)
    assert stima.numeri()["manca"] == pytest.approx(700, abs=15)


def test_servono_almeno_tre_passi_diversi_prima_di_dire_il_tempo():
    orologio = Orologio()
    stima = avanzamento.Avanzamento(orologio)
    stima.fasi({"corsa": 1})
    stima.fase("corsa")
    orologio.ora += avanzamento.RISCALDO
    for passo in (1, 2):
        _avanti(orologio, stima, 40, passo, 10)
    assert stima.numeri()["manca"] is None
    stima.passo(2, 10)
    assert stima.numeri()["manca"] is None
    _avanti(orologio, stima, 40, 3, 10)
    assert stima.numeri()["manca"] == pytest.approx(7 * 40, abs=5)


def test_lo_stato_dice_passi_fatti_totali_e_tempi_dei_passi():
    orologio = Orologio()
    stima = avanzamento.Avanzamento(orologio)
    stima.fasi({"corsa": 1})
    assert "passi_fatti" not in stima.numeri()
    stima.fase("corsa")
    for passo, secondi in ((0, 0), (1, 12), (2, 8), (3, 10)):
        _avanti(orologio, stima, secondi, passo, 5)
    numeri = stima.numeri()
    assert (numeri["passi_fatti"], numeri["passi_totali"]) == (3, 5)
    assert numeri["passi_secondi"] == [12.0, 8.0, 10.0]
    assert numeri["secondi_della_fase"] == 30.0


def test_i_salti_non_contano_come_tempo_di_un_passo_e_i_tempi_sono_pochi():
    orologio = Orologio()
    stima = avanzamento.Avanzamento(orologio)
    stima.fasi({"corsa": 1})
    stima.fase("corsa")
    _avanti(orologio, stima, 1, 0, 100)
    _avanti(orologio, stima, 5, 40, 100)
    assert stima.numeri()["passi_secondi"] == []
    for passo in range(41, 100):
        _avanti(orologio, stima, 2, passo, 100)
    assert len(stima.numeri()["passi_secondi"]) == avanzamento.QUANTI_TEMPI


def test_i_casi_gia_fatti_che_saltano_non_falsano_la_stima():
    orologio = Orologio()
    stima = avanzamento.Avanzamento(orologio)
    stima.fasi({"corsa": 1})
    stima.fase("corsa")
    for passo in range(1, 51):
        _avanti(orologio, stima, 0.01, passo, 100)
    for passo in range(51, 71):
        _avanti(orologio, stima, 10, passo, 100)
    assert stima.numeri()["manca"] == pytest.approx(300, abs=20)


def test_la_pausa_ferma_il_tempo():
    orologio = Orologio()
    stima = avanzamento.Avanzamento(orologio)
    stima.fasi({"corsa": 1})
    stima.fase("corsa")
    for passo in range(1, 21):
        _avanti(orologio, stima, 10, passo, 100)
    prima = stima.numeri()["manca"]
    stima.pausa(True)
    orologio.ora += 3600
    numeri = stima.numeri()
    assert numeri["in_pausa"] and numeri["manca"] is None
    stima.pausa(False)
    assert stima.numeri()["manca"] == prima


def test_il_lavoro_mostra_la_barra_e_la_pausa_della_scheda():
    turno = TurnoDellaScheda()
    altro, mio = Lavoro("altro"), Lavoro("mio")
    turno.prendi(altro, "altro")
    mio.fasi(corsa=1)
    mio.fase("corsa")
    mio.a_che_punto_a_pezzi(3, 10)
    assert mio.come_va()["tutto"] == 30
    filo = threading.Thread(target=turno.prendi, args=(mio, "mio"), daemon=True)
    filo.start()
    for _ in range(200):
        if mio.come_va()["in_pausa"]:
            break
        time.sleep(0.01)
    assert mio.fotografia()["numeri"]["in_pausa"] is True
    turno.lascia(altro)
    filo.join(5)
    assert not filo.is_alive()
    assert mio.come_va()["in_pausa"] is False


COPIONE = """
const f = await import(process.argv[2]);
const adesso = new Date(2026, 10, 11, 22, 30);
console.log(JSON.stringify([
    f.frase({ tutto: 0, manca: null }, false, adesso),
    f.frase({ tutto: 42, manca: 720 }, false, adesso),
    f.frase({ tutto: 42, manca: 2 * 3600 }, false, adesso),
    f.frase({ tutto: 42, manca: 3 * 86400 }, false, adesso),
    f.frase({ tutto: 100, manca: 5 }, false, adesso),
    f.frase({ tutto: 42, manca: 720 }, true, adesso),
    f.frase({ tutto: 42, manca: null, in_pausa: true }, false, adesso),
    f.frase({ tutto: 42, manca: 1500, prova_n: 3, prova_di: 5 }, false, adesso),
    f.frase({ tutto: 42, manca: null, prova_n: 3, prova_di: 5 }, false, adesso),
    f.frase({ tutto: 42, manca: 1500, prova_n: 3, prova_di: 5 }, true, adesso),
    f.frase({ tutto: 42, manca: 1500, prova_n: 9, prova_di: 5 }, false, adesso),
    f.frase({ tutto: 42, manca: 1500, prova_n: 0, prova_di: 5 }, false, adesso),
    f.frase({ tutto: 42, manca: 1500, prova_n: "x" }, false, adesso),
    f.frase({ tutto: 42, manca: null, prova_n: 2, prova_di: 4, prova_cosa: "modo" }, false, adesso),
]));
"""


@pytest.mark.skipif(NODE is None, reason="manca node")
def test_le_frasi_della_barra(tmp_path):
    copione = tmp_path / "prova.mjs"
    copione.write_text(COPIONE, encoding="utf-8")
    uscita = subprocess.run([NODE, str(copione), (JS / "avanzamento.js").as_uri()],
                            capture_output=True, text=True, timeout=60, check=True)
    assert json.loads(uscita.stdout) == [
        "1% · calcolo il tempo…",
        "42% · finisce verso le 22:42 (circa 12 min)",
        "42% · finisce domani verso le 00:30 (circa 2 h)",
        "42% · finisce sabato verso le 22:30 (circa 72 h)",
        "99% · finisce verso le 22:30 (circa 1 min)",
        "42% · in pausa",
        "42% · in pausa",
        "prova 3 di 5 · 42% · finisce verso le 22:55 (circa 25 min)",
        "prova 3 di 5 · 42% · calcolo il tempo…",
        "prova 3 di 5 · 42% · in pausa",
        "prova 5 di 5 · 42% · finisce verso le 22:55 (circa 25 min)",
        "42% · finisce verso le 22:55 (circa 25 min)",
        "42% · finisce verso le 22:55 (circa 25 min)",
        "modo 2 di 4 · 42% · calcolo il tempo…",
    ]


COPIONE_PAGINA = """
const f = await import(process.argv[2]);
class Pezzo {
    constructor() { this.hidden = true; this.firstElementChild = null; this.nodi = {}; this.classList = { add() {} }; }
    set innerHTML(_) { this.firstElementChild = {}; this.nodi = { barra: { style: {} }, riga: { textContent: "" } }; }
    querySelector(cosa) { return cosa.includes("barra") ? this.nodi.barra : this.nodi.riga; }
}
const fuori = [];
for (const stato of [
    { sta_lavorando: false, tutto: 40, manca: 100 },
    { sta_lavorando: true, tutto: null },
    { sta_lavorando: true, tutto: 42, manca: 1500, prova_n: 3, prova_di: 5 },
]) {
    const dove = new Pezzo();
    f.scriviAvanzamento(dove, stato, false);
    fuori.push([dove.hidden, dove.nodi.riga ? dove.nodi.riga.textContent.replace(/verso le \\d\\d:\\d\\d/, "verso le HH:MM") : null]);
}
console.log(JSON.stringify(fuori));
"""


@pytest.mark.skipif(NODE is None, reason="manca node")
def test_la_riga_c_e_solo_mentre_la_prova_lavora(tmp_path):
    copione = tmp_path / "pagina.mjs"
    copione.write_text(COPIONE_PAGINA, encoding="utf-8")
    uscita = subprocess.run([NODE, str(copione), (JS / "avanzamento.js").as_uri()],
                            capture_output=True, text=True, timeout=60, check=True)
    assert json.loads(uscita.stdout) == [
        [True, None],
        [True, None],
        [False, "prova 3 di 5 · 42% · finisce verso le HH:MM (circa 25 min)"],
    ]


def test_la_previsione_vale_finche_non_c_e_la_misura_e_la_pausa_non_la_consuma():
    orologio = Orologio()
    stima = avanzamento.Avanzamento(orologio=orologio)
    stima.fasi({"prepara": 100, "modi": 900})
    stima.prevedi(1000)
    stima.fase("prepara")
    assert stima.numeri()["manca"] == 1000
    stima.pausa(True)
    orologio.ora += 500
    assert stima.numeri()["manca"] is None
    stima.pausa(False)
    assert stima.numeri()["manca"] == 1000
    orologio.ora += 100
    stima.fase("modi")
    assert stima.numeri()["manca"] == 900
    for fatti in range(1, 31):
        _avanti(orologio, stima, 5, fatti, 100)
    assert 340 <= stima.numeri()["manca"] <= 360
