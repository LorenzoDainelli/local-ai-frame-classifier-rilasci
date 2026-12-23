from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from officina.miglioria import qualita


def _pulisci_l_aspetto():
    from officina.programma import carta

    tutta = carta.leggi()
    tutta.pop("aspetto", None)
    carta.scrivi(tutta)


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web import server

    _pulisci_l_aspetto()
    yield TestClient(server.app, client=("127.0.0.1", 51000))
    _pulisci_l_aspetto()


def test_il_voto_guarda_il_lato_corto():
    assert qualita.voto(1280, 719) == qualita.BASSA
    assert qualita.voto(720, 1280) == qualita.MEDIA
    assert qualita.voto(1920, 1079) == qualita.MEDIA
    assert qualita.voto(1080, 1920) == qualita.ALTA
    assert qualita.voto(3240, 2159) == qualita.ALTA
    assert qualita.voto(2560, 1440) == qualita.ALTA
    assert qualita.voto(3840, 2159) == qualita.MASSIMA
    assert qualita.voto(2160, 3840) == qualita.MASSIMA
    assert qualita.voto(3024, 4032) == qualita.MASSIMA
    assert qualita.voto(None, 100) is None


def test_da_dove_viene_si_capisce_dal_nome_e_dalla_cartella():
    assert qualita.fonte("C:/Foto/Snapchat-123456.jpg") == qualita.SNAPCHAT
    assert qualita.fonte("C:/Telefono/Snapchat/abc.mp4") == qualita.SNAPCHAT
    assert qualita.fonte("D:\\WA\\IMG-20210101-WA0003.jpg") == qualita.WHATSAPP
    assert qualita.fonte("VID-20200202-WA0010.mp4") == qualita.WHATSAPP
    assert qualita.fonte("/x/123456789_987654321_1122334455_n.jpg") == qualita.INSTAGRAM
    assert qualita.fonte("/x/Screenshot 2024-01-01.png") == qualita.SCHERMATA
    assert qualita.fonte("/x/a.png", sembra_schermata=True) == qualita.SCHERMATA
    assert qualita.fonte("/x/IMG_1234.HEIC") == qualita.IPHONE
    assert qualita.fonte("/x/foto.jpg", identificatore_ios="ABC") == qualita.IPHONE
    assert qualita.fonte("/x/vacanze.jpg") == qualita.ALTRO


def _voce(i, fonte, voto, genere="foto"):
    return qualita.Voce(scatto_id=i, file_id=i, fonte=fonte, voto=voto,
                        lato=720, genere=genere)


def test_tabella_e_filtri_contano_giusto():
    voci = [_voce(1, qualita.SNAPCHAT, qualita.BASSA),
            _voce(2, qualita.SNAPCHAT, qualita.BASSA, genere="video"),
            _voce(3, qualita.IPHONE, qualita.ALTA),
            _voce(4, qualita.WHATSAPP, qualita.MEDIA),
            _voce(5, qualita.IPHONE, qualita.MASSIMA, genere="live")]
    tabella = qualita.tabella(voci)
    assert tabella["bassi"] == 2 and tabella["totale"] == 5
    snap = next(r for r in tabella["righe"] if r["fonte"] == qualita.SNAPCHAT)
    assert snap["conti"] == [2, 0, 0, 0]
    iphone = next(r for r in tabella["righe"] if r["fonte"] == qualita.IPHONE)
    assert iphone["conti"] == [0, 0, 1, 1]
    assert [v.scatto_id for v in qualita.filtra(voci, ["snapchat"], ["bassa"])] == [1, 2]
    assert [v.scatto_id for v in qualita.filtra(voci, ["snapchat"], ["bassa"], "foto")] == [1]
    assert [v.scatto_id for v in qualita.filtra(voci, [], [], "live")] == [5]
    assert [v.scatto_id for v in qualita.filtra(voci, [], ["massima"])] == [5]
    assert len(qualita.filtra(voci, [], [])) == 5
    assert qualita.tabella(voci, "video")["totale"] == 1
    assert qualita.tabella(voci, "live")["totale"] == 1
    assert voci[1].video and not voci[4].video


def test_la_pagina_ha_la_tabella_e_l_api_risponde(cliente, archivio_pieno):
    pagina = cliente.get("/miglioramento").text
    assert 'id="qualita"' in pagina and "data-voti" in pagina and "data-tabella" not in pagina
    assert "data-barre" not in pagina

    dati = cliente.get("/api/miglioramento/qualita").json()
    assert dati["tabella"]["totale"] == sum(r["totale"] for r in dati["tabella"]["righe"])
    assert dati["quanti"] == dati["tabella"]["totale"]
    assert len(dati["tabella"]["righe"]) == len(qualita.FONTI)
    vuoto = cliente.post("/api/miglioramento/qualita/metti",
                         json={"fonti": ["snapchat"], "voti": ["alta"]})
    assert vuoto.status_code >= 400


def test_il_conto_torna_con_la_galleria_e_chi_manca_si_misura(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as connessione:
        principali = connessione.execute(
            "SELECT f.id, f.scatto_id, f.larghezza, f.altezza FROM file_media f "
            "WHERE f.ruolo = 'principale' ORDER BY f.id").fetchall()
        smisurato, fuori = principali[0], principali[1]
        connessione.execute("UPDATE file_media SET larghezza = NULL, altezza = NULL "
                            "WHERE id = ?", (smisurato["id"],))
        connessione.execute("UPDATE scatti SET fuori_archivio = 1 WHERE id = ?",
                            (fuori["scatto_id"],))
        in_galleria = connessione.execute(
            "SELECT count(*) FROM scatti WHERE fuori_archivio = 0").fetchone()[0]

    with archivio_pieno.lettura() as connessione:
        assert all(v.scatto_id != fuori["scatto_id"] for v in qualita.tutte(connessione))

    dati = cliente.get("/api/miglioramento/qualita").json()
    assert dati["galleria"] == in_galleria
    assert dati["tabella"]["totale"] + dati["senza_misura"] == in_galleria
    assert dati["misurati_ora"] == 1 and dati["senza_misura"] == 0
    with archivio_pieno.lettura() as connessione:
        rimesso = connessione.execute("SELECT larghezza, altezza FROM file_media WHERE id = ?",
                                      (smisurato["id"],)).fetchone()
    assert (rimesso["larghezza"], rimesso["altezza"]) == (smisurato["larghezza"], smisurato["altezza"])
    assert "Controlla le misure" in cliente.get("/miglioramento").text


def test_col_gruppo_scelto_il_conto_guarda_solo_il_gruppo(cliente, archivio_pieno):
    from officina.importazione import gruppi

    with archivio_pieno.scrittura() as connessione:
        cartella = connessione.execute(
            "INSERT INTO cartelle_sorgente (percorso, aggiunta_il) VALUES ('altrove', '2026')"
        ).lastrowid
        un_file = connessione.execute(
            "SELECT f.id FROM file_media f WHERE f.ruolo = 'principale' ORDER BY f.id LIMIT 1"
        ).fetchone()["id"]
        connessione.execute("UPDATE percorsi SET cartella_id = ? WHERE file_id = ?",
                            (cartella, un_file))
        gruppo = gruppi.trova_o_crea(connessione, "uno")
        gruppi.assegna(connessione, cartella, gruppo)
        gruppi.ricorda_ultimo(connessione, gruppo)
        nel_gruppo = connessione.execute(
            "SELECT count(*) FROM scatti s WHERE s.fuori_archivio = 0"
            + gruppi.clausola(connessione, "miglioramento")).fetchone()[0]
        in_galleria = connessione.execute(
            "SELECT count(*) FROM scatti WHERE fuori_archivio = 0").fetchone()[0]
    assert 0 < nel_gruppo < in_galleria

    dati = cliente.get("/api/miglioramento/qualita").json()
    assert dati["galleria"] == nel_gruppo
    assert dati["tabella"]["totale"] + dati["senza_misura"] == nel_gruppo
    assert dati["senza_misura"] == 0


def test_i_messi_da_parte_restano_fuori_come_in_galleria(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as connessione:
        da_parte = connessione.execute(
            "SELECT scatto_id FROM file_media WHERE ruolo = 'principale' ORDER BY id LIMIT 1"
        ).fetchone()["scatto_id"]
        connessione.execute("UPDATE scatti SET evidenziato = 1 WHERE id = ?", (da_parte,))
        in_galleria = connessione.execute(
            "SELECT count(*) FROM scatti WHERE fuori_archivio = 0 AND evidenziato = 0"
        ).fetchone()[0]

    with archivio_pieno.lettura() as connessione:
        assert all(v.scatto_id != da_parte for v in qualita.tutte(connessione))
    dati = cliente.get("/api/miglioramento/qualita").json()
    assert dati["galleria"] == in_galleria
    assert dati["tabella"]["totale"] + dati["senza_misura"] == in_galleria


def test_cambiare_filtro_non_rilegge_tutto_l_archivio(archivio_pieno, monkeypatch):
    from officina.web import server

    _pulisci_l_aspetto()
    letture = []
    vera = qualita.fonte

    def contata(*argomenti, **chiavi):
        letture.append(1)
        return vera(*argomenti, **chiavi)

    with monkeypatch.context() as m, TestClient(server.app, client=("127.0.0.1", 51000)) as cliente:
        m.setattr(qualita, "fonte", contata)
        primo = cliente.get("/api/miglioramento/qualita").json()
        una_volta = len(letture)
        filtrato = cliente.get("/api/miglioramento/qualita?voti=bassa&tipo=foto").json()
        assert una_volta > 0 and len(letture) == una_volta
        assert filtrato["tabella"]["totale"] <= primo["tabella"]["totale"]
        with archivio_pieno.scrittura() as connessione:
            connessione.execute(
                "UPDATE scatti SET fuori_archivio = 1 WHERE id = (SELECT scatto_id FROM file_media "
                "WHERE ruolo = 'principale' AND larghezza > 0 ORDER BY id LIMIT 1)")
        dopo = cliente.get("/api/miglioramento/qualita").json()
        assert len(letture) > una_volta
        assert dopo["tabella"]["totale"] == primo["tabella"]["totale"] - 1


def test_la_griglia_mostra_tutti_i_file_trovati(cliente, monkeypatch):
    fonte = next(iter(qualita.NOMI_DELLE_FONTI))
    tante = [qualita.Voce(scatto_id=n, file_id=n, fonte=fonte, voto=qualita.BASSA,
                          lato=480, genere="foto") for n in range(1, 88)]
    monkeypatch.setattr(qualita, "tutte", lambda connessione: tante)
    dati = cliente.get("/api/miglioramento/qualita").json()
    assert dati["quanti"] == 87
    assert [v["file"] for v in dati["voci"]] == list(range(1, 88))


def test_in_coda_vanno_solo_gli_scatti_selezionati(cliente, archivio_pieno):
    from officina.miglioria import coda

    dati = cliente.get("/api/miglioramento/qualita").json()
    scatti = list(dict.fromkeys(v["scatto"] for v in dati["voci"]))
    assert len(scatti) >= 3
    nessuno = cliente.post("/api/miglioramento/qualita/metti", json={"scatti": []})
    assert nessuno.status_code >= 400
    scelti = scatti[:2]
    esito = cliente.post("/api/miglioramento/qualita/metti",
                         json={"scatti": scelti + [10**9], "senza_l_archivio": True}).json()
    assert esito["messi"] >= 1
    with archivio_pieno.lettura() as connessione:
        in_coda = {r["scatto_id"] for r in connessione.execute(
            "SELECT DISTINCT scatto_id FROM migliorie WHERE stato = ?", (coda.IN_CODA,))}
    assert in_coda and in_coda <= set(scelti)


def test_migliora_parte_da_solo_e_non_disturba_chi_lavora(cliente, archivio_pieno, monkeypatch):
    from officina.miglioria import preparazione
    from officina.web import miglioramento as miglioramento_web
    from officina.web.strade import miglioramento as strade

    partiti = []
    pronto, lavora = [False], [False]
    monkeypatch.setattr(strade, "avvia_il_miglioramento", partiti.append)
    monkeypatch.setattr(preparazione, "e_pronto", lambda *argomenti: pronto[0])
    monkeypatch.setattr(miglioramento_web, "sta_lavorando", lambda: lavora[0])
    dati = cliente.get("/api/miglioramento/qualita").json()
    scatti = list(dict.fromkeys(v["scatto"] for v in dati["voci"]))

    def metti(scatto):
        return cliente.post("/api/miglioramento/qualita/metti",
                            json={"scatti": [scatto], "senza_l_archivio": True}).json()

    messi = 0
    for pronto[0], lavora[0], attesi in ((False, False, 0), (True, True, 0), (True, False, 1)):
        while not metti(scatti.pop(0))["messi"]:
            assert partiti == []
        messi += 1
        assert len(partiti) == attesi
    assert messi == 3


def test_la_griglia_ha_la_scelta_come_la_galleria(cliente):
    pagina = cliente.get("/miglioramento").text
    assert "data-tutti" in pagina and "Scegli tutti" in pagina
    assert "data-metti" in pagina and "data-lascia" in pagina
    assert "Metti in coda questi" not in pagina


def test_dopo_metti_in_coda_la_coda_compare_senza_ricaricare(cliente, archivio_pieno, monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    from officina.miglioria import preparazione
    from prove.test_ritocca_nel_browser import _apri

    from officina.web.strade import miglioramento as strade

    monkeypatch.setattr(preparazione, "e_pronto", lambda *argomenti: True)
    monkeypatch.setattr(strade, "avvia_il_miglioramento", lambda archivio: None)

    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/miglioramento")
        pagina.wait_for_selector(".qa-scheda")
        assert pagina.locator('form[action$="/togli"]').count() == 0
        pagina.evaluate("window.restoNellaPagina = true")
        schede = pagina.locator(".qa-scheda")
        for i in range(2):
            schede.nth(i).locator(".qa-spunta").click()
        assert pagina.locator(".qa-scheda.scelta-attiva").count() == 2
        assert pagina.locator("[data-scelti]").inner_text() == "2 scelti"
        pagina.locator("[data-metti]").click()
        pagina.wait_for_selector('form[action$="/togli"]', state="attached")
        assert pagina.evaluate("window.restoNellaPagina") is True
        assert pagina.locator("#qualita").count() == 1
        assert pagina.locator(".qa-scheda.scelta-attiva").count() == 0
        assert "in coda" in pagina.locator("#qualita [data-detto]").inner_text()
        pagina.locator("[data-tutti]").click()
        assert pagina.locator("[data-tutti]").inner_text() == "Togli la scelta"
        assert pagina.locator(".qa-scheda.scelta-attiva").count() == pagina.locator(".qa-scheda").count()
        pagina.locator("[data-tutti]").click()
        assert pagina.locator(".qa-scheda.scelta-attiva").count() == 0
        assert not errori, errori
        browser.close()


@pytest.mark.parametrize("larga, alta", [
    (1079, 1920), (1080, 1921), (718, 1280), (368, 656), (854, 480), (1179, 2556), (1080, 2160),
    (1080, 1350), (300, 1500)])
def test_chi_e_stato_portato_a_4k_ha_sempre_il_voto_massimo(larga, alta):
    from officina.miglioria import misura

    for pari in (False, True):
        assert qualita.voto(*misura.di_arrivo(larga, alta, pari)) == qualita.MASSIMA
        assert qualita.voto(*misura.di_arrivo(larga, alta, pari, misura.DUE_K)) != qualita.MASSIMA
