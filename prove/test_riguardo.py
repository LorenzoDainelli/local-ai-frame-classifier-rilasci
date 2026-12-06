from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

from officina.miglioria import lavoro
from officina.programma import riguardo


class _Libreria:

    def __init__(self, memoria=1, disco=0) -> None:
        self.chiesti: list = []
        self.kernel32 = SimpleNamespace(SetProcessInformation=self._memoria)
        self.ntdll = SimpleNamespace(NtSetInformationProcess=self._disco)
        self._esiti = (memoria, disco)

    def _memoria(self, maniglia, classe, dato, misura):
        self.chiesti.append(("memoria", maniglia.value, classe, dato._obj.MemoryPriority, misura))
        return self._esiti[0]

    def _disco(self, maniglia, classe, dato, misura):
        self.chiesti.append(("disco", maniglia.value, classe, dato._obj.value, misura))
        return self._esiti[1]


def test_su_windows_il_lavoro_pesante_cede_memoria_e_disco_alle_pagine(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    libreria = _Libreria()
    esito = riguardo.con_riguardo(SimpleNamespace(_handle=77), libreria)
    assert esito == {"memoria": True, "disco": True}
    assert libreria.chiesti == [("memoria", 77, 0, 2, 4), ("disco", 77, 33, 1, 4)]
    assert riguardo.bandiere() == 0x00004000
    rifiutato = riguardo.con_riguardo(SimpleNamespace(_handle=5), _Libreria(memoria=0, disco=-1))
    assert rifiutato == {"memoria": False, "disco": False}
    assert riguardo.con_riguardo(SimpleNamespace(), libreria) == {}


def test_fuori_da_windows_non_tocca_niente(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert riguardo.bandiere() == 0
    assert riguardo.con_riguardo(SimpleNamespace(_handle=1), _Libreria()) == {}


def test_la_stanza_parte_sotto_il_normale_e_col_riguardo(monkeypatch):
    aperti, segnati, avvisi = [], [], []

    def apri(comando, **opzioni):
        aperti.append(opzioni["creationflags"])
        return SimpleNamespace(_handle=9)

    monkeypatch.setattr(subprocess, "Popen", apri)
    monkeypatch.setattr(riguardo, "bandiere", lambda: 0x00004000)
    monkeypatch.setattr(riguardo, "con_riguardo",
                        lambda processo: segnati.append(processo._handle) or
                        {"memoria": True, "disco": False})
    monkeypatch.setattr(lavoro.registro, "avviso",
                        lambda codice, **dati: avvisi.append((codice, dati)))
    lavoro.apri_la_stanza("officina.miglioria.stanza")
    assert aperti[0] & 0x00004000 and segnati == [9]
    assert avvisi == [("miglioria.stanza_senza_riguardo", {"memoria": 1, "disco": 0})]
