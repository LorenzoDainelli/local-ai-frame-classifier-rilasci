from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from officina.archivio import migrazioni
from officina.errori import OperazioneNonPermessa
from officina.modello import mosse_dei_luoghi as mosse
from officina.modello import posti
from prove.test_luoghi_ad_albero import _casa, _scatti


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _dove(c, scatto):
    return sorted(m["posto_id"] for m in posti.di_scatto(c, scatto))


def _quadro(c):
    righe = c.execute("SELECT scatto_id, posto_id, messo_il FROM posti_negli_scatti "
                      "ORDER BY scatto_id, posto_id").fetchall()
    luoghi = c.execute("SELECT id, genitore_id, nome, stato, latitudine, longitudine, "
                       "raggio_metri, coordinate_da FROM posti ORDER BY id").fetchall()
    non_so = c.execute("SELECT id, posto_non_so FROM scatti ORDER BY id").fetchall()
    return [tuple(r) for r in righe], [tuple(r) for r in luoghi], [tuple(r) for r in non_so]


def _due_case(c):
    p = _casa(c)
    doppia = posti.crea(c, "Casa al mare", p["paese"])
    sotto_doppio = posti.crea(c, "piano terra", doppia)
    terrazza = posti.crea(c, "Terrazza", doppia)
    return p, doppia, sotto_doppio, terrazza


def test_la_migrazione_crea_la_tabella_delle_mosse():
    connessione = sqlite3.connect(":memory:")
    connessione.row_factory = sqlite3.Row
    migrazioni.aggiorna(connessione)
    colonne = {r[1] for r in connessione.execute("PRAGMA table_info('mosse_dei_luoghi')")}
    assert {"genere", "fatta_il", "da_id", "verso_id", "scatti", "dati",
            "annullata_il"} <= colonne
    with pytest.raises(sqlite3.IntegrityError):
        connessione.execute("INSERT INTO mosse_dei_luoghi (genere, fatta_il, dati) "
                            "VALUES ('altro', 'x', '{}')")
    assert migrazioni.indici_dei_legami(connessione) == []


def test_annullare_un_unione_rimette_tutto_com_era(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p, doppia, sotto_doppio, terrazza = _due_case(c)
        uno_, due, tre, quattro = _scatti(c, 4)
        posti.metti(c, uno_, doppia)
        posti.metti(c, due, sotto_doppio)
        posti.metti(c, tre, p["cucina"])
        posti.metti(c, quattro, terrazza)
        posti.metti_coordinate(c, doppia, 40.0, 9.0)
        prima = _quadro(c)
        esito = mosse.unisci(c, doppia, p["casa"])
        assert esito["mossa"] and esito["scatti"] == 2
        assert posti.per_id(c, doppia)["stato"] == "cestino"
        assert posti.per_id(c, terrazza)["genitore_id"] == p["casa"]
        assert posti.per_id(c, p["casa"])["latitudine"] == 40.0
        assert [u["da"] for u in mosse.unioni_qui(c, p["casa"])] == ["Casa al mare"]
        tornato = mosse.annulla(c, esito["mossa"])
        assert tornato["rimessi"] == 2 and tornato["rimasti"] == 0
        assert _quadro(c) == prima
        assert mosse.unioni_qui(c, p["casa"]) == []
        with pytest.raises(OperazioneNonPermessa):
            mosse.annulla(c, esito["mossa"])


def test_annullare_dopo_uno_spostamento_rimette_solo_quelli_rimasti(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p, doppia, _, _ = _due_case(c)
        uno_, due, tre = _scatti(c, 3)
        for scatto in (uno_, due, tre):
            posti.metti(c, scatto, doppia)
        esito = mosse.unisci(c, doppia, p["casa"])
        posti.metti(c, due, p["piazza"])
        posti.non_so(c, tre)
        tornato = mosse.annulla(c, esito["mossa"])
        assert (tornato["rimessi"], tornato["rimasti"]) == (1, 2)
        assert posti.per_id(c, doppia)["stato"] == "attivo"
        assert _dove(c, uno_) == [doppia]
        assert _dove(c, due) == [p["piazza"]]
        assert _dove(c, tre) == []
        assert c.execute("SELECT posto_non_so FROM scatti WHERE id = ?", (tre,)).fetchone()[0] == 1


def test_un_luogo_rinominato_dopo_l_unione_tiene_il_nome_nuovo(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p, doppia, _, terrazza = _due_case(c)
        esito = mosse.unisci(c, doppia, p["casa"])
        posti.rinomina(c, terrazza, "Veranda")
        posti.sposta(c, terrazza, p["piazza"])
        mosse.annulla(c, esito["mossa"])
        assert posti.per_id(c, terrazza)["nome"] == "Veranda"
        assert posti.per_id(c, terrazza)["genitore_id"] == p["piazza"]
        assert posti.per_id(c, doppia)["stato"] == "attivo"


def test_scatti_di_giorni_diversi_prendono_lo_stesso_luogo_e_si_annulla(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        scatti = _scatti(c, 5)
        for numero, scatto in enumerate(scatti):
            c.execute("UPDATE scatti SET giorno = ? WHERE id = ?",
                      (f"2021-0{numero + 1}-10", scatto))
        posti.metti(c, scatti[0], p["piazza"])
        posti.metti(c, scatti[1], p["cucina"])
        posti.non_so(c, scatti[2])
        prima = _quadro(c)
        esito = mosse.metti_tanti(c, scatti[:4], p["bagno"])
        assert esito["messi"] == 4 and esito["mossa"]
        assert _dove(c, scatti[0]) == [p["bagno"]]
        assert _dove(c, scatti[1]) == sorted([p["cucina"], p["bagno"]])
        assert _dove(c, scatti[2]) == [p["bagno"]] == _dove(c, scatti[3])
        assert _dove(c, scatti[4]) == []
        mosse.annulla(c, esito["mossa"])
        assert _quadro(c) == prima


def test_non_so_su_tanti_scatti_si_annulla(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        scatti = _scatti(c, 3)
        prima = _quadro(c)
        esito = mosse.non_so_tanti(c, scatti)
        assert esito["messi"] == 3
        tornato = mosse.annulla(c, esito["mossa"])
        assert tornato["rimessi"] == 3
        assert _quadro(c) == prima


def test_dalla_pagina_scatti_sparsi_e_annulla(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        scatti = _scatti(c, 3)
    risposta = cliente.post("/api/luoghi/scatti", json={
        "scatti": scatti, "posto_id": p["camera"]})
    assert risposta.status_code == 200, risposta.text
    esito = risposta.json()
    assert esito["messi"] == 3 and esito["mossa"] and esito["percorso"].endswith("Camera")
    with archivio_pieno.lettura() as c:
        assert all(_dove(c, s) == [p["camera"]] for s in scatti)
    assert cliente.get("/api/luoghi/mosse").json()["mosse"][0]["id"] == esito["mossa"]
    tornato = cliente.post("/api/luoghi/annulla", data={"mossa": esito["mossa"]}).json()
    assert tornato["rimessi"] == 3
    with archivio_pieno.lettura() as c:
        assert all(_dove(c, s) == [] for s in scatti)
    di_nuovo = cliente.post("/api/luoghi/annulla", data={"mossa": esito["mossa"]})
    assert di_nuovo.status_code >= 400


def test_dalla_pagina_l_unione_si_annulla_anche_dalla_scheda(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p, doppia, _, _ = _due_case(c)
        uno_ = _scatti(c, 1)[0]
        posti.metti(c, uno_, doppia)
    esito = cliente.post("/api/luoghi/unisci",
                         data={"da": doppia, "verso": p["casa"]}).json()
    assert esito["mossa"]
    scheda = cliente.get(f"/api/luoghi/luogo/{p['casa']}").json()
    assert [u["id"] for u in scheda["unioni"]] == [esito["mossa"]]
    assert scheda["unioni"][0]["da"] == "Casa al mare"
    cliente.post("/api/luoghi/annulla", data={"mossa": esito["mossa"]})
    with archivio_pieno.lettura() as c:
        assert _dove(c, uno_) == [doppia]
    assert cliente.get(f"/api/luoghi/luogo/{p['casa']}").json()["unioni"] == []


def test_dalla_galleria_tutti_i_risultati_prendono_il_luogo(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        quanti = c.execute("SELECT count(*) FROM scatti WHERE fuori_archivio = 0").fetchone()[0]
    esito = cliente.post("/api/luoghi/scatti", json={
        "scatti": [], "tutti_i_risultati": True, "filtro": {}, "posto_id": p["casa"]}).json()
    assert esito["messi"] == quanti
    cliente.post("/api/luoghi/annulla", data={"mossa": esito["mossa"]})
    with archivio_pieno.lettura() as c:
        assert c.execute("SELECT count(*) FROM posti_negli_scatti").fetchone()[0] == 0
    assert cliente.post("/api/luoghi/scatti", json={"posto_id": p["piazza"]}).status_code >= 400


def test_togliere_scollega_soltanto_anche_dai_luoghi_dentro(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        uno_, due, tre, quattro = _scatti(c, 4)
        for scatto in (uno_, due, tre):
            c.execute("UPDATE scatti SET latitudine = 43.0, longitudine = 11.0 WHERE id = ?",
                      (scatto,))
            posti.metti(c, scatto, p["cucina"])
        posti.metti(c, uno_, p["camera"])
        posti.metti(c, quattro, p["piazza"])
        c.execute("UPDATE posti_negli_scatti SET messo_il = '2020-01-01T00:00:0' || (id % 10) || 'Z'")
        assert posti.per_id(c, p["cucina"])["coordinate_da"] == "foto"
        prima = _quadro(c)
        altro = {tabella: c.execute(f"SELECT * FROM {tabella}").fetchall()
                 for tabella in ("etichette", "persone_negli_scatti", "file_media")}
        scatti = c.execute("SELECT * FROM scatti").fetchall()

        esito = mosse.togli_dal_ramo(c, [uno_, due, quattro], p["casa"])
        assert esito["tolti"] == 2, "quello in piazza non sta nella casa"
        assert _dove(c, uno_) == [] == _dove(c, due)
        assert _dove(c, tre) == [p["cucina"]] and _dove(c, quattro) == [p["piazza"]]
        assert posti.per_id(c, p["cucina"])["latitudine"] is None, "resta una foto sola col GPS"
        assert [tuple(r) for r in c.execute("SELECT * FROM scatti")] == [tuple(r) for r in scatti]
        for tabella, righe in altro.items():
            assert [tuple(r) for r in c.execute(f"SELECT * FROM {tabella}")] == [
                tuple(r) for r in righe], tabella
        assert mosse.ultime(c)[0]["genere"] == mosse.TOLTO

        tornato = mosse.annulla(c, esito["mossa"])
        assert (tornato["genere"], tornato["rimessi"], tornato["rimasti"]) == (mosse.TOLTO, 2, 0)
        assert _quadro(c) == prima
        with pytest.raises(OperazioneNonPermessa):
            mosse.togli_dal_ramo(c, [quattro], p["casa"])


def test_annullare_il_togliere_non_tocca_le_foto_spostate_dopo(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        uno_, due, tre = _scatti(c, 3)
        for scatto in (uno_, due, tre):
            posti.metti(c, scatto, p["cucina"])
        esito = mosse.togli_dal_ramo(c, [uno_, due, tre], p["casa"])
        posti.metti(c, due, p["piazza"])
        posti.non_so(c, tre)
        tornato = mosse.annulla(c, esito["mossa"])
        assert (tornato["rimessi"], tornato["rimasti"]) == (1, 2)
        assert _dove(c, uno_) == [p["cucina"]]
        assert _dove(c, due) == [p["piazza"]]
        assert _dove(c, tre) == []
        assert c.execute("SELECT posto_non_so FROM scatti WHERE id = ?", (tre,)).fetchone()[0] == 1


def test_annulla_tutti_i_collegamenti_dal_piu_recente(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p, doppia, _, _ = _due_case(c)
        scatti = _scatti(c, 6)
        posti.metti(c, scatti[5], doppia)
        prima = _quadro(c)
        mosse.metti_tanti(c, scatti[:4], p["cucina"])
        mosse.metti_tanti(c, scatti[1:3], p["piazza"])
        mosse.non_so_tanti(c, [scatti[4]])
        unione = mosse.unisci(c, doppia, p["casa"])["mossa"]
        tolta = mosse.togli_dal_ramo(c, [scatti[5]], p["casa"])["mossa"]
        mosse.annulla(c, tolta)
    elenco = cliente.get("/api/luoghi/collegamenti").json()
    assert [(v["genere"], v["luogo"], v["scatti"]) for v in elenco["collegamenti"]] == [
        ("non_so", None, 1), ("luogo", "Piazza", 2), ("luogo", "Cucina", 4)]
    assert elenco["scatti"] == 5, "ogni scatto si conta una volta"
    esito = cliente.post("/api/luoghi/collegamenti/annulla",
                         data={"fino_a": elenco["collegamenti"][0]["id"]}).json()
    assert esito == {"mosse": 3, "rimessi": 5, "rimasti": 0}
    assert cliente.get("/api/luoghi/collegamenti").json() == {"collegamenti": [], "scatti": 0}
    with archivio_pieno.scrittura() as c:
        assert all(_dove(c, s) == [] for s in scatti[:5])
        assert posti.per_id(c, doppia)["stato"] == "cestino", "le unioni non si toccano"
        assert _dove(c, scatti[5]) == [p["casa"]]
        mosse.annulla(c, unione)
        assert _quadro(c) == prima
    assert cliente.post("/api/luoghi/collegamenti/annulla", data={"fino_a": 9999}).status_code >= 400


def test_annulla_tutti_lascia_cio_che_e_cambiato_dopo_e_i_nuovi(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        uno_, due, tre, quattro = _scatti(c, 4)
        mosse.metti_tanti(c, [uno_, due, tre], p["cucina"])
        posti.metti(c, due, p["piazza"])
        mosse.togli_dal_ramo(c, [tre], p["cucina"])
    visto = cliente.get("/api/luoghi/collegamenti").json()["collegamenti"][0]["id"]
    with archivio_pieno.scrittura() as c:
        dopo = mosse.metti_tanti(c, [quattro], p["piazza"])["mossa"]
    esito = cliente.post("/api/luoghi/collegamenti/annulla", data={"fino_a": visto}).json()
    assert esito == {"mosse": 1, "rimessi": 1, "rimasti": 2}
    with archivio_pieno.lettura() as c:
        assert _dove(c, uno_) == [] == _dove(c, tre)
        assert _dove(c, due) == [p["piazza"]] == _dove(c, quattro)
    assert [v["id"] for v in cliente.get("/api/luoghi/collegamenti").json()["collegamenti"]] == [dopo]


def test_si_vedono_tutti_i_collegamenti_anche_se_sono_tanti(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        scatto = _scatti(c, 1)[0]
        for numero in range(130):
            mosse.metti_tanti(c, [scatto], p["piazza"] if numero % 2 else p["casa"])
    elenco = cliente.get("/api/luoghi/collegamenti").json()
    assert len(elenco["collegamenti"]) == 130 and elenco["scatti"] == 1
    esito = cliente.post("/api/luoghi/collegamenti/annulla",
                         data={"fino_a": elenco["collegamenti"][0]["id"]}).json()
    assert esito == {"mosse": 130, "rimessi": 1, "rimasti": 0}
    with archivio_pieno.lettura() as c:
        assert _dove(c, scatto) == []


def test_dalla_pagina_togliere_e_annullare(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        uno_, due = _scatti(c, 2)
        posti.metti(c, uno_, p["cucina"])
        posti.metti(c, due, p["bagno"])
    togli = f"/api/luoghi/luogo/{p['casa']}/togli"
    esito = cliente.post(togli, data={"scatti": f"{uno_},{due}"}).json()
    assert esito["tolti"] == 2 and esito["mossa"]
    assert cliente.get(f"/api/luoghi/luogo/{p['casa']}/foto").json()["scatti"] == 0
    assert cliente.get("/api/luoghi/collegamenti").json()["collegamenti"] == []
    cliente.post("/api/luoghi/annulla", data={"mossa": esito["mossa"]})
    with archivio_pieno.lettura() as c:
        assert _dove(c, uno_) == [p["cucina"]] and _dove(c, due) == [p["bagno"]]
    assert cliente.post(togli, data={"scatti": ""}).status_code >= 400
    assert cliente.post(togli, data={"scatti": "a,b"}).status_code >= 400
    assert cliente.post("/api/luoghi/luogo/999999/togli", data={"scatti": str(uno_)}).status_code >= 400
