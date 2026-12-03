from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest

from officina.programma import aggiornamenti, aggiornarsi, carta

NUOVA = aggiornamenti.Rilascio(versione="2.0.0-beta.999", indirizzo="https://x/y.exe",
                               nome_file="local-ai-frame-classifier-2.0.0-beta.999.exe",
                               peso=84_000_000, sha256="a" * 64, note="", pubblicato="")


@pytest.fixture(autouse=True)
def _carta_finta(monkeypatch):
    scritto: dict = {}
    monkeypatch.setattr(carta, "leggi", lambda: dict(scritto))
    monkeypatch.setattr(carta, "aggiorna", lambda **cose: scritto.update(cose))
    return scritto


def _programma():
    io = SimpleNamespace(canale=aggiornamenti.BETA, aggiornamento_trovato=None,
                         aggiornamento_stato={"fase": "fermo", "fatti": 0, "totale": 0, "guasto": ""},
                         _cercando=threading.Lock(), versione="2.0.0-beta.263")
    io._guarda_adesso = lambda: aggiornarsi.Aggiornarsi._guarda_adesso(io)
    io.come_va_l_aggiornamento = lambda: dict(io.aggiornamento_stato)
    return io


def _rilasci() -> bytes:
    nome = "local-ai-frame-classifier-2.0.0-beta.999.exe"
    risorse = [{"name": nome, "size": 1, "digest": "sha256:" + "b" * 64,
                "browser_download_url": "https://x/" + nome}]
    risorse.append({"name": nome + ".firma", "browser_download_url": "https://x/" + nome + ".firma"})
    return json.dumps([{"tag_name": "v2.0.0-beta.999", "assets": risorse}]).encode()


def test_in_beta_lo_scaricamento_si_vede_mentre_avanza(monkeypatch):
    io = _programma()
    visto = []

    def scarica(rilascio, al_passo=None):
        visto.append((io.aggiornamento_stato["fase"], io.aggiornamento_trovato.versione))
        al_passo(42_000_000, 84_000_000)
        visto.append((io.aggiornamento_stato["fatti"], io.aggiornamento_stato["totale"]))

    monkeypatch.setattr(aggiornamenti, "cerca", lambda: NUOVA)
    monkeypatch.setattr(aggiornamenti, "pronto_da_installare", lambda: None)
    monkeypatch.setattr(aggiornamenti, "scarica", scarica)
    io._guarda_adesso()
    assert visto == [("scarico", "2.0.0-beta.999"), (42_000_000, 84_000_000)]
    assert io.aggiornamento_stato["fase"] == "pronto_alla_prossima"


def test_in_beta_uno_scaricamento_rotto_non_blocca_i_controlli_dopo(monkeypatch):
    io = _programma()

    def rotto(rilascio, al_passo=None):
        raise OSError("disco")

    monkeypatch.setattr(aggiornamenti, "cerca", lambda: NUOVA)
    monkeypatch.setattr(aggiornamenti, "pronto_da_installare", lambda: None)
    monkeypatch.setattr(aggiornamenti, "scarica", rotto)
    io._guarda_adesso()
    assert io.aggiornamento_stato["fase"] == "guasto"
    assert "riprovo" in io.aggiornamento_stato["guasto"]
    monkeypatch.setattr(aggiornamenti, "scarica", lambda rilascio, al_passo=None: None)
    io._guarda_adesso()
    assert io.aggiornamento_stato["fase"] == "pronto_alla_prossima"


def test_cerca_adesso_aspetta_il_controllo_in_corso_invece_di_dire_niente(monkeypatch):
    io = _programma()
    monkeypatch.setattr(aggiornamenti, "cerca", lambda: NUOVA)
    monkeypatch.setattr(aggiornamenti, "pronto_da_installare", lambda: None)
    monkeypatch.setattr(aggiornamenti, "scarica", lambda rilascio, al_passo=None: None)
    io._cercando.acquire()
    risposta = aggiornarsi.Aggiornarsi.cerca_gli_aggiornamenti_adesso(io)
    assert risposta["cerco"] is True
    assert aggiornarsi.Aggiornarsi.cerca_gli_aggiornamenti_adesso(io)["cerco"] is True
    time.sleep(0.2)
    assert io.aggiornamento_stato["cerco"] is True
    io._cercando.release()
    fine = time.monotonic() + 5
    while io.aggiornamento_stato["cerco"] and time.monotonic() < fine:
        time.sleep(0.02)
    assert io.aggiornamento_stato["cerco"] is False
    assert io.aggiornamento_stato["fase"] == "pronto_alla_prossima"
    assert io.aggiornamento_stato["esito"] == ""
    assert io.aggiornamento_stato["cercato_alle"]


def test_github_che_non_risponde_si_distingue_da_nessun_aggiornamento(monkeypatch):
    io = _programma()
    monkeypatch.setattr(aggiornamenti, "_chiedi", lambda indirizzo, entro=8.0: None)
    io._guarda_adesso()
    assert io.aggiornamento_stato["esito"] == "irraggiungibile"
    assert io.aggiornamento_stato["fase"] == "fermo"


def test_una_versione_nuova_senza_firma_leggibile_si_dice(monkeypatch):
    risposte = {aggiornamenti.indirizzo_dei_rilasci(): _rilasci()}
    monkeypatch.setattr(aggiornamenti, "_chiedi", lambda indirizzo, entro=8.0: risposte.get(indirizzo))
    assert aggiornamenti.cerca(canale=aggiornamenti.BETA, attuale="2.0.0-beta.263") is None
    assert carta.leggi()["aggiornamenti_ultimo_controllo"]["esito"] == "non_firmato"
    assert aggiornamenti.cerca(canale=aggiornamenti.BETA, attuale="2.0.0-beta.999") is None
    assert carta.leggi()["aggiornamenti_ultimo_controllo"]["esito"] == "niente"
