from __future__ import annotations

import hashlib
import io
import re
import threading

import pytest

from officina.descrittori.scaricamento import ScaricamentoFallito
from officina.miglioria import da_hf
from officina.ritocco import pesi_gara
from officina.ritocco.pellicola import Fermato

DATI = {("a/uno", "x/grande.bin"): bytes(range(256)) * 12_000, ("b/due", "piccolo.json"): b"{}"}


class Rete:

    def __init__(self, dati=None, si_rompe=None):
        self.dati = dict(dati or DATI)
        self.si_rompe = si_rompe
        self.richieste = []

    def __call__(self, richiesta, timeout=None):
        repo, nome = next(v for v in self.dati if v[0] in richiesta.full_url
                          and richiesta.full_url.endswith(v[1]))
        da = int((richiesta.get_header("Range") or "bytes=0-")[6:-1])
        self.richieste.append((nome, da))
        corpo = self.dati[(repo, nome)][da:]
        rete = self

        class Risposta(io.BytesIO):
            status = 206 if da else 200
            def read(self, quanti):
                if rete.si_rompe and self.tell():
                    rete.si_rompe()
                return super().read(quanti)

        risposta = Risposta(corpo)
        risposta.headers = {"Content-Length": str(len(corpo))}
        return risposta


@pytest.fixture
def finti(monkeypatch):
    elenco = {"revisioni": {"a/uno": "r1", "b/due": "r2"}, "file": {}, "modelli": {
        "m": {"titolo": "M", "file": [list(v) for v in DATI]},
        "n": {"titolo": "N", "file": [["b/due", "piccolo.json"]]}}}
    for (repo, nome), dati in DATI.items():
        elenco["file"].setdefault(repo, {})[nome] = [hashlib.sha256(dati).hexdigest(), len(dati)]
    monkeypatch.setattr(pesi_gara, "elenco", lambda: elenco)


def test_l_elenco_vero_e_completo():
    pesi_gara.elenco.cache_clear()
    elenco = pesi_gara.elenco()
    assert set(elenco["modelli"]) == {"svor", "effecterase", "osor", "qwen", "objectclear"}
    for repo, nome in pesi_gara.tutti_i_file():
        impronta, byte = elenco["file"][repo][nome]
        assert re.fullmatch(r"[0-9a-f]{64}", impronta) and byte > 0
        assert re.fullmatch(r"[0-9a-f]{40}", elenco["revisioni"][repo])
        assert ".." not in nome and not nome.startswith("/") and not nome.endswith(".py")
    assert pesi_gara.byte_in_tutto() == 66_798_645_830


def test_scarica_tutto_una_volta_sola(tmp_path, finti):
    rete = Rete()
    pesi_gara.scarica(tmp_path, apri=rete, c_e_rete=lambda: True)
    assert pesi_gara.e_in_casa(tmp_path, "m") and pesi_gara.e_in_casa(tmp_path, "n")
    assert sorted(rete.richieste) == [("piccolo.json", 0), ("x/grande.bin", 0)]
    assert (pesi_gara.dove(tmp_path, "a/uno") / "x/grande.bin").read_bytes() == DATI[
        ("a/uno", "x/grande.bin")]
    pesi_gara.scarica(tmp_path, apri=rete, c_e_rete=lambda: True)
    assert len(rete.richieste) == 2


def test_fermato_riprende_da_dove_era(tmp_path, finti):
    fermati = threading.Event()
    with pytest.raises(Fermato):
        pesi_gara.scarica(tmp_path, apri=Rete(si_rompe=fermati.set), fermati=fermati,
                          c_e_rete=lambda: True)
    arrivati = pesi_gara.byte_in_tutto() - pesi_gara.byte_che_mancano(tmp_path)
    assert arrivati >= da_hf.PEZZO
    rete = Rete()
    pesi_gara.scarica(tmp_path, apri=rete, c_e_rete=lambda: True)
    assert rete.richieste[0] == ("x/grande.bin", arrivati)
    assert pesi_gara.byte_che_mancano(tmp_path) == 0


def test_un_file_diverso_non_si_usa(tmp_path, finti):
    guasti = {v: b"z" * len(d) for v, d in DATI.items()}
    with pytest.raises(ScaricamentoFallito, match="non è identico"):
        pesi_gara.scarica(tmp_path, apri=Rete(guasti), c_e_rete=lambda: True)
    assert not pesi_gara.e_in_casa(tmp_path, "m")
    assert pesi_gara.byte_che_mancano(tmp_path) == pesi_gara.byte_in_tutto()


def test_senza_rete_aspetta_e_poi_riprende(tmp_path, finti, monkeypatch):
    monkeypatch.setattr(da_hf, "ATTESA", 0.0)
    monkeypatch.setattr(pesi_gara, "ATTESA_RETE", 0.0)
    viva = {"si": False, "chieste": 0}
    rete = Rete()

    def apri(richiesta, timeout=None):
        if not viva["si"]:
            raise OSError("niente rete")
        return rete(richiesta, timeout)

    def c_e_rete():
        viva["chieste"] += 1
        viva["si"] = viva["chieste"] >= 3
        return viva["si"]

    detti = []
    pesi_gara.scarica(tmp_path, di=detti.append, apri=apri, c_e_rete=c_e_rete)
    assert pesi_gara.e_in_casa(tmp_path, "m")
    assert any("rete" in riga for riga in detti)


def test_con_la_rete_viva_un_guasto_che_resta_si_dice(tmp_path, finti, monkeypatch):
    monkeypatch.setattr(da_hf, "ATTESA", 0.0)

    def rotta(richiesta, timeout=None):
        raise OSError("rotta")

    with pytest.raises(ScaricamentoFallito, match="arrivato resta"):
        pesi_gara.scarica(tmp_path, apri=rotta, c_e_rete=lambda: True)


def test_senza_spazio_non_comincia(tmp_path, finti, monkeypatch):
    monkeypatch.setattr(pesi_gara, "byte_liberi", lambda _dove: 10)
    rete = Rete()
    with pytest.raises(ScaricamentoFallito, match="Libera spazio"):
        pesi_gara.scarica(tmp_path, apri=rete)
    assert rete.richieste == []


def test_lo_scaricatore_dice_come_va_e_non_prende_la_scheda(tmp_path, finti):
    scaricatore = pesi_gara.Scaricatore(tmp_path, scarica=lambda dove, **resto: pesi_gara.scarica(
        dove, apri=Rete(), c_e_rete=lambda: True, **resto))
    assert scaricatore.lavoro.scheda is False
    prima = scaricatore.come_va()
    assert not prima["in_casa"] and prima["byte_mancano"] == prima["byte_totali"]
    assert scaricatore.parti()
    assert scaricatore.lavoro.aspetta_che_finisca(10)
    dopo = scaricatore.come_va()
    assert dopo["in_casa"] and dopo["byte_mancano"] == 0 and not dopo["guasto"]


def test_mentre_scarica_dice_la_percentuale(tmp_path, finti):
    import threading

    a_meta, avanti = threading.Event(), threading.Event()

    def finta(_dove, a_che_punto, **_resto):
        a_che_punto(30, 100)
        a_meta.set()
        avanti.wait(10)

    scaricatore = pesi_gara.Scaricatore(tmp_path, scarica=finta)
    assert scaricatore.parti() and a_meta.wait(10)
    try:
        assert scaricatore.come_va()["tutto"] == 30
    finally:
        avanti.set()
    assert scaricatore.lavoro.aspetta_che_finisca(10)


def test_la_pagina_legge_a_che_punto_sono_i_modelli(archivio, monkeypatch):
    from fastapi.testclient import TestClient

    from officina.archivio import accesso
    from officina.web.server import app

    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    risposta = TestClient(app, client=("127.0.0.1", 51000)).get("/api/modelli-togli")
    assert risposta.status_code == 200
    assert risposta.json()
