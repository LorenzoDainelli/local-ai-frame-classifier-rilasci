from __future__ import annotations

import sqlite3

import pytest

from officina.apprendimento import pezzi
from officina.archivio import migrazioni
from officina.archivio.database import tutti, uno
from officina.modello import parti, sagome
from officina.ritocco import segui
from officina.web import lavori, seguire_sagome
from officina.web.strade import sagome as sagome_strade
from prove import test_ritocco_video as video_di_prova
from prove import test_sagome_video as sagome_di_prova
from prove.test_sagome_pezzi import _metti_sagome, _nodo_con_tanti_si

_aspetta = video_di_prova._aspetta
_nel_video = sagome_di_prova._nel_video
_preparato = sagome_di_prova._preparato
_sagoma = sagome_di_prova._sagoma
cartella = video_di_prova.cartella
importato = video_di_prova.importato
sam3 = video_di_prova.sam3
apri = video_di_prova.apri
turno_pulito = video_di_prova.turno_pulito
pronto = sagome_di_prova.pronto
seguitore_nuovo = sagome_di_prova.seguitore_nuovo
JSON = {"accept": "application/json"}
VISTA = ("fotogramma", "x", "y", "w", "h", "area")


def _seguita_tutta(cliente, pronto) -> dict[int, dict]:
    assert _aspetta(lambda: _nel_video(cliente, pronto)["seguita"]["stato"]
                    == seguire_sagome.SEGUITA)
    return {r["fotogramma"]: r for r in _nel_video(cliente, pronto)["fotogrammi"]}


def _vota(cliente, riga, buona: bool) -> None:
    risposta = cliente.post(f"/api/sagome/{riga['id']}/buona", json={"buona": buona})
    assert risposta.status_code == 200


def test_il_voto_si_ricorda_nella_striscia(apri, pronto):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 0))
    righe = _seguita_tutta(cliente, pronto)
    assert not righe[0]["controllata"]
    assert all(not r["controllata"] for r in righe.values())
    _vota(cliente, righe[1], True)
    _vota(cliente, righe[2], False)
    dopo = {r["fotogramma"]: r for r in _nel_video(cliente, pronto)["fotogrammi"]}
    assert dopo[1]["controllata"] and dopo[1]["buona"]
    assert dopo[2]["controllata"] and not dopo[2]["buona"]
    assert not dopo[3]["controllata"]


def test_dopo_una_correzione_i_voti_restano_dove_la_sagoma_e_la_stessa(apri, pronto):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    quanti = preparato["quanti"]
    ultimo = quanti - 1
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 0))
    righe = _seguita_tutta(cliente, pronto)
    chi = segui.da_chi([0, ultimo], quanti)
    restano = [f for f in range(1, ultimo) if chi[f] == 0]
    cambiano = [f for f in range(1, ultimo) if chi[f] == ultimo]
    assert len(restano) >= 2 and cambiano
    _vota(cliente, righe[restano[0]], True)
    _vota(cliente, righe[restano[1]], False)
    _vota(cliente, righe[cambiano[0]], True)
    _vota(cliente, righe[ultimo], False)
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, ultimo, x=20))
    dopo = _seguita_tutta(cliente, pronto)
    assert dopo[ultimo]["come"] == sagome.MANO
    assert dopo[restano[0]]["controllata"] and dopo[restano[0]]["buona"]
    assert dopo[restano[1]]["controllata"] and not dopo[restano[1]]["buona"]
    assert dopo[cambiano[0]]["controllata"] and dopo[cambiano[0]]["buona"]
    assert dopo[restano[0]]["id"] == righe[restano[0]]["id"]
    assert dopo[cambiano[0]]["id"] == righe[cambiano[0]]["id"]
    assert dopo[restano[1]]["id"] != righe[restano[1]]["id"]


def test_il_voto_torna_solo_sulla_stessa_identica_sagoma(pronto):
    archivio = pronto["archivio"]
    with archivio.scrittura() as connessione:
        scelta = sagome.salva(connessione, scatto_id=pronto["scatto_id"],
                              file_id=pronto["file_id"], nodo_id=pronto["nodo"],
                              maschera=_maschera(), come=sagome.MANO, fotogramma=0)
        scelte = seguire_sagome.scelte_dell_utente(connessione, pronto["file_id"],
                                                   pronto["nodo"])
        arrivati = [(1, 0, _maschera(), 0.9), (2, 0, _maschera(), 0.9)]
        seguire_sagome.scrivi(connessione, pronto["file_id"], pronto["nodo"], scelte,
                              [], 0, arrivati)
        righe = {r["fotogramma"]: r["id"] for r in tutti(
            connessione, "SELECT id, fotogramma FROM sagome WHERE origine_id = ?", scelta)}
        sagome.segna_buona(connessione, righe[1], True)
        sagome.segna_buona(connessione, righe[2], False)
        voti = sagome.voti_seguiti(connessione, pronto["file_id"], pronto["nodo"])
        assert {f: v["buona"] for f, v in voti.items()} == {1: True, 2: False}
        connessione.execute("DELETE FROM sagome WHERE come = ?", (sagome.SEGUITA,))
        seguire_sagome.scrivi(connessione, pronto["file_id"], pronto["nodo"], scelte, [], 0,
                              [(1, 0, _maschera(), 0.9), (2, 0, _maschera(spostata=3), 0.9)],
                              voti)
        dopo = {r["fotogramma"]: dict(r) for r in tutti(
            connessione, "SELECT fotogramma, buona, controllata FROM sagome "
            "WHERE origine_id = ?", scelta)}
    assert dopo[1] == {"fotogramma": 1, "buona": 1, "controllata": 1}
    assert dopo[2] == {"fotogramma": 2, "buona": 1, "controllata": 0}


def _maschera(spostata: int = 0) -> bytes:
    import numpy

    from officina.ritocco import maschere

    piena = numpy.zeros((96, 160), dtype=bool)
    piena[10:30, 10 + spostata:40 + spostata] = True
    return maschere.comprimi(piena, (0, 0), 160, 96)


class SeguitoFinto:

    def __init__(self, giri, cede=0):
        self.giri = list(giri)
        self.cede = cede
        self.passaggi = 0

    def ha_ceduto(self):
        if self.cede:
            self.cede -= 1
            return True
        return False

    def lascia_passare(self, quanto=None, fermati=None):
        self.passaggi += 1

    def segui(self, cartella, chiave, percorso, maschere, tratti, al_passo, *altro):
        self.maschere = dict(maschere)
        arrivati, fermato = self.giri.pop(0)
        al_passo({"fotogrammi": arrivati})
        return {"fermato": fermato, "fatti": len(arrivati), "dove": "scheda"}


def _invecchia(archivio) -> None:
    with archivio.scrittura() as connessione:
        connessione.execute("UPDATE sagome SET cambiata_il = '2000-01-01T00:00:00Z' "
                            "WHERE come = 'seguita'")


def test_un_seguito_fermato_non_perde_i_voti_non_ancora_riscritti(pronto, tmp_path):
    archivio = pronto["archivio"]
    with archivio.scrittura() as connessione:
        scelta = sagome.salva(connessione, scatto_id=pronto["scatto_id"],
                              file_id=pronto["file_id"], nodo_id=pronto["nodo"],
                              maschera=_maschera(), come=sagome.MANO, fotogramma=0)
        scelte = seguire_sagome.scelte_dell_utente(connessione, pronto["file_id"],
                                                   pronto["nodo"])
        seguire_sagome.scrivi(connessione, pronto["file_id"], pronto["nodo"], scelte, [], 0,
                              [(1, 0, _maschera(), 0.9), (2, 0, _maschera(), 0.9)])
        for fotogramma in (1, 2):
            sagome.segna_buona(connessione, uno(
                connessione, "SELECT id FROM sagome WHERE fotogramma = ? AND origine_id = ?",
                fotogramma, scelta)["id"], False)
    _invecchia(archivio)
    tutti_e_due = [(1, 0, _maschera(), 0.9), (2, 0, _maschera(), 0.9)]
    finto = SeguitoFinto([([(1, 0, _maschera(), 0.9)], True), (tutti_e_due, False),
                          (tutti_e_due, False)])
    seguitore = seguire_sagome.SeguitoreDelleSagome(al_clic=finto)
    chi = (pronto["file_id"], pronto["nodo"])
    preparato = {"quanti": 3, "istanti": [0, 40, 80], "inizio": 0}

    def voti():
        with archivio.lettura() as connessione:
            return {r["fotogramma"]: (r["buona"], r["controllata"]) for r in tutti(
                connessione, "SELECT fotogramma, buona, controllata FROM sagome "
                "WHERE come = 'seguita'")}

    seguitore._un_giro(chi, tmp_path, tmp_path / "finto.mp4", "chiave", preparato)
    assert voti() == {1: (0, 1)}
    seguitore._un_giro(chi, tmp_path, tmp_path / "finto.mp4", "chiave", preparato)
    assert voti() == {1: (0, 1), 2: (0, 1)}
    with archivio.scrittura() as connessione:
        connessione.execute("UPDATE sagome SET buona = 1, controllata = 0 "
                            "WHERE come = 'seguita'")
    _invecchia(archivio)
    seguitore._un_giro(chi, tmp_path, tmp_path / "finto.mp4", "chiave", preparato)
    assert voti() == {1: (1, 0), 2: (1, 0)}


def test_seguire_di_nuovo_tiene_le_buone_e_parte_anche_da_loro(pronto, tmp_path):
    archivio = pronto["archivio"]
    with archivio.scrittura() as connessione:
        scelta = sagome.salva(connessione, scatto_id=pronto["scatto_id"],
                              file_id=pronto["file_id"], nodo_id=pronto["nodo"],
                              maschera=_maschera(), come=sagome.MANO, fotogramma=0)
        scelte = seguire_sagome.scelte_dell_utente(connessione, pronto["file_id"],
                                                   pronto["nodo"])
        seguire_sagome.scrivi(connessione, pronto["file_id"], pronto["nodo"], scelte, [], 0,
                              [(f, 0, _maschera(spostata=f), 0.9) for f in (1, 2, 3)])
        righe = {r["fotogramma"]: r["id"] for r in tutti(
            connessione, "SELECT id, fotogramma FROM sagome WHERE origine_id = ?", scelta)}
        sagome.segna_buona(connessione, righe[3], False)
    _invecchia(archivio)
    with archivio.scrittura() as connessione:
        sagome.segna_buona(connessione, righe[2], True)
    finto = SeguitoFinto([([(f, 0 if f == 1 else 2, _maschera(spostata=9), 0.9)
                            for f in (1, 2, 3)], False)])
    seguitore = seguire_sagome.SeguitoreDelleSagome(al_clic=finto)
    seguitore._un_giro((pronto["file_id"], pronto["nodo"]), tmp_path, tmp_path / "finto.mp4",
                       "chiave", {"quanti": 4, "istanti": [0, 40, 80, 120], "inizio": 0})
    assert set(finto.maschere) == {0, 2}
    assert finto.maschere[2] == _maschera(spostata=2)
    with archivio.lettura() as connessione:
        dopo = {r["fotogramma"]: dict(r) for r in tutti(
            connessione, "SELECT id, fotogramma, buona, controllata, maschera, origine_id "
            "FROM sagome WHERE come = 'seguita'")}
    assert dopo[2]["id"] == righe[2] and dopo[2]["maschera"] == _maschera(spostata=2)
    assert dopo[2]["buona"] and dopo[2]["controllata"]
    assert dopo[3]["id"] != righe[3] and not dopo[3]["controllata"]
    assert dopo[3]["maschera"] == _maschera(spostata=9)
    assert dopo[1]["origine_id"] == scelta and dopo[3]["origine_id"] == righe[2]


def test_dopo_aver_lasciato_passare_un_clic_il_seguito_riparte_da_solo(pronto, tmp_path):
    archivio = pronto["archivio"]
    with archivio.scrittura() as connessione:
        sagome.salva(connessione, scatto_id=pronto["scatto_id"], file_id=pronto["file_id"],
                     nodo_id=pronto["nodo"], maschera=_maschera(), come=sagome.MANO,
                     fotogramma=0)
    tutti_e_due = [(1, 0, _maschera(), 0.9), (2, 0, _maschera(), 0.9)]
    finto = SeguitoFinto([([(1, 0, _maschera(), 0.9)], True), (tutti_e_due, False)], cede=1)
    seguitore = seguire_sagome.SeguitoreDelleSagome(al_clic=finto)
    seguitore.lavoro = lavori.Lavoro("segui la sagoma di prova")
    preparato = {"quanti": 3, "istanti": [0, 40, 80], "inizio": 0}
    seguitore.parti(pronto["file_id"], pronto["nodo"], tmp_path, tmp_path / "finto.mp4",
                    "chiave", preparato)
    assert seguitore.aspetta(10)
    assert finto.giri == [] and finto.passaggi == 1
    assert seguitore.stato(pronto["file_id"], pronto["nodo"])["stato"] == seguire_sagome.SEGUITA
    with archivio.lettura() as connessione:
        assert {r["fotogramma"] for r in tutti(
            connessione, "SELECT fotogramma FROM sagome WHERE come = 'seguita'")} == {1, 2}


def test_un_seguito_fermato_da_te_non_riparte(pronto, tmp_path):
    archivio = pronto["archivio"]
    with archivio.scrittura() as connessione:
        sagome.salva(connessione, scatto_id=pronto["scatto_id"], file_id=pronto["file_id"],
                     nodo_id=pronto["nodo"], maschera=_maschera(), come=sagome.MANO,
                     fotogramma=0)
    finto = SeguitoFinto([([(1, 0, _maschera(), 0.9)], True)])
    seguitore = seguire_sagome.SeguitoreDelleSagome(al_clic=finto)
    seguitore.lavoro = lavori.Lavoro("segui la sagoma di prova")
    seguitore.parti(pronto["file_id"], pronto["nodo"], tmp_path, tmp_path / "finto.mp4",
                    "chiave", {"quanti": 3, "istanti": [0, 40, 80], "inizio": 0})
    assert seguitore.aspetta(10)
    assert finto.passaggi == 0
    assert seguitore.stato(pronto["file_id"], pronto["nodo"])["stato"] == seguire_sagome.FERMATA


def test_una_correzione_toglie_il_voto_e_diventa_una_scelta(apri, pronto):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 0))
    righe = _seguita_tutta(cliente, pronto)
    _vota(cliente, righe[3], False)
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 3, x=30))
    dopo = _seguita_tutta(cliente, pronto)
    assert dopo[3]["id"] == righe[3]["id"]
    assert dopo[3]["come"] == sagome.MANO and dopo[3]["buona"] and not dopo[3]["controllata"]
    with pronto["archivio"].lettura() as connessione:
        scelte = seguire_sagome.scelte_dell_utente(connessione, pronto["file_id"],
                                                   pronto["nodo"])
        origini = {r["fotogramma"]: r["origine_id"] for r in tutti(
            connessione, "SELECT fotogramma, origine_id FROM sagome WHERE come = 'seguita'")}
    assert sorted(scelte) == [0, 3]
    assert origini[4] == righe[3]["id"] and origini[1] == righe[0]["id"]


def test_la_migrazione_ritrova_i_voti_gia_dati():
    connessione = sqlite3.connect(":memory:")
    connessione.execute("CREATE TABLE sagome (id INTEGER PRIMARY KEY, come TEXT, buona INTEGER, "
                        "da_controllare INTEGER, sicurezza REAL)")
    connessione.executemany(
        "INSERT INTO sagome (id, come, buona, da_controllare, sicurezza) VALUES (?,?,?,?,?)",
        [(1, "seguita", 0, 0, 0.9), (2, "seguita", 1, 0, 0.3), (3, "seguita", 1, 0, 0.9),
         (4, "seguita", 1, 1, 0.3), (5, "mano", 0, 0, None)])
    migrazioni._versione_106(connessione)
    controllate = {r[0] for r in connessione.execute(
        "SELECT id FROM sagome WHERE controllata = 1")}
    assert controllate == {1, 2}


def test_le_seguite_controllate_insegnano_le_non_buone_no(archivio_misurabile):
    archivio = archivio_misurabile
    with archivio.lettura() as connessione:
        nodo_id, scatti = _nodo_con_tanti_si(connessione)
    [prima] = _metti_sagome(archivio, nodo_id, scatti[:1])
    with archivio.scrittura() as connessione:
        riga = sagome.per_id(connessione, prima)
        connessione.execute("UPDATE sagome SET fotogramma = 3 WHERE id = ?", (prima,))
        fatte = {}
        for numero, sicurezza in ((5, 0.3), (6, 0.3), (10, 0.9), (15, 0.9), (20, 0.9)):
            fatte[numero] = sagome.salva(
                connessione, scatto_id=riga["scatto_id"], file_id=riga["file_id"],
                nodo_id=nodo_id, maschera=riga["maschera"], come=sagome.SEGUITA,
                fotogramma=numero, sicurezza=sicurezza, origine_id=prima,
                da_controllare=sicurezza < seguire_sagome.SICURA)
        prima_dei_voti = {r["id"] for r in pezzi.da_fare(connessione, "disegnato", "x")}
        assert prima_dei_voti == {prima, fatte[10], fatte[15], fatte[20]}
        sagome.segna_buona(connessione, fatte[5], True)
        sagome.segna_buona(connessione, fatte[6], True)
        sagome.segna_buona(connessione, fatte[15], False)
        sagome.segna_buona(connessione, fatte[20], True)
        da = {r["id"] for r in pezzi.da_fare(connessione, "disegnato", "x")}
        assert uno(connessione, "SELECT controllata FROM sagome WHERE id = ?",
                   fatte[10])["controllata"] == 0
    assert da == {prima, fatte[5], fatte[10], fatte[20]}


@pytest.mark.parametrize("buona", [True, False])
def test_il_voto_vale_anche_per_le_parti_imparate(archivio_misurabile, buona):
    from officina.corpi import imparate

    archivio = archivio_misurabile
    with archivio.lettura() as connessione:
        nodo_id, scatti = _nodo_con_tanti_si(connessione)
    [prima] = _metti_sagome(archivio, nodo_id, scatti[:1])
    with archivio.scrittura() as connessione:
        riga = sagome.per_id(connessione, prima)
        connessione.execute("UPDATE sagome SET fotogramma = 0 WHERE id = ?", (prima,))
        seguita = sagome.salva(connessione, scatto_id=riga["scatto_id"],
                               file_id=riga["file_id"], nodo_id=nodo_id,
                               maschera=riga["maschera"], come=sagome.SEGUITA, fotogramma=5,
                               sicurezza=0.2, origine_id=prima, da_controllare=True)
        sagome.segna_buona(connessione, seguita, buona)
        parte = parti.aggiungi(connessione, "Parte finta", "thing")
        parti.scegli_il_nodo(connessione, parte, nodo_id)
        quali = {v["id"] for v in imparate.sagome_della_parte(connessione, parte)}
    assert (seguita in quali) is buona and prima in quali


def test_il_voto_non_finisce_su_una_sagoma_che_l_utente_non_ha_visto(apri, pronto):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 0))
    riga = _seguita_tutta(cliente, pronto)[2]
    vista = {chiave: riga[chiave] for chiave in VISTA}
    indirizzo = f"/api/sagome/{riga['id']}/buona"
    for storta in ({**vista, "fotogramma": 3}, {**vista, "x": vista["x"] + 0.01}):
        risposta = cliente.post(indirizzo, json={"buona": False, "vista": storta},
                                headers=JSON)
        assert risposta.status_code == 400
        assert risposta.json()["messaggio"] == sagome_strade.CAMBIATA
    sbagliata = cliente.post(indirizzo, json={"buona": False, "vista": {**vista, "area": "x"}},
                             headers=JSON)
    assert sbagliata.json()["messaggio"] == sagome_strade.NON_SI_CAPISCE
    assert not _seguita_tutta(cliente, pronto)[2]["controllata"]
    assert cliente.post(indirizzo, json={"buona": False, "vista": vista}).status_code == 200
    dopo = _seguita_tutta(cliente, pronto)[2]
    assert dopo["controllata"] and not dopo["buona"]


def test_il_seguito_in_fila_dice_perche_aspetta(pronto, tmp_path, monkeypatch):
    from officina.web import lavori
    from officina.web import ritocco as ritocco_web

    archivio = pronto["archivio"]
    with archivio.scrittura() as connessione:
        sagome.salva(connessione, scatto_id=pronto["scatto_id"], file_id=pronto["file_id"],
                     nodo_id=pronto["nodo"], maschera=_maschera(), come=sagome.MANO,
                     fotogramma=0)
    chi = (pronto["file_id"], pronto["nodo"])
    preparato = {"quanti": 3, "istanti": [0, 40, 80], "inizio": 0}
    arrivati = [(1, 0, _maschera(), 0.9), (2, 0, _maschera(), 0.9)]

    ceduto = seguire_sagome.SeguitoreDelleSagome(al_clic=SeguitoFinto([(arrivati, True)], cede=1))
    assert ceduto._un_giro(chi, tmp_path, tmp_path / "finto.mp4", "chiave", preparato)
    stato = ceduto.stato(*chi)
    assert stato["stato"] == seguire_sagome.IN_CODA
    assert stato["attesa"] == seguire_sagome.MENTRE_DISEGNI

    class Occupata(SeguitoFinto):
        lavoro = lavori.Lavoro("ritocco")

        def segui(self, *argomenti):
            raise ritocco_web.SchedaOccupata("occupata")

    with archivio.scrittura() as connessione:
        connessione.execute("DELETE FROM sagome WHERE come = ?", (sagome.SEGUITA,))
    occupata = seguire_sagome.SeguitoreDelleSagome(al_clic=Occupata([]))
    chi_la_tiene = lavori.Lavoro("miglioramento")
    visti = []

    def prendi(lavoro, nome):
        visti.append(dict(occupata.stato(*chi)))
        return False

    monkeypatch.setattr(lavori.turno, "_chi", chi_la_tiene)
    monkeypatch.setattr(lavori.turno, "prendi", prendi)
    assert not occupata._un_giro(chi, tmp_path, tmp_path / "finto.mp4", "chiave", preparato)
    assert visti[0]["stato"] == seguire_sagome.IN_CODA
    assert visti[0]["attesa"] == "il miglioramento"
    assert occupata.stato(*chi)["stato"] == seguire_sagome.FERMATA


def test_i_fotogrammi_visti_scorrendo_diventano_buone_tutte_insieme(apri, pronto):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 0))
    righe = _seguita_tutta(cliente, pronto)
    _vota(cliente, righe[3], False)

    def voce(riga, **cambio):
        return {"id": riga["id"], "vista": {**{k: riga[k] for k in VISTA}, **cambio}}

    giro = cliente.post("/api/sagome/buone", json={"voti": [
        voce(righe[1]), voce(righe[2], x=righe[2]["x"] + 0.01), voce(righe[3]), voce(righe[0])]})
    assert giro.status_code == 200
    assert giro.json() == {"segnate": [righe[1]["id"]],
                           "cambiate": [righe[2]["id"], righe[3]["id"], righe[0]["id"]]}
    dopo = _seguita_tutta(cliente, pronto)
    assert dopo[1]["controllata"] and dopo[1]["buona"]
    assert not dopo[2]["controllata"]
    assert dopo[3]["controllata"] and not dopo[3]["buona"]
    for storto in ({"voti": []}, {"voti": [{"id": righe[1]["id"]}]},
                   {"voti": [voce(righe[1])] * (sagome_strade.VOTI_INSIEME + 1)}, {}):
        assert cliente.post("/api/sagome/buone", json=storto, headers=JSON).status_code == 400


def test_il_voto_singolo_puo_non_rimandare_tutto_l_elenco(apri, pronto):
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 0))
    riga = _seguita_tutta(cliente, pronto)[1]
    corto = cliente.post(f"/api/sagome/{riga['id']}/buona", json={"buona": True, "elenco": False})
    assert corto.json() == {"segnata": True}
    assert _seguita_tutta(cliente, pronto)[1]["controllata"]
