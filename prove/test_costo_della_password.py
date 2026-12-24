from __future__ import annotations

import json
from pathlib import Path

import pytest

from officina import forziere
from officina.errori import ErroreOfficina
from officina.programma import sigillo
from officina.telefono import cifratura
from prove import test_forziere as base

PAROLA = base.PAROLA
cassetto = base.cassetto
RADICE = Path(__file__).resolve().parent.parent


def _costo_scritto(file: Path) -> int:
    with open(file, "rb") as dentro:
        return forziere._leggi_intestazione(dentro)["n"]


def test_le_cose_nuove_costano_come_l_archivio_sicuro():
    assert forziere.COSTO == 2 ** 18
    assert sigillo.COSTO == 2 ** 18
    assert cifratura.COSTO == 2 ** 18
    assert cifratura.COSTO in cifratura.COSTI_AMMESSI
    assert (forziere.BLOCCO_SCRYPT, forziere.PARALLELO) == (8, 1)


def test_un_forziere_vecchio_si_apre_e_alla_chiusura_passa_al_costo_nuovo(
        cassetto, monkeypatch):
    prima = base.contenuto(cassetto.cartella)
    monkeypatch.setattr(forziere, "COSTO", 2 ** 15)
    cassetto.accendi(PAROLA)
    monkeypatch.undo()
    assert _costo_scritto(cassetto.file) == 2 ** 15

    cassetto.apri(PAROLA)
    assert base.contenuto(cassetto.cartella) == prima
    cassetto.chiudi(PAROLA)
    assert _costo_scritto(cassetto.file) == 2 ** 18
    cassetto.apri(PAROLA)
    assert base.contenuto(cassetto.cartella) == prima


def test_un_costo_esagerato_scritto_nel_file_non_si_calcola(cassetto, monkeypatch):
    cassetto.accendi(PAROLA)
    grezzo = cassetto.file.read_bytes()
    inizio = len(forziere.FIRMA)
    quanto = int.from_bytes(grezzo[inizio:inizio + 4], "big")
    testa = json.loads(grezzo[inizio + 4:inizio + 4 + quanto])
    testa["n"] = 2 ** 30
    nuova = json.dumps(testa).encode("utf-8")
    cassetto.file.write_bytes(forziere.FIRMA + len(nuova).to_bytes(4, "big") + nuova
                              + grezzo[inizio + 4 + quanto:])
    calcolati = []
    monkeypatch.setattr(forziere.hashlib, "scrypt",
                        lambda *a, **k: calcolati.append(k) or b"x" * 32)
    with pytest.raises(ErroreOfficina):
        cassetto.apri(PAROLA)
    assert not cassetto.la_password_e_giusta(PAROLA)
    assert calcolati == []


def test_le_chiavi_cifrate_nuove_usano_il_costo_nuovo(tmp_path):
    from officina import chiavi

    chiavi.scrivi(tmp_path, PAROLA, [{"nome": "una", "testo": "finta", "quando": ""}])
    grezzo = chiavi.file_delle_chiavi(tmp_path).read_bytes()[len(chiavi.FIRMA):]
    quanto = int.from_bytes(grezzo[:4], "big")
    assert json.loads(grezzo[4:4 + quanto])["n"] == 2 ** 18
    assert chiavi.leggi(tmp_path, PAROLA)[0]["testo"] == "finta"


def test_il_sigillo_non_calcola_un_costo_esagerato():
    with pytest.raises(sigillo.SigilloRotto):
        sigillo._dalla_password("x", b"s" * 16, 2 ** 30, 8, 1)
    assert len(sigillo._dalla_password("x", b"s" * 16, 2 ** 15, 8, 1)) == 32


def test_il_visore_legge_il_costo_dal_pacchetto_e_accetta_quello_nuovo():
    sorgente = (RADICE / "iphone" / "LocBoxKit" / "Sources" / "LocBoxKit"
                / "Cifratura.swift")
    if not sorgente.parent.parent.parent.is_dir():
        pytest.skip("il codice del Visore non è in questa copia")
    testo = sorgente.read_text(encoding="utf-8")
    assert "1 << 18].contains(carta.n)" in testo
    assert "n: carta.n" in testo
