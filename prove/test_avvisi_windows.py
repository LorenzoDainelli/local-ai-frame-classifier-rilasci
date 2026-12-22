from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from officina import avvisi
from officina.programma import barra
from officina.web.lavori import Lavoro
from prove.test_ritocca_nel_browser import _apri

sync_api = pytest.importorskip("playwright.sync_api")

PONTE_FINTO = """
window.chiamate = [];
Document.prototype.hasFocus = () => false;
const veri = {
    avvisa: async (titolo, testo) => { window.chiamate.push(["avvisa", titolo, testo]); return true; },
    avanzamento: async (percento) => { window.chiamate.push(["avanzamento", percento]); return true; },
};
window.pywebview = {api: new Proxy(veri, {get: (dentro, nome) => dentro[nome] || (async () => null)})};
"""


@pytest.fixture(autouse=True)
def avvisi_puliti():
    avvisi.svuota()
    yield
    avvisi.svuota()


@pytest.fixture
def cliente(archivio_pieno):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def test_la_barra_sa_quando_c_e_un_numero_e_quando_no():
    assert barra.stato_di(None) == (barra.SENZA, 0)
    assert barra.stato_di(-1) == (barra.SENZA_NUMERO, 0)
    assert barra.stato_di(0) == (barra.NORMALE, 0)
    assert barra.stato_di(42.5) == (barra.NORMALE, 425)
    assert barra.stato_di(140) == (barra.NORMALE, barra.TOTALE)


def test_fuori_da_windows_la_barra_non_fa_niente():
    barra.BarraDelleApplicazioni().mostra(0, 50)


def test_si_avvisa_solo_per_i_lavori_lunghi():
    avvisi.finito("ritocco", avvisi.SOGLIA - 1)
    avvisi.finito("", avvisi.SOGLIA + 1)
    assert avvisi.dopo(0) == (0, [])
    avvisi.finito("ritocco", 600)
    avvisi.finito("stampa", 300, "Manca la cartella.")
    ultimo, nuovi = avvisi.dopo(0)
    assert ultimo == 2
    assert [(n["cosa"], n["minuti"], n["guasto"]) for n in nuovi] == [
        ("ritocco", 10, ""), ("stampa", 5, "Manca la cartella.")]
    assert [n["numero"] for n in avvisi.dopo(1)[1]] == [2]
    assert avvisi.dopo(2) == (2, [])


def test_se_ne_tengono_pochi():
    for _ in range(avvisi.QUANTI + 7):
        avvisi.finito("ritocco", 600)
    ultimo, nuovi = avvisi.dopo(0)
    assert ultimo == avvisi.QUANTI + 7
    assert len(nuovi) == avvisi.QUANTI


def _aspetta(lavoro: Lavoro) -> None:
    scade = time.monotonic() + 3
    while lavoro.sta_lavorando and time.monotonic() < scade:
        time.sleep(0.01)
    assert not lavoro.sta_lavorando


def test_il_lavoro_avvisa_solo_se_glielo_si_chiede(monkeypatch):
    monkeypatch.setattr(avvisi, "SOGLIA", 0.0)
    zitto = Lavoro("ritocco")
    zitto.parti(lambda: None)
    _aspetta(zitto)
    assert avvisi.dopo(0) == (0, [])
    parla = Lavoro("ritocco", avvisa=True)
    parla.parti(lambda: None)
    _aspetta(parla)
    ultimo, nuovi = avvisi.dopo(0)
    assert ultimo == 1 and nuovi[0]["cosa"] == "ritocco" and nuovi[0]["guasto"] == ""


def test_il_lavoro_rotto_avvisa_col_guasto(monkeypatch):
    monkeypatch.setattr(avvisi, "SOGLIA", 0.0)

    def rompi():
        raise RuntimeError("rotto")

    lavoro = Lavoro("stampa", avvisa=True)
    lavoro.parti(rompi)
    _aspetta(lavoro)
    _ultimo, nuovi = avvisi.dopo(0)
    assert nuovi and nuovi[0]["guasto"] == lavoro.guasto != ""


def test_la_strada_degli_avvisi_parla_da_utente(cliente):
    avvisi.finito("ritocco", 600)
    avvisi.finito("miglioramento", 300, "La scheda video è occupata.")
    risposta = cliente.get("/api/avvisi?dopo=0")
    assert risposta.status_code == 200
    dati = risposta.json()
    assert dati["ultimo"] == 2 and dati["giro"] == avvisi.GIRO
    testi = [(a["testo"]) for a in dati["avvisi"]]
    assert testi == ["Ha finito, dopo 10 minuti.", "Si è fermato: La scheda video è occupata."]
    assert all(a["titolo"] and a["titolo"] != "ritocco" for a in dati["avvisi"])
    assert cliente.get("/api/avvisi?dopo=2").json()["avvisi"] == []


def test_la_finestra_mostra_barra_e_avvisi_solo_quando_serve(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.add_init_script(PONTE_FINTO)
        pagina.clock.install()
        pagina.goto("http://prova/")
        pagina.wait_for_function("() => window.chiamate.length >= 1")
        assert pagina.evaluate("window.chiamate") == [["avanzamento", None]]
        avvisi.finito("ritocco", 600)
        pagina.clock.run_for(5500)
        pagina.wait_for_function("() => window.chiamate.some(c => c[0] === 'avvisa')")
        fatte = pagina.evaluate("window.chiamate")
        assert [c for c in fatte if c[0] == "avvisa"] == [
            ["avvisa", fatte[-1][1], "Ha finito, dopo 10 minuti."]]
        assert [c for c in fatte if c[0] == "avanzamento"] == [["avanzamento", None]]
        pagina.reload()
        pagina.wait_for_function("() => window.chiamate.length >= 1")
        pagina.clock.run_for(5500)
        pagina.wait_for_timeout(300)
        assert not [c for c in pagina.evaluate("window.chiamate") if c[0] == "avvisa"]
        assert pagina.evaluate("window.avvisiWindows.avanzamentoDi([])") is None
        assert pagina.evaluate("window.avvisiWindows.avanzamentoDi([{percento: null}])") == -1
        assert pagina.evaluate("window.avvisiWindows.avanzamentoDi([{percento: null}, {percento: 37}])") == 37
        assert not errori, errori
        browser.close()


def test_il_ponte_controlla_quello_che_arriva():
    from officina.programma.ponti import PontePrincipale

    fatte = []
    programma = SimpleNamespace(avvisa=lambda t, s: fatte.append((t, s)) or True,
                                avanzamento=lambda p: fatte.append(p) or True)
    ponte = PontePrincipale.__new__(PontePrincipale)
    ponte._programma = programma
    assert ponte.avanzamento("cento") is False
    assert ponte.avanzamento(40) is True
    assert ponte.avanzamento(None) is True
    assert ponte.avvisa("Ritocco", "Ha finito.") is True
    assert fatte == [40, None, ("Ritocco", "Ha finito.")]
