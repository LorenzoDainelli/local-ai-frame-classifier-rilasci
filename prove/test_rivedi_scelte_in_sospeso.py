from __future__ import annotations

import re
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from officina.archivio import accesso, database, migrazioni
from officina.importazione import impronta
from officina.miglioria import attesa, coda, scambio
from officina.web import scelte_rivedi
from prove.test_miglioria import _gira, _metti, _riga, cartella, importato
from prove.test_web_miglioramento import JSON, _applica, _pagina, cliente

pytest.importorskip("av")

__all__ = ["cartella", "cliente", "importato"]


def _due(importato) -> list[int]:
    _metti(importato, "piccola.jpg", "breve.MOV")
    _gira(importato)
    ids = [riga["id"] for riga in _riga(importato, coda.DA_RIVEDERE)]
    assert len(ids) == 2
    return ids


def _una(importato):
    _metti(importato, "piccola.jpg")
    _gira(importato)
    [riga] = _riga(importato, coda.DA_RIVEDERE)
    return riga


def _di(importato, miglioria_id: int):
    with importato.lettura() as connessione:
        return coda.per_id(connessione, miglioria_id)


def _segna(cliente, miglioria_id: int, come: str):
    risposta = cliente.post(f"/api/miglioramento/{miglioria_id}/{come}", headers=JSON)
    assert risposta.status_code == 200, risposta.text
    return risposta.json()


def test_la_scelta_si_segna_senza_toccare_i_file(cliente, importato, cartella):
    originale = cartella / "2016" / "piccola.jpg"
    prima = impronta.del_file(originale)
    riga = _una(importato)
    migliorata = Path(riga["in_revisione"])
    dati = migliorata.read_bytes()

    for come in ("approva", "rifiuta"):
        assert _segna(cliente, riga["id"], come)["scelta"] == come
        adesso = _di(importato, riga["id"])
        assert adesso["stato"] == coda.DA_RIVEDERE
        assert adesso["in_sospeso"] == come and adesso["sospesa_il"]
        assert impronta.del_file(originale) == prima
        assert migliorata.read_bytes() == dati
        assert not (cartella / "2016" / attesa.ORIGINALI).exists()


def test_annulla_torna_da_decidere(cliente, importato):
    riga = _una(importato)
    _segna(cliente, riga["id"], "approva")
    detto = _segna(cliente, riga["id"], "annulla")
    assert detto["scelta"] is None
    adesso = _di(importato, riga["id"])
    assert adesso["in_sospeso"] is None and adesso["sospesa_il"] is None
    _applica(cliente)
    assert _di(importato, riga["id"])["stato"] == coda.DA_RIVEDERE


def test_si_cambia_idea_e_vale_l_ultima_scelta(cliente, importato, cartella):
    originale = cartella / "2016" / "piccola.jpg"
    prima = impronta.del_file(originale)
    riga = _una(importato)
    _segna(cliente, riga["id"], "approva")
    _segna(cliente, riga["id"], "rifiuta")
    assert _di(importato, riga["id"])["in_sospeso"] == "rifiuta"
    esito = _applica(cliente)
    assert esito["riuscite"] == 1 and esito["non_riuscite"] == 0
    assert _di(importato, riga["id"])["stato"] == coda.RIFIUTATA
    assert impronta.del_file(originale) == prima
    assert not Path(riga["in_revisione"]).exists()
    assert not (cartella / "2016" / attesa.ORIGINALI).exists()


def test_applica_usa_lo_scambio_di_sempre_nell_ordine_delle_scelte(
        cliente, importato, monkeypatch):
    primo, secondo = _due(importato)
    chiamate = []
    approva, rifiuta = scambio.approva, scambio.rifiuta
    monkeypatch.setattr(scambio, "approva", lambda archivio, numero: (
        chiamate.append(("approva", numero)), approva(archivio, numero))[1])
    monkeypatch.setattr(scambio, "rifiuta", lambda archivio, numero: (
        chiamate.append(("rifiuta", numero)), rifiuta(archivio, numero))[1])

    _segna(cliente, secondo, "rifiuta")
    _segna(cliente, primo, "approva")
    esito = _applica(cliente)
    assert chiamate == [("rifiuta", secondo), ("approva", primo)]
    assert esito["riuscite"] == 2 and esito["totale"] == 2
    assert _di(importato, primo)["stato"] == coda.APPROVATA
    assert _di(importato, secondo)["stato"] == coda.RIFIUTATA
    assert _di(importato, primo)["in_sospeso"] is None


def test_una_che_non_riesce_torna_da_rivedere_e_le_altre_vanno_avanti(
        cliente, importato, monkeypatch):
    primo, secondo = _due(importato)
    approva = scambio.approva

    def ferma_il_primo(archivio, numero):
        if numero == primo:
            raise scambio.ScambioFermato("Fermato per prova. Nessun file è stato toccato.")
        return approva(archivio, numero)

    monkeypatch.setattr(scambio, "approva", ferma_il_primo)
    _segna(cliente, primo, "approva")
    _segna(cliente, secondo, "approva")
    esito = _applica(cliente)
    assert esito["riuscite"] == 1 and esito["non_riuscite"] == 1
    fermo = _di(importato, primo)
    assert fermo["stato"] == coda.DA_RIVEDERE and fermo["in_sospeso"] is None
    assert fermo["non_applicata"] == "Fermato per prova. Nessun file è stato toccato."
    assert Path(fermo["in_revisione"]).is_file()
    assert _di(importato, secondo)["stato"] == coda.APPROVATA

    pagina = _pagina(cliente, "/miglioramento")
    assert "Scelte non applicate" in pagina and "Fermato per prova" in pagina
    assert "tornata da decidere" in pagina.casefold()
    rivedi = _pagina(cliente, f"/miglioramento/rivedi?quale={primo}")
    assert "non si è potuta applicare: Fermato per prova" in rivedi

    _segna(cliente, primo, "rifiuta")
    assert _di(importato, primo)["non_applicata"] is None


def test_mentre_si_applica_la_scelta_non_si_cambia(cliente, importato, monkeypatch):
    primo, secondo = _due(importato)
    dentro, vai = threading.Event(), threading.Event()
    approva = scambio.approva

    def aspetta(archivio, numero):
        dentro.set()
        assert vai.wait(30)
        return approva(archivio, numero)

    monkeypatch.setattr(scambio, "approva", aspetta)
    _segna(cliente, primo, "approva")
    _segna(cliente, secondo, "approva")
    cliente.post("/api/miglioramento/rivedi/applica", headers=JSON)
    try:
        assert dentro.wait(30)
        assert scelte_rivedi.bloccata(primo) and scelte_rivedi.bloccata(secondo)
        risposta = cliente.post(f"/api/miglioramento/{secondo}/rifiuta", headers=JSON)
        assert risposta.status_code == 400
        assert risposta.json()["messaggio"] == scelte_rivedi.BLOCCATA
        stato = cliente.get("/api/miglioramento/rivedi/applica").json()
        assert stato["sta_lavorando"] and stato["totale"] == 2
        pagina = _pagina(cliente, f"/miglioramento/rivedi?quale={secondo}")
        assert "Sto applicando le scelte fatte" in pagina
        assert "La sto applicando adesso" in pagina
        assert "Sto applicando le scelte di Rivedi" in _pagina(cliente, "/miglioramento")
    finally:
        vai.set()
    assert scelte_rivedi.lavoro.aspetta_che_finisca(60)
    assert _di(importato, secondo)["stato"] == coda.APPROVATA
    assert not scelte_rivedi.bloccata(secondo)


def test_all_avvio_si_applicano_le_scelte_rimaste(importato, monkeypatch, cliente):
    from officina.miglioria import sopra
    from officina.programma import avvio
    from officina.ritocco import copia, tolti
    from officina.web import coda_ritocco
    from officina.web import miglioramento as miglioramento_web

    primo, secondo = _due(importato)
    _segna(cliente, primo, "approva")
    _segna(cliente, secondo, "rifiuta")
    rifatto = []
    monkeypatch.setattr(accesso, "aperto", lambda: importato)
    for modulo, nome in ((copia, "ripara"), (tolti, "ripara"),
                         (sopra, "rifai_i_lasciati"), (coda_ritocco, "ripara")):
        monkeypatch.setattr(modulo, nome, lambda archivio: None)
    monkeypatch.setattr(miglioramento_web, "rifai_se_serve", lambda archivio: rifatto.append(
        scelte_rivedi.lavoro.sta_lavorando))
    avvio.Programma._ripara_i_ritocchi(None)
    assert rifatto == [False]
    assert _di(importato, primo)["stato"] == coda.APPROVATA
    assert _di(importato, secondo)["stato"] == coda.RIFIUTATA


def test_uscendo_da_rivedi_si_applica_e_rientrando_si_aspetta(cliente, importato):
    riga = _una(importato)
    _segna(cliente, riga["id"], "approva")
    scelte_rivedi.all_uscita(importato, dopo=30.0)
    _pagina(cliente, "/miglioramento/rivedi")
    assert scelte_rivedi._uscita is None
    assert _di(importato, riga["id"])["stato"] == coda.DA_RIVEDERE

    assert cliente.post("/api/miglioramento/rivedi/uscito").status_code == 204
    assert scelte_rivedi._uscita is not None
    assert cliente.post("/api/miglioramento/rivedi/qui").status_code == 204
    assert scelte_rivedi._uscita is None
    assert _di(importato, riga["id"])["stato"] == coda.DA_RIVEDERE
    scelte_rivedi.all_uscita(importato, dopo=0.05)
    scadenza = time.monotonic() + 60
    while _di(importato, riga["id"])["stato"] != coda.APPROVATA:
        assert time.monotonic() < scadenza
        time.sleep(0.1)
    assert scelte_rivedi.lavoro.aspetta_che_finisca(60)


def test_il_contatore_cresce_e_resta_il_totale(cliente, importato):
    primo, secondo = _due(importato)
    pagina = _pagina(cliente, "/miglioramento/rivedi")
    assert "1 di 2" in pagina and "ne restano 2 da decidere" in pagina

    _segna(cliente, primo, "approva")
    pagina = _pagina(cliente, "/miglioramento/rivedi")
    assert f"/miglioramento/{secondo}/mostra/prima" in pagina
    assert "2 di 2" in pagina and "ne resta 1 da decidere" in pagina

    indietro = _pagina(cliente, f"/miglioramento/rivedi?quale={primo}")
    assert "1 di 2" in indietro and "Hai scelto:" in indietro
    assert "data-scelta-fatta>Approvata</b>" in indietro
    assert 'id="rv-scelta" hidden' not in indietro
    assert re.search(r'data-decidi="approva"[^>]*aria-pressed="true"', indietro)
    assert re.search(r'data-decidi="rifiuta"[^>]*aria-pressed="false"', indietro)
    assert "Indietro" in indietro and "Ho finito" in indietro

    ordine = cliente.get("/api/miglioramento/rivedi/ordine").json()
    assert ordine["ordine"] == [primo, secondo]
    assert ordine["scelte"] == {str(primo): "approva"}

    _segna(cliente, secondo, "rifiuta")
    finita = _pagina(cliente, "/miglioramento/rivedi")
    assert "Hai deciso tutte le 2" in finita
    assert "1 approvate, 1 rifiutate" in finita
    assert f"/miglioramento/rivedi?quale={secondo}" in finita
    assert 'action="/miglioramento/scelte/applica"' in finita

    coda_pagina = _pagina(cliente, "/miglioramento")
    assert '<b class="numeri">2</b> scelte da applicare' in coda_pagina
    assert "Applica ora" in coda_pagina
    risposta = cliente.post("/miglioramento/scelte/applica", follow_redirects=False)
    assert risposta.status_code == 303
    assert scelte_rivedi.lavoro.aspetta_che_finisca(60)
    assert "Non c'è niente da rivedere" in _pagina(cliente, "/miglioramento/rivedi")


def test_nel_menu_le_scelte_segnate_non_contano_da_rivedere(cliente, importato):
    from officina.web.strade import base

    primo, _ = _due(importato)
    _segna(cliente, primo, "approva")
    with importato.lettura() as connessione:
        assert base._conta_la_barra(connessione)["da_rivedere"] == 1


def test_la_migrazione_115_aggiunge_la_scelta_in_sospeso(tmp_path, monkeypatch, importato):
    connessione = database.connetti(tmp_path / "vecchio.db")
    database.crea_da_zero(connessione)
    for migrazione in migrazioni.MIGRAZIONI:
        if 2 <= migrazione.versione <= 114:
            migrazione.applica(connessione)
    colonne = {riga[1] for riga in connessione.execute("PRAGMA table_info(migliorie)")}
    assert "in_sospeso" not in colonne
    [nuova] = [m for m in migrazioni.MIGRAZIONI if m.versione == 115]
    nuova.applica(connessione)
    colonne = {riga[1] for riga in connessione.execute("PRAGMA table_info(migliorie)")}
    assert {"in_sospeso", "sospesa_il", "non_applicata"} <= colonne
    connessione.close()

    _metti(importato, "piccola.jpg")
    [riga] = _riga(importato, coda.IN_CODA)
    assert riga["in_sospeso"] is None
    with pytest.raises(sqlite3.IntegrityError), importato.scrittura() as scrittura:
        scrittura.execute("UPDATE migliorie SET in_sospeso = 'forse' WHERE id = ?",
                              (riga["id"],))


def test_cambiando_stato_la_scelta_si_dimentica(importato):
    _metti(importato, "piccola.jpg")
    [riga] = _riga(importato, coda.IN_CODA)
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE migliorie SET stato = ?, in_sospeso = 'approva', "
                            "sospesa_il = 'x' WHERE id = ?", (coda.DA_RIVEDERE, riga["id"]))
        coda.segna(connessione, riga["id"], coda.DA_RIVEDERE)
    assert _di(importato, riga["id"])["in_sospeso"] == "approva"
    with importato.scrittura() as connessione:
        coda.segna(connessione, riga["id"], coda.IN_SCAMBIO)
        coda.segna(connessione, riga["id"], coda.DA_RIVEDERE)
    adesso = _di(importato, riga["id"])
    assert adesso["in_sospeso"] is None and adesso["sospesa_il"] is None
