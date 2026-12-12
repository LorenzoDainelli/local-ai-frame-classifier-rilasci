from __future__ import annotations

import pytest

from officina.apprendimento import esempi as esempi_mod
from officina.apprendimento import oggetti_aiutano, proposte
from officina.modello import nodi, oggetti


def _presenze(scatti_di, collegati=None, nomi=None):
    return oggetti_aiutano.Presenze(
        scatti_di={o: frozenset(s) for o, s in scatti_di.items()},
        nomi=nomi or {o: f"oggetto {o}" for o in scatti_di},
        collegati={n: frozenset(q) for n, q in (collegati or {}).items()})


def test_un_oggetto_che_sta_quasi_sempre_col_nodo_tira_dentro():
    presenze = _presenze({7: range(12)})
    voce = oggetti_aiutano.migliore(presenze, {7}, 1, list(range(10)), list(range(10, 50)))
    assert voce.si == 10 and voce.decisi == 12 and not voce.collegato
    assert voce.spinta > 0
    assert voce.quota == pytest.approx((10 + 4 * 0.2) / 16)


def test_un_oggetto_che_non_sta_mai_col_nodo_tira_fuori():
    presenze = _presenze({7: range(20, 32)})
    voce = oggetti_aiutano.migliore(presenze, {7}, 1, list(range(10)), list(range(10, 50)))
    assert voce.si == 0 and voce.spinta < 0


def test_con_pochi_scatti_decisi_l_oggetto_non_dice_niente():
    presenze = _presenze({7: [0, 1]})
    assert oggetti_aiutano.migliore(presenze, {7}, 1, list(range(10)),
                                    list(range(10, 50))) is None


def test_se_l_hai_collegato_parte_dal_novanta_per_cento():
    presenze = _presenze({7: []}, collegati={1: {7}})
    voce = oggetti_aiutano.migliore(presenze, {7}, 1, list(range(10)), list(range(10, 50)))
    assert voce.collegato and voce.decisi == 0
    assert voce.quota == pytest.approx(0.9)
    assert voce.spinta == oggetti_aiutano.MASSIMA_SPINTA


def test_vince_l_oggetto_che_dice_di_piu_senza_sommare():
    presenze = _presenze({7: range(12), 8: list(range(5)) + list(range(20, 27))})
    voce = oggetti_aiutano.migliore(presenze, {7, 8}, 1, list(range(10)), list(range(10, 50)))
    assert voce.oggetto_id == 7
    sola = oggetti_aiutano.migliore(presenze, {7}, 1, list(range(10)), list(range(10, 50)))
    assert voce.spinta == sola.spinta


def test_la_spinta_non_cambia_cosa_il_programma_mette_da_solo():
    gli_esempi = esempi_mod.Esempi(nodo_id=1, si=list(range(10)), no=list(range(10, 50)))
    proposta = proposte.Proposta(nodo_id=1, nome="nodo", percorso="", punteggio=0.3,
                                 soglia=0.5, esempi=50,
                                 taratura=proposte.Taratura(soglia=0.6), punteggio_base=0.3)
    proposte._aggiungi_l_oggetto(proposta, _presenze({7: range(12)}), {7}, gli_esempi)
    assert proposta.punteggio > 0.6
    assert not proposta.ci_crede
    assert proposta.per_l_oggetto
    frase = proposta.perche_l_oggetto
    assert frase.startswith("Tira dentro") and "12" in frase and "10" in frase


def test_un_oggetto_che_tira_fuori_non_propone():
    gli_esempi = esempi_mod.Esempi(nodo_id=1, si=list(range(10)), no=list(range(10, 50)))
    proposta = proposte.Proposta(nodo_id=1, nome="nodo", percorso="", punteggio=0.55,
                                 soglia=0.5, esempi=50, punteggio_base=0.55)
    proposte._aggiungi_l_oggetto(proposta, _presenze({7: range(20, 32)}), {7}, gli_esempi)
    assert proposta.punteggio < 0.55 and not proposta.per_l_oggetto


def _scatto(connessione) -> int:
    connessione.execute("INSERT INTO scatti (genere, creato_il) VALUES ('foto', '2026')")
    return connessione.execute("SELECT max(id) FROM scatti").fetchone()[0]


def test_un_nodo_collegato_si_propone_anche_senza_modello(connessione):
    nodo = nodi.crea(connessione, "scrollare")
    altro = nodi.crea(connessione, "altro")
    telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
    iphone = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
    oggetti.collega_nodo(connessione, telefono, nodo)
    con, senza, rifiutato = _scatto(connessione), _scatto(connessione), _scatto(connessione)
    oggetti.aggiungi_tuo(connessione, con, None, iphone, 0, (0, 0, 1, 1), None)
    trovato = oggetti.aggiungi_tuo(connessione, rifiutato, None, telefono, 0, (0, 0, 1, 1), None)
    oggetti.decidi(connessione, trovato, "no")
    bottega = proposte.Bottega()

    [proposta] = bottega.per_scatto(connessione, con)
    assert proposta.nodo_id == nodo and proposta.senza_modello and proposta.per_l_oggetto
    assert not proposta.ci_crede
    assert "Telefono" in proposta.perche_l_oggetto
    assert bottega.per_scatto(connessione, senza) == []
    assert bottega.per_scatto(connessione, rifiutato) == []
    assert bottega.per_scatto(connessione, con, escludi={nodo}) == []

    oggetti.collega_nodo(connessione, telefono, altro)
    assert {p.nodo_id for p in bottega.per_scatto(connessione, con)} == {nodo, altro}
    oggetti.scollega_nodo(connessione, telefono, nodo)
    assert [p.nodo_id for p in bottega.per_scatto(connessione, con)] == [altro]
