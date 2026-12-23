from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from officina.descrittori import vettori
from officina.errori import OperazioneNonPermessa
from officina.modello import persone
from officina.volti import gruppi
from prove import impronte_vuote
from prove.test_volti import metti_scatti, metti_volto

senza_impronte_vere = impronte_vuote.senza_impronte_vere


def _verso(connessione, volto_id: int, *valori: float) -> None:
    connessione.execute("UPDATE volti SET impronta = ? WHERE id = ?", (
        vettori.a_byte(vettori.normalizza([*valori, *[0.0] * (8 - len(valori))])), volto_id))


def _di_chi(connessione, volto_id: int):
    return connessione.execute("SELECT persona_id FROM volti WHERE id = ?",
                               (volto_id,)).fetchone()[0]


def _gruppi(connessione, quanti: int) -> list[int]:
    fatti = []
    for scatto in metti_scatti(connessione, quanti)[-quanti:]:
        chi = persone.crea(connessione)
        _verso(connessione, metti_volto(connessione, scatto, 0.9, persona_id=chi), 1.0)
        fatti.append(chi)
    connessione.commit()
    return fatti


def test_piu_gruppi_ignorati_insieme_diventano_una_persona_sola(archivio):
    connessione = archivio.connessione
    scelti = _gruppi(connessione, 3)
    persone.ignora_insieme(connessione, set(scelti))
    ignorati = persone.elenco(connessione, "ignora")
    assert [voce["volti"] for voce in ignorati] == [3]
    assert persone.elenco(connessione) == []


def test_un_gruppo_nuovo_si_aggiunge_a_chi_e_gia_ignorato(archivio):
    connessione = archivio.connessione
    prima, dopo = _gruppi(connessione, 2)
    persone.ignora(connessione, prima)
    assert persone.ignora_insieme(connessione, {prima, dopo}) == prima
    assert [voce["volti"] for voce in persone.elenco(connessione, "ignora")] == [2]


def test_chi_ha_un_nome_non_si_ignora_e_non_cambia_niente(archivio):
    connessione = archivio.connessione
    uno, due = _gruppi(connessione, 2)
    persone.chiama(connessione, uno, "Persona A")
    with pytest.raises(OperazioneNonPermessa):
        persone.ignora_insieme(connessione, {uno, due})
    with pytest.raises(OperazioneNonPermessa):
        persone.ignora_insieme(connessione, {due, 99999})
    assert {voce["id"] for voce in persone.elenco(connessione)} == {uno, due}


def test_la_faccia_nuova_di_un_ignorato_va_da_sola_fra_gli_ignorati(archivio):
    connessione = archivio.connessione
    scatti = metti_scatti(connessione, 5)
    chi = persone.crea(connessione)
    _verso(connessione, metti_volto(connessione, scatti[0], 0.9, persona_id=chi), 1.0)
    persone.ignora(connessione, chi)
    uguali = [metti_volto(connessione, s, 0.9) for s in scatti[1:3]]
    diversi = [metti_volto(connessione, s, 0.9) for s in scatti[3:5]]
    for volto in uguali:
        _verso(connessione, volto, 0.9, 0.3)
    for volto in diversi:
        _verso(connessione, volto, 0.65, 0.76)
    fatto = gruppi.raggruppa(connessione)
    assert (fatto.di_ignorati, fatto.gruppi_nuovi) == (2, 1)
    assert {_di_chi(connessione, v) for v in uguali} == {chi}
    assert chi not in {_di_chi(connessione, v) for v in diversi}


def test_nel_dubbio_con_una_persona_con_nome_la_faccia_resta_visibile(archivio):
    connessione = archivio.connessione
    scatti = metti_scatti(connessione, 4)
    ignorato, nota = persone.crea(connessione), persone.crea(connessione, "Persona A")
    _verso(connessione, metti_volto(connessione, scatti[0], 0.9, persona_id=ignorato), 1.0)
    suo = metti_volto(connessione, scatti[1], 0.9, persona_id=nota)
    _verso(connessione, suo, 0.8, 0.6)
    connessione.execute("UPDATE volti SET deciso_da = 'utente' WHERE id = ?", (suo,))
    persone.ignora(connessione, ignorato)
    a_meta = metti_volto(connessione, scatti[2], 0.9)
    _verso(connessione, a_meta, 0.95, 0.312)
    della_nota = metti_volto(connessione, scatti[3], 0.9)
    _verso(connessione, della_nota, 0.75, 0.66)
    fatto = gruppi.raggruppa(connessione)
    assert fatto.di_ignorati == 0
    assert _di_chi(connessione, a_meta) != ignorato
    assert _di_chi(connessione, della_nota) == nota


def test_i_forse_di_chi_e_ignorato_non_si_contano(archivio):
    connessione = archivio.connessione
    uno, due = _gruppi(connessione, 2)
    persone.segna_forse(connessione, uno, due, 0.5)
    assert persone.quanti_da_guardare(connessione)["forse"] == 1
    persone.ignora(connessione, uno)
    assert persone.quanti_da_guardare(connessione)["forse"] == 0


def test_la_strada_ignora_insieme_e_la_pagina_resta_anche_senza_persone(archivio):
    from officina.web import server

    cliente = TestClient(server.app, client=("127.0.0.1", 51000))
    scelti = _gruppi(archivio.connessione, 3)
    risposta = cliente.post("/persone/ignora", data={"gruppi": [str(n) for n in scelti]},
                            follow_redirects=False)
    assert risposta.status_code == 303
    pagina = cliente.get("/persone").text
    assert "Non ho ancora cercato i volti" not in pagina
    assert pagina.count("data-riprendi=") == 1
