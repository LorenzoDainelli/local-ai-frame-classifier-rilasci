from __future__ import annotations

import math

import pytest
from PIL import Image

from officina.corpi import figli_oggetti as figli
from officina.descrittori import Dinov3, vettori
from officina.modello import oggetti

pytest.importorskip("numpy")

ROSSI = [(250, 10, 10), (240, 30, 20), (230, 20, 40), (255, 40, 30)]
BLU = [(10, 10, 250), (30, 20, 240), (20, 40, 230), (40, 30, 255)]


def _vettore(colore) -> bytes:
    return vettori.a_byte([float(c) + 1.0 for c in colore])


class Finto:

    scheda = Dinov3.scheda

    def __init__(self) -> None:
        self.descritte = 0
        self.chiuso = False

    def descrivi(self, immagini):
        self.descritte += len(immagini)
        fuori = []
        for immagine in immagini:
            colore = immagine.resize((1, 1)).getpixel((0, 0))
            fuori.append(vettori.normalizza([float(c) + 1.0 for c in colore]))
        return fuori

    def chiudi(self) -> None:
        self.chiuso = True


def _esempi(colori_per_figlio: dict[int, list]) -> list[figli.Esempio]:
    fuori = []
    scatto = 0
    for figlio, colori in colori_per_figlio.items():
        for colore in colori:
            scatto += 1
            fuori.append(figli.Esempio(scatto, figlio, _vettore(colore)))
    return fuori


def test_con_esempi_chiari_propone_il_figlio_giusto_e_si_astiene_nel_dubbio():
    taratura = figli.tara(_esempi({1: ROSSI, 2: BLU}))
    assert isinstance(taratura, figli.Taratura)
    assert all(taratura.giusti) and len(taratura.giusti) == 8
    figlio, sicurezza = figli.proponi(taratura, _vettore((245, 25, 25)))
    assert figlio == 1 and sicurezza == 1.0
    assert figli.proponi(taratura, _vettore((130, 20, 130))) == (None, None)


def test_servono_due_figli_in_tre_scatti_diversi():
    assert isinstance(figli.tara(_esempi({1: ROSSI})), str)
    assert isinstance(figli.tara(_esempi({1: ROSSI, 2: BLU[:2]})), str)
    stesso_scatto = [figli.Esempio(1, 2, _vettore(c)) for c in BLU]
    assert isinstance(figli.tara(_esempi({1: ROSSI}) + stesso_scatto), str)


def test_se_i_figli_si_confondono_non_propone_niente():
    mescolati = [(200 + 10 * (i % 3), 30, 30 + 20 * (i // 3)) for i in range(8)]
    taratura = figli.tara(_esempi({1: mescolati[0::2], 2: mescolati[1::2]}))
    assert isinstance(taratura, str)


def test_il_ritaglio_tiene_un_margine_e_scarta_i_troppo_piccoli():
    immagine = Image.new("RGB", (1000, 500))
    pezzo = figli.ritaglio(immagine, (0.5, 0.5, 0.2, 0.2))
    assert pezzo.size == (240, 120)
    assert figli.ritaglio(immagine, (0.0, 0.0, 0.1, 0.1)).size == (110, 55)
    assert figli.ritaglio(immagine, (0.5, 0.5, 0.01, 0.01)) is None


def _scatto(connessione) -> int:
    connessione.execute("INSERT INTO scatti (genere, origine_data, creato_il) "
                        "VALUES ('foto','assente','2026-01-01T00:00:00')")
    return connessione.execute("SELECT max(id) FROM scatti").fetchone()[0]


def _prepara(archivio):
    colori = {}
    with archivio.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        tredici = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        for figlio, tinte in ((tredici, ROSSI), (sette, BLU)):
            for colore in tinte:
                scatto = _scatto(connessione)
                colori[scatto] = colore
                oggetti.aggiungi_tuo(connessione, scatto, None, figlio, 0,
                                     (0.2, 0.2, 0.5, 0.5), None)
        giudicati = {}
        for nome, colore in (("rosso", (245, 25, 25)), ("dubbio", (130, 20, 130))):
            scatto = _scatto(connessione)
            colori[scatto] = colore
            giudicati[nome] = oggetti.aggiungi_tuo(connessione, scatto, None, telefono, 0,
                                                   (0.2, 0.2, 0.5, 0.5), None)
    def leggi(scatto_id, _file, fotogrammi):
        return {numero: Image.new("RGB", (200, 100), colori[scatto_id])
                for numero in fotogrammi}

    return telefono, tredici, giudicati, leggi, colori


def test_il_riconoscimento_propone_ricorda_le_impronte_e_riparte_se_cambia_qualcosa(archivio):
    _telefono, tredici, giudicati, leggi, colori = _prepara(archivio)
    with archivio.lettura() as connessione:
        assert figli.quanti_mancano(connessione) == 1
    finto = Finto()
    avanzamento = figli.Riconoscimento(archivio, descrittore=finto, leggi=leggi).esegui()
    assert avanzamento.proposti == 1 and finto.descritte == 10 and finto.chiuso
    with archivio.lettura() as connessione:
        rosso = oggetti.trovato(connessione, giudicati["rosso"])
        dubbio = oggetti.trovato(connessione, giudicati["dubbio"])
        assert (rosso["figlio_id"], rosso["figlio_come"]) == (tredici, "proposto")
        assert math.isclose(rosso["figlio_sicurezza"], 1.0)
        assert dubbio["figlio_id"] is None
        assert figli.quanti_mancano(connessione) == 0
    with archivio.scrittura() as connessione:
        scatto = _scatto(connessione)
        colori[scatto] = (235, 15, 25)
        oggetti.aggiungi_tuo(connessione, scatto, None, tredici, 0, (0.2, 0.2, 0.5, 0.5), None)
        assert figli.quanti_mancano(connessione) == 1
    secondo = Finto()
    figli.Riconoscimento(archivio, descrittore=secondo, leggi=leggi).esegui()
    assert secondo.descritte == 1
    with archivio.lettura() as connessione:
        assert figli.quanti_mancano(connessione) == 0


def test_senza_abbastanza_esempi_le_vecchie_proposte_si_tolgono(archivio):
    _telefono, tredici, giudicati, leggi, _ = _prepara(archivio)
    figli.Riconoscimento(archivio, descrittore=Finto(), leggi=leggi).esegui()
    with archivio.scrittura() as connessione:
        connessione.execute("DELETE FROM oggetti_trovati WHERE figlio_id = ? "
                            "AND figlio_come = 'tuo'", (tredici,))
    figli.Riconoscimento(archivio, descrittore=Finto(), leggi=leggi).esegui()
    with archivio.lettura() as connessione:
        assert oggetti.trovato(connessione, giudicati["rosso"])["figlio_id"] is None
        assert connessione.execute("SELECT count(*) FROM oggetti_impronte "
                                   "WHERE trovato_id NOT IN (SELECT id FROM oggetti_trovati)"
                                   ).fetchone()[0] == 0


def test_il_figlio_scelto_da_te_non_si_tocca(archivio):
    telefono, _tredici, giudicati, leggi, _ = _prepara(archivio)
    with archivio.scrittura() as connessione:
        sette = oggetti.aggiungi(connessione, "Altro", None, telefono)
        oggetti.scegli_figlio(connessione, giudicati["rosso"], sette)
    figli.Riconoscimento(archivio, descrittore=Finto(), leggi=leggi).esegui()
    with archivio.lettura() as connessione:
        voce = oggetti.trovato(connessione, giudicati["rosso"])
        assert (voce["figlio_id"], voce["figlio_come"]) == (sette, "tuo")


def test_un_figlio_che_hai_rifiutato_non_torna(archivio):
    _telefono, _tredici, giudicati, leggi, _ = _prepara(archivio)
    figli.Riconoscimento(archivio, descrittore=Finto(), leggi=leggi).esegui()
    with archivio.scrittura() as connessione:
        oggetti.rifiuta_figlio(connessione, giudicati["rosso"])
        assert figli.quanti_mancano(connessione) == 1
    figli.Riconoscimento(archivio, descrittore=Finto(), leggi=leggi).esegui()
    with archivio.lettura() as connessione:
        assert oggetti.trovato(connessione, giudicati["rosso"])["figlio_id"] is None
