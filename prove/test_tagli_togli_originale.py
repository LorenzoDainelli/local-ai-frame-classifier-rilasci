from __future__ import annotations

import json

import pytest

from officina.archivio.database import adesso
from officina.importazione import annulla
from officina.modello import inizi, tolti

ORIGINALE, NELLA_STESSA, ALTROVE, UNIONE, ALTRO = 1, 2, 3, 4, 5


def _scatto(connessione, numero: int, cartella: int) -> None:
    connessione.execute("INSERT INTO scatti (id, genere, creato_il) VALUES (?, 'video', ?)",
                        (numero, adesso()))
    connessione.execute(
        "INSERT INTO file_media (id, impronta, dimensione, genere, scatto_id, ruolo, aggiunto_il) "
        "VALUES (?, ?, 1, 'video', ?, 'principale', ?)", (numero, f"i{numero}", numero, adesso()))
    connessione.execute(
        "INSERT INTO percorsi (file_id, cartella_id, percorso, nome, visto_il) "
        "VALUES (?, ?, ?, ?, ?)",
        (numero, cartella, f"{cartella}/v{numero}.mov", f"v{numero}.mov", adesso()))


def _taglio(connessione, numero: int, da: int, fonti: list[int] | None = None) -> None:
    connessione.execute(
        "INSERT INTO tagli (scatto_id, file_id, da_scatto_id, da_file_id, da_impronta, pezzi, "
        "fatto_il, fonti) VALUES (?, ?, ?, ?, ?, '[[0, 1]]', ?, ?)",
        (numero, numero, da, da, f"i{da}", adesso(),
         json.dumps([{"scatto": s} for s in fonti]) if fonti else None))


@pytest.fixture
def con_i_tagli(archivio):
    connessione = archivio.connessione
    for numero, percorso in ((1, "A"), (2, "B")):
        connessione.execute("INSERT INTO cartelle_sorgente (id, percorso, aggiunta_il) "
                            "VALUES (?, ?, ?)", (numero, percorso, adesso()))
    _scatto(connessione, ORIGINALE, 1)
    _scatto(connessione, NELLA_STESSA, 1)
    _scatto(connessione, ALTROVE, 2)
    _scatto(connessione, ALTRO, 2)
    _scatto(connessione, UNIONE, 2)
    _taglio(connessione, NELLA_STESSA, ORIGINALE)
    _taglio(connessione, ALTROVE, ORIGINALE)
    _taglio(connessione, UNIONE, ALTRO, [ALTRO, ORIGINALE])
    connessione.commit()
    return connessione


def _ci_sono(connessione) -> set[int]:
    return {r[0] for r in connessione.execute("SELECT id FROM scatti")}


def test_il_conto_dice_quanti_tagli_restano_fuori_dalla_cartella(con_i_tagli):
    conti = annulla.conti(con_i_tagli)
    assert (conti[1].tagli, conti[1].tagli_bloccati) == (2, 0)
    assert conti[2].tagli == 0
    assert annulla.conta(con_i_tagli, 1).tagli == 2
    assert annulla.tagli_che_restano(con_i_tagli) == {1: [ALTROVE, UNIONE]}


def test_annullare_e_tenere_i_tagli_li_lascia_e_ricorda_da_dove_venivano(con_i_tagli):
    annulla.annulla(con_i_tagli, 1)
    assert _ci_sono(con_i_tagli) == {ALTROVE, ALTRO, UNIONE}
    riga = con_i_tagli.execute("SELECT da_scatto_id, da_impronta FROM tagli WHERE scatto_id = ?",
                               (ALTROVE,)).fetchone()
    assert (riga[0], riga[1]) == (None, "i1")


def test_annullare_con_i_tagli_toglie_anche_quelli_altrove(con_i_tagli):
    annulla.annulla(con_i_tagli, 1, anche_i_tagli=True)
    assert _ci_sono(con_i_tagli) == {ALTRO}
    assert tolti.e_tolto(con_i_tagli, "i3") and tolti.e_tolto(con_i_tagli, "i4")


def test_un_taglio_con_un_lavoro_resta_e_si_dice_prima(con_i_tagli):
    con_i_tagli.execute("INSERT INTO ritocchi_lavori (scatto_id, messo_il) VALUES (?, ?)",
                        (ALTROVE, adesso()))
    assert annulla.conti(con_i_tagli)[1].tagli_bloccati == 1
    annulla.annulla(con_i_tagli, 1, anche_i_tagli=True)
    assert _ci_sono(con_i_tagli) == {ALTROVE, ALTRO}


def test_il_programma_da_solo_non_toglie_mai_un_video_con_dei_tagli(con_i_tagli):
    assert tolti.tagli_di(con_i_tagli, [ORIGINALE]) == [NELLA_STESSA, ALTROVE, UNIONE]
    assert inizi._si_puo_togliere_da_solo(con_i_tagli, ORIGINALE) is False
    assert inizi._si_puo_togliere_da_solo(con_i_tagli, ALTROVE) is True


def test_la_pagina_chiede_e_senza_risposta_non_annulla(con_i_tagli):
    from fastapi.testclient import TestClient

    from officina.apprendimento import proposte
    from officina.web import server
    from officina.web.strade import comune

    comune.bottega = proposte.Bottega()
    cliente = TestClient(server.app, client=("127.0.0.1", 51000))
    finestra = cliente.get("/importazione").text.split('id="annulla-1"', 1)[1].split(
        "</dialog>", 1)[0]
    assert "2</b> tagli che stanno in un'altra cartella" in finestra
    assert 'name="tagli" value="tieni"' in finestra and 'name="tagli" value="togli"' in finestra
    cliente.post("/importazione/cartella/1/annulla", follow_redirects=False)
    assert ORIGINALE in _ci_sono(con_i_tagli)
    cliente.post("/importazione/cartella/1/annulla", data={"tagli": "togli"},
                 follow_redirects=False)
    assert _ci_sono(con_i_tagli) == {ALTRO}
