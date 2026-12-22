from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from officina import forziere
from officina.archivio import accesso, motore
from officina.errori import ErroreOfficina
from officina.sicuro import cache_cifrata, sempre

pytest.importorskip("sqlcipher3")

PAROLA = "tre parole che ricordo"
ALTRA = "quattro parole nuove davvero"
MINIATURA = b"\xff\xd8\xff\xe0" + b"SEGRETO_miniatura" * 200
TESTE_LEGGIBILI = (b"SQLite format 3", b"\xff\xd8\xff", b"\x89PNG", b"GIF8", b"RIFF")


class Spina(BaseException):
    pass


@pytest.fixture
def casa(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(tmp_path / "archivio"))
    accesso.chiudi(con_copia=False)
    yield tmp_path / "archivio"
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()


def _riempi(nome_nodo: str = "SEGRETO_nodo", miniatura: str = "ab/una.avif"):
    from officina.modello import nodi

    archivio = accesso.apri("finto")
    nodi.crea(archivio.connessione, nome_nodo, None)
    archivio.connessione.commit()
    archivio.scrivi_miniatura(miniatura, MINIATURA)
    dove = archivio.dove
    accesso.chiudi(con_copia=True)
    return dove


def _nomi(archivio) -> list[str]:
    from officina.modello import nodi

    return sorted(r["nome"] for r in nodi.elenco(archivio.connessione))


def _leggibili(radice: Path) -> list[str]:
    trovati = []
    for file in sorted(radice.parent.rglob("*")):
        if not file.is_file():
            continue
        dati = file.read_bytes()
        if b"SEGRETO" in dati:
            trovati.append(f"{file}: parola segreta")
        if dati.startswith(TESTE_LEGGIBILI) or dati[4:12] in (b"ftypavif", b"ftypheic"):
            trovati.append(f"{file}: si legge")
    return trovati


def _acceso(casa) -> forziere.Forziere:
    dove = _riempi()
    cassa = forziere.Forziere(dove)
    cassa.accendi(PAROLA)
    assert cassa.sempre_cifrato
    return cassa


def test_acceso_niente_si_legge_sul_disco_neanche_ad_archivio_aperto(casa):
    from officina.modello import nodi

    cassa = _acceso(casa)
    assert _leggibili(casa) == []

    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_nodo" in _nomi(archivio)
    assert archivio.leggi_miniatura("ab/una.avif") == MINIATURA
    with archivio._lucchetto:
        nodi.crea(archivio.connessione, "SEGRETO_aperto", None)
        archivio.connessione.commit()
    archivio.scrivi_miniatura("cd/due.avif", MINIATURA)
    assert _leggibili(casa) == []
    with archivio._lucchetto:
        archivio.connessione.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert _leggibili(casa) == []

    accesso.chiudi(con_copia=True)
    assert _leggibili(casa) == []
    assert forziere.chiave_aperta(cassa.cartella) is None
    assert cache_cifrata.stato(cassa.posizione)[0] == cache_cifrata.CHIUSA

    archivio = accesso.apri("finto", password=PAROLA)
    assert {"SEGRETO_nodo", "SEGRETO_aperto"} <= set(_nomi(archivio))
    assert archivio.leggi_miniatura("cd/due.avif") == MINIATURA


def test_senza_password_o_con_quella_sbagliata_non_si_apre_e_non_si_tocca_niente(casa):
    cassa = _acceso(casa)
    prima = {p: p.read_bytes() for p in casa.rglob("*") if p.is_file()}
    with pytest.raises(forziere.ForziereChiuso):
        accesso.apri("finto")
    accesso.chiudi(con_copia=False)
    with pytest.raises(forziere.PasswordSbagliata):
        accesso.apri("finto", password=ALTRA)
    accesso.chiudi(con_copia=False)
    dopo = {p: p.read_bytes() for p in casa.rglob("*") if p.is_file()}
    assert dopo == prima
    assert forziere.chiave_aperta(cassa.cartella) is None


def test_cambiare_la_password_riscrive_solo_la_testa(casa):
    cassa = _acceso(casa)
    database = cassa.posizione.database.read_bytes()
    cassa.apri(PAROLA)
    cassa.chiudi(ALTRA)
    assert cassa.posizione.database.read_bytes() == database
    with pytest.raises(forziere.PasswordSbagliata):
        cassa.apri(PAROLA)
    archivio = accesso.apri("finto", password=ALTRA)
    assert "SEGRETO_nodo" in _nomi(archivio)


def test_una_testa_rovinata_si_rimette_dalla_riserva(casa):
    cassa = _acceso(casa)
    cassa.file.write_bytes(b"rovinata" * 10)
    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_nodo" in _nomi(archivio)


def test_con_tutte_e_due_le_teste_rovinate_non_si_cancella_niente(casa):
    cassa = _acceso(casa)
    cassa.file.write_bytes(b"rovinata" * 10)
    (cassa.cartella / sempre.TESTA_DI_RISERVA).write_bytes(b"anche questa" * 10)
    database = cassa.posizione.database.read_bytes()
    with pytest.raises(forziere.ErroreOfficina):
        accesso.apri("finto", password=PAROLA)
    accesso.chiudi(con_copia=False)
    assert cassa.posizione.database.read_bytes() == database


def _v1(casa, monkeypatch) -> forziere.Forziere:
    dove = _riempi()
    with monkeypatch.context() as finto:
        finto.setattr(forziere, "_cifrato_sempre_possibile", lambda: False)
        cassa = forziere.Forziere(dove)
        cassa.accendi(PAROLA)
    assert cassa.versione == 1
    return cassa


def _righe(percorso: Path, chiave: bytes | None) -> list:
    conn = motore.connetti(percorso, chiave)
    try:
        return [tuple(r) for r in conn.execute("SELECT * FROM nodi ORDER BY id")]
    finally:
        conn.close()


def test_il_passaggio_dalla_versione_uno_tiene_ogni_riga_e_ogni_byte(casa, monkeypatch):
    cassa = _v1(casa, monkeypatch)
    with monkeypatch.context() as finto:
        finto.setattr(forziere, "_cifrato_sempre_possibile", lambda: False)
        cassa.apri(PAROLA)
        righe_prima = _righe(cassa.posizione.database, None)
        miniature_prima = {p.relative_to(cassa.cartella): p.read_bytes()
                           for p in (cassa.cartella / "miniature").rglob("*") if p.is_file()}
        cassa.chiudi(PAROLA)
    v1 = cassa.file.read_bytes()

    archivio = accesso.apri("finto", password=PAROLA)
    assert cassa.sempre_cifrato
    chiave = forziere.chiave_del_database(cassa.posizione.database)
    assert _righe(cassa.posizione.database, chiave) == righe_prima
    for relativo, dati in miniature_prima.items():
        nome = "/".join(relativo.parts[1:])
        assert archivio.leggi_miniatura(nome) == dati
    assert sempre.vecchio(cassa).read_bytes() == v1
    assert _leggibili(casa) == []
    accesso.chiudi(con_copia=False)

    accesso.apri("finto", password=PAROLA)
    assert not sempre.vecchio(cassa).exists()


def test_se_il_passaggio_non_torna_si_resta_sulla_versione_uno_senza_perdere_niente(
        casa, monkeypatch):
    cassa = _v1(casa, monkeypatch)

    def sbaglia(*_, **__):
        raise motore.Diversi("finta differenza")

    with monkeypatch.context() as finto:
        finto.setattr(motore, "confronta", sbaglia)
        archivio = accesso.apri("finto", password=PAROLA)
        assert cassa.versione == 1
        assert "SEGRETO_nodo" in _nomi(archivio)
        accesso.chiudi(con_copia=False)
    assert not sempre._cantiere(cassa).exists()
    archivio = accesso.apri("finto", password=PAROLA)
    assert cassa.sempre_cifrato
    assert "SEGRETO_nodo" in _nomi(archivio)


@pytest.mark.parametrize("dove_cade", ["prima_rinomina", "seconda_rinomina", "testa"])
def test_un_accendi_interrotto_si_finisce_al_prossimo_avvio(casa, monkeypatch, dove_cade):
    dove = _riempi()
    cassa = forziere.Forziere(dove)
    vere = {"rinomina": sempre._rinomina, "replace": os.replace}
    volte = {"n": 0}

    def rinomina(da, verso):
        volte["n"] += 1
        if (dove_cade, volte["n"]) in (("prima_rinomina", 1), ("seconda_rinomina", 2)):
            raise Spina
        vere["rinomina"](da, verso)

    def sostituisci(da, verso):
        if dove_cade == "testa" and Path(verso) == cassa.file:
            raise Spina
        vere["replace"](da, verso)

    with monkeypatch.context() as finto:
        finto.setattr(sempre, "_rinomina", rinomina)
        finto.setattr(sempre.os, "replace", sostituisci)
        with pytest.raises(Spina):
            cassa.accendi(PAROLA)

    archivio = accesso.apri("finto", password=PAROLA)
    assert cassa.sempre_cifrato
    assert "SEGRETO_nodo" in _nomi(archivio)
    assert archivio.leggi_miniatura("ab/una.avif") == MINIATURA
    assert not sempre._giornale(cassa).exists()
    assert not sempre._cantiere(cassa).exists()
    accesso.chiudi(con_copia=False)
    assert _leggibili(casa) == []


def test_un_cantiere_lasciato_a_meta_si_butta_e_l_archivio_resta_com_era(casa):
    cassa = _acceso(casa)
    cantiere = sempre._cantiere(cassa)
    cantiere.mkdir()
    (cantiere / "mezzo.bin").write_bytes(b"x")
    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_nodo" in _nomi(archivio)
    assert not cantiere.exists()


def test_spegnere_riporta_tutto_in_chiaro_e_leggibile(casa):
    cassa = _acceso(casa)
    archivio = accesso.apri("finto", password=PAROLA)
    righe = _righe(cassa.posizione.database, forziere.chiave_del_database(
        cassa.posizione.database))
    accesso.chiudi(con_copia=False)
    cassa.spegni(PAROLA)
    assert not cassa.acceso
    assert not (cassa.cartella / sempre.SEGNO).exists()
    assert not (cassa.cartella / sempre.TESTA_DI_RISERVA).exists()
    conn = sqlite3.connect(cassa.posizione.database)
    try:
        assert [tuple(r) for r in conn.execute("SELECT * FROM nodi ORDER BY id")] == righe
    finally:
        conn.close()
    archivio = accesso.apri("finto")
    assert archivio.leggi_miniatura("ab/una.avif") == MINIATURA


def test_le_copie_di_riserva_sono_cifrate_e_si_rileggono(casa):
    from officina.archivio import copie

    cassa = _acceso(casa)
    archivio = accesso.apri("finto", password=PAROLA)
    fatte = copie.elenco(archivio.dove)
    assert fatte
    for copia in fatte:
        assert not copia.percorso.read_bytes().startswith(b"SQLite format 3")
        copie.verifica(copia.percorso)
    accesso.chiudi(con_copia=False)
    assert cassa.acceso


def test_i_lettori_si_scaldano_in_sottofondo(casa):
    from officina.archivio import in_memoria

    _acceso(casa)
    archivio = accesso.apri("finto", password=PAROLA)
    scade = time.monotonic() + 60
    while not in_memoria.pronto() and time.monotonic() < scade:
        time.sleep(0.05)
    assert in_memoria.pronto()
    with archivio.lettura() as conn:
        assert conn.execute("SELECT count(*) FROM nodi").fetchone()[0] >= 1
    assert archivio.quanti_lettori() >= 1


UCCISO = textwrap.dedent("""
    import os, signal, sys
    from officina.archivio import accesso
    from officina.modello import nodi
    archivio = accesso.apri("finto", password=sys.argv[1])
    with archivio._lucchetto:
        nodi.crea(archivio.connessione, "SEGRETO_prima_di_morire", None)
        archivio.connessione.commit()
    archivio.scrivi_miniatura("ef/tre.avif", b"\\xff\\xd8\\xff" + b"SEGRETO_ucciso" * 100)
    with archivio.lettura() as conn:
        conn.execute("SELECT * FROM nodi").fetchall()
    print("pronto", flush=True)
    os.kill(os.getpid(), signal.SIGKILL)
""")


@pytest.mark.skipif(sys.platform == "win32", reason="SIGKILL")
def test_dopo_un_uccisione_del_programma_niente_si_legge_e_si_riapre(casa, tmp_path):
    _acceso(casa)
    ambiente = dict(os.environ, OFFICINA_ARCHIVIO=str(casa),
                    PYTHONPATH=str(Path(__file__).resolve().parent.parent))
    giro = subprocess.run([sys.executable, "-c", UCCISO, PAROLA], env=ambiente,
                          capture_output=True, text=True, timeout=300, check=False,
                          cwd=Path(__file__).resolve().parent.parent)
    assert "pronto" in giro.stdout, giro.stderr[-2000:]
    assert giro.returncode != 0
    assert _leggibili(casa) == []
    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_prima_di_morire" in _nomi(archivio)
    assert archivio.leggi_miniatura("ef/tre.avif").startswith(b"\xff\xd8\xff")


def test_esporta_e_confronta_tengono_rowid_e_tipi(tmp_path):
    chiaro = tmp_path / "chiaro.sqlite"
    conn = sqlite3.connect(chiaro)
    conn.executescript("""
        CREATE TABLE a (x INTEGER PRIMARY KEY, y, z BLOB);
        CREATE TABLE b (k TEXT PRIMARY KEY, v REAL) WITHOUT ROWID;
        CREATE INDEX a_y ON a(y);
    """)
    conn.executemany("INSERT INTO a VALUES (?, ?, ?)",
                     [(5, 1.5, b"\x00\x01"), (90, "testo", None), (91, 7, b"")])
    conn.execute("DELETE FROM a WHERE x = 91")
    conn.execute("INSERT INTO b VALUES ('k', 0.1)")
    conn.execute("PRAGMA user_version = 42")
    conn.commit()
    conn.close()
    chiave = bytes(range(32))
    cifrato = tmp_path / "cifrato.sqlite"
    motore.esporta(chiaro, cifrato, None, chiave)
    assert not cifrato.read_bytes().startswith(b"SQLite format 3")
    assert motore.confronta(chiaro, None, cifrato, chiave) == 3
    conn = motore.connetti(cifrato, chiave)
    assert [tuple(r) for r in conn.execute("SELECT x FROM a")] == [(5,), (90,)]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 42
    assert conn.execute("PRAGMA temp_store").fetchone()[0] == 2
    conn.execute("UPDATE b SET v = 0.1000000001")
    conn.commit()
    conn.close()
    with pytest.raises(motore.Diversi):
        motore.confronta(chiaro, None, cifrato, chiave)
    with pytest.raises(motore.DatabaseError):
        motore.connetti(cifrato, bytes(32)).execute("SELECT 1 FROM a").fetchall()


def test_compattare_un_archivio_cifrato_non_scrive_file_provvisori_in_chiaro(casa):
    _acceso(casa)
    archivio = accesso.apri("finto", password=PAROLA)
    archivio.compatta()
    conn = archivio.connessione
    assert conn.execute("PRAGMA temp_store").fetchone()[0] == 2
    accesso.chiudi(con_copia=False)
    assert _leggibili(casa) == []


def test_la_copia_esterna_porta_la_testa_e_tutto_l_archivio_cifrato(casa, tmp_path):
    from officina.archivio import riserva
    from officina.sicuro import copia_intera

    cassa = _acceso(casa)
    archivio = accesso.apri("finto", password=PAROLA)
    fuori = tmp_path / "chiavetta"
    fuori.mkdir()
    fatto = riserva.parti(archivio, fuori, in_sottofondo=False)
    assert fatto["fase"] == "fatto" and not fatto["errori"]
    copia = riserva.dove_va(fuori, "finto") / "archivio" / cassa.file.name
    assert sempre.solo_la_testa(copia) == cassa.file.read_bytes()
    assert copia_intera.dove_comincia(copia)
    assert b"SEGRETO" not in copia.read_bytes()
    assert b"SQLite format 3" not in copia.read_bytes()


def _righe_dei_nomi(percorso: Path, chiave: bytes) -> list:
    conn = motore.connetti(percorso, chiave)
    try:
        return conn.execute("SELECT nome FROM nodi").fetchall()
    finally:
        conn.close()


def test_gli_originali_arrivati_dal_portatile_da_chiuso_sono_cifrati(casa):
    from officina.sicuro import originali_chiusi, ricevuti

    dove = _riempi()
    arrivato = dove.radice / "ricevute" / "ab" / "abc.jpg"
    arrivato.parent.mkdir(parents=True)
    foto = b"\xff\xd8\xff\xe1" + b"SEGRETO_originale" * 50000
    arrivato.write_bytes(foto)
    cassa = forziere.Forziere(dove)
    cassa.accendi(PAROLA)
    assert not arrivato.exists()
    assert _leggibili(casa) == []

    accesso.apri("finto", password=PAROLA)
    assert not arrivato.exists()
    assert ricevuti.sul_disco(arrivato).read_bytes() == foto
    accesso.chiudi(con_copia=False)
    chiuso = arrivato.with_name(arrivato.name + originali_chiusi.CODA)
    assert not arrivato.exists() and chiuso.exists()
    assert _leggibili(casa) == []

    rovinato = bytearray(chiuso.read_bytes())
    rovinato[-5] ^= 1
    chiuso.write_bytes(bytes(rovinato))
    accesso.apri("finto", password=PAROLA)
    assert not arrivato.exists()
    assert chiuso.read_bytes() == bytes(rovinato)
    accesso.chiudi(con_copia=False)

    with pytest.raises(ErroreOfficina):
        cassa.spegni(PAROLA)
    assert cassa.sempre_cifrato
    assert chiuso.read_bytes() == bytes(rovinato)


def test_il_pacchetto_tra_fisso_e_portatile_non_passa_dal_disco_in_chiaro(
        casa, tmp_path, monkeypatch):
    from officina.archivio.accesso import Archivio
    from officina.impostazioni import Posizione
    from officina.sincronia import costruzione, fusione, lettore

    _acceso(casa)
    archivio = accesso.apri("finto", password=PAROLA)

    def vietato(*_):
        raise AssertionError("appoggio in chiaro sul disco")

    with monkeypatch.context() as finto:
        finto.setattr(costruzione, "_appoggio", vietato)
        finto.setattr(lettore, "_appoggio", vietato)
        fatto = costruzione.costruisci(archivio, tmp_path / "scambio", PAROLA)
    assert b"SEGRETO" not in b"".join(p.read_bytes() for p in fatto.cartella.rglob("*")
                                      if p.is_file())
    lavoro = Path(archivio.dove.radice) / "lavoro"
    assert not lavoro.exists() or not any(lavoro.iterdir())

    altro = Archivio(Posizione(tmp_path / "zenbook", "finto")).apri()
    try:
        esito = fusione.fondi(altro, fatto.cartella, PAROLA)
        assert esito.mittente is not None
    finally:
        altro.chiudi(con_copia=False)


def test_gli_errori_dei_due_database_non_stanno_dentro_un_altro_elenco():
    import ast

    radice = Path(__file__).resolve().parent.parent
    gruppi = {"Error", "DatabaseError", "OperationalError", "IntegrityError"}
    annidati = []
    for sorgente in sorted((radice / "officina").rglob("*.py")):
        albero = ast.parse(sorgente.read_text(encoding="utf-8"))
        for nodo in ast.walk(albero):
            if not (isinstance(nodo, ast.ExceptHandler) and isinstance(nodo.type, ast.Tuple)):
                continue
            for voce in nodo.type.elts:
                if (isinstance(voce, ast.Attribute) and voce.attr in gruppi
                        and isinstance(voce.value, ast.Name) and voce.value.id == "motore"):
                    annidati.append(f"{sorgente.relative_to(radice)}:{voce.lineno}")
    assert not annidati, (
        "`motore.Error` e simili sono già un elenco: dentro un altro elenco di "
        "`except` vanno scritti con l'asterisco, altrimenti al primo errore Python "
        "si ferma con TypeError. " + ", ".join(annidati))


def test_colorare_una_pagina_chiede_una_volta_sola_se_il_forziere_e_chiuso(archivio, monkeypatch):
    from officina.importazione import miniature

    with archivio.scrittura() as connessione:
        connessione.executemany(
            "INSERT INTO file_media (impronta, dimensione, genere, miniatura, aggiunto_il) "
            "VALUES (?, 1, 'immagine', ?, '2026')", [(f"{n:064d}", f"ab/{n}.avif") for n in range(120)])
        file = [riga[0] for riga in connessione.execute("SELECT id FROM file_media")]
    domande = []
    vera = forziere.chiuso_a_chiave
    monkeypatch.setattr(forziere, "chiuso_a_chiave", lambda dove: domande.append(1) or vera(dove))
    miniature.colora(archivio, file, secondi=60)
    assert len(domande) == 1
