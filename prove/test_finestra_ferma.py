from __future__ import annotations

import threading
import time

import pytest

from officina.programma import finestra_ferma


@pytest.fixture(autouse=True)
def casa(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path))


def _aspetta(cosa) -> None:
    scade = time.monotonic() + 10
    while not cosa():
        assert time.monotonic() < scade
        time.sleep(0.02)


def test_una_finestra_ferma_si_segna_con_chi_lavorava_anche_se_poi_si_chiude_a_forza():
    libera = threading.Event()
    bloccata = threading.Event()

    def tocca():
        bloccata.set()
        libera.wait(20)

    def lavoro_che_tiene_la_finestra():
        libera.wait(20)

    threading.Thread(target=lavoro_che_tiene_la_finestra, name="colpevole", daemon=True).start()
    guardia = finestra_ferma.Guardia(tocca, ogni=0.05, ferma_da=0.2, occhiata=0.05)
    guardia.parti()
    try:
        assert bloccata.wait(10)
        _aspetta(finestra_ferma.lette)
        testo = finestra_ferma.resoconto()
        assert "colpevole:" in testo and "lavoro_che_tiene_la_finestra" in testo
        assert "poi il programma è stato chiuso" in testo
        libera.set()
        _aspetta(lambda: finestra_ferma.lette()[0]["finita"])
        assert finestra_ferma.lette()[0]["secondi"] >= 0.2
        assert "poi il programma" not in finestra_ferma.resoconto()
    finally:
        libera.set()
        guardia.ferma()


def test_una_finestra_che_risponde_non_si_segna():
    toccate = []
    guardia = finestra_ferma.Guardia(lambda: toccate.append(1), ogni=0.02, ferma_da=0.5,
                                     occhiata=0.02)
    guardia.parti()
    _aspetta(lambda: len(toccate) > 5)
    guardia.ferma()
    assert finestra_ferma.lette() == []
    assert finestra_ferma.resoconto() == "Finestra ferma: mai, da quando si misura."


def test_una_finestra_gia_chiusa_non_rompe_la_guardia():
    toccate = []

    def tocca():
        toccate.append(1)
        raise RuntimeError("finestra chiusa")

    guardia = finestra_ferma.Guardia(tocca, ogni=0.02, ferma_da=0.5, occhiata=0.02)
    guardia.parti()
    _aspetta(lambda: len(toccate) > 3)
    guardia.ferma()
    assert finestra_ferma.lette() == []


@pytest.mark.parametrize(("salto", "segnate"), [(1.0, 0), (9.5, 1), (3600.0, 0)])
def test_se_si_ferma_tutto_il_programma_si_segna_ma_non_se_il_computer_dormiva(
        monkeypatch, salto, segnate):
    guardia = finestra_ferma.Guardia(lambda: None, ferma_da=2, occhiata=0.5)
    ore, giri = iter([100.0, 100.0 + salto]), iter([False, True])
    with monkeypatch.context() as finto:
        finto.setattr(finestra_ferma.time, "monotonic", lambda: next(ore))
        finto.setattr(guardia._fermo, "wait", lambda _quanto: next(giri))
        guardia._guarda()
    assert len(finestra_ferma.lette()) == segnate
    if segnate:
        assert finestra_ferma.lette()[0]["secondi"] == 9.0
        assert "fermo tutto il programma" in finestra_ferma.resoconto()


def test_chi_legge_non_trova_mai_il_file_a_meta():
    guardia = finestra_ferma.Guardia(lambda: None)
    voce = {"quando": "2026-01-01 00:00:00", "secondi": 3.0, "finita": True, "fili": ["x" * 4000]}
    guardia._scrivi(voce)
    basta = threading.Event()

    def riscrive():
        while not basta.is_set():
            guardia._scrivi(voce)

    filo = threading.Thread(target=riscrive, daemon=True)
    filo.start()
    try:
        assert all(finestra_ferma.lette() == [voce] for _ in range(1500))
    finally:
        basta.set()
        filo.join()
