from __future__ import annotations

import subprocess
import sys
import time

import numpy
import pytest

from officina import presenti
from officina.apprendimento import proposte
from officina.archivio import accesso
from officina.web import in_disparte, proposte_a_parte
from officina.web.strade import comune, generale
from prove.ricevuti_finti import nel_forziere


def dorme(archivio, stato: dict):
    proposte_a_parte.lavoro.parti(lambda: time.sleep(60), "dorme")
    return proposte_a_parte.lavoro


def cade(archivio, stato: dict):
    raise SystemExit(3)


@pytest.fixture(autouse=True)
def pulito(monkeypatch):
    monkeypatch.setattr(in_disparte, "A_PARTE", True)
    proposte_a_parte._smesso.clear()
    proposte_a_parte._fallite[0] = 0
    proposte_a_parte._arrivato.clear()
    yield
    in_disparte.subito(proposte_a_parte.NOME)
    proposte_a_parte.lavoro.aspetta_del_tutto(10)
    proposte_a_parte._smesso.clear()
    proposte_a_parte._fallite[0] = 0


def _nuova():
    bottega = comune.bottega_nuova()
    bottega.quiete = 0.0
    return bottega


def _impara(bottega) -> None:
    with accesso.aperto().lettura() as connessione:
        bottega.assicura(connessione)
    if bottega._filo is not None:
        bottega._filo.join(60)


@pytest.mark.parametrize("cifrato", [False, True])
def test_imparare_a_parte_da_gli_stessi_risultati(archivio_misurabile, cartella_foto_grande,
                                                  monkeypatch, cifrato):
    foto = sorted(cartella_foto_grande.rglob("*"))
    if cifrato:
        pytest.importorskip("sqlcipher3")
        nel_forziere(archivio_misurabile)
        assert sorted(cartella_foto_grande.rglob("*")) == foto
    qui = proposte.Bottega()
    with accesso.aperto().lettura() as connessione:
        qui.riaddestra(connessione)
    monkeypatch.setattr(proposte.Bottega, "_riaddestra",
                        lambda *_: pytest.fail("ha imparato dentro il programma"))
    di_la = _nuova()
    _impara(di_la)
    assert di_la.pronta and qui.modelli.keys() == di_la.modelli.keys() and qui.modelli
    for nodo_id, modello in qui.modelli.items():
        numpy.testing.assert_allclose(di_la.modelli[nodo_id].pesi, modello.pesi, atol=1e-9)
        assert di_la.tarature[nodo_id].soglia == pytest.approx(qui.tarature[nodo_id].soglia)
    with accesso.aperto().lettura() as connessione:
        assert not di_la.scaduta(connessione)


def test_la_chiusura_non_aspetta_l_apprendimento(archivio_misurabile, monkeypatch):
    monkeypatch.setattr(proposte_a_parte, "DI_LA", "prove.test_proposte_a_parte:dorme")
    bottega = _nuova()
    with accesso.aperto().lettura() as connessione:
        bottega.assicura(connessione)
    fine = time.monotonic() + 20
    while not in_disparte.sta_girando(proposte_a_parte.NOME) and time.monotonic() < fine:
        time.sleep(0.05)
    inizio = time.monotonic()
    generale.ferma_tutto(5)
    accesso.chiudi(con_copia=False)
    assert time.monotonic() - inizio < 8
    assert not in_disparte.sta_girando(proposte_a_parte.NOME)


def test_dopo_tre_cadute_impara_dentro_il_programma(archivio_misurabile, monkeypatch):
    monkeypatch.setattr(proposte_a_parte, "DI_LA", "prove.test_proposte_a_parte:cade")
    bottega = _nuova()
    for _ in range(3):
        _impara(bottega)
        assert not bottega.pronta
    _impara(bottega)
    assert bottega.pronta


def test_controllare_se_ci_sono_le_librerie_non_le_apre(tmp_path):
    for nome in ("torch", "transformers", "onnxruntime"):
        (tmp_path / f"{nome}.py").write_text("raise RuntimeError('aperta')", encoding="utf-8")
    subprocess.run([sys.executable, "-c", (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "from officina.corpi import rilevatore as c\n"
        "from officina.volti import rilevatore as v\n"
        "from officina.descrittori import torcia as t\n"
        "assert c.c_e_onnxruntime() and c.c_e_transformers() and v.c_e_onnxruntime()\n"
        "assert t.c_e_torch() and t.c_e_transformers()\n"
        "assert not {'torch', 'transformers', 'onnxruntime'} & set(sys.modules)"),
        str(tmp_path)], check=True, timeout=60)
    assert not presenti.c_e("questa_libreria_non_esiste")
