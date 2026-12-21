from __future__ import annotations

import contextlib
import sqlite3

import pytest

from officina import descrittori
from officina.descrittori import sgombero
from officina.descrittori.grandi import Radio4
from officina.modello import impronte as magazzino
from officina.programma import novita


class ArchivioFinto:

    def __init__(self):
        self.connessione = sqlite3.connect(":memory:")
        self.connessione.execute(
            "CREATE TABLE impronte (id INTEGER PRIMARY KEY, descrittore TEXT, "
            "versione TEXT, dimensione INTEGER)")

    @contextlib.contextmanager
    def scrittura(self):
        with self.connessione:
            yield self.connessione

    def metti(self, descrittore, versione, quante, dimensione):
        for _ in range(quante):
            self.connessione.execute(
                "INSERT INTO impronte (descrittore, versione, dimensione) VALUES (?, ?, ?)",
                (descrittore, versione, dimensione))

    def quante(self, descrittore):
        riga = self.connessione.execute(
            "SELECT count(*) FROM impronte WHERE descrittore = ?", (descrittore,)).fetchone()
        return riga[0]


@pytest.fixture
def mondo(monkeypatch):
    from officina.programma import carta

    prima = carta.leggi()
    tutta = dict(prima)
    tutta.pop(sgombero.CHIAVE_CARTA, None)
    tutta.pop(sgombero.CHIAVE_DA_COMPATTARE, None)
    carta.scrivi(tutta)
    stato = {"superato": True, "da_fare": 0}
    monkeypatch.setitem(descrittori.SCHEDE, "radio4", Radio4.scheda)
    monkeypatch.setattr(descrittori, "superato_da", lambda nome, _: (
        "radio4" if nome == "siglip2" and stato["superato"] else None))
    monkeypatch.setattr(magazzino, "quanti_da_fare", lambda _c, _n, _v: stato["da_fare"])
    archivio = ArchivioFinto()
    archivio.metti("siglip2", "1", 3, 1152)
    archivio.metti("dinov3", "1", 2, 1024)
    archivio.metti("radio4", Radio4.scheda.versione, 3, 1536)
    yield archivio, stato
    carta.scrivi(prima)


def test_finite_le_nuove_si_tolgono_le_vecchie_e_si_dice(mondo, tmp_path):
    archivio, _ = mondo
    tolte = sgombero.togli_le_superate(archivio, tmp_path)
    assert tolte == {"siglip2": {"impronte": 3, "byte": 3 * 1152 * 4, "da": "radio4"}}
    assert archivio.quante("siglip2") == 0
    assert archivio.quante("dinov3") == 2 and archivio.quante("radio4") == 3
    detto = sgombero.da_dire_superate("siglip2")
    assert "3 impronte vecchie di SigLIP 2 so400m" in detto
    assert "C-RADIOv4-H" in detto and "occupavano 1 MB" in detto and "vestiti" in detto
    righe = novita._con_le_pulizie({"semplice": [], "tolti": ["siglip2"]})
    assert righe == [["disco", detto]]


def test_durante_il_rifacimento_non_si_tocca_niente(mondo, tmp_path):
    archivio, stato = mondo
    stato["da_fare"] = 40
    assert sgombero.togli_le_superate(archivio, tmp_path) == {}
    assert archivio.quante("siglip2") == 3
    assert sgombero.da_dire_superate("siglip2") == ""


def test_senza_radio4_in_casa_non_si_tocca_niente(mondo, tmp_path):
    archivio, stato = mondo
    stato["superato"] = False
    assert sgombero.togli_le_superate(archivio, tmp_path) == {}
    assert archivio.quante("siglip2") == 3


def test_senza_impronte_nuove_non_si_tocca_niente(mondo, tmp_path):
    archivio, _ = mondo
    archivio.connessione.execute("DELETE FROM impronte WHERE descrittore = 'radio4'")
    assert sgombero.togli_le_superate(archivio, tmp_path) == {}
    assert archivio.quante("siglip2") == 3


def test_impronte_nuove_di_versione_vecchia_non_bastano(mondo, tmp_path):
    archivio, _ = mondo
    archivio.connessione.execute("UPDATE impronte SET versione = 'vecchia' "
                                 "WHERE descrittore = 'radio4'")
    assert sgombero.togli_le_superate(archivio, tmp_path) == {}
    assert archivio.quante("siglip2") == 3


def test_la_seconda_volta_non_dice_di_piu(mondo, tmp_path):
    archivio, _ = mondo
    sgombero.togli_le_superate(archivio, tmp_path)
    assert sgombero.togli_le_superate(archivio, tmp_path) == {}
    assert "3 impronte" in sgombero.da_dire_superate("siglip2")


def test_si_tolgono_a_pezzi_e_tutte(mondo, tmp_path, monkeypatch):
    archivio, _ = mondo
    monkeypatch.setattr(sgombero, "PEZZO_DA_TOGLIERE", 2)
    tolte = sgombero.togli_le_superate(archivio, tmp_path)
    assert tolte["siglip2"]["impronte"] == 3
    assert archivio.quante("siglip2") == 0 and archivio.quante("radio4") == 3


class ArchivioSulDisco:

    def __init__(self, cartella):
        from types import SimpleNamespace

        self.dove = SimpleNamespace(database=cartella / "archivio.db", copie=cartella / "copie")
        self.connessione = sqlite3.connect(self.dove.database, isolation_level=None,
                                           check_same_thread=False)
        self.connessione.execute("PRAGMA journal_mode = WAL")
        self.connessione.execute("CREATE TABLE impronte (dati BLOB)")
        for _ in range(40000):
            self.connessione.execute("INSERT INTO impronte VALUES (?)", (b"x" * 4096,))
        self.connessione.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.connessione.execute("DELETE FROM impronte")
        self.compattato = 0
        self.copie = []

    @contextlib.contextmanager
    def lettura(self):
        yield self.connessione

    def copia_adesso(self, motivo):
        from types import SimpleNamespace

        self.copie.append(motivo)
        return SimpleNamespace(nome=f"copia.{motivo}.sqlite")

    def compatta(self):
        assert self.copie, "la copia di riserva va fatta prima"
        self.compattato += 1
        self.connessione.execute("VACUUM")
        self.connessione.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _spazio(libero):
    return lambda _: type("U", (), {"free": libero})()


def test_la_stima_non_cambia_niente_e_dice_quanto_si_libera(mondo, tmp_path):
    sul_disco = ArchivioSulDisco(tmp_path)
    conti = sgombero.stima(sul_disco, disco=_spazio(10 ** 12))
    assert conti["vuoti"] > 100 * 2 ** 20 and not conti["manca"]
    assert conti["dopo"] == conti["prima"] - conti["vuoti"]
    assert sul_disco.compattato == 0 and sul_disco.copie == []
    detto = sgombero.compattazione_a_parole(conti)
    assert "vuoti" in detto and "la prima volta lo misuro" in detto


def test_compatta_dopo_la_copia_e_dice_i_gb_veri(mondo, tmp_path):
    archivio, _ = mondo
    sgombero.togli_le_superate(archivio, tmp_path)
    sul_disco = ArchivioSulDisco(tmp_path)
    esito = sgombero.compatta_adesso(sul_disco, disco=_spazio(10 ** 12))
    assert esito["fatto"] and sul_disco.copie == ["prima_compattazione"]
    assert esito["liberati"] > 100 * 2 ** 20 and sul_disco.compattato == 1
    voluto = f"sul disco hai {sgombero._gb(esito['liberati'])} liberi in più"
    assert voluto in sgombero.da_dire_superate("siglip2")
    assert "copia.prima_compattazione.sqlite" in sgombero.compattazione_a_parole(esito)
    seconda = sgombero.stima(sul_disco, disco=_spazio(10 ** 12))
    assert seconda["manca"] and seconda["secondi"] is not None


def test_con_poco_disco_non_copia_e_non_compatta(mondo, tmp_path):
    sul_disco = ArchivioSulDisco(tmp_path)
    esito = sgombero.compatta_adesso(sul_disco, disco=_spazio(10 ** 6))
    assert not esito["fatto"] and "servono almeno" in esito["manca"]
    assert sul_disco.compattato == 0 and sul_disco.copie == []


def test_l_archivio_vero_si_compatta_nella_sua_cartella_e_resta_uguale(archivio):
    with archivio.scrittura() as connessione:
        connessione.execute("CREATE TABLE prova_peso (dati BLOB)")
        for numero in range(3000):
            connessione.execute("INSERT INTO prova_peso VALUES (?)",
                                (bytes([numero % 251]) * 4096,))
        connessione.execute("DELETE FROM prova_peso WHERE rowid % 3 != 0")
    with archivio.lettura() as connessione:
        prima = [riga[0] for riga in connessione.execute(
            "SELECT dati FROM prova_peso ORDER BY rowid").fetchall()]
        libere = connessione.execute("PRAGMA freelist_count").fetchone()[0]
    assert libere > 1000
    archivio.compatta()
    with archivio.lettura() as connessione:
        dopo = [riga[0] for riga in connessione.execute(
            "SELECT dati FROM prova_peso ORDER BY rowid").fetchall()]
        assert connessione.execute("PRAGMA freelist_count").fetchone()[0] == 0
        assert connessione.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert dopo == prima
    cartella = archivio.connessione.execute("PRAGMA temp_store_directory").fetchone()[0]
    from pathlib import Path

    assert Path(cartella).resolve() == Path(archivio.dove.database).parent.resolve()
    assert archivio.connessione.execute("PRAGMA temp_store").fetchone()[0] == 2


@pytest.mark.parametrize("tabella", ["impronte", "etichette", "file_media"])
def test_le_tabelle_lette_per_rowid_hanno_un_numero_proprio_che_la_compattazione_non_cambia(
        archivio, tabella):
    with archivio.lettura() as connessione:
        colonne = connessione.execute(f"PRAGMA table_info({tabella})").fetchall()
    chiavi = [colonna for colonna in colonne if colonna[5]]
    assert len(chiavi) == 1 and chiavi[0][2].upper() == "INTEGER"
