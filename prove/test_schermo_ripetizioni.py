from __future__ import annotations

import http.client
import io
import json
import urllib.parse

import pytest

from officina.schermo import collega


class _Risposta:

    def __init__(self, stato: int, corpo: bytes, intestazioni: list | None = None):
        self.status = stato
        self.reason = "OK"
        self._corpo = io.BytesIO(corpo)
        self._intestazioni = (intestazioni or [("content-type", "application/json")]) + [
            ("content-length", str(len(corpo)))]

    def getheader(self, nome, altrimenti=None):
        for chiave, valore in self._intestazioni:
            if chiave.lower() == nome.lower():
                return valore
        return altrimenti

    def getheaders(self):
        return list(self._intestazioni)

    def read(self, quanto=None):
        return self._corpo.read() if quanto is None else self._corpo.read(quanto)

    def read1(self, quanto):
        return self._corpo.read(quanto)


class _FissoFinto:

    def __init__(self, guasti: list):
        self.guasti = list(guasti)
        self.risposte: dict[str, tuple] = {}
        self.arrivate: list[tuple[str, str]] = []
        self.aperte = 0

    def connessione(self, *argomenti, **parole):
        self.aperte += 1
        fisso = self

        class _Connessione:

            def request(self, metodo, percorso, body=None, headers=None):
                fisso.arrivate.append((metodo, percorso))

            def getresponse(self):
                if fisso.guasti:
                    raise fisso.guasti.pop(0)
                percorso = fisso.arrivate[-1][1]
                if percorso in fisso.risposte:
                    return _Risposta(*fisso.risposte[percorso])
                return _Risposta(200, b'{"fatto": true}')

            def close(self):
                pass

        return _Connessione()


@pytest.fixture
def ponte_finto(monkeypatch):
    def fai(guasti):
        fisso = _FissoFinto(guasti)
        monkeypatch.setattr(collega, "_connessione", fisso.connessione)
        ponte = collega.Ponte(collega.Fisso("fisso", "127.0.0.1", 1, "x", "pem"), "sessione")
        ponte.parti()
        return ponte, fisso

    fatti = []

    def tieni(guasti):
        ponte, fisso = fai(guasti)
        fatti.append(ponte)
        return ponte, fisso

    yield tieni
    for ponte in fatti:
        ponte.ferma()


def _entra(ponte) -> tuple[http.client.HTTPConnection, dict]:
    vicino = http.client.HTTPConnection("127.0.0.1", ponte.porta_locale, timeout=30)
    vicino.request("GET", urllib.parse.urlsplit(ponte.indirizzo).path)
    risposta = vicino.getresponse()
    risposta.read()
    return vicino, {"cookie": risposta.getheader("set-cookie").split(";")[0]}


def _chiedi(vicino, metodo, percorso, biscotto):
    vicino.request(metodo, percorso, body=b"{}" if metodo == "POST" else None,
                   headers={"accept": "application/json", "content-type": "application/json",
                            **biscotto})
    risposta = vicino.getresponse()
    return risposta.status, json.loads(risposta.read() or b"{}")


def test_un_comando_rimasto_senza_risposta_non_si_manda_due_volte(ponte_finto):
    ponte, fisso = ponte_finto([TimeoutError("il fisso ci mette troppo")])
    vicino, biscotto = _entra(ponte)
    stato, dati = _chiedi(vicino, "POST", "/api/qualcosa/togli", biscotto)
    assert fisso.arrivate == [("POST", "/api/qualcosa/togli")]
    assert stato == 504 and dati["messaggio"] == collega.FISSO_ZITTO


def test_un_comando_su_una_connessione_nuova_che_cade_non_si_ripete(ponte_finto):
    ponte, fisso = ponte_finto([http.client.RemoteDisconnected("caduta")])
    vicino, biscotto = _entra(ponte)
    stato, _ = _chiedi(vicino, "POST", "/api/qualcosa/sposta", biscotto)
    assert fisso.arrivate == [("POST", "/api/qualcosa/sposta")]
    assert stato == 504


def test_un_comando_su_una_connessione_vecchia_chiusa_dal_fisso_si_rimanda(ponte_finto):
    ponte, fisso = ponte_finto([])
    vicino, biscotto = _entra(ponte)
    assert _chiedi(vicino, "GET", "/api/stato", biscotto)[0] == 200
    fisso.guasti.append(http.client.RemoteDisconnected("il fisso ha chiuso la connessione"))
    stato, dati = _chiedi(vicino, "POST", "/api/qualcosa/salva", biscotto)
    assert stato == 200 and dati == {"fatto": True}
    assert fisso.arrivate[1:] == [("POST", "/api/qualcosa/salva")] * 2


def test_una_lettura_senza_risposta_si_riprova(ponte_finto):
    ponte, fisso = ponte_finto([TimeoutError("lento")])
    vicino, biscotto = _entra(ponte)
    stato, dati = _chiedi(vicino, "GET", "/api/stato", biscotto)
    assert stato == 200 and dati == {"fatto": True}
    assert fisso.arrivate == [("GET", "/api/stato")] * 2



def test_quando_il_fisso_si_blocca_il_ponte_dimentica_le_miniature(ponte_finto):
    ponte, fisso = ponte_finto([])
    fisso.risposte["/miniatura/7"] = (200, b"foto", [("content-type", "image/jpeg")])
    vicino, biscotto = _entra(ponte)
    vicino.request("GET", "/miniatura/7", headers=biscotto)
    assert vicino.getresponse().read() == b"foto"
    assert ponte._miniatura_tenuta("/miniatura/7") is not None

    fisso.risposte["/etichetta"] = (303, b"", [("location", "/blocco")])
    vicino.request("GET", "/etichetta", headers={"accept": "text/html", **biscotto})
    risposta = vicino.getresponse()
    risposta.read()
    assert risposta.status == 303
    assert ponte._miniature == {}

    fisso.risposte["/miniatura/7"] = (303, b"", [("location", "/blocco")])
    vicino.request("GET", "/miniatura/7", headers=biscotto)
    risposta = vicino.getresponse()
    assert risposta.read() == b"" and risposta.status == 303


def _con_il_fisso_spostato(monkeypatch, fisso, trovato):
    vera = fisso.connessione

    def connessione(indirizzo, *argomenti, **parole):
        if indirizzo == "127.0.0.1":
            raise collega.NoDalFisso(collega.NON_RAGGIUNGO)
        return vera(indirizzo, *argomenti, **parole)

    monkeypatch.setattr(collega, "_connessione", connessione)
    cercato = []

    def ritrova(vecchio):
        cercato.append(vecchio.indirizzo)
        if trovato is None:
            raise collega.NoDalFisso(collega.NON_RAGGIUNGO)
        return collega.Fisso(vecchio.nome, trovato, vecchio.porta, vecchio.impronta,
                             vecchio.pem)

    monkeypatch.setattr(collega, "ritrova", ritrova)
    return cercato


def test_se_il_fisso_cambia_indirizzo_il_ponte_lo_ritrova_da_solo(ponte_finto, monkeypatch):
    ponte, fisso = ponte_finto([])
    vicino, biscotto = _entra(ponte)
    cercato = _con_il_fisso_spostato(monkeypatch, fisso, "192.168.1.77")
    vicino.request("GET", "/etichetta", headers={"accept": "text/html", **biscotto})
    risposta = vicino.getresponse()
    assert risposta.status == 200 and json.loads(risposta.read()) == {"fatto": True}
    assert cercato == ["127.0.0.1"]
    assert ponte.fisso.indirizzo == "192.168.1.77" and not ponte.chiuso
    assert fisso.arrivate == [("GET", "/etichetta")]


def test_se_il_fisso_non_si_ritrova_il_collegamento_si_chiude_come_prima(ponte_finto,
                                                                          monkeypatch):
    ponte, fisso = ponte_finto([])
    vicino, biscotto = _entra(ponte)
    cercato = _con_il_fisso_spostato(monkeypatch, fisso, None)
    vicino.request("GET", "/etichetta", headers={"accept": "text/html", **biscotto})
    risposta = vicino.getresponse()
    assert b"collegamento con il fisso" in risposta.read()
    assert cercato == ["127.0.0.1"] and ponte.chiuso


@pytest.mark.parametrize("accetta", ["text/html", "application/json"])
def test_un_fisso_che_ha_staccato_il_portatile_non_si_cerca_e_il_ponte_e_gia_chiuso(
        ponte_finto, monkeypatch, accetta):
    ponte, fisso = ponte_finto([])
    chiusi = []
    ponte.quando_chiuso = lambda: chiusi.append(True)
    vicino, biscotto = _entra(ponte)
    cercato = []
    monkeypatch.setattr(collega, "ritrova", lambda vecchio: cercato.append(1))
    fisso.risposte["/etichetta"] = (401, b"{}", [("content-type", "application/json"),
                                                 (collega.CHIUSO, "1")])
    vicino.request("GET", "/etichetta", headers={"accept": accetta, **biscotto})
    vicino.getresponse().read()
    assert chiusi == [True] and ponte.chiuso
    assert cercato == []


def test_un_fisso_lento_non_fa_cercare_il_fisso_in_giro(ponte_finto, monkeypatch):
    ponte, fisso = ponte_finto([TimeoutError("lento"), TimeoutError("lento")])
    vicino, biscotto = _entra(ponte)
    cercato = []
    monkeypatch.setattr(collega, "ritrova", lambda vecchio: cercato.append(1))
    vicino.request("GET", "/etichetta", headers={"accept": "text/html", **biscotto})
    vicino.getresponse().read()
    assert cercato == [] and len(fisso.arrivate) == 2
