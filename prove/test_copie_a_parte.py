from __future__ import annotations

import os
import time

import pytest

from officina.archivio import accesso
from officina.immagini import copie_galleria
from officina.importazione.motore import Motore
from officina.programma import avvio
from officina.web import copie_piccole, in_disparte
from officina.web.strade import comune, generale
from prove.ricevuti_finti import nel_forziere
from prove.test_copie_galleria import _lungo
from prove.test_video_specchiati import MATRICI, _filmato

NOME = "Anteprime dei video"


def cade_sul_primo(archivio, saputo: dict):
    vera = copie_galleria._una
    primo = copie_galleria._righe(archivio)[0]["mostrata"]

    def una(archivio, impronta, percorso, al_passo):
        if impronta == primo:
            os._exit(139)
        vera(archivio, impronta, percorso, al_passo)

    copie_galleria._una = una
    return copie_piccole.di_la(archivio, saputo)


def cade_sempre(archivio, saputo: dict):
    os._exit(139)


@pytest.fixture
def programma(monkeypatch):
    monkeypatch.setattr(in_disparte, "A_PARTE", True)
    monkeypatch.setattr(copie_galleria, "SPAZIO_DA_LASCIARE", 0)
    copie_galleria._saltati.clear()
    copie_galleria._tolti.clear()
    copie_piccole._cadute[0] = 0
    programma = object.__new__(avvio.Programma)
    programma._sta_chiudendo = programma._spento = False
    yield programma
    in_disparte.chiudi(2.0)
    comune.lavoro_copie_piccole.aspetta_che_finisca(5)
    copie_galleria._saltati.clear()
    copie_galleria._tolti.clear()


@pytest.fixture
def due_video(archivio, tmp_path):
    cartella = tmp_path / "foto"
    _lungo(cartella / "lungo.mp4", 2)
    _filmato(cartella / "specchiato.mov", MATRICI["specchio"])
    motore = Motore(archivio)
    motore.prepara([cartella])
    motore.esegui()
    return archivio


def _pronte() -> int:
    return copie_galleria.come_va(accesso.aperto())["pronte"]


@pytest.mark.parametrize("cifrato", [False, True])
def test_le_copie_nascono_in_un_altro_processo(programma, due_video, cifrato):
    if cifrato:
        pytest.importorskip("sqlcipher3")
        nel_forziere(due_video)
    assert programma._un_giro_di_copie_piccole() == 2
    assert _pronte() == 2
    assert in_disparte._processi["copie_galleria"]["processo"].exitcode == 0
    assert programma._un_giro_di_copie_piccole() is None


def test_se_la_conversione_cade_il_programma_resta_e_quel_video_si_salta(
        programma, due_video, monkeypatch):
    monkeypatch.setattr(copie_piccole, "DI_LA", "prove.test_copie_a_parte:cade_sul_primo")
    assert programma._un_giro_di_copie_piccole() == 0
    assert programma._un_giro_di_copie_piccole() == 1
    assert _pronte() == 1
    assert not copie_galleria.c_e_da_fare(accesso.aperto())


def test_dopo_troppe_cadute_non_si_riprova(programma, due_video, monkeypatch):
    monkeypatch.setattr(copie_piccole, "DI_LA", "prove.test_copie_a_parte:cade_sempre")
    monkeypatch.setattr(copie_piccole, "CADUTE_AL_MASSIMO", 1)
    assert programma._un_giro_di_copie_piccole() == 0
    assert copie_galleria.c_e_da_fare(accesso.aperto())
    assert programma._un_giro_di_copie_piccole() is None


def test_il_riquadro_mostra_a_che_punto_sono_e_non_tengono_occupato(monkeypatch):
    lavoro = comune.lavoro_copie_piccole
    lavoro.rifletti({"sta_lavorando": True, "numeri": {"percento": 15, "scaricati": 120,
                                                       "da_scaricare": 793}})
    try:
        voce = next(v for v in generale.api_in_corso()["lavori"] if v["nome"] == NOME)
        assert voce == {"nome": NOME, "dove": "/stato", "percento": 15, "detto": "120 di 793"}
        assert not generale.lavori_in_corso()
    finally:
        lavoro.smetti_di_riflettere()


def test_alla_chiusura_si_fermano_subito(programma, due_video):
    assert copie_piccole.parti(accesso.aperto())
    inizio = time.monotonic()
    generale.ferma_tutto(8)
    assert time.monotonic() - inizio < 12
    assert not in_disparte.sta_girando("copie_galleria")
