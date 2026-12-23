from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from officina.immagini import consegna, ritagli
from officina.sicuro import cache_cifrata
from officina.web.strade import persone as strada
from prove.test_schermo_veloce import _un_volto


def _i_file(archivio) -> list[Path]:
    return sorted(p for p in Path(archivio.dove.miniature).rglob("v-*") if p.is_file())


@pytest.fixture
def mondo(archivio_pieno, monkeypatch):
    from officina.web.server import app

    aperte = []
    vera = strada._apri

    def apri(riga, percorso, istante):
        aperte.append(riga["id"])
        return vera(riga, percorso, istante)

    monkeypatch.setattr(strada, "_apri", apri)
    volto = _un_volto(archivio_pieno)
    _riavvia()
    yield archivio_pieno, TestClient(app, client=("127.0.0.1", 51000)), volto, aperte
    _riavvia()


def _riavvia():
    consegna.gia_pronte.svuota()
    strada._aperte.clear()
    cache_cifrata.dimentica_le_decifrate()


def test_dopo_un_riavvio_la_faccia_e_gia_pronta_e_uguale(mondo):
    archivio, cliente, volto, aperte = mondo
    prima = cliente.get(f"/volto/{volto}?lato=200")
    assert prima.status_code == 200 and len(aperte) == 1
    assert len(_i_file(archivio)) == 1
    _riavvia()
    dopo = cliente.get(f"/volto/{volto}?lato=200")
    assert dopo.content == prima.content
    assert dopo.headers["content-type"] == prima.headers["content-type"]
    assert len(aperte) == 1


def test_le_facce_grandi_non_si_salvano(mondo):
    archivio, cliente, volto, _ = mondo
    assert cliente.get(f"/volto/{volto}?lato=1200").status_code == 200
    assert _i_file(archivio) == []


def test_un_ritaglio_che_non_si_salva_si_vede_lo_stesso(mondo, monkeypatch):
    archivio, cliente, volto, _ = mondo

    def pieno(nome, dati):
        raise OSError("disco pieno")

    monkeypatch.setattr(archivio, "scrivi_miniatura", pieno)
    assert cliente.get(f"/volto/{volto}?lato=200").status_code == 200


def test_con_la_password_il_ritaglio_e_cifrato(mondo, monkeypatch):
    archivio, cliente, volto, aperte = mondo
    chiave = b"k" * 32
    monkeypatch.setattr(cache_cifrata, "stato",
                        lambda dove, uso=cache_cifrata.USO: (cache_cifrata.APERTA, chiave))
    prima = cliente.get(f"/volto/{volto}?lato=200").content
    uno, = _i_file(archivio)
    assert uno.name.endswith(cache_cifrata.CODA)
    assert prima not in uno.read_bytes()
    _riavvia()
    assert cliente.get(f"/volto/{volto}?lato=200").content == prima
    assert len(aperte) == 1
    monkeypatch.setattr(cache_cifrata, "stato",
                        lambda dove, uso=cache_cifrata.USO: (cache_cifrata.CHIUSA, None))
    assert ritagli.leggi(archivio, "x", "y", 200) is None


def test_i_ritagli_di_una_foto_tolta_si_buttano_e_gli_altri_restano(mondo):
    archivio, cliente, volto, _ = mondo
    cliente.get(f"/volto/{volto}?lato=200")
    vivo, = _i_file(archivio)
    ritagli.scrivi(archivio, "una foto che non c'e", "chiave", 200, b"dati")
    normale = archivio.scrivi_miniatura(archivio.nome_miniatura("altra", 320), b"mini")
    assert ritagli.butta_gli_orfani(archivio) == 1
    assert _i_file(archivio) == [vivo]
    assert normale.exists()
    with archivio.lettura() as c:
        madre = c.execute("SELECT f.impronta FROM volti v JOIN file_media f ON f.id = v.file_id "
                          "WHERE v.id = ?", (volto,)).fetchone()[0]
    assert ritagli.butta(archivio, madre) == 1
    assert _i_file(archivio) == []


def test_due_foto_diverse_non_si_scambiano_la_faccia(mondo):
    archivio, cliente, volto, aperte = mondo
    with archivio.scrittura() as c:
        altra = c.execute("SELECT id, scatto_id FROM file_media WHERE scatto_id IS NOT NULL "
                          "AND genere != 'video' AND id != (SELECT file_id FROM volti WHERE id = ?) "
                          "ORDER BY id LIMIT 1", (volto,)).fetchone()
        secondo = c.execute(
            "INSERT INTO volti (scatto_id, file_id, fotogramma, riquadro, area, nitidezza, "
            "sicurezza, modello, versione, deciso_da, trovato_il) SELECT ?, ?, fotogramma, "
            "riquadro, area, nitidezza, sicurezza, modello, versione, deciso_da, trovato_il "
            "FROM volti WHERE id = ?", (altra["scatto_id"], altra["id"], volto)).lastrowid
    una = cliente.get(f"/volto/{volto}?lato=200").content
    due = cliente.get(f"/volto/{secondo}?lato=200").content
    assert una != due
    assert aperte == [volto, secondo]
