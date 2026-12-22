from __future__ import annotations

import random
import shutil

import pytest
from fastapi.testclient import TestClient

from officina.apprendimento import proposte
from officina.importazione import annulla, gruppi, scansione
from officina.importazione.motore import Motore


def _importa(archivio, cartelle):
    motore = Motore(archivio)
    motore.prepara(cartelle)
    assert motore.esegui().stato == "finita"


def _quanti(connessione, tabella):
    return connessione.execute(f"SELECT count(*) FROM {tabella}").fetchone()[0]


def test_annullare_toglie_gli_scatti_ma_non_gli_originali(archivio, tmp_path):
    from officina.finto import generatore

    generale = tmp_path / "generale"
    snap = tmp_path / "snap"
    generatore.genera(generale, quanti=6, seme=3, leggero=True)
    generatore.genera(snap, quanti=4, seme=9, leggero=True)
    copiati = sorted(p for p in generale.rglob("*") if p.is_file())[:2]
    for file in copiati:
        shutil.copy2(file, snap / f"copia_{file.name}")
    connessione = archivio.connessione
    scansione.aggiungi_cartella(connessione, generale)
    snap_id = scansione.aggiungi_cartella(connessione, snap, gruppi.trova_o_crea(connessione, "Snap"))
    connessione.commit()
    _importa(archivio, [generale])
    prima = _quanti(connessione, "scatti")
    _importa(archivio, [snap])
    assert _quanti(connessione, "scatti") > prima

    conto = annulla.conta(connessione, snap_id)
    assert conto.spariscono == _quanti(connessione, "scatti") - prima
    annulla.annulla(connessione, snap_id)
    connessione.commit()

    assert _quanti(connessione, "scatti") == prima
    assert connessione.execute(
        "SELECT count(*) FROM cartelle_sorgente WHERE id = ?", (snap_id,)).fetchone()[0] == 0
    assert all(file.exists() for file in snap.rglob("*"))
    assert connessione.execute(
        "SELECT count(*) FROM percorsi WHERE percorso LIKE ?", ("%copia_%",)).fetchone()[0] == 0


def test_il_doppione_tenuto_dalla_cartella_annullata_rimette_l_originale(archivio):
    from officina.archivio.database import adesso

    connessione = archivio.connessione
    connessione.execute("INSERT INTO cartelle_sorgente (id, percorso, aggiunta_il) VALUES (1, 'A', ?)", (adesso(),))
    connessione.execute("INSERT INTO cartelle_sorgente (id, percorso, aggiunta_il) VALUES (2, 'B', ?)", (adesso(),))
    for numero, cartella, fuori in ((1, 1, 1), (2, 2, 0)):
        connessione.execute("INSERT INTO scatti (id, genere, creato_il, fuori_archivio) VALUES (?, 'foto', ?, ?)",
                            (numero, adesso(), fuori))
        connessione.execute(
            "INSERT INTO file_media (id, impronta, dimensione, genere, scatto_id, ruolo, aggiunto_il) "
            "VALUES (?, ?, 1, 'immagine', ?, 'principale', ?)", (numero, f"i{numero}", numero, adesso()))
        connessione.execute(
            "INSERT INTO percorsi (file_id, cartella_id, percorso, nome, visto_il) VALUES (?, ?, ?, 'x', ?)",
            (numero, cartella, f"{cartella}/x{numero}", adesso()))
    connessione.execute(
        "INSERT INTO doppioni_decisi (firma, scelta, tenuto_id, messi_fuori, deciso_il) "
        "VALUES ('f', 'tenuto', 2, '1', ?)", (adesso(),))

    annulla.annulla(connessione, 2)

    assert connessione.execute("SELECT fuori_archivio FROM scatti WHERE id = 1").fetchone()[0] == 0
    assert connessione.execute("SELECT count(*) FROM scatti WHERE id = 2").fetchone()[0] == 0
    assert connessione.execute("SELECT count(*) FROM doppioni_decisi").fetchone()[0] == 0


def test_il_gruppo_scelto_resta_ovunque(archivio, tmp_path):
    from officina.web import server
    from officina.web.strade import comune

    comune.bottega = proposte.Bottega()
    cliente = TestClient(server.app, client=("127.0.0.1", 51000))
    gruppo_id = gruppi.trova_o_crea(archivio.connessione, "Snap")
    archivio.connessione.commit()
    cartella = tmp_path / "nuova"
    cartella.mkdir()
    cliente.post("/importazione/cartella", data={"percorso": str(cartella), "gruppo": str(gruppo_id)},
                 follow_redirects=False)
    assert gruppi.scelto(archivio.connessione, "intelligenza") == gruppo_id
    assert gruppi.scelto(archivio.connessione, "etichetta") == gruppo_id
    pagina = cliente.get("/importazione").text
    domanda = pagina.split("data-chiedi-gruppo", 1)[1].split("</dialog>", 1)[0]
    assert f'<input type="radio" name="gruppo" value="{gruppo_id}" checked>' in domanda
    assert domanda.count(" checked>") == 1
    assert '<span>Gruppo Snap</span>' in pagina.split('id="cartelle"', 1)[1]


def test_piu_gruppi_di_persone_si_uniscono_in_uno(archivio):
    from officina.modello import persone
    from officina.web import server
    from officina.web.strade import comune

    comune.bottega = proposte.Bottega()
    cliente = TestClient(server.app, client=("127.0.0.1", 51000))
    connessione = archivio.connessione
    meta, uno, due = (persone.crea(connessione) for _ in range(3))
    connessione.commit()
    risposta = cliente.post("/persone/unisci", data={"gruppi": [str(uno), str(due), str(meta)],
                                                     "verso": str(meta)}, follow_redirects=False)
    assert risposta.status_code == 303
    stati = dict(connessione.execute("SELECT id, stato FROM persone").fetchall())
    assert stati[uno] == stati[due] == "congelata"
    assert stati[meta] != "congelata"


def test_unisci_i_gruppi_sta_accanto_a_dai_i_nomi(archivio):
    from officina.modello import persone
    from officina.web import server
    from officina.web.strade import comune

    comune.bottega = proposte.Bottega()
    cliente = TestClient(server.app, client=("127.0.0.1", 51000))
    connessione = archivio.connessione
    for _ in range(2):
        persone.crea(connessione)
    connessione.commit()
    pagina = cliente.get("/persone").text
    assert "data-unisci-via" in pagina
    assert "pe-barra-unisci" in pagina
    assert "unisci_persone.js" in pagina
    assert "pe-unisci-dentro" not in pagina


def _cartelle_a_caso(connessione, seme: int) -> None:
    import random

    caso = random.Random(seme)
    quando = "2026-01-01T00:00:00Z"
    cartelle = [connessione.execute(
        "INSERT INTO cartelle_sorgente (percorso, aggiunta_il, attiva) VALUES (?, ?, ?)",
        (f"D:/caso{seme}/{n}", quando, caso.choice((0, 1)))).lastrowid
        for n in range(caso.randint(1, 7))]
    scatti = [connessione.execute(
        "INSERT INTO scatti (genere, creato_il) VALUES ('foto', ?)", (quando,)).lastrowid
        for _ in range(caso.randint(5, 60))]
    numero = 0
    for indice in range(caso.randint(5, 120)):
        scatto = None if caso.random() < 0.1 else caso.choice(scatti)
        file_id = connessione.execute(
            "INSERT INTO file_media (impronta, dimensione, genere, scatto_id, aggiunto_il) "
            "VALUES (?, 1, 'immagine', ?, ?)", (f"caso{seme}-{indice}", scatto, quando)).lastrowid
        for _ in range(caso.choice((0, 1, 1, 1, 2, 3))):
            numero += 1
            connessione.execute(
                "INSERT INTO percorsi (file_id, cartella_id, percorso, nome, visto_il) "
                "VALUES (?, ?, ?, 'x', ?)",
                (file_id, None if caso.random() < 0.1 else caso.choice(cartelle),
                 f"D:/caso{seme}/p{numero}", quando))


def test_i_conti_di_tutte_le_cartelle_insieme_sono_quelli_di_una_alla_volta(archivio):
    connessione = archivio.connessione
    for seme in range(25):
        _cartelle_a_caso(connessione, seme)
    insieme = annulla.conti(connessione)
    quali = [riga[0] for riga in connessione.execute("SELECT id FROM cartelle_sorgente")]
    assert sorted(insieme) == sorted(quali)
    for cartella_id in quali:
        assert insieme[cartella_id] == annulla.conta(connessione, cartella_id)
    assert any(conto.spariscono for conto in insieme.values())
    assert any(conto.restano for conto in insieme.values())


def test_i_conti_ricordati_cambiano_appena_cambia_l_archivio(archivio):
    connessione = archivio.connessione
    _cartelle_a_caso(connessione, 3)
    prima = annulla.conti(connessione)
    di_nuovo = annulla.conti(connessione)
    assert di_nuovo == prima and di_nuovo is not prima
    for conto in di_nuovo.values():
        conto.file = -1
    assert annulla.conti(connessione) == prima
    with archivio.lettura() as lettore:
        assert annulla.conti(lettore) == prima
    _cartelle_a_caso(connessione, 4)
    dopo = annulla.conti(connessione)
    assert dopo == annulla._conti_da_capo(connessione)
    assert dopo != prima
    with archivio.lettura() as lettore:
        assert annulla.conti(lettore) == dopo


UNA_ALLA_VOLTA = (
    "SELECT p.cartella_id, count(DISTINCT f.scatto_id) AS scatti, count(DISTINCT f.id) AS file "
    "FROM percorsi p JOIN file_media f ON f.id = p.file_id "
    "WHERE p.cartella_id IS NOT NULL GROUP BY p.cartella_id")
SPARISCONO = (
    annulla.PER_FILE + "SELECT sola, count(*) AS quanti FROM (SELECT min(pf.sola) AS sola "
    "FROM file_media f LEFT JOIN per_file pf ON pf.file_id = f.id WHERE f.scatto_id IS NOT NULL "
    "GROUP BY f.scatto_id HAVING count(*) = count(pf.sola) "
    "AND min(pf.sola) = max(pf.sola)) GROUP BY sola")


@pytest.mark.parametrize("seme", range(6))
def test_i_conti_in_una_passata_sono_quelli_del_database(archivio, seme):
    caso = random.Random(seme)
    with archivio.scrittura() as connessione:
        connessione.executemany(
            "INSERT INTO cartelle_sorgente (id, percorso, attiva, aggiunta_il) "
            "VALUES (?, ?, 1, '2026')", [(100 + n, f"/c{seme}/{n}") for n in range(4)])
        scatti = [connessione.execute(
            "INSERT INTO scatti (genere, origine_data, creato_il) VALUES ('foto', 'exif', '2026')"
            ).lastrowid for _ in range(60)]
        for numero in range(150):
            file_id = connessione.execute(
                "INSERT INTO file_media (impronta, dimensione, genere, scatto_id, aggiunto_il) "
                "VALUES (?, 1, 'immagine', ?, '2026')",
                (f"{seme}-{numero}", caso.choice([None, *scatti]))).lastrowid
            for copia in range(caso.choice([0, 1, 1, 1, 2, 3])):
                connessione.execute(
                    "INSERT INTO percorsi (file_id, percorso, nome, cartella_id, presente, "
                    "visto_il) VALUES (?, ?, 'x', ?, 1, '2026')",
                    (file_id, f"/{seme}/{numero}/{copia}",
                     caso.choice([None, 100, 100, 101, 102])))
        voluti = {riga["cartella_id"]: [riga["scatti"], riga["file"], 0]
                  for riga in connessione.execute(UNA_ALLA_VOLTA)}
        for riga in connessione.execute(SPARISCONO):
            voluti[riga["sola"]][2] = riga["quanti"]
        assert any(via for _, _, via in voluti.values())
        assert annulla._numeri_delle_cartelle(connessione) == {
            cartella: tuple(numeri) for cartella, numeri in voluti.items()}
