from __future__ import annotations

import numpy
import pytest
from PIL import Image

from officina.archivio.database import tutti, uno
from officina.corpi import imparate
from officina.corpi import oggetti_imparati as imp
from officina.corpi import prova_oggetti_imparati as prova_imp
from officina.descrittori import griglia
from officina.modello import oggetti, sagome
from officina.ritocco import maschere

LARGA, ALTA = 400, 200
LATO = 40


def _maschera(x0, y0, x1, y1, larga=LARGA, alta=ALTA) -> bytes:
    piena = numpy.zeros((alta, larga), dtype=bool)
    piena[y0:y1, x0:x1] = True
    return maschere.comprimi(piena, (0, 0), larga, alta)


def _dove(fotogramma: int) -> tuple[int, int]:
    return (20 + (fotogramma * 37) % (LARGA - LATO - 40), 20 + (fotogramma * 23) % (ALTA - LATO - 40))


def _immagine(fotogramma: int | None, buia: bool = False) -> Image.Image:
    fondo = 20 if buia else 128
    piena = numpy.full((ALTA, LARGA, 3), fondo, dtype=numpy.uint8)
    if fotogramma is not None:
        x, y = _dove(fotogramma)
        piena[y:y + LATO, x:x + LATO] = 255
    return Image.fromarray(piena)


class Carta:
    nome = "disegnato"
    versione = "x"
    lato = 32


class Descrittore:

    def __init__(self):
        self.aperto = 0
        self.chiuso = 0
        self.ritagli = 0

    def apri(self):
        self.aperto += 1

    def chiudi(self):
        self.chiuso += 1

    def descrivi(self, immagini):
        self.ritagli += len(immagini)
        fuori = []
        for una in immagini:
            valori = numpy.asarray(una.convert("L"), dtype=numpy.float64) / 255.0
            chiari = float((valori > 0.9).mean())
            fuori.append([chiari, 1.0 - chiari, float(valori.mean()), 1.0])
        return fuori


class Cercatore:

    def __init__(self, aiuta: bool = True):
        self.aiuta = aiuta
        self.chieste: list[dict] = []
        self.spento = 0

    def cerca_con_sagome(self, immagine, parole, sicurezza_minima=None, riquadri=None):
        self.chieste.append(dict(riquadri or {}))
        fuori = {}
        for parola in parole:
            if riquadri and parola in riquadri:
                riquadro = riquadri[parola] if self.aiuta else (0.0, 0.0, 0.1, 0.1)
                fuori[parola] = [(riquadro, 0.9, b"")]
            else:
                fuori[parola] = [((0.85, 0.75, 0.1, 0.2), 0.6, b"")]
        return fuori

    def spegni(self):
        self.spento += 1


def _quadro(tipo, fotogramma, gruppo, descrittore, buia=False, id_=0):
    immagine = _immagine(None if tipo == imp.ASSENTE else fotogramma, buia)
    riga = {"id": id_, "scatto_id": 1, "file_id": gruppo if gruppo is not None else 999,
            "fotogramma": fotogramma if gruppo is not None else -1, "istante_ms": None}
    if tipo != imp.ASSENTE:
        x, y = _dove(fotogramma)
        riga["maschera"] = _maschera(x, y, x + LATO, y + LATO)
    impronte = imparate.impronte_delle_caselle(descrittore, Carta, immagine)
    return imp.quadro_da(tipo, riga, immagine, impronte, [])


def test_i_fotogrammi_si_prendono_sparsi_in_tutto_il_video():
    righe = [{"id": i, "fotogramma": i} for i in range(100)]
    scelti = imp.sparsi(righe, 10)
    assert [r["fotogramma"] for r in scelti] == list(range(0, 100, 10))
    assert imp.sparsi(righe[:3], 10) == righe[:3]


def test_il_riquadro_ha_la_misura_imparata_e_resta_dentro_la_foto():
    assert imp.in_cornice(0.5, 0.5, 0.2, 0.4) == (0.4, 0.3, 0.2, 0.4)
    assert imp.in_cornice(0.02, 0.98, 0.2, 0.2) == (0.0, 0.8, 0.2, 0.2)
    assert imp.in_cornice(0.5, 0.5, 1.5, 0.1)[2] == 1.0


def test_la_sovrapposizione_confronta_la_sagoma_vera_e_quella_trovata():
    giusta = imp.griglia_della_sagoma(_maschera(100, 50, 200, 150))
    stessa = imp.griglia_del_trovato((0.25, 0.25, 0.25, 0.5), b"")
    assert imp.sovrapposizione(giusta, stessa) == pytest.approx(1.0, abs=0.02)
    meta = imp.griglia_del_trovato((0.25, 0.25, 0.125, 0.5), b"")
    assert imp.sovrapposizione(giusta, meta) == pytest.approx(0.5, abs=0.03)
    lontana = imp.griglia_del_trovato((0.8, 0.8, 0.1, 0.1), b"")
    assert imp.sovrapposizione(giusta, lontana) == 0.0


def test_una_sagoma_non_buona_insegna_il_no_solo_lontano_dall_oggetto_vero():
    caselle = griglia.caselle(LARGA, ALTA, imparate.CASELLE)
    sbagliata = _maschera(0, 0, LARGA, ALTA)
    tutte = imp.risposte_non_buona(sbagliata, caselle, None)
    assert tutte.count(0) == len(caselle)
    vicino = (0.0, 0.0, 0.25, 0.5)
    lontane = imp.risposte_non_buona(sbagliata, caselle, vicino)
    assert lontane.count(None) > 0 and lontane.count(0) > 0
    for casella, risposta in zip(caselle, lontane, strict=True):
        if casella.riquadro[0] > 0.6:
            assert risposta == 0


def test_batte_solo_se_meglio_sul_totale_e_sui_difficili_senza_inventare_di_piu():
    def gruppo(iou_p, iou_i, meglio, peggio, inv_p=0, inv_i=0):
        return {"parola": {"con": 5, "iou": iou_p, "inventati": inv_p},
                "imparato": {"con": 5, "iou": iou_i, "inventati": inv_i},
                "meglio": meglio, "peggio": peggio}

    assert imp.batte(gruppo(0.3, 0.5, 4, 1))
    assert not imp.batte(gruppo(0.3, 0.5, 2, 3))
    assert not imp.batte(gruppo(0.3, 0.5, 4, 1, inv_p=0, inv_i=1))
    assert not imp.batte(gruppo(0.5, 0.5, 4, 1))
    conti = {"totale": gruppo(0.3, 0.5, 4, 1), "difficili": gruppo(0.3, 0.2, 1, 3)}
    assert imp.decidi(conti) == (False, "non_batte_sui_difficili")
    conti["difficili"] = gruppo(0.3, 0.6, 3, 0)
    assert imp.decidi(conti) == (True, "batte")
    conti["difficili"] = {**gruppo(0, 0, 0, 0), "parola": {"con": 0, "iou": None, "inventati": 0}}
    assert imp.decidi(conti) == (False, "nessun_difficile")


def test_alla_cieca_impara_dagli_altri_video_e_trova_dove_sta_l_oggetto():
    descrittore = Descrittore()
    quadri = []
    for gruppo in (11, 12, 13):
        for fotogramma in range(6):
            quadri.append(_quadro(imp.BUONA, fotogramma + gruppo, gruppo, descrittore,
                                  buia=fotogramma % 2 == 0, id_=len(quadri) + 1))
        quadri.append(_quadro(imp.ASSENTE, 0, gruppo, descrittore, id_=len(quadri) + 1))
    quadri = [q for q in quadri if q is not None]
    assert sum(1 for q in quadri if q.tipo == imp.BUONA) >= 15
    proposte, conti = imp.proposte_alla_cieca(quadri)
    assert conti["video"] == 3 and sorted(conti["provati"]) == [11, 12, 13]
    buone = [i for i, q in enumerate(quadri) if q.tipo == imp.BUONA]
    assert len([i for i in buone if i in proposte]) >= len(buone) // 2
    for posto, riquadro in proposte.items():
        quadro = quadri[posto]
        assert quadro.tipo == imp.BUONA
        vero = imparate.riquadro_di(quadro.riga["maschera"])
        casella = quadro.caselle[0].riquadro
        assert abs((vero[0] + vero[2] / 2) - (riquadro[0] + riquadro[2] / 2)) <= casella[2] / 2
        assert abs((vero[1] + vero[3] / 2) - (riquadro[1] + riquadro[3] / 2)) <= casella[3] / 2
        assert riquadro[2] == pytest.approx(LATO / LARGA, abs=0.01)


def test_con_un_solo_video_la_misura_non_si_fa():
    descrittore = Descrittore()
    quadri = [q for q in (_quadro(imp.BUONA, f, 11, descrittore, id_=f + 1) for f in range(10))
              if q is not None]
    proposte, conti = imp.proposte_alla_cieca(quadri)
    assert conti["video"] == 1 and conti["provati"] == [] and proposte == {}


def _video(archivio, quanti: int = 3):
    with archivio.lettura() as connessione:
        righe = [dict(r) for r in tutti(
            connessione, "SELECT min(id) AS id, scatto_id FROM file_media GROUP BY scatto_id "
            "ORDER BY scatto_id LIMIT ?", quanti)]
    assert len(righe) == quanti
    return righe


def _con_sagome(archivio, video, buone_per_video=6, assenti=True, parola="phone"):
    with archivio.scrittura() as connessione:
        oggetto = oggetti.aggiungi(connessione, "Telefono", parola)
        for posto, file in enumerate(video):
            for fotogramma in range(buone_per_video):
                numero = posto * 100 + fotogramma
                x, y = _dove(numero)
                sagome.salva(connessione, scatto_id=file["scatto_id"], file_id=file["id"],
                             nodo_id=-oggetto, maschera=_maschera(x, y, x + LATO, y + LATO),
                             come=sagome.MANO, fotogramma=numero)
            if assenti:
                sagome.segna_assente(connessione, scatto_id=file["scatto_id"],
                                     file_id=file["id"], nodo_id=-oggetto,
                                     fotogramma=posto * 100 + 90)
    return oggetto


def _leggi(riga):
    numero = int(riga["fotogramma"])
    if numero % 100 >= 90:
        return _immagine(None)
    return _immagine(numero, buia=numero % 2 == 0)


def test_gli_esempi_sono_le_tue_sagome_buone_e_i_non_c_e(archivio_pieno):
    video = _video(archivio_pieno)
    oggetto = _con_sagome(archivio_pieno, video)
    with archivio_pieno.scrittura() as connessione:
        figlio = oggetti.aggiungi(connessione, "iPhone", None, oggetto)
        sagome.salva(connessione, scatto_id=video[0]["scatto_id"], file_id=video[0]["id"],
                     nodo_id=-figlio, maschera=_maschera(0, 0, 50, 50), come=sagome.MANO,
                     fotogramma=50)
        sagome.segna_assente(connessione, scatto_id=video[0]["scatto_id"],
                             file_id=video[0]["id"], nodo_id=-figlio, fotogramma=60)
        esempi = imp.esempi_di(connessione, oggetto)
    assert len(esempi[imp.BUONA]) == 3 * 6 + 1
    assert len(esempi[imp.ASSENTE]) == 3
    assert imp.video_con_sagome(esempi) == {v["id"] for v in video}
    assert imp.si_puo_misurare(esempi)
    with archivio_pieno.scrittura() as connessione:
        prima = imp.firma_di(esempi, "disegnato", "x")
        sagome.segna_buona(connessione, esempi[imp.BUONA][0]["id"], False)
        dopo = imp.esempi_di(connessione, oggetto)
    assert len(dopo[imp.BUONA]) == len(esempi[imp.BUONA]) - 1
    assert len(dopo[imp.NON_BUONA]) == 1
    assert imp.firma_di(dopo, "disegnato", "x") != prima


def test_con_le_sagome_di_un_solo_video_non_si_puo_misurare(archivio_pieno):
    video = _video(archivio_pieno, 1)
    oggetto = _con_sagome(archivio_pieno, video, buone_per_video=12)
    with archivio_pieno.lettura() as connessione:
        esempi = imp.esempi_di(connessione, oggetto)
        assert not imp.si_puo_misurare(esempi)
        stato = prova_imp.stato_degli_oggetti(connessione)
    assert stato[0]["video"] == 1 and not stato[0]["si_puo"]


def _misura(archivio, oggetto, cercatore):
    return prova_imp.Misuratore(archivio, cercatore, Descrittore(), Carta,
                                leggi=_leggi).misura_oggetto(oggetto)


def test_la_misura_accende_l_oggetto_solo_se_batte_la_parola(archivio_pieno):
    video = _video(archivio_pieno)
    oggetto = _con_sagome(archivio_pieno, video)
    esito = _misura(archivio_pieno, oggetto, Cercatore(aiuta=True))
    assert esito["motivo"] == "batte" and esito["acceso"]
    conti = esito["conti"]
    assert conti["totale"]["imparato"]["iou"] > conti["totale"]["parola"]["iou"]
    assert conti["difficili"]["parola"]["con"] > 0
    with archivio_pieno.scrittura() as connessione:
        accesi = imp.accesi(connessione, "disegnato", "x")
    assert set(accesi) == {oggetto}
    assert accesi[oggetto].larga == pytest.approx(LATO / LARGA, abs=0.01)

    peggio = _misura(archivio_pieno, oggetto, Cercatore(aiuta=False))
    assert not peggio["acceso"] and peggio["motivo"].startswith("non_batte")
    with archivio_pieno.scrittura() as connessione:
        assert imp.accesi(connessione, "disegnato", "x") == {}


def test_se_cambiano_le_sagome_si_spegne_e_si_rimisura(archivio_pieno):
    video = _video(archivio_pieno)
    oggetto = _con_sagome(archivio_pieno, video)
    assert _misura(archivio_pieno, oggetto, Cercatore())["acceso"]
    with archivio_pieno.scrittura() as connessione:
        x, y = _dove(7)
        sagome.salva(connessione, scatto_id=video[1]["scatto_id"], file_id=video[1]["id"],
                     nodo_id=-oggetto, maschera=_maschera(x, y, x + LATO, y + LATO),
                     come=sagome.MANO, fotogramma=107)
        assert imp.da_rimisurare(connessione, "disegnato", "x") == [oggetto]
        assert imp.accesi(connessione, "disegnato", "x") == {}
        assert uno(connessione, "SELECT acceso FROM oggetti_imparati WHERE oggetto_id = ?",
                   oggetto)["acceso"] == 0
        assert imp.da_rimisurare(connessione, "altro", "x") == [oggetto]


def _pronti(archivio, video):
    with archivio.scrittura() as connessione:
        for file in video:
            connessione.execute(
                "INSERT OR IGNORE INTO impronte (scatto_id, descrittore, versione, inquadratura, "
                "metodo, dimensione, valori, calcolata_il) "
                "VALUES (?, 'disegnato', '2', 'intera', 'intera', 2, X'0000', "
                "'2026-01-01T00:00:00Z')", (file["scatto_id"],))


def _passata(archivio, cercatore, descrittore, monkeypatch):
    from officina.corpi import oggetti as lavoro

    monkeypatch.setattr(lavoro, "quadri_di",
                        lambda archivio, scatto_id: (None, iter([(0, _immagine(3))])))
    return lavoro.Passata(archivio, cercatore=cercatore, descrittore=descrittore, carta=Carta)


def test_la_passata_da_a_sam_il_riquadro_solo_se_l_oggetto_e_acceso(archivio_pieno,
                                                                     monkeypatch):
    video = _video(archivio_pieno)
    oggetto = _con_sagome(archivio_pieno, video)
    _pronti(archivio_pieno, video)
    spento = Cercatore()
    _passata(archivio_pieno, spento, Descrittore(), monkeypatch).esegui()
    assert spento.chieste and all(c == {} for c in spento.chieste)

    assert _misura(archivio_pieno, oggetto, Cercatore())["acceso"]
    with archivio_pieno.scrittura() as connessione:
        connessione.execute("DELETE FROM oggetti_guardati")
    acceso = Cercatore()
    descrittore = Descrittore()
    fatto = _passata(archivio_pieno, acceso, descrittore, monkeypatch).esegui()
    assert fatto.fatti > 0 and descrittore.aperto == 1
    assert acceso.chieste and all(set(c) == {"phone"} for c in acceso.chieste)
    x, y = _dove(3)
    vero = (x / LARGA, y / ALTA, LATO / LARGA, LATO / ALTA)
    for chiesta in acceso.chieste:
        assert imp.sovrapposizione(imp.griglia_del_trovato(vero, b""),
                                   imp.griglia_del_trovato(chiesta["phone"], b"")) > 0.3


def test_la_passata_rimisura_da_sola_se_le_sagome_sono_cambiate(archivio_pieno, monkeypatch):
    video = _video(archivio_pieno)
    oggetto = _con_sagome(archivio_pieno, video)
    _pronti(archivio_pieno, video)
    assert _misura(archivio_pieno, oggetto, Cercatore())["acceso"]
    with archivio_pieno.scrittura() as connessione:
        x, y = _dove(8)
        sagome.salva(connessione, scatto_id=video[2]["scatto_id"], file_id=video[2]["id"],
                     nodo_id=-oggetto, maschera=_maschera(x, y, x + LATO, y + LATO),
                     come=sagome.MANO, fotogramma=208)
    monkeypatch.setattr(prova_imp, "_leggi_dall_archivio", lambda archivio, riga: _leggi(riga))
    cercatore = Cercatore()
    _passata(archivio_pieno, cercatore, Descrittore(), monkeypatch).esegui()
    with archivio_pieno.lettura() as connessione:
        assert imp.da_rimisurare(connessione, "disegnato", "x") == []
        riga = uno(connessione, "SELECT acceso FROM oggetti_imparati WHERE oggetto_id = ?",
                   oggetto)
    assert riga["acceso"] == 1


def test_i_dettagli_hanno_solo_numeri_e_mai_nomi(archivio_pieno):
    video = _video(archivio_pieno)
    oggetto = _con_sagome(archivio_pieno, video)
    _misura(archivio_pieno, oggetto, Cercatore())
    prova = prova_imp.ProvaOggettiImparati(archivio_pieno)
    testo = prova.dettagli()
    assert "oggetto 1:" in testo and "totale imparato" in testo
    assert "Telefono" not in testo and "phone" not in testo


def test_togliere_l_oggetto_toglie_quello_che_ha_imparato(archivio_pieno):
    video = _video(archivio_pieno)
    oggetto = _con_sagome(archivio_pieno, video)
    _misura(archivio_pieno, oggetto, Cercatore())
    with archivio_pieno.scrittura() as connessione:
        oggetti.togli(connessione, oggetto)
        assert uno(connessione, "SELECT count(*) AS q FROM oggetti_imparati")["q"] == 0


def test_la_pagina_parcheggiata_dice_che_servono_due_video(archivio_pieno):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    video = _video(archivio_pieno, 1)
    _con_sagome(archivio_pieno, video, buone_per_video=10)
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    assert "/prova-oggetti-imparati" not in cliente.get("/banco-prove").text
    pagina = cliente.get("/prova-oggetti-imparati").text
    assert "Prova oggetti imparati" in pagina and "almeno 2 video diversi" in pagina
    assert "coperto non si riconosce da solo" in pagina
    stato = cliente.get("/api/prova-oggetti-imparati").json()
    assert stato["oggetti"][0]["video"] == 1 and not stato["oggetti"][0]["si_puo"]
    rifiuto = cliente.post("/api/prova-oggetti-imparati/avvia")
    assert rifiuto.status_code == 409 and "almeno 2 video diversi" in rifiuto.json()["messaggio"]
    testo = cliente.get("/api/prova-oggetti-imparati/dettagli").json()["testo"]
    assert "oggetto 1:" in testo and "Telefono" not in testo


@pytest.mark.parametrize("pesi", [b"", b"\x00" * 13, b"\x00" * 7 * 8 + b"\xff" * 8,
                                  numpy.asarray([0.1, 0.2, numpy.nan, 0.0, 0.3]).tobytes()])
def test_un_modello_salvato_rovinato_si_spegne_e_la_passata_usa_la_parola(
        archivio_pieno, monkeypatch, pesi):
    video = _video(archivio_pieno)
    oggetto = _con_sagome(archivio_pieno, video)
    _pronti(archivio_pieno, video)
    assert _misura(archivio_pieno, oggetto, Cercatore())["acceso"]
    with archivio_pieno.scrittura() as connessione:
        connessione.execute("UPDATE oggetti_imparati SET pesi = ?", (pesi,))
        connessione.execute("DELETE FROM oggetti_guardati")
    cercatore = Cercatore()
    fatto = _passata(archivio_pieno, cercatore, Descrittore(), monkeypatch).esegui()
    assert fatto.fatti > 0
    assert cercatore.chieste and all(c == {} for c in cercatore.chieste)
    with archivio_pieno.lettura() as connessione:
        assert uno(connessione, "SELECT acceso FROM oggetti_imparati")["acceso"] == 0


def test_pesi_di_misura_diversa_dal_descrittore_non_si_usano():
    buoni = numpy.asarray([0.1, 0.2, 0.3, 0.4, 0.0]).tobytes()
    assert imp.leggi_i_pesi(buoni, 4) is not None
    assert imp.leggi_i_pesi(buoni, 8) is None
    assert imp.leggi_i_pesi(buoni) is not None
    assert not imp.misure_giuste(0.5, 0.0, 0.2) and not imp.misure_giuste("x", 1, 1)
    assert imp.misure_giuste(0.5, 0.2, 1.0)


def test_lo_stato_dice_a_che_oggetto_e_con_quanti_passi_mentre_lavora(archivio_pieno,
                                                                      monkeypatch):
    from officina.web import lavori

    video = _video(archivio_pieno)
    primo = _con_sagome(archivio_pieno, video, parola="phone")
    with archivio_pieno.scrittura() as connessione:
        oggetti.cambia(connessione, primo, "Tazza", "mug")
    _con_sagome(archivio_pieno, video, parola="phone")
    prova = prova_imp.ProvaOggettiImparati(archivio_pieno, cercatore=Cercatore(),
                                           descrittore=Descrittore(), carta=Carta,
                                           turno=lavori.TurnoDellaScheda(), leggi=_leggi)
    viste = []

    def guarda(self, oggetto):
        viste.append(prova.lavoro.come_va())

    monkeypatch.setattr(prova_imp.Misuratore, "misura_oggetto", guarda)
    prova._corri()
    assert [(v["prova_n"], v["prova_di"]) for v in viste] == [(1, 2), (2, 2)]
    assert [v["passi_fatti"] for v in viste] == [0, 1]
    assert all(v["passi_totali"] == 2 and 1 <= v["tutto"] <= 99 for v in viste)
    assert viste[0]["tutto"] < viste[1]["tutto"]
