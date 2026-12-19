from __future__ import annotations

import threading

import numpy
import pytest
from PIL import Image

from officina.archivio.database import tutti, uno
from officina.corpi import maschere as maschere_trovate
from officina.corpi import oggetti_imparati as imp
from officina.modello import oggetti, sagome
from officina.ritocco import maschere
from officina.web import proposte_sagome, seguire_sagome
from prove.test_oggetti_imparati import Carta, Descrittore
from prove.test_ritocco_lavoro import _file_di
from prove.test_ritocco_video import (  # noqa: F401
    _aspetta,
    apri,
    cartella,
    importato,
    sam3,
    turno_pulito,
)
from prove.test_sagome_video import _preparato, _sagoma, seguitore_nuovo  # noqa: F401

RIQUADRO = (0.25, 0.25, 0.5, 0.5)
BUONO_DA = 3


class Cercatore:

    def __init__(self):
        self.chieste: list[dict] = []
        self.spento = 0
        self.numero = 0

    def cerca_con_sagome(self, immagine, parole, sicurezza_minima=None, riquadri=None):
        self.chieste.append(dict(riquadri or {}))
        sicurezza = 0.9 if immagine.info.get("fotogramma", 0) >= BUONO_DA else 0.3
        piena = numpy.ones((10, 10), dtype=bool)
        return {parola: [(riquadri[parola], sicurezza, maschere_trovate.comprimi(piena))]
                for parola in parole}

    def spegni(self):
        self.spento += 1


def _leggi(riga):
    immagine = Image.new("RGB", (64, 48), (128, 128, 128))
    immagine.info["fotogramma"] = int(riga["fotogramma"])
    return immagine


@pytest.fixture
def pronto(importato):  # noqa: F811
    file_id = _file_di(importato, "giro.mp4")
    with importato.scrittura() as connessione:
        scatto_id = uno(connessione, "SELECT scatto_id FROM file_media WHERE id = ?",
                        file_id)["scatto_id"]
        oggetto = oggetti.aggiungi(connessione, "Telefono", "phone")
    return {"archivio": importato, "file_id": file_id, "scatto_id": scatto_id,
            "nodo": -oggetto, "oggetto": oggetto}


def _accendi(pronto, monkeypatch, acceso: bool = True):
    with pronto["archivio"].scrittura() as connessione:
        connessione.execute(
            "INSERT INTO oggetti_imparati (oggetto_id, descrittore, versione, pesi, soglia, "
            "larga, alta, esempi, firma, acceso, allenato_il) "
            "VALUES (?, 'disegnato', '1', X'00', 0.5, 0.5, 0.5, 10, 'firma-1', ?, "
            "'2026-12-19T00:00:00Z')", (pronto["oggetto"], int(acceso)))
    imparato = imp.Imparato(pronto["oggetto"], None, 0.5, 0.5, 0.5, "firma-1")
    monkeypatch.setattr(imp, "accesi", lambda connessione, nome, versione, *_:
                        {pronto["oggetto"]: imparato} if acceso else {})
    monkeypatch.setattr(imp, "riquadro_proposto", lambda imparato, impronte, caselle: RIQUADRO)


@pytest.fixture
def cercatore():
    return Cercatore()


@pytest.fixture
def proponitore(monkeypatch, cercatore):
    descrittore = Descrittore()
    nuovo = proposte_sagome.Proponitore(
        strumenti=lambda archivio: (descrittore, Carta, cercatore), leggi=_leggi)
    nuovo.descrittore = descrittore
    monkeypatch.setattr(proposte_sagome, "proponitore", nuovo)
    yield nuovo
    nuovo.lascia_il_video(0)
    nuovo.aspetta(5.0)


def _nel_video(cliente, pronto, proponi=True) -> dict:
    coda = "?proponi=1" if proponi else ""
    return cliente.get(f"/api/sagome/video/{pronto['file_id']}/{pronto['nodo']}{coda}").json()


def test_i_fotogrammi_da_guardare_sono_sparsi_e_dentro_il_video():
    assert proposte_sagome.fotogrammi_da_guardare(4) == [0, 1, 2, 3]
    scelti = proposte_sagome.fotogrammi_da_guardare(2500)
    assert len(scelti) == proposte_sagome.FOTOGRAMMI_DA_GUARDARE
    assert scelti[0] > 0 and scelti[-1] < 2499
    passi = numpy.diff(scelti)
    assert passi.max() - passi.min() <= 1
    assert proposte_sagome.fotogrammi_da_guardare(0) == []


def test_si_sceglie_il_trovato_piu_sicuro_dentro_il_riquadro_e_il_fotogramma_migliore():
    dati = maschere_trovate.comprimi(numpy.ones((4, 4), dtype=bool))
    trovati = [((0.0, 0.0, 0.1, 0.1), 0.99, dati), ((0.3, 0.3, 0.2, 0.2), 0.7, dati),
               ((0.4, 0.4, 0.2, 0.2), 0.8, dati), ((0.3, 0.3, 0.1, 0.1), 0.95, b""),
               ((0.3, 0.3, 0.1, 0.1), 0.4, dati)]
    scelto = proposte_sagome.scegli_il_trovato(trovati, RIQUADRO, 0.5)
    assert scelto[1] == 0.8
    assert proposte_sagome.scegli_il_trovato(trovati[:1], RIQUADRO, 0.5) is None
    candidati = [(9, (None, 0.8, b"")), (4, (None, 0.9, b"")), (2, (None, 0.9, b""))]
    assert proposte_sagome.scegli_il_fotogramma(candidati)[0] == 2
    assert proposte_sagome.scegli_il_fotogramma([]) is None


def test_la_sagoma_trovata_diventa_una_sagoma_della_misura_del_video():
    piena = numpy.zeros((10, 10), dtype=bool)
    piena[2:8, 2:8] = True
    dati = proposte_sagome.in_sagoma((0.5, 0.5, 0.25, 0.5), maschere_trovate.comprimi(piena),
                                     200, 100)
    pezzo = maschere.apri(dati)
    assert (pezzo.larghezza, pezzo.altezza) == (200, 100)
    assert abs(pezzo.x - 110) <= 2 and abs(pezzo.y - 60) <= 2
    assert abs(pezzo.maschera.shape[1] - 30) <= 3 and abs(pezzo.maschera.shape[0] - 30) <= 3
    assert proposte_sagome.in_sagoma((0.5, 0.5, 0.2, 0.2), b"", 200, 100) == b""


def _riga(connessione, file_id, chiave, fotogramma, come, controllata=0, buona=1, origine=None):
    pezzo = numpy.zeros((4, 4), dtype=bool)
    pezzo[1:3, 1:3] = True
    return connessione.execute(
        "INSERT INTO sagome (scatto_id, file_id, fotogramma, oggetto_id, maschera, x, y, w, h, "
        "area, come, buona, controllata, origine_id, creata_il, cambiata_il) "
        "SELECT scatto_id, id, ?, ?, ?, 0, 0, 1, 1, 1, ?, ?, ?, ?, 'a', 'a' "
        "FROM file_media WHERE id = ?",
        (fotogramma, -chiave, maschere.comprimi(pezzo, (0, 0), 4, 4), come, buona, controllata,
         origine, file_id)).lastrowid


def test_la_proposta_fa_da_partenza_finche_non_disegni_tu(pronto):
    archivio, file_id, chiave = pronto["archivio"], pronto["file_id"], pronto["nodo"]
    with archivio.scrittura() as connessione:
        proposta = _riga(connessione, file_id, chiave, 5, sagome.SEGUITA)
        figlia = _riga(connessione, file_id, chiave, 6, sagome.SEGUITA, origine=proposta)
        partenze = seguire_sagome.partenze(connessione, file_id, chiave)
        assert list(partenze) == [5] and partenze[5]["manuale"] is False
        assert figlia not in {r["id"] for r in partenze.values()}
        _riga(connessione, file_id, chiave, 1, sagome.MANO)
        assert list(seguire_sagome.partenze(connessione, file_id, chiave)) == [1]
        sagome.segna_buona(connessione, proposta, True)
        assert sorted(seguire_sagome.partenze(connessione, file_id, chiave)) == [1, 5]
        sagome.segna_buona(connessione, proposta, False)
        assert list(seguire_sagome.partenze(connessione, file_id, chiave)) == [1]


def test_senza_oggetto_acceso_tutto_resta_come_oggi(apri, pronto, proponitore,  # noqa: F811
                                                    monkeypatch, cercatore):
    _accendi(pronto, monkeypatch, acceso=False)
    cliente = apri()
    _preparato(cliente, pronto["file_id"])
    dati = _nel_video(cliente, pronto)
    assert dati["proposta"] is None and dati["fotogrammi"] == []
    assert cercatore.chieste == [] and proponitore.descrittore.aperto == 0


def test_un_oggetto_acceso_propone_la_prima_sagoma_e_poi_la_segue(apri, pronto,  # noqa: F811
                                                                  proponitore, monkeypatch,
                                                                  cercatore):
    _accendi(pronto, monkeypatch)
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    quanti = preparato["quanti"]
    assert quanti > BUONO_DA
    assert _nel_video(cliente, pronto, proponi=False)["proposta"] is None
    primo = _nel_video(cliente, pronto)["proposta"]
    assert primo["stato"] in proposte_sagome.IN_CORSO
    assert proponitore.aspetta(10.0)
    assert proponitore.stato(pronto["file_id"], pronto["nodo"])["fotogramma"] == BUONO_DA
    assert cercatore.chieste and all(c == {"phone": RIQUADRO} for c in cercatore.chieste)
    assert cercatore.spento == 1 and proponitore.descrittore.chiuso == 1
    assert _aspetta(lambda: _nel_video(cliente, pronto)["seguita"]["stato"]
                    == seguire_sagome.SEGUITA)
    righe = {r["fotogramma"]: r for r in _nel_video(cliente, pronto)["fotogrammi"]}
    assert sorted(righe) == list(range(quanti))
    proposta = righe[BUONO_DA]
    assert proposta["proposta"] and proposta["da_controllare"] and proposta["buona"]
    assert proposta["sicurezza"] == pytest.approx(0.9)
    with pronto["archivio"].lettura() as connessione:
        salvata = maschere.apri(uno(connessione, "SELECT maschera FROM sagome WHERE id = ?",
                                    proposta["id"])["maschera"])
    assert (salvata.larghezza, salvata.altezza) == (preparato["larghezza"],
                                                    preparato["altezza"])
    assert not any(r["proposta"] for f, r in righe.items() if f != BUONO_DA)
    with pronto["archivio"].lettura() as connessione:
        origini = {r["origine_id"] for r in tutti(
            connessione, "SELECT origine_id FROM sagome WHERE origine_id IS NOT NULL")}
        assert origini == {proposta["id"]}
        assert pronto["archivio"].impostazione(
            proposte_sagome.chiave_del_ricordo(pronto["file_id"], pronto["nodo"])) == "firma-1"
        assert imp.esempi_di(connessione, pronto["oggetto"])[imp.BUONA] == []

    cliente.post(f"/api/sagome/{proposta['id']}/buona", json={"buona": True})
    with pronto["archivio"].lettura() as connessione:
        assert len(imp.esempi_di(connessione, pronto["oggetto"])[imp.BUONA]) == 1

    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 0, x=20))
    assert _aspetta(lambda: _nel_video(cliente, pronto)["seguita"]["stato"]
                    == seguire_sagome.SEGUITA)
    righe = {r["fotogramma"]: r for r in _nel_video(cliente, pronto)["fotogrammi"]}
    assert righe[0]["come"] == sagome.MANO and righe[BUONO_DA]["proposta"]


def test_le_tue_correzioni_vincono_sulla_proposta_non_controllata(apri, pronto,  # noqa: F811
                                                                  proponitore, monkeypatch):
    _accendi(pronto, monkeypatch)
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    _nel_video(cliente, pronto)
    assert proponitore.aspetta(10.0)
    assert _aspetta(lambda: _nel_video(cliente, pronto)["seguita"]["stato"]
                    == seguire_sagome.SEGUITA)
    tua = cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 0)).json()["id"]
    assert _aspetta(lambda: _nel_video(cliente, pronto)["seguita"]["stato"]
                    == seguire_sagome.SEGUITA)
    with pronto["archivio"].lettura() as connessione:
        origini = {r["origine_id"] for r in tutti(
            connessione, "SELECT origine_id FROM sagome WHERE come = 'seguita'")}
    assert origini == {tua}
    assert not any(r["proposta"] for r in _nel_video(cliente, pronto)["fotogrammi"])
    assert _nel_video(cliente, pronto)["proposta"]["stato"] == proposte_sagome.FATTA


def test_se_disegni_mentre_cerca_la_proposta_si_lascia(apri, pronto, monkeypatch):  # noqa: F811
    _accendi(pronto, monkeypatch)
    partito, vai = threading.Event(), threading.Event()

    def leggi(riga):
        partito.set()
        vai.wait(5.0)
        return _leggi(riga)

    nuovo = proposte_sagome.Proponitore(
        strumenti=lambda archivio: (Descrittore(), Carta, Cercatore()), leggi=leggi)
    monkeypatch.setattr(proposte_sagome, "proponitore", nuovo)
    cliente = apri()
    preparato = _preparato(cliente, pronto["file_id"])
    _nel_video(cliente, pronto)
    assert partito.wait(5.0)
    cliente.post("/api/sagome/salva", json=_sagoma(pronto, preparato, 1))
    vai.set()
    assert nuovo.aspetta(10.0)
    assert nuovo.stato(pronto["file_id"], pronto["nodo"])["stato"] == proposte_sagome.LASCIATA
    with pronto["archivio"].lettura() as connessione:
        assert uno(connessione, "SELECT count(*) AS q FROM sagome WHERE come = 'seguita' "
                   "AND origine_id IS NULL")["q"] == 0
    assert pronto["archivio"].impostazione(
        proposte_sagome.chiave_del_ricordo(pronto["file_id"], pronto["nodo"])) is None


def test_se_il_modello_si_guasta_non_cambia_niente(apri, pronto, monkeypatch):  # noqa: F811
    _accendi(pronto, monkeypatch)

    def rotto(archivio):
        raise RuntimeError("guasto finto")

    nuovo = proposte_sagome.Proponitore(strumenti=rotto, leggi=_leggi)
    monkeypatch.setattr(proposte_sagome, "proponitore", nuovo)
    cliente = apri()
    _preparato(cliente, pronto["file_id"])
    _nel_video(cliente, pronto)
    assert nuovo.aspetta(10.0)
    dati = _nel_video(cliente, pronto)
    assert dati["proposta"]["stato"] == proposte_sagome.GUASTA
    assert dati["fotogrammi"] == [] and dati["seguita"]["stato"] == seguire_sagome.FERMA


def test_una_proposta_gia_provata_non_si_rifa_finche_il_modello_non_cambia(
        apri, pronto, monkeypatch, cercatore):  # noqa: F811
    _accendi(pronto, monkeypatch)
    pronto["archivio"].imposta(
        proposte_sagome.chiave_del_ricordo(pronto["file_id"], pronto["nodo"]), "firma-1")
    assert not proposte_sagome.si_puo_chiedere(pronto["archivio"], pronto["file_id"],
                                               pronto["nodo"])
    with pronto["archivio"].scrittura() as connessione:
        connessione.execute("UPDATE oggetti_imparati SET firma = 'firma-2'")
    assert proposte_sagome.si_puo_chiedere(pronto["archivio"], pronto["file_id"], pronto["nodo"])
    assert not proposte_sagome.si_puo_chiedere(pronto["archivio"], pronto["file_id"], 5)


def test_se_la_rifinitura_col_clic_non_riesce_niente_proposta(apri, pronto, proponitore,  # noqa: F811
                                                              monkeypatch):
    _accendi(pronto, monkeypatch)
    cliente = apri("Rotta")
    _preparato(cliente, pronto["file_id"])
    _nel_video(cliente, pronto)
    assert proponitore.aspetta(10.0)
    dati = _nel_video(cliente, pronto)
    assert dati["proposta"]["stato"] == proposte_sagome.NIENTE
    assert dati["fotogrammi"] == [] and dati["seguita"]["stato"] == seguire_sagome.FERMA


def test_la_proposta_si_scarta_se_la_rifinitura_trova_un_altra_cosa():
    grande = numpy.zeros((100, 200), dtype=bool)
    grande[20:80, 50:150] = True
    piccola = numpy.zeros((100, 200), dtype=bool)
    piccola[20:30, 50:60] = True
    a = maschere.comprimi(grande, (0, 0), 200, 100)
    b = maschere.comprimi(piccola, (0, 0), 200, 100)
    assert proposte_sagome.d_accordo(a, a)
    assert not proposte_sagome.d_accordo(a, b)
