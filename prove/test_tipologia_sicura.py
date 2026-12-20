from __future__ import annotations

import random

from officina.apprendimento import proposte
from officina.archivio.database import adesso
from officina.modello import etichette, impronte, nodi


def _vettore(asse, rumore, caso):
    valori = [caso.gauss(0, rumore) for _ in range(8)]
    if asse is not None:
        valori[asse] += 1.0
    norma = sum(v * v for v in valori) ** 0.5
    return [v / norma for v in valori]


def _scatto(c, asse, caso, rumore=0.15):
    scatto = c.execute("INSERT INTO scatti (genere, creato_il) VALUES ('foto', ?)",
                       (adesso(),)).lastrowid
    impronte.scrivi(c, scatto, None, "prova_tipi", "1", "intera", "prova", None,
                    _vettore(asse, rumore, caso))
    return scatto


def _albero(archivio, quanti_grande=110, quanti_piccolo=30, altri=300):
    caso = random.Random(7)
    with archivio.scrittura() as c:
        radice = nodi.crea(c, "Albero prova")
        grande = nodi.crea(c, "Grande", radice)
        piccolo = nodi.crea(c, "Piccolo", radice)
        resto = nodi.crea(c, "Resto", radice)
        for _ in range(quanti_grande):
            etichette.metti(c, _scatto(c, 0, caso), grande, "si", "utente")
        for _ in range(quanti_piccolo):
            etichette.metti(c, _scatto(c, 1, caso), piccolo, "si", "utente")
        for numero in range(altri):
            etichette.metti(c, _scatto(c, 2 + numero % 5, caso), resto, "si", "utente")
        nuovo_grande = _scatto(c, 0, caso)
        nuovo_strano = _scatto(c, None, caso, rumore=1.0)
    return {"grande": grande, "piccolo": piccolo, "resto": resto, "radice": radice,
            "nuovo_grande": nuovo_grande, "nuovo_strano": nuovo_strano}


def test_la_soglia_sicura_vuole_almeno_settantatre_giuste():
    assert proposte.soglia_sicura([0.9] * 72, [True] * 72).soglia is None
    fatta = proposte.soglia_sicura([0.9] * 73, [True] * 73)
    assert fatta.soglia == 0.9 and fatta.giuste == 73 and fatta.dette == 73
    misti = proposte.soglia_sicura([0.95] * 100 + [0.6] * 50 + [0.2] * 300,
                                   [True] * 100 + [False] * 50 + [False] * 300)
    assert misti.soglia == 0.95
    assert proposte.soglia_sicura([], []).soglia is None


def test_i_no_li_ricava_dagli_altri_rami(archivio):
    p = _albero(archivio)
    bottega = proposte.Bottega()
    with archivio.lettura() as c:
        bottega.riaddestra(c)
    gli_esempi = bottega.esempi_di[p["grande"]]
    assert len(gli_esempi.si) == 110
    assert gli_esempi.no_dedotti == 330
    assert p["grande"] in bottega.modelli


def test_propone_solo_i_nodi_che_superano_la_prova(archivio):
    p = _albero(archivio)
    bottega = proposte.Bottega()
    with archivio.lettura() as c:
        bottega.riaddestra(c)
        assert bottega.tarature[p["grande"]].soglia is not None
        assert bottega.tarature[p["piccolo"]].soglia is None
        tempi: dict[str, float] = {}
        dette = {x.nodo_id: x for x in bottega.per_scatto(c, p["nuovo_grande"], quante=9,
                                                          tempi=tempi)}
        assert {"lettura", "oggetti", "luogo", "punteggi"} <= set(tempi)
        assert all(secondi >= 0 for secondi in tempi.values())
        assert dette[p["grande"]].ci_crede
        assert "volte su" not in dette[p["grande"]].perche
        assert not any(x.ci_crede for x in dette.values() if x.nodo_id == p["piccolo"])
        strane = bottega.per_scatto(c, p["nuovo_strano"], quante=9)
        assert not any(x.ci_crede and x.nodo_id == p["piccolo"] for x in strane)
        assert bottega.qualcuno_e_sicuro()


def test_con_pochi_esempi_spiega_perche_non_propone(archivio):
    from officina.web import etichettatura

    _albero(archivio, quanti_grande=30, quanti_piccolo=30, altri=40)
    bottega = proposte.Bottega()
    with archivio.lettura() as c:
        bottega.riaddestra(c)
        assert bottega.modelli and not bottega.qualcuno_e_sicuro()
        assert "superato la prova" in etichettatura._perche_niente_proposte(c, bottega)


def test_in_sottofondo_chi_chiede_non_aspetta(archivio):
    p = _albero(archivio, quanti_grande=20, quanti_piccolo=10, altri=40)
    bottega = proposte.Bottega(sottofondo=archivio.lettura)
    with archivio.lettura() as c:
        bottega.assicura(c)
        prima = bottega.modelli
    with archivio.scrittura() as c:
        etichette.metti(c, p["nuovo_grande"], p["grande"], "si", "utente")
    with archivio.lettura() as c:
        assert bottega.scaduta(c)
        bottega.assicura(c)
        filo = bottega._filo
    assert filo is not None
    filo.join(60)
    with archivio.lettura() as c:
        assert not bottega.scaduta(c)
    assert bottega.modelli is not prima
    assert p["nuovo_grande"] in bottega.esempi_di[p["grande"]].si


def test_propone_solo_i_nodi_che_scegli_tu(archivio):
    p = _albero(archivio)
    with archivio.scrittura() as c:
        sopra = nodi.crea(c, "Sopra")
        sotto = nodi.crea(c, "Sotto", sopra)
        scatti = [r[0] for r in c.execute(
            "SELECT scatto_id FROM etichette WHERE nodo_id = ? ORDER BY scatto_id", (p["grande"],))]
        for scatto in scatti[:20]:
            etichette.metti(c, scatto, sotto, "si", "utente")
        for scatto in scatti[20:20 + proposte.SCELTI_ALMENO - 1]:
            etichette.metti(c, scatto, sopra, "si", "utente")
    bottega = proposte.Bottega()
    with archivio.lettura() as c:
        bottega.riaddestra(c)
    assert p["radice"] not in bottega.modelli
    assert sopra not in bottega.modelli
    assert sotto in bottega.modelli and p["grande"] in bottega.modelli
    with archivio.scrittura() as c:
        etichette.metti(c, scatti[40], sopra, "si", "utente")
    with archivio.lettura() as c:
        bottega.riaddestra(c)
    assert sopra in bottega.modelli
