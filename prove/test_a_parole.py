from __future__ import annotations

import pytest

from officina import ricerca
from officina.modello import frasi, nodi
from officina.modello import impronte as magazzino
from officina.parole import a_parole

VETTORI = {
    "frase salto": [1.0, 0.0, 0.0, 0.0],
    "frase corda": [0.8, 0.0, 0.6, 0.0],
    "frase punta": [0.0, 1.0, 0.0, 0.0],
    "frase nuova contro": [0.0, 0.0, 0.0, 1.0],
}


@pytest.fixture
def finto(archivio, monkeypatch):
    chiesti = []

    def parole(nome, cartella, modi):
        chiesti.append(tuple(modi))
        return [VETTORI[m] for m in modi]

    monkeypatch.setattr(a_parole, "_modello", lambda c, m: ("finto", "1", ""))
    monkeypatch.setattr(a_parole, "_riscritte", lambda cartella, testi: [[t] for t in testi])
    monkeypatch.setattr(ricerca, "_parole_in_vettori", parole)
    connessione = archivio.connessione
    padre = nodi.crea(connessione, "nodo_sport")
    idea = nodi.crea(connessione, "nodo_idea", padre)
    figli = {n: nodi.crea(connessione, n, idea) for n in ("nodo_uno", "nodo_due", "nodo_tre")}
    for nome, volte in (("nodo_uno", "1"), ("nodo_due", "2"), ("nodo_tre", "3 o più")):
        frasi.metti_le_volte(connessione, figli[nome], volte)
    frasi.aggiungi(connessione, idea, "frase salto")
    frasi.aggiungi(connessione, idea, "frase corda")
    frasi.aggiungi(connessione, idea, "frase punta", contro=True)
    connessione.commit()
    return connessione, idea, figli, chiesti


def _proposta(connessione, scatto, idea, *altro, **chiavi):
    a_parole.prepara(connessione, "", idea)
    return a_parole.proposta(connessione, "", scatto, idea, *altro, **chiavi)


def _scatto(connessione, *fotogrammi, genere="foto"):
    connessione.execute("INSERT INTO scatti (genere, origine_data, creato_il) "
                        "VALUES (?, 'assente', '2026-01-01T00:00:00')", (genere,))
    scatto_id = connessione.execute("SELECT max(id) FROM scatti").fetchone()[0]
    for numero, valori in enumerate(fotogrammi):
        magazzino.scrivi(connessione, scatto_id, None, "finto", "1", "intera", "intera", None,
                         valori, fotogramma=numero, istante_ms=numero * 100)
    return scatto_id


def test_somiglia_alla_frase_e_la_propone(finto):
    connessione, idea, _, chiesti = finto
    scatto = _scatto(connessione, [0.9, 0.1, 0.1, 0.0])
    dati = _proposta(connessione, scatto, idea)
    assert dati["stato"] == "pronta"
    assert dati["propone"] is True
    assert dati["frase"] == "frase salto"
    assert dati["incerta"] is True
    assert dati["imparata"] is False
    assert len(chiesti) == 3
    _proposta(connessione, scatto, idea)
    assert len(chiesti) == 3


def test_somiglia_di_piu_al_non_e(finto):
    connessione, idea, _, _ = finto
    scatto = _scatto(connessione, [0.3, 1.0, 0.0, 0.0])
    dati = _proposta(connessione, scatto, idea)
    assert dati["propone"] is False
    assert dati["frase_contro"] == "frase punta"


def test_nel_video_conta_il_quarto_migliore_non_un_fotogramma_solo(finto):
    connessione, idea, _, _ = finto
    lampo = _scatto(connessione, [0, 0, 0, 1], [0, 0, 0, 1], [0, 0, 0, 1], [0, 0, 0, 1],
                    [0, 0, 0, 1], [0, 0, 0, 1], [0, 0, 0, 1], [1, 0, 0, 0], genere="video")
    dati = _proposta(connessione, lampo, idea)
    assert dati["simile"] == pytest.approx(0.5)
    lunghe = [[0, 0, 0, 1]] * 4 + [[1, 0, 0, 0]] * 4
    tanto = _scatto(connessione, *lunghe, genere="video")
    assert _proposta(connessione, tanto, idea)["simile"] == pytest.approx(1.0)
    poco = _scatto(connessione, *([[0, 0, 0, 1]] * 7 + [[0.05, 0, 0, 1]]), genere="video")
    assert _proposta(connessione, poco, idea)["simile"] < 0.06


def test_senza_frasi_e_senza_impronte(finto):
    connessione, idea, figli, _ = finto
    scatto = _scatto(connessione)
    assert _proposta(connessione, scatto, figli["nodo_uno"])["stato"] == "senza_frasi"
    assert _proposta(connessione, scatto, idea)["stato"] == "senza_impronte"


def test_la_soglia_si_impara_dalle_risposte():
    assert a_parole.soglia_imparata([])["soglia"] == a_parole.SOGLIA_DI_PARTENZA
    assert a_parole.soglia_imparata([(0.2, True), (0.1, False)])["imparata"] is False
    soglia = a_parole.soglia_imparata([(0.20, True), (0.18, True), (0.08, False), (0.10, False)])
    assert soglia["imparata"] is True
    assert 0.10 < soglia["soglia"] < 0.18
    assert (soglia["da"], soglia["a"]) == (0.10, 0.18)


def test_la_soglia_con_risposte_mescolate_sbaglia_il_meno_possibile():
    risposte = [(0.30, True), (0.25, True), (0.12, True), (0.15, False), (0.05, False), (0.04, False)]
    soglia = a_parole.soglia_imparata(risposte)
    errori = sum((p >= soglia["soglia"]) != giusta for p, giusta in risposte)
    assert errori == 1
    assert soglia["da"] <= soglia["a"]


def test_le_risposte_fanno_imparare_la_soglia_e_tolgono_il_dubbio(finto):
    connessione, idea, _, _ = finto
    for valori, giusta in (([1, 0, 0, 0], True), ([0.9, 0, 0.1, 0.4], True),
                           ([0.1, 0, 0, 1], False), ([0.2, 0, 0, 1], False)):
        a_parole.rispondi(connessione, _scatto(connessione, valori), idea, giusta)
    nuovo = _scatto(connessione, [1, 0, 0, 0.05])
    dati = _proposta(connessione, nuovo, idea)
    assert dati["imparata"] is True
    assert dati["propone"] is True
    assert dati["incerta"] is False
    assert dati["risposte"] == 4


def test_un_no_col_perche_diventa_una_frase_contro(finto):
    connessione, idea, _, _ = finto
    scatto = _scatto(connessione, [1, 0, 0, 0])
    a_parole.rispondi(connessione, scatto, idea, False, perche_no="frase nuova contro")
    assert "frase nuova contro" in [f["testo"] for f in frasi.del_nodo(connessione, idea)["no"]]
    dati = _proposta(connessione, scatto, idea)
    assert dati["risposta"] == {"giusta": False, "volte": None, "segni": None}


def test_rispondere_due_volte_tiene_l_ultima(finto):
    connessione, idea, figli, _ = finto
    scatto = _scatto(connessione, [1, 0, 0, 0])
    a_parole.rispondi(connessione, scatto, idea, False)
    fatto = a_parole.rispondi(connessione, scatto, idea, True, volte_ia=3, volte_giuste=2,
                              segni=[3000, 700])
    assert fatto["figlio"] == figli["nodo_due"]
    righe = connessione.execute("SELECT giusta, volte_giuste, segni FROM risposte_a_parole").fetchall()
    assert [tuple(r) for r in righe] == [(1, 2, "[700, 3000]")]


def test_numeri_impossibili_no(finto):
    from officina.errori import OperazioneNonPermessa

    connessione, idea, _, _ = finto
    scatto = _scatto(connessione, [1, 0, 0, 0])
    with pytest.raises(OperazioneNonPermessa):
        a_parole.rispondi(connessione, scatto, idea, True, volte_giuste=-1)
    with pytest.raises(OperazioneNonPermessa):
        a_parole.rispondi(connessione, 999999, idea, True)


def _video_con_salti(connessione, scatto, idea, salti):
    connessione.execute("INSERT INTO file_media (impronta, dimensione, genere, scatto_id, ruolo, aggiunto_il) "
                        "VALUES (?, 1, 'video', ?, 'principale', '2026-01-01T00:00:00')", (f"v{scatto}", scatto))
    file_id = connessione.execute("SELECT max(id) FROM file_media").fetchone()[0]
    for numero in range(180):
        t = round(numero * 1000 / 30)
        su = 0.0
        for centro in salti:
            u = (t / 1000 - centro) / 0.15
            if abs(u) < 1:
                su = max(su, 0.075 * (1 - u * u))
        connessione.execute(
            "INSERT INTO sagome (scatto_id, file_id, fotogramma, istante_ms, nodo_id, maschera, x, y, w, h, "
            "area, come, creata_il, cambiata_il) VALUES (?, ?, ?, ?, ?, x'00', 0.4, ?, 0.2, 0.5, 0.1, "
            "'seguita', '2026', '2026')", (scatto, file_id, numero, t, idea, 0.4 - su))
    return file_id


def test_nel_video_conta_le_volte_e_sceglie_il_figlio(finto):
    connessione, idea, figli, _ = finto
    frasi.conta_le_volte(connessione, idea, True)
    scatto = _scatto(connessione, [1, 0, 0, 0], genere="video")
    file_id = _video_con_salti(connessione, scatto, idea, (1, 2.5, 4))
    dati = _proposta(connessione, scatto, idea, file_id, video=True)
    assert dati["volte"]["volte"] == 3
    assert dati["volte"]["figlio"] == figli["nodo_tre"]
    assert len(dati["volte"]["istanti_ms"]) == 3
    assert dati["persone"] == 0


def test_senza_la_persona_seguita_non_conta(finto):
    connessione, idea, _, _ = finto
    frasi.conta_le_volte(connessione, idea, True)
    scatto = _scatto(connessione, [1, 0, 0, 0], genere="video")
    dati = _proposta(connessione, scatto, idea, 12345, video=True)
    assert dati["volte"] == {"stato": "senza_persona"}


def test_le_volte_corrette_insegnano_il_salto(finto, monkeypatch):
    connessione, idea, _, _ = finto
    frasi.conta_le_volte(connessione, idea, True)
    viste = []
    monkeypatch.setattr(a_parole.contatore, "impara_il_salto", lambda esempi: viste.append(esempi) or 0.04)
    vecchio = _scatto(connessione, [1, 0, 0, 0], genere="video")
    vecchio_file = _video_con_salti(connessione, vecchio, idea, (1, 3))
    a_parole.rispondi(connessione, vecchio, idea, True, file_id=vecchio_file, volte_ia=2, volte_giuste=2)
    nuovo = _scatto(connessione, [1, 0, 0, 0], genere="video")
    nuovo_file = _video_con_salti(connessione, nuovo, idea, (2,))
    _proposta(connessione, nuovo, idea, nuovo_file, video=True)
    assert [giuste for _, giuste in viste[-1]] == [2]
    assert len(viste[-1][0][0]) == 180


def test_senza_il_modello_di_lingua_le_frasi_restano_come_sono(tmp_path):
    from officina.lingua.riformulatore import forme_fisse

    fuori = a_parole._riscritte(tmp_path, ["frase  salto", "frase corda"])
    assert fuori == [list(forme_fisse("frase  salto").modi), list(forme_fisse("frase corda").modi)]
    assert a_parole._riscritte(tmp_path, []) == []


@pytest.fixture
def cliente(archivio_misurabile, monkeypatch):
    from fastapi.testclient import TestClient

    from officina.apprendimento import proposte
    from officina.web import server
    from officina.web.strade import comune

    monkeypatch.setattr(a_parole, "_modello", lambda c, m: ("finto", "1", ""))
    monkeypatch.setattr(a_parole, "_riscritte", lambda cartella, testi: [[t] for t in testi])
    monkeypatch.setattr(ricerca, "_parole_in_vettori", lambda nome, cartella, modi: [VETTORI[m] for m in modi])
    comune.bottega = proposte.Bottega()
    return TestClient(server.app, client=("127.0.0.1", 51000))


def test_le_strade_a_parole(cliente, archivio_misurabile):
    connessione = archivio_misurabile.connessione
    padre = nodi.crea(connessione, "nodo_strada")
    idea = nodi.crea(connessione, "nodo_strada_idea", padre)
    uno = nodi.crea(connessione, "nodo_strada_uno", idea)
    frasi.metti_le_volte(connessione, uno, "1")
    frasi.aggiungi(connessione, idea, "frase salto")
    scatto = _scatto(connessione, [1, 0, 0, 0])
    connessione.commit()

    dati = cliente.get(f"/api/parole/{scatto}/{idea}").json()
    assert dati["stato"] == "pronta"
    assert dati["propone"] is True
    assert connessione.execute("SELECT count(*) FROM vettori_delle_frasi").fetchone()[0] == 1

    fatto = cliente.post(f"/api/parole/{scatto}/{idea}/risposta",
                         json={"giusta": True, "volte_ia": 1, "volte_giuste": 1, "segni": [500]}).json()
    assert fatto["figlio"] == uno
    dati = cliente.get(f"/api/parole/{scatto}/{idea}").json()
    assert dati["risposta"] == {"giusta": True, "volte": 1, "segni": [500]}


@pytest.mark.parametrize("corpo", [
    {"giusta": "si"}, {"giusta": True, "volte_giuste": -2}, {"giusta": True, "segni": "tre"},
    {"giusta": False, "perche_no": 3}, {"giusta": True, "volte_ia": 1.5}, [1, 2],
])
def test_le_risposte_sbagliate_si_rifiutano(cliente, archivio_misurabile, corpo):
    connessione = archivio_misurabile.connessione
    idea = nodi.crea(connessione, "nodo_rifiuto")
    scatto = _scatto(connessione, [1, 0, 0, 0])
    connessione.commit()
    risposta = cliente.post(f"/api/parole/{scatto}/{idea}/risposta", json=corpo)
    assert 400 <= risposta.status_code < 500
    assert connessione.execute("SELECT count(*) FROM risposte_a_parole").fetchone()[0] == 0


def test_le_tue_etichette_insegnano_anche_loro(finto):
    from officina.modello import etichette

    connessione, idea, figli, _ = finto
    for valori in ([1, 0, 0, 0], [0.9, 0, 0.1, 0.3]):
        etichette.metti(connessione, _scatto(connessione, valori), figli["nodo_due"], "si", "utente")
    for valori in ([0.1, 0, 0, 1], [0.15, 0, 0, 1]):
        etichette.metti(connessione, _scatto(connessione, valori), idea, "no", "utente")
    etichette.metti(connessione, _scatto(connessione, [0, 0, 0, 1]), idea, "si", "sistema")
    dati = _proposta(connessione, _scatto(connessione, [1, 0, 0, 0.02]), idea)
    assert dati["imparata"] is True
    assert dati["risposte"] == 4


def test_la_soglia_ricordata_cambia_con_una_nuova_risposta(finto):
    connessione, idea, _, _ = finto
    for valori, giusta in (([1, 0, 0, 0], True), ([0.9, 0, 0.1, 0.4], True),
                           ([0.1, 0, 0, 1], False)):
        a_parole.rispondi(connessione, _scatto(connessione, valori), idea, giusta)
    nuovo = _scatto(connessione, [1, 0, 0, 0.05])
    assert _proposta(connessione, nuovo, idea)["imparata"] is False
    a_parole.rispondi(connessione, _scatto(connessione, [0.2, 0, 0, 1]), idea, False)
    assert _proposta(connessione, nuovo, idea)["imparata"] is True


def test_le_proposte_dello_scatto_saltano_quelle_gia_decise(finto):
    connessione, idea, _, _ = finto
    altra = nodi.crea(connessione, "nodo_altra")
    frasi.aggiungi(connessione, altra, "frase corda")
    spenta = nodi.crea(connessione, "nodo_spento")
    frasi.aggiungi(connessione, spenta, "frase salto")
    nodi.cambia_stato(connessione, spenta, "congelato")
    for nodo in (idea, altra):
        a_parole.prepara(connessione, "", nodo)
    scatto = _scatto(connessione, [1, 0, 0, 0])
    fuori = a_parole.proposte_dello_scatto(connessione, "", scatto, set())
    assert [voce["nodo_id"] for voce in fuori] == [idea, altra]
    assert fuori[0]["frase"] == "frase salto"
    assert [v["nodo_id"] for v in a_parole.proposte_dello_scatto(connessione, "", scatto, {idea})] == [altra]
    assert a_parole.proposte_dello_scatto(connessione, "", _scatto(connessione, [0, 1, 0, 0]), set()) == []
