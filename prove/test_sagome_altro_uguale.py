from __future__ import annotations

import numpy

from officina.archivio.database import tutti, uno
from officina.modello import sagome
from officina.ritocco import maschere
from officina.web import seguire_sagome
from prove import test_ritocco_video as nel_video
from prove import test_sagome_video as sv
from prove.test_sagome import _maschera

apri = nel_video.apri
cartella = nel_video.cartella
importato = nel_video.importato
sam3 = nel_video.sam3
turno_pulito = nel_video.turno_pulito
pronto = sv.pronto
seguitore_nuovo = sv.seguitore_nuovo
JSON = sv.JSON
_aspetta = nel_video._aspetta

PRIMO = _maschera(2, 2, 12, 12)
ALTRO = _maschera(60, 30, 70, 40)


def _piena(dati: bytes):
    return maschere.intera(maschere.apri(dati))


def _righe(archivio, file_id: int, nodo: int) -> dict[int, dict]:
    with archivio.lettura() as connessione:
        return {riga["fotogramma"]: dict(riga) for riga in tutti(
            connessione, "SELECT * FROM sagome WHERE file_id = ? AND chiave = ?",
            file_id, nodo)}


def test_l_altro_si_unisce_senza_toccare_il_primo_e_senza_rifare_le_confermate(pronto,
                                                                              monkeypatch):
    orologio = iter(range(10, 60))
    monkeypatch.setattr(sagome, "adesso", lambda: f"2026-12-20T10:00:{next(orologio)}Z")
    file_id, nodo, scatto = pronto["file_id"], pronto["nodo"], pronto["scatto_id"]
    archivio = pronto["archivio"]
    with archivio.scrittura() as connessione:
        partenza = sagome.salva(connessione, scatto_id=scatto, file_id=file_id, nodo_id=nodo,
                                maschera=PRIMO, come=sagome.MANO, fotogramma=0)
        scelte = {0: {"id": partenza, "scatto_id": scatto}}
        seguire_sagome.scrivi(connessione, file_id, nodo, scelte, [0] * 8, 0,
                              [(f, 0, PRIMO, 0.9) for f in (1, 2, 3, 4, 6)]
                              + [(5, 0, b"", 0.0)], vuote=True)
        confermata = uno(connessione, "SELECT id FROM sagome WHERE file_id = ? AND chiave = ? "
                         "AND fotogramma = 3", file_id, nodo)["id"]
        sagome.segna_buona(connessione, confermata, True)
        sagome.segna_assente(connessione, scatto_id=scatto, file_id=file_id, nodo_id=nodo,
                             fotogramma=7)
    prima = _righe(archivio, file_id, nodo)
    with archivio.scrittura() as connessione:
        esiti = sagome.aggiungi_un_altro(connessione, file_id, nodo, {
            0: ALTRO, 1: ALTRO, 2: _maschera(3, 3, 8, 8), 3: ALTRO, 4: b"", 5: ALTRO,
            7: ALTRO})
    assert esiti == {0: "unita", 1: "unita", 2: "gia_dentro", 3: "unita", 5: "da_rifare",
                     7: "non_c_e"}
    dopo = _righe(archivio, file_id, nodo)
    for f in (0, 1, 3):
        assert numpy.array_equal(_piena(dopo[f]["maschera"]),
                                 _piena(PRIMO) | _piena(ALTRO))
        assert dopo[f]["area"] > prima[f]["area"]
    for f in (2, 4, 6):
        assert dopo[f]["maschera"] == prima[f]["maschera"]
    assert dopo[0]["come"] == sagome.MANO
    assert dopo[1]["da_controllare"] == 1 and dopo[1]["buona"] == 1
    assert (dopo[3]["controllata"], dopo[3]["buona"], dopo[3]["da_controllare"]) == (1, 1, 1)
    with archivio.lettura() as connessione:
        assert sagome.vuote(connessione, file_id, nodo) == {}
        assert set(sagome.assenti(connessione, file_id, nodo)) == {7}
        progetto = seguire_sagome.SeguitoreDelleSagome()._piano(
            connessione, file_id, nodo, 8, 0, None)[1]
    assert not set(progetto.da_togliere) & {dopo[f]["id"] for f in (1, 2, 3, 4, 6)}
    assert progetto.da_scrivere == {5}


def test_dove_disegno_io_l_altro_il_non_c_e_lascia_il_posto(pronto):
    file_id, nodo, scatto = pronto["file_id"], pronto["nodo"], pronto["scatto_id"]
    with pronto["archivio"].scrittura() as connessione:
        for f in (3, 7):
            sagome.segna_assente(connessione, scatto_id=scatto, file_id=file_id, nodo_id=nodo,
                                 fotogramma=f)
        assert sagome.aggiungi_un_altro(connessione, file_id, nodo, {3: ALTRO, 7: ALTRO}, 7) == {
            3: "non_c_e", 7: "da_rifare"}
        assert set(sagome.assenti(connessione, file_id, nodo)) == {3}


def test_un_altro_dentro_il_primo_non_aggiunge_niente():
    assert sagome.unisci_un_altro(PRIMO, _maschera(4, 4, 10, 10)) is None
    assert sagome.unisci_un_altro(PRIMO, _maschera(8, 8, 13, 13)) is None
    assert sagome.unisci_un_altro(PRIMO, b"") is None
    unita = sagome.unisci_un_altro(PRIMO, _maschera(10, 10, 20, 20))
    assert unita is not None
    assert numpy.array_equal(_piena(unita) & _piena(PRIMO), _piena(PRIMO))


def _altro(pronto, preparato, fotogramma) -> dict:
    pezzo = numpy.zeros((6, 6), dtype=bool)
    pezzo[1:5, 1:5] = True
    return {"larghezza": preparato["larghezza"], "altezza": preparato["altezza"],
            "fotogramma": fotogramma, "x": 40, "y": 20, "larga": 6, "alta": 6,
            "png": sv._png(pezzo)}


def _aggiunta_finita(cliente, pronto) -> bool:
    seguita = sv._nel_video(cliente, pronto)["seguita"]
    return seguita["stato"] == seguire_sagome.SEGUITA and "aggiunte" in seguita


def test_dalla_pagina_l_altro_si_segue_in_tutto_il_video_e_si_aggiunge(apri, pronto, sam3):
    cliente = apri()
    preparato = sv._preparato(cliente, pronto["file_id"])
    quanti = preparato["quanti"]
    cliente.post("/api/sagome/salva", json=sv._sagoma(pronto, preparato, 0), headers=JSON)
    assert _aspetta(lambda: len(sv._nel_video(cliente, pronto)["fotogrammi"]) == quanti
                    and sv._nel_video(cliente, pronto)["seguita"]["stato"]
                    == seguire_sagome.SEGUITA)
    prima = _righe(pronto["archivio"], pronto["file_id"], pronto["nodo"])
    confermata = prima[2]
    assert cliente.post(f"/api/sagome/{confermata['id']}/buona",
                        json={"buona": True}, headers=JSON).status_code == 200
    via = f"/api/sagome/video/{pronto['file_id']}/{pronto['nodo']}/aggiungi"
    risposta = cliente.post(via, json=_altro(pronto, preparato, 1), headers=JSON)
    assert risposta.status_code == 200, risposta.text
    assert _aspetta(lambda: _aggiunta_finita(cliente, pronto))
    seguita = sv._nel_video(cliente, pronto)["seguita"]
    assert seguita["aggiunte"]["unita"] == quanti
    dopo = _righe(pronto["archivio"], pronto["file_id"], pronto["nodo"])
    assert set(dopo) == set(prima)
    for f, riga in dopo.items():
        vecchia = _piena(prima[f]["maschera"])
        assert numpy.array_equal(_piena(riga["maschera"]) & vecchia, vecchia)
        assert riga["area"] > prima[f]["area"]
    assert dopo[2]["controllata"] == 1 and dopo[2]["da_controllare"] == 1
    assert dopo[0]["come"] == sagome.MANO
    vista = {chiave: dopo[2][chiave] for chiave in ("fotogramma", "x", "y", "w", "h", "area")}
    voto = cliente.post("/api/sagome/buone", json={"voti": [{"id": dopo[2]["id"],
                                                            "vista": vista}]}, headers=JSON)
    assert voto.json()["segnate"] == [dopo[2]["id"]]
    assert _righe(pronto["archivio"], pronto["file_id"], pronto["nodo"])[2][
        "da_controllare"] == 0


def test_senza_il_primo_l_altro_non_parte(apri, pronto):
    cliente = apri()
    preparato = sv._preparato(cliente, pronto["file_id"])
    via = f"/api/sagome/video/{pronto['file_id']}/{pronto['nodo']}/aggiungi"
    risposta = cliente.post(via, json=_altro(pronto, preparato, 0), headers=JSON)
    assert risposta.status_code >= 400
    assert "primo" in risposta.json()["messaggio"]
    fuori = cliente.post(via, json=_altro(pronto, preparato, preparato["quanti"]), headers=JSON)
    assert fuori.status_code >= 400
