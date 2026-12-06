from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from officina.apprendimento import proposte
from officina.errori import OperazioneNonPermessa
from officina.modello import frasi, nodi


@pytest.mark.parametrize("scritto, da, a", [
    ("3", 3, 3), (" 12 ", 12, 12), ("2 o più", 2, None), ("2 o piu", 2, None),
    ("2+", 2, None), ("da 2 a 4", 2, 4), ("2-4", 2, 4), ("2 a 4", 2, 4),
    ("0", 0, 0), ("", None, None), ("   ", None, None),
])
def test_le_volte_si_leggono(scritto, da, a):
    volte = frasi.leggi_le_volte(scritto)
    assert (volte.da, volte.a) == (da, a)


@pytest.mark.parametrize("scritto", ["tre", "4-2", "1000", "2 o meno", "-1"])
def test_le_volte_sbagliate_si_spiegano(scritto):
    with pytest.raises(OperazioneNonPermessa):
        frasi.leggi_le_volte(scritto)


def test_le_volte_contengono_il_numero_giusto():
    assert frasi.Volte(2, None).contiene(7)
    assert not frasi.Volte(2, None).contiene(1)
    assert frasi.Volte(3, 3).contiene(3)
    assert not frasi.Volte(3, 3).contiene(4)
    assert not frasi.Volte(None, None).contiene(0)
    assert frasi.Volte(2, None).a_parole() == "2 o più"
    assert frasi.Volte(2, 4).a_parole() == "da 2 a 4"


@pytest.fixture
def saltare(archivio):
    connessione = archivio.connessione
    sport = nodi.crea(connessione, "nodo_sport")
    idea = nodi.crea(connessione, "nodo_idea", sport)
    figli = {nome: nodi.crea(connessione, nome, idea)
             for nome in ("nodo_uno", "nodo_due", "nodo_tre", "nodo_tanti")}
    connessione.commit()
    return connessione, sport, idea, figli


def test_frasi_a_favore_e_contro_restano_separate(saltare):
    connessione, _, idea, _ = saltare
    frasi.aggiungi(connessione, idea, "  frase   uno ")
    frasi.aggiungi(connessione, idea, "frase due")
    frasi.aggiungi(connessione, idea, "frase contro", contro=True)
    dati = frasi.del_nodo(connessione, idea)
    assert [f["testo"] for f in dati["si"]] == ["frase uno", "frase due"]
    assert [f["testo"] for f in dati["no"]] == ["frase contro"]
    assert frasi.con_le_frasi(connessione) == {idea}


def test_la_stessa_frase_non_si_ripete(saltare):
    connessione, _, idea, _ = saltare
    prima = frasi.aggiungi(connessione, idea, "frase uno")
    dopo = frasi.aggiungi(connessione, idea, "frase  uno")
    assert prima == dopo
    assert len(frasi.del_nodo(connessione, idea)["si"]) == 1


def test_frasi_vuote_o_troppo_lunghe_no(saltare):
    connessione, _, idea, _ = saltare
    with pytest.raises(OperazioneNonPermessa):
        frasi.aggiungi(connessione, idea, "   ")
    with pytest.raises(OperazioneNonPermessa):
        frasi.aggiungi(connessione, idea, "x" * (frasi.LUNGHEZZA_MASSIMA + 1))


def test_un_nodo_ha_un_tetto_di_frasi(saltare):
    connessione, _, idea, _ = saltare
    for numero in range(frasi.FRASI_MASSIME):
        frasi.aggiungi(connessione, idea, f"frase {numero}")
    with pytest.raises(OperazioneNonPermessa):
        frasi.aggiungi(connessione, idea, "una di troppo")


def test_il_figlio_giusto_e_quello_piu_stretto(saltare):
    connessione, _, idea, figli = saltare
    frasi.metti_le_volte(connessione, figli["nodo_uno"], "1")
    frasi.metti_le_volte(connessione, figli["nodo_due"], "2")
    frasi.metti_le_volte(connessione, figli["nodo_tre"], "3")
    frasi.metti_le_volte(connessione, figli["nodo_tanti"], "2 o più")
    assert frasi.il_figlio_per(connessione, idea, 1) == figli["nodo_uno"]
    assert frasi.il_figlio_per(connessione, idea, 2) == figli["nodo_due"]
    assert frasi.il_figlio_per(connessione, idea, 3) == figli["nodo_tre"]
    assert frasi.il_figlio_per(connessione, idea, 9) == figli["nodo_tanti"]
    assert frasi.il_figlio_per(connessione, idea, 0) is None


def test_un_figlio_archiviato_non_si_propone(saltare):
    connessione, _, idea, figli = saltare
    frasi.metti_le_volte(connessione, figli["nodo_tre"], "3")
    nodi.cambia_stato(connessione, figli["nodo_tre"], "congelato")
    assert frasi.il_figlio_per(connessione, idea, 3) is None


def test_la_cima_non_ha_le_volte(saltare):
    connessione, sport, _, _ = saltare
    with pytest.raises(OperazioneNonPermessa):
        frasi.metti_le_volte(connessione, sport, "3")


def test_cancellare_il_nodo_cancella_le_frasi(saltare):
    connessione, _, idea, _ = saltare
    frasi.aggiungi(connessione, idea, "frase uno")
    connessione.execute("DELETE FROM nodi WHERE genitore_id = ?", (idea,))
    connessione.execute("DELETE FROM nodi WHERE id = ?", (idea,))
    assert connessione.execute("SELECT count(*) FROM frasi_dei_nodi").fetchone()[0] == 0


def test_copiare_il_ramo_porta_frasi_e_volte(saltare):
    connessione, _, idea, figli = saltare
    frasi.aggiungi(connessione, idea, "frase uno")
    frasi.aggiungi(connessione, idea, "frase contro", contro=True)
    frasi.conta_le_volte(connessione, idea, True)
    frasi.metti_le_volte(connessione, figli["nodo_tanti"], "2 o più")
    altrove = nodi.crea(connessione, "nodo_altrove")
    copia = nodi.copia_ramo(connessione, idea, altrove)
    dati = frasi.del_nodo(connessione, copia)
    assert [f["testo"] for f in dati["si"]] == ["frase uno"]
    assert [f["testo"] for f in dati["no"]] == ["frase contro"]
    assert dati["conta_le_volte"] is True
    assert {f["nome"]: f["volte"] for f in dati["figli"]}["nodo_tanti"] == "2 o più"
    assert len(frasi.del_nodo(connessione, idea)["si"]) == 1


def test_unire_porta_le_frasi_nel_nodo_che_resta(saltare):
    connessione, sport, idea, _ = saltare
    altro = nodi.crea(connessione, "nodo_altro", sport)
    frasi.aggiungi(connessione, idea, "frase uno")
    frasi.aggiungi(connessione, altro, "frase uno")
    frasi.aggiungi(connessione, altro, "frase due")
    frasi.conta_le_volte(connessione, altro, True)
    nodi.unisci(connessione, altro, idea)
    dati = frasi.del_nodo(connessione, idea)
    assert sorted(f["testo"] for f in dati["si"]) == ["frase due", "frase uno"]
    assert dati["conta_le_volte"] is True
    assert frasi.del_nodo(connessione, altro)["si"] == []


@pytest.fixture
def cliente(archivio_misurabile):
    from officina.web import server
    from officina.web.strade import comune

    comune.bottega = proposte.Bottega()
    return TestClient(server.app, client=("127.0.0.1", 51000))


def test_le_strade_delle_frasi(cliente, archivio_misurabile):
    connessione = archivio_misurabile.connessione
    padre = nodi.crea(connessione, "nodo_strade")
    figlio = nodi.crea(connessione, "nodo_strade_figlio", padre)
    connessione.commit()

    dati = cliente.post(f"/api/albero/nodo/{padre}/frasi", data={"testo": "frase uno"}).json()
    assert [f["testo"] for f in dati["si"]] == ["frase uno"]
    dati = cliente.post(f"/api/albero/nodo/{padre}/frasi",
                        data={"testo": "frase contro", "contro": "1"}).json()
    assert [f["testo"] for f in dati["no"]] == ["frase contro"]
    dati = cliente.post(f"/api/albero/nodo/{padre}/conta-le-volte", data={"acceso": "1"}).json()
    assert dati["conta_le_volte"] is True
    dati = cliente.post(f"/api/albero/nodo/{figlio}/volte", data={"volte": "2 o più"}).json()
    assert dati["nodo_id"] == padre
    assert dati["figli"][0]["volte"] == "2 o più"
    frase = dati["si"][0]["id"]
    dati = cliente.post(f"/api/albero/nodo/{padre}/frasi/{frase}/togli").json()
    assert dati["si"] == []

    forma = {n["id"]: n for n in cliente.get("/api/albero").json()["nodi"]}
    assert forma[padre]["idea"] is False
    assert forma[figlio]["volte"] == "2 o più"
    cliente.post(f"/api/albero/nodo/{padre}/frasi", data={"testo": "frase due"})
    forma = {n["id"]: n for n in cliente.get("/api/albero").json()["nodi"]}
    assert forma[padre]["idea"] is True


def test_un_numero_sbagliato_non_cambia_niente(cliente, archivio_misurabile):
    connessione = archivio_misurabile.connessione
    padre = nodi.crea(connessione, "nodo_numero")
    figlio = nodi.crea(connessione, "nodo_numero_figlio", padre)
    connessione.commit()
    cliente.post(f"/api/albero/nodo/{figlio}/volte", data={"volte": "3"})
    risposta = cliente.post(f"/api/albero/nodo/{figlio}/volte", data={"volte": "tre"})
    assert risposta.status_code >= 400
    assert nodi.per_id(connessione, figlio)["volte_da"] == 3
