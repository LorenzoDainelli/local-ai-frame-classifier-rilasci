from __future__ import annotations

import pytest

from officina import forziere
from officina.impostazioni import Posizione
from prove import test_forziere as base

PAROLA = base.PAROLA
cassetto = base.cassetto
contenuto = base.contenuto


def _crash(cassa) -> None:
    cassa.apri(PAROLA)
    assert cassa.aperto


def test_dopo_un_crash_senza_password_non_si_apre_niente(tmp_path, monkeypatch):
    from officina.archivio import accesso
    from officina.modello import nodi

    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(tmp_path / "archivio"))
    accesso.chiudi(con_copia=False)
    archivio = accesso.apri("finto")
    nodi.crea(archivio.connessione, "nodo_vecchio", None)
    archivio.connessione.commit()
    dove = archivio.dove
    accesso.chiudi(con_copia=False)
    cassa = forziere.Forziere(dove)
    cassa.accendi(PAROLA)
    _crash(cassa)

    with pytest.raises(forziere.ForziereChiuso):
        accesso.apri("finto")
    accesso.chiudi(con_copia=False)
    with pytest.raises(forziere.PasswordSbagliata):
        accesso.apri("finto", password="un'altra password lunga")
    accesso.chiudi(con_copia=False)
    assert cassa.aperto


def test_il_segno_messo_a_mano_non_apre_e_non_rovina_niente(cassetto):
    prima = contenuto(cassetto.cartella)
    cassetto.accendi(PAROLA)
    file_prima = cassetto.file.read_bytes()
    (cassetto.cartella / forziere.MARCATORE_APERTO).write_text("x", encoding="utf-8")
    assert cassetto.aperto

    with pytest.raises(forziere.PasswordSbagliata):
        cassetto.apri("un'altra password lunga")
    assert cassetto.file.read_bytes() == file_prima

    cassetto.apri(PAROLA)
    assert contenuto(cassetto.cartella) == prima
    cassetto.chiudi(PAROLA)
    assert contenuto(cassetto.cartella) == {}


def test_dopo_un_crash_la_copia_in_chiaro_piu_nuova_si_ricifra_senza_perdere_niente(
        cassetto):
    cassetto.accendi(PAROLA)
    _crash(cassetto)
    (cassetto.cartella / "archivio.sqlite").write_bytes(b"SQLite format 3\x00" + b"nuovo" * 999)
    (cassetto.cartella / "miniature" / "due.avif").write_bytes(b"\x07" * 333)
    dopo_il_lavoro = contenuto(cassetto.cartella)
    vecchio = cassetto.file.read_bytes()

    cassetto.apri(PAROLA)
    assert cassetto.aperto
    assert cassetto.file.read_bytes() != vecchio
    assert contenuto(cassetto.cartella) == dopo_il_lavoro

    cassetto.chiudi(PAROLA)
    assert contenuto(cassetto.cartella) == {}
    cassetto.apri(PAROLA)
    assert contenuto(cassetto.cartella) == dopo_il_lavoro


def test_la_ricifratura_dopo_il_crash_si_vede_nel_file_anche_se_poi_si_spegne_tutto(
        cassetto):
    cassetto.accendi(PAROLA)
    _crash(cassetto)
    (cassetto.cartella / "miniature" / "tre.avif").write_bytes(b"\x09" * 77)
    atteso = contenuto(cassetto.cartella)
    cassetto.apri(PAROLA)

    altrove = cassetto.cartella.parent / "altrove"
    (altrove / "finto").mkdir(parents=True)
    (altrove / cassetto.file.name).write_bytes(cassetto.file.read_bytes())
    lontano = forziere.Forziere(Posizione(altrove / "finto", "finto"))
    lontano.apri(PAROLA)
    assert contenuto(lontano.cartella) == atteso


def test_avanzi_senza_database_si_cifrano_a_parte_e_non_restano_in_chiaro(cassetto):
    prima = contenuto(cassetto.cartella)
    cassetto.accendi(PAROLA)
    (cassetto.cartella / forziere.MARCATORE_APERTO).write_text("x", encoding="utf-8")
    (cassetto.cartella / "strano.bin").write_bytes(b"\x05" * 50)

    cassetto.apri(PAROLA)
    assert contenuto(cassetto.cartella) == prima
    avanzi = list(cassetto.file.parent.glob(f"{cassetto.file.name}.avanzo-*"))
    assert len(avanzi) == 1
    assert b"\x05" * 50 not in avanzi[0].read_bytes()

    (cassetto.cartella.parent / "avanzo").mkdir()
    messo = cassetto.cartella.parent / "avanzo.forziere"
    messo.write_bytes(avanzi[0].read_bytes())
    leggi = forziere.Forziere(Posizione(cassetto.cartella.parent / "avanzo", "avanzo"))
    leggi.apri(PAROLA)
    assert (leggi.cartella / "strano.bin").read_bytes() == b"\x05" * 50


def test_all_avvio_con_il_forziere_acceso_si_chiede_sempre_la_password(tmp_path, monkeypatch):
    monkeypatch.setattr(forziere, "_cifrato_sempre_possibile", lambda: False)
    from officina.programma import avvio

    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(tmp_path / "archivio"))
    radice = tmp_path / "archivio" / "reale"
    radice.mkdir(parents=True)
    (radice / "archivio.sqlite").write_bytes(b"SQLite format 3\x00" + b"x" * 100)
    cassa = forziere.Forziere(Posizione(radice, "reale"))
    cassa.accendi(PAROLA)
    (radice / forziere.MARCATORE_APERTO).write_text("x", encoding="utf-8")

    finto = avvio.Programma.__new__(avvio.Programma)
    assert finto._forziere_chiuso()


def test_la_scheda_dell_archivio_non_legge_il_database_se_c_e_il_forziere(tmp_path):
    from officina.programma import carta

    radice = tmp_path / "reale"
    radice.mkdir()
    (radice / "archivio.sqlite").write_bytes(b"non leggermi")
    (tmp_path / "reale.forziere").write_bytes(b"x" * 10)
    (radice / forziere.MARCATORE_APERTO).write_text("x", encoding="utf-8")
    trovato = carta.guarda(tmp_path)
    assert trovato.nel_forziere and trovato.scatti is None
