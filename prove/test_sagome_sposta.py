from __future__ import annotations

import pytest

from officina.archivio.database import tutti
from officina.modello import etichette, nodi, oggetti, sagome, sposta_sagome
from officina.web import seguire_sagome
from prove import test_sagome as base

_maschera = base._maschera
cliente = base.cliente
importato = base.importato
pronto = base.pronto
sam3 = base.sam3
turno_pulito = base.turno_pulito


def _salva(connessione, pronto, chiave, fotogramma, come=sagome.MANO, origine=None, x=10):
    return sagome.salva(connessione, scatto_id=pronto["scatto_id"], file_id=pronto["file_id"],
                        nodo_id=chiave, maschera=_maschera(x, 10, x + 20, 30), come=come,
                        fotogramma=fotogramma, origine_id=origine)


def _righe(connessione, pronto):
    return {(riga["chiave"], riga["fotogramma"]): dict(riga) for riga in tutti(
        connessione, "SELECT id, chiave, fotogramma, origine_id, x FROM sagome "
        "WHERE scatto_id = ?", pronto["scatto_id"])}


def _nodi_dello_scatto(connessione, pronto):
    return {voce["nodo_id"] for voce in etichette.di_scatto(connessione, pronto["scatto_id"])}


def test_da_nodo_a_nodo_vince_la_spostata_e_non_si_perde_niente(pronto):
    cosa, dentro = pronto["cosa"], pronto["dentro"]
    with pronto["archivio"].scrittura() as connessione:
        etichette.metti(connessione, pronto["scatto_id"], cosa)
        mia = _salva(connessione, pronto, cosa, 0, x=10)
        seguita = _salva(connessione, pronto, cosa, 1, come=sagome.SEGUITA, origine=mia, x=12)
        vecchia = _salva(connessione, pronto, dentro, 1, x=50)
        figlia = _salva(connessione, pronto, dentro, 2, come=sagome.SEGUITA, origine=vecchia,
                        x=52)
        assert sposta_sagome.sposta(connessione, pronto["scatto_id"], cosa, dentro) == 2
        righe = _righe(connessione, pronto)
        assert set(righe) == {(dentro, 0), (dentro, 1), (dentro, 2)}
        assert righe[(dentro, 0)]["id"] == mia
        assert righe[(dentro, 1)]["id"] == seguita
        assert righe[(dentro, 1)]["origine_id"] == mia
        assert righe[(dentro, 2)]["id"] == figlia
        assert righe[(dentro, 2)]["origine_id"] == seguita
        assert _nodi_dello_scatto(connessione, pronto) == {dentro}


def test_da_telefono_al_figlio_il_telefono_resta_sottinteso(pronto):
    with pronto["archivio"].scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        iphone = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        oggetti.c_e(connessione, pronto["scatto_id"], telefono)
        _salva(connessione, pronto, -telefono, 0)
        assert sposta_sagome.sposta(connessione, pronto["scatto_id"], -telefono, -iphone) == 1
        assert set(_righe(connessione, pronto)) == {(-iphone, 0)}
        qui = oggetti.nello_scatto(connessione, pronto["scatto_id"])
        assert [(v["oggetto_id"], v["figlio_id"], v["stato"]) for v in qui] == [
            (telefono, iphone, "si")]


def test_dal_figlio_al_padre_e_fra_fratelli(pronto):
    with pronto["archivio"].scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        tredici = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        oggetti.c_e(connessione, pronto["scatto_id"], tredici)
        _salva(connessione, pronto, -tredici, 0)
        sposta_sagome.sposta(connessione, pronto["scatto_id"], -tredici, -sette)
        qui = oggetti.nello_scatto(connessione, pronto["scatto_id"])
        assert [(v["oggetto_id"], v["figlio_id"]) for v in qui] == [(telefono, sette)]
        sposta_sagome.sposta(connessione, pronto["scatto_id"], -sette, -telefono)
        qui = oggetti.nello_scatto(connessione, pronto["scatto_id"])
        assert [(v["oggetto_id"], v["figlio_id"], v["stato"]) for v in qui] == [
            (telefono, None, "si")]
        assert set(_righe(connessione, pronto)) == {(-telefono, 0)}


def test_fra_nodo_e_oggetto_nei_due_sensi(pronto):
    cosa = pronto["cosa"]
    with pronto["archivio"].scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        etichette.metti(connessione, pronto["scatto_id"], cosa)
        _salva(connessione, pronto, cosa, 0)
        sposta_sagome.sposta(connessione, pronto["scatto_id"], cosa, -telefono)
        assert _nodi_dello_scatto(connessione, pronto) == set()
        assert [v["oggetto_id"] for v in oggetti.nello_scatto(
            connessione, pronto["scatto_id"])] == [telefono]
        sposta_sagome.sposta(connessione, pronto["scatto_id"], -telefono, cosa)
        assert _nodi_dello_scatto(connessione, pronto) == {cosa}
        assert oggetti.nello_scatto(connessione, pronto["scatto_id"]) == []
        assert set(_righe(connessione, pronto)) == {(cosa, 0)}


def test_le_altre_foto_non_si_toccano(pronto):
    cosa, dentro = pronto["cosa"], pronto["dentro"]
    with pronto["archivio"].scrittura() as connessione:
        altro = connessione.execute(
            "INSERT INTO scatti (genere, creato_il) VALUES ('foto', '2026')").lastrowid
        etichette.metti(connessione, altro, cosa)
        _salva(connessione, pronto, cosa, 0)
        sposta_sagome.sposta(connessione, pronto["scatto_id"], cosa, dentro)
        assert _nodi_dello_scatto(connessione, {"scatto_id": altro}) == {cosa}


def test_senza_senso_si_rifiuta(pronto):
    cosa, dentro = pronto["cosa"], pronto["dentro"]
    with pronto["archivio"].scrittura() as connessione:
        with pytest.raises(sagome.SagomaSbagliata):
            sposta_sagome.sposta(connessione, pronto["scatto_id"], cosa, dentro)
        _salva(connessione, pronto, cosa, 0)
        with pytest.raises(sagome.SagomaSbagliata):
            sposta_sagome.sposta(connessione, pronto["scatto_id"], cosa, cosa)
        with pytest.raises(sagome.SagomaSbagliata):
            sposta_sagome.sposta(connessione, pronto["scatto_id"], cosa, 999999)
        with pytest.raises(sagome.SagomaSbagliata):
            sposta_sagome.sposta(connessione, pronto["scatto_id"], cosa, -999999)
        assert set(_righe(connessione, pronto)) == {(cosa, 0)}


def test_dove_spostare_ha_nodi_e_oggetti_col_percorso(pronto):
    with pronto["archivio"].scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        iphone = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        spento = nodi.crea(connessione, "spento_finto")
        connessione.execute("UPDATE nodi SET stato = 'cestino' WHERE id = ?", (spento,))
        voci = {voce["id"]: voce for voce in sposta_sagome.dove(connessione)}
    assert voci[-iphone] == {"id": -iphone, "nome": "iPhone 13", "via": "Telefono",
                             "oggetto": True}
    assert voci[pronto["dentro"]]["via"] == "cosa_finta"
    assert not voci[pronto["dentro"]]["oggetto"]
    assert spento not in voci


def test_la_strada_sposta_e_cerca(cliente, pronto):
    cosa, dentro = pronto["cosa"], pronto["dentro"]
    with pronto["archivio"].scrittura() as connessione:
        etichette.metti(connessione, pronto["scatto_id"], cosa)
        _salva(connessione, pronto, cosa, sagome.FOTO)
    trovate = cliente.get(f"/api/sagome/scatto/{pronto['scatto_id']}/dove-spostare",
                          params={"da": cosa, "cerca": "PEZZO"}).json()["voci"]
    assert [voce["id"] for voce in trovate] == [dentro]
    tutte = cliente.get(f"/api/sagome/scatto/{pronto['scatto_id']}/dove-spostare",
                        params={"da": cosa}).json()["voci"]
    assert cosa not in [voce["id"] for voce in tutte]
    risposta = cliente.post(f"/api/sagome/scatto/{pronto['scatto_id']}/sposta",
                            json={"da": cosa, "a": dentro}).json()
    assert risposta["spostate"] == 1
    assert [voce["nodo_id"] for voce in risposta["sagome"]] == [dentro]
    assert cliente.post(f"/api/sagome/scatto/{pronto['scatto_id']}/sposta",
                        json={"da": "x", "a": dentro},
                        headers={"accept": "application/json"}).status_code == 400


def test_non_si_sposta_mentre_la_sta_seguendo(cliente, pronto, monkeypatch):
    cosa, dentro = pronto["cosa"], pronto["dentro"]
    with pronto["archivio"].scrittura() as connessione:
        _salva(connessione, pronto, cosa, 0)
    monkeypatch.setattr(seguire_sagome.seguitore, "sta_seguendo",
                        lambda file_id, nodo_id: nodo_id == cosa)
    risposta = cliente.post(f"/api/sagome/scatto/{pronto['scatto_id']}/sposta",
                            json={"da": cosa, "a": dentro}, headers={"accept": "application/json"})
    assert risposta.status_code >= 400
    assert "ancora seguendo" in risposta.json()["messaggio"]
    with pronto["archivio"].lettura() as connessione:
        assert set(_righe(connessione, pronto)) == {(cosa, 0)}


def test_sta_seguendo_guarda_coda_lavoro_e_gruppo():
    seguitore = seguire_sagome.SeguitoreDelleSagome()
    assert not seguitore.sta_seguendo(1, 2)
    seguitore._stati[(1, 2)] = {"stato": seguire_sagome.IN_CODA}
    assert seguitore.sta_seguendo(1, 2)
    seguitore._stati[(1, 2)] = {"stato": seguire_sagome.SEGUITA}
    assert not seguitore.sta_seguendo(1, 2)
    seguitore._chi, seguitore._gira = (1, (2, 3)), True
    assert seguitore.sta_seguendo(1, 3)
