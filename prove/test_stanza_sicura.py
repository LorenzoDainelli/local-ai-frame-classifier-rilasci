from __future__ import annotations

import random
from types import SimpleNamespace

from officina.archivio.database import adesso
from officina.modello import impronte, posti, stanza_sicura

BOTTEGA = SimpleNamespace(descrittore="prova_stanze", versione="1")


def _casa(c):
    paese = posti.crea(c, "Paese finto")
    casa = posti.crea(c, "Casa finta", paese)
    return {"paese": paese, "casa": casa,
            "cucina": posti.crea(c, "Cucina", casa),
            "bagno": posti.crea(c, "Bagno", casa)}


def _scatto(c, lat=43.0, lon=11.0, giorno=None, istante=None):
    return c.execute(
        "INSERT INTO scatti (genere, creato_il, latitudine, longitudine, giorno, istante_utc) "
        "VALUES ('foto', ?, ?, ?, ?, ?)", (adesso(), lat, lon, giorno, istante)).lastrowid


def _vettore(asse, rumore, caso):
    valori = [caso.gauss(0, rumore) for _ in range(8)]
    valori[asse] += 1.0
    norma = sum(v * v for v in valori) ** 0.5
    return [v / norma for v in valori]


def _impronta(c, scatto, asse, rumore=0.05, caso=None):
    impronte.scrivi(c, scatto, None, BOTTEGA.descrittore, BOTTEGA.versione, "intera",
                    "prova", None, _vettore(asse, rumore, caso or random.Random(scatto)))


def _riempi(c, p, quanti, caso, sbagliate=0.0):
    for numero in range(quanti):
        for asse, stanza in ((0, "cucina"), (1, "bagno")):
            scatto = _scatto(c, 43.0 + caso.uniform(-0.0003, 0.0003),
                             11.0 + caso.uniform(-0.0003, 0.0003))
            vero = asse if caso.random() >= sbagliate else 1 - asse
            _impronta(c, scatto, vero, caso=caso)
            posti.metti(c, scatto, p[stanza])


def test_il_limite_di_uno_su_venti():
    assert stanza_sicura.giuste_almeno(73, 73) >= stanza_sicura.GIUSTE_ALMENO
    assert stanza_sicura.giuste_almeno(72, 72) < stanza_sicura.GIUSTE_ALMENO
    assert stanza_sicura.giuste_almeno(0, 0) == 0.0


def test_se_i_segnali_non_vanno_d_accordo_niente_stanza():
    soglie = {"gps": 0.9, "vicini": -10, "aspetto": 5}
    tutti_e_tre = ("gps", "vicini", "aspetto")
    assert stanza_sicura.decidi({"gps": None, "vicini": (1, -2), "aspetto": (2, 6)},
                         soglie, tutti_e_tre) == (None, [])
    assert stanza_sicura.decidi({"gps": None, "vicini": (1, -2), "aspetto": (1, 6)},
                         soglie, tutti_e_tre) == (1, ["vicini", "aspetto"])
    assert stanza_sicura.decidi({"gps": None, "vicini": (1, -2), "aspetto": (2, 3)},
                         soglie, tutti_e_tre) == (1, ["vicini"])
    assert stanza_sicura.decidi({"gps": None, "vicini": (1, -2), "aspetto": None},
                         soglie, ("aspetto",)) == (None, [])


def test_con_poche_etichette_propone_la_casa(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        _riempi(c, p, 5, random.Random(1))
        nuovo = _scatto(c)
        _impronta(c, nuovo, 0)
        proposta = posti.proposta(c, nuovo, BOTTEGA)
        assert proposta["posto_id"] == p["casa"]
        assert "non è sicura" in proposta["perche"]


def test_l_aspetto_sicuro_sceglie_la_stanza(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        _riempi(c, p, 90, random.Random(2))
        cucina = _scatto(c)
        _impronta(c, cucina, 0)
        bagno = _scatto(c)
        _impronta(c, bagno, 1)
        detta = posti.proposta(c, cucina, BOTTEGA)
        assert detta["posto_id"] == p["cucina"]
        assert "aspetto" in detta["perche"]
        assert posti.proposta(c, bagno, BOTTEGA)["posto_id"] == p["bagno"]
        assert posti.proposta(c, cucina)["posto_id"] == p["casa"]
        _, taratura = stanza_sicura.preparate(c, BOTTEGA.descrittore, BOTTEGA.versione)
        assert taratura.accesi == ("aspetto",)
        assert taratura.sbagli_ora <= taratura.sbagli_prima
        assert taratura.giuste > taratura.giuste_prima


def test_lo_scatto_di_pochi_minuti_prima_sceglie_la_stanza(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        for giorno in range(1, 21):
            stanza = "cucina" if giorno % 2 else "bagno"
            for minuto in range(0, 50, 10):
                scatto = _scatto(c, giorno=f"2022-03-{giorno:02d}",
                                 istante=f"2022-03-{giorno:02d}T10:{minuto:02d}:00Z")
                posti.metti(c, scatto, p[stanza])
        nuovo = _scatto(c, giorno="2022-03-03", istante="2022-03-03T10:55:00Z")
        detta = posti.proposta(c, nuovo)
        assert detta["posto_id"] == p["cucina"]
        assert "poco prima o dopo" in detta["perche"]
        senza_ora = _scatto(c)
        assert posti.proposta(c, senza_ora)["posto_id"] == p["casa"]


def test_con_etichette_confuse_non_e_mai_peggio_di_prima(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        _riempi(c, p, 80, random.Random(3), sbagliate=0.3)
        _, taratura = stanza_sicura.preparate(c, BOTTEGA.descrittore, BOTTEGA.versione)
        assert taratura.prove == 160
        assert taratura.sbagli_ora <= taratura.sbagli_prima
        if taratura.stanze:
            assert stanza_sicura.giuste_almeno(taratura.giuste, taratura.stanze) >= 0.95
        nuovo = _scatto(c)
        _impronta(c, nuovo, 0)
        assert posti.proposta(c, nuovo, BOTTEGA)["posto_id"] == p["casa"]


def test_senza_un_luogo_che_le_contiene_resta_come_prima(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        sola = posti.crea(c, "Casa sola")
        altra = posti.crea(c, "Altra casa sola")
        for _ in range(3):
            posti.metti(c, _scatto(c), sola)
        posti.metti(c, _scatto(c), altra)
        assert posti.proposta(c, _scatto(c))["posto_id"] == sola


def test_una_nuova_etichetta_rifà_i_conti(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        _riempi(c, p, 3, random.Random(4))
        prima = stanza_sicura.preparate(c)
        assert stanza_sicura.preparate(c) is not None
        assert stanza_sicura.preparate(c)[0] is prima[0]
        posti.metti(c, _scatto(c), p["bagno"])
        assert stanza_sicura.preparate(c)[0] is not prima[0]
