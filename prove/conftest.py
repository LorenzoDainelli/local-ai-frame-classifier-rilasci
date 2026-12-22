from __future__ import annotations

import ipaddress
import os
from pathlib import Path

import pytest

CHIAVI_DELLE_PROVE = {"attive": True}


def pytest_configure(config):
    import tempfile
    import urllib.request

    os.environ.setdefault("OFFICINA_NOMI_AMMESSI", "testserver")
    os.environ.setdefault("OFFICINA_CASA_PROGRAMMA",
                          tempfile.mkdtemp(prefix="casa-programma-"))
    config.addinivalue_line(
        "filterwarnings",
        "error::pytest.PytestUnhandledThreadExceptionWarning")
    urllib.request.install_opener(
        urllib.request.build_opener(urllib.request.HTTPCookieProcessor()))
    _i_clienti_di_prova_entrano_come_la_finestra()


def _il_browser_serve() -> bool:
    return os.environ.get("OFFICINA_BROWSER_OBBLIGATORIO") == "1"


def _manca_il_browser(esito) -> bool:
    testo = str(getattr(esito, "longrepr", "") or "")
    return esito.skipped and ("niente browser" in testo or "playwright" in testo)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    esito = (yield).get_result()
    if _il_browser_serve() and _manca_il_browser(esito):
        esito.outcome = "failed"
        esito.longrepr = f"qui il browser è obbligatorio, e non si è aperto: {esito.longrepr}"


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    esito = (yield).get_result()
    if _il_browser_serve() and _manca_il_browser(esito):
        esito.outcome = "failed"
        esito.longrepr = f"qui il browser è obbligatorio, e manca: {esito.longrepr}"


def pytest_collection_modifyitems(config, items):
    pezzo = os.environ.get("OFFICINA_PEZZO", "")
    if not pezzo:
        return
    numero, quanti = (int(parte) for parte in pezzo.split("/"))
    tenuti = [prova for indice, prova in enumerate(items) if indice % quanti == numero - 1]
    lasciati = [prova for indice, prova in enumerate(items) if indice % quanti != numero - 1]
    if lasciati:
        config.hook.pytest_deselected(items=lasciati)
    items[:] = tenuti


def _metti_le_chiavi(richiesta, indirizzo: str) -> None:
    from officina.web import origine

    if not CHIAVI_DELLE_PROVE["attive"]:
        return
    try:
        ip = ipaddress.ip_address(indirizzo)
    except ValueError:
        return
    if not ip.is_loopback:
        return
    biscotto = f"{origine.BISCOTTO_DELLA_FINESTRA}={origine.chiave_della_finestra()}"
    gia = richiesta.headers.get("cookie")
    richiesta.headers["cookie"] = f"{gia}; {biscotto}" if gia else biscotto


def _i_clienti_di_prova_entrano_come_la_finestra() -> None:
    from starlette.testclient import TestClient

    partenza_vera = TestClient.__init__

    def partenza(self, app, base_url="http://testserver", *argomenti, **parole):
        indirizzo = (parole.get("client") or ("testclient", 50000))[0]
        partenza_vera(self, app, base_url, *argomenti, **parole)
        self.event_hooks["request"].append(
            lambda richiesta: _metti_le_chiavi(richiesta, indirizzo))

    TestClient.__init__ = partenza


@pytest.fixture
def porta_finta(tmp_path, monkeypatch):
    from officina.schermo import porta as porta_mod

    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path / "casa"))
    nuova = porta_mod.Porta()
    monkeypatch.setattr(nuova, "_accendi_il_servitore", lambda: None)
    monkeypatch.setattr(nuova, "_accendi_l_ascolto", lambda: None)
    vecchia, porta_mod.porta = porta_mod.porta, nuova
    yield nuova
    nuova.chiudi()
    porta_mod.porta = vecchia


@pytest.fixture
def portatile(porta_finta):
    from starlette.testclient import TestClient

    from officina.schermo import porta as porta_mod

    porta_finta.apri()
    porta_finta._sessioni["prova"] = porta_mod._Sessione("abc")
    return TestClient(porta_mod.app_della_porta, headers={"x-schermo-sessione": "prova"},
                      follow_redirects=False)


@pytest.fixture
def senza_chiavi_delle_prove(monkeypatch):
    monkeypatch.setitem(CHIAVI_DELLE_PROVE, "attive", False)


@pytest.fixture(autouse=True)
def lavori_nello_stesso_processo(monkeypatch):
    from officina.web import in_disparte

    monkeypatch.setattr(in_disparte, "A_PARTE", False)


_PEZZI_DELLA_RETE = (("socket", "connect"), ("socket", "connect_ex"), ("socket", "sendto"),
                     (None, "create_connection"), (None, "getaddrinfo"))


def _la_rete_com_e() -> list:
    import socket

    return [getattr(socket.socket if dove else socket, nome) for dove, nome in _PEZZI_DELLA_RETE]


@pytest.fixture(autouse=True)
def la_rete_non_resta_chiusa():
    import socket

    from officina.miglioria import rete

    prima = _la_rete_com_e()
    interruttori = {nome: os.environ.get(nome)
                    for nome in (*rete.INTERRUTTORI, "HF_HUB_DISABLE_TELEMETRY", "DO_NOT_TRACK")}
    yield
    dopo = _la_rete_com_e()
    for (dove, nome), vecchio in zip(_PEZZI_DELLA_RETE, prima):
        setattr(socket.socket if dove else socket, nome, vecchio)
    for nome, valore in interruttori.items():
        if valore is None:
            os.environ.pop(nome, None)
        else:
            os.environ[nome] = valore
    assert dopo == prima, "la prova ha lasciato la rete chiusa"


@pytest.fixture(autouse=True)
def i_lavori_di_sottofondo_non_restano_accesi():
    import sys
    import time

    yield
    comune = sys.modules.get("officina.web.strade.comune")
    if comune is None:
        return
    if getattr(comune, "passata_volti", None) is not None:
        try:
            comune.passata_volti.ferma()
        except Exception:
            pass
    for nome in ("lavoro_modelli", "lavoro_volti"):
        lavoro = getattr(comune, nome, None)
        scade = time.monotonic() + 15
        while getattr(lavoro, "sta_lavorando", False) and time.monotonic() < scade:
            time.sleep(0.01)


@pytest.fixture(autouse=True)
def le_foto_pronte_non_passano_da_una_prova_all_altra():
    import sys

    yield
    consegna = sys.modules.get("officina.immagini.consegna")
    if consegna is not None:
        consegna.foto_pronte.svuota()
        consegna.foto_dall_archivio.svuota()


@pytest.fixture(autouse=True)
def il_giro_non_resta_aperto():
    import sys

    yield
    giro = sys.modules.get("officina.web.giro")
    if giro is not None:
        giro.stato.passo = None
        giro.stato.cartella_foto = None
        giro.stato.lo_ha_fatto_il_giro = False


@pytest.fixture(autouse=True)
def windows_non_chiede_nulla(request, monkeypatch):
    from officina.programma import sigillo

    if request.module.__name__.endswith("test_sigillo"):
        return

    class SenzaHello(sigillo.PortaHello):
        def c_e(self) -> bool:
            return False

    class SenzaWindows(sigillo.PortaWindows):
        def c_e(self) -> bool:
            return False

    monkeypatch.setattr(sigillo, "PortaHello", SenzaHello)
    monkeypatch.setattr(sigillo, "PortaWindows", SenzaWindows)


@pytest.fixture(autouse=True, scope="session")
def senza_la_data_di_windows():
    from officina.importazione import metadati

    metadati.CON_LA_DATA_DEL_FILE = False
    yield


@pytest.fixture(scope="session")
def cartella_foto(tmp_path_factory) -> Path:
    from officina.finto import generatore

    dove = tmp_path_factory.mktemp("foto-finte")
    generatore.genera(dove, quanti=24, seme=42, leggero=True)
    return dove


@pytest.fixture(scope="session")
def rapporto_finto(cartella_foto) -> "object":
    from officina.finto import generatore

    return generatore.piano(24, __import__("random").Random(42))


@pytest.fixture
def archivio(tmp_path, monkeypatch):
    from officina.archivio import accesso

    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(tmp_path / "archivio"))
    accesso.chiudi(con_copia=False)
    aperto = accesso.apri("finto")
    yield aperto
    accesso.chiudi(con_copia=False)


@pytest.fixture(scope="session")
def archivio_gia_importato(tmp_path_factory, cartella_foto) -> Path:
    from officina.archivio import accesso
    from officina.importazione.motore import Motore

    dove = tmp_path_factory.mktemp("archivio-modello")
    vecchio = os.environ.get("OFFICINA_ARCHIVIO")
    os.environ["OFFICINA_ARCHIVIO"] = str(dove)
    accesso.chiudi(con_copia=False)
    try:
        aperto = accesso.apri("finto")
        motore = Motore(aperto)
        motore.prepara([cartella_foto])
        motore.esegui()
    finally:
        accesso.chiudi(con_copia=False)
        if vecchio is None:
            os.environ.pop("OFFICINA_ARCHIVIO", None)
        else:
            os.environ["OFFICINA_ARCHIVIO"] = vecchio
    return dove


@pytest.fixture
def archivio_pieno(tmp_path, monkeypatch, archivio_gia_importato):
    import shutil

    from officina.archivio import accesso

    mio = tmp_path / "archivio"
    shutil.copytree(archivio_gia_importato, mio)
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(mio))
    accesso.chiudi(con_copia=False)
    aperto = accesso.apri("finto")
    yield aperto
    accesso.chiudi(con_copia=False)


@pytest.fixture
def connessione(archivio):
    return archivio.connessione


@pytest.fixture(scope="session")
def cartella_foto_grande(tmp_path_factory) -> Path:
    from officina.finto import generatore

    dove = tmp_path_factory.mktemp("foto-finte-grandi")
    generatore.genera(dove, quanti=56, seme=17, leggero=True)
    return dove


@pytest.fixture(scope="session")
def archivio_con_impronte(tmp_path_factory, cartella_foto_grande) -> Path:
    import os

    from officina.archivio import accesso
    from officina.finto import etichette
    from officina.importazione.motore import Motore
    from officina.impronte.motore import Passata

    dove = tmp_path_factory.mktemp("archivio-con-impronte")
    vecchio = os.environ.get("OFFICINA_ARCHIVIO")
    os.environ["OFFICINA_ARCHIVIO"] = str(dove)
    accesso.chiudi(con_copia=False)
    try:
        aperto = accesso.apri("finto")
        motore = Motore(aperto)
        motore.prepara([cartella_foto_grande])
        motore.esegui()
        etichette.metti(aperto, cartella_foto_grande)
        Passata(aperto, "disegnato", fotogrammi_per_video=4).esegui()
    finally:
        accesso.chiudi(con_copia=False)
        if vecchio is None:
            os.environ.pop("OFFICINA_ARCHIVIO", None)
        else:
            os.environ["OFFICINA_ARCHIVIO"] = vecchio
    return dove


@pytest.fixture
def archivio_misurabile(tmp_path, monkeypatch, archivio_con_impronte):
    import shutil

    from officina.archivio import accesso

    mio = tmp_path / "archivio"
    shutil.copytree(archivio_con_impronte, mio)
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(mio))
    accesso.chiudi(con_copia=False)
    aperto = accesso.apri("finto")
    yield aperto
    accesso.chiudi(con_copia=False)


def tutto_pronto_per_il_telefono(archivio) -> None:
    from officina.archivio.database import adesso

    with archivio.scrittura() as connessione:
        connessione.execute(
            "INSERT INTO nodi (nome, creato_il) VALUES ('pronti_per_il_telefono', ?)",
            (adesso(),))
        nodo = connessione.execute("SELECT last_insert_rowid()").fetchone()[0]
        connessione.execute(
            "INSERT OR IGNORE INTO etichette (scatto_id, nodo_id, stato, origine, creata_il) "
            "SELECT id, ?, 'si', 'utente', ? FROM scatti", (nodo, adesso()))
