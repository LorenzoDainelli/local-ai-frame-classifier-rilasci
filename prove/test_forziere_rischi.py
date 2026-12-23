from __future__ import annotations

import contextlib
import os
import sqlite3
from pathlib import Path

import pytest

from officina import forziere
from officina.archivio import accesso, motore, riserva
from officina.errori import ErroreOfficina
from officina.sicuro import originali_chiusi, sempre

pytest.importorskip("sqlcipher3")

PAROLA = "tre parole che ricordo"
MINIATURA = b"\xff\xd8\xff\xe0" + b"SEGRETO_miniatura" * 200
FOTO = b"\xff\xd8\xff\xe1" + b"SEGRETO_originale" * 50000


@pytest.fixture(autouse=True)
def casa(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(tmp_path / "archivio"))
    monkeypatch.setattr(forziere, "PAUSA", 0.001)
    accesso.chiudi(con_copia=False)
    yield tmp_path / "archivio"
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()


def _riempi():
    from officina.modello import nodi

    archivio = accesso.apri("finto")
    nodi.crea(archivio.connessione, "SEGRETO_nodo", None)
    archivio.connessione.commit()
    archivio.scrivi_miniatura("ab/una.avif", MINIATURA)
    dove = archivio.dove
    for relativo, dati in PIENO.items():
        file = dove.radice / relativo
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(dati)
    accesso.chiudi(con_copia=True)
    return dove


PIENO = {
    "ricevute/ab/abc.jpg": FOTO,
    "rovinati/1-foto.jpg": b"SEGRETO_rovinato" * 1000,
    "aiuti/uno.jpg": b"SEGRETO_aiuto" * 100,
    "imparato/punteggi.json": b'{"uno": 1}',
    "profili/una.jpg": b"SEGRETO_profilo" * 100,
    "chiavi.cifrate": b"chiavi finte",
}


def _nomi(archivio) -> list[str]:
    from officina.modello import nodi

    return [r["nome"] for r in nodi.elenco(archivio.connessione)]


def _acceso() -> forziere.Forziere:
    cassa = forziere.Forziere(_riempi())
    cassa.accendi(PAROLA)
    return cassa


def _in_chiaro(cassa) -> dict[str, bytes]:
    cassa.spegni(PAROLA)
    return {file.relative_to(cassa.cartella).as_posix(): file.read_bytes()
            for file in cassa.cartella.rglob("*") if file.is_file()}


def _c_e_tutto(dentro: dict[str, bytes]) -> None:
    for relativo, dati in PIENO.items():
        assert dentro.get(relativo) == dati, relativo
    assert dentro["miniature/ab/una.avif"] == MINIATURA


def _fuori(tmp_path) -> Path:
    fuori = tmp_path / "chiavetta"
    fuori.mkdir(exist_ok=True)
    return fuori


def test_a_la_copia_esterna_ha_tutto_e_si_rimette(tmp_path):
    cassa = _acceso()
    archivio = accesso.apri("finto", password=PAROLA)
    fuori = _fuori(tmp_path)
    assert riserva.parti(archivio, fuori, in_sottofondo=False)["fase"] == "fatto"
    accesso.chiudi(con_copia=False)
    via = tmp_path / "perso"
    via.mkdir()
    for roba in list(cassa.file.parent.iterdir()):
        roba.rename(via / roba.name)

    assert riserva.rimetti(cassa.posizione, fuori, PAROLA) == []
    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_nodo" in _nomi(archivio)
    assert archivio.leggi_miniatura("ab/una.avif") == MINIATURA
    accesso.chiudi(con_copia=False)
    _c_e_tutto(_in_chiaro(cassa))


def test_a_la_copia_esterna_si_rimette_anche_a_mano_come_prima(tmp_path):
    import shutil

    cassa = _acceso()
    archivio = accesso.apri("finto", password=PAROLA)
    riserva.parti(archivio, _fuori(tmp_path), in_sottofondo=False)
    accesso.chiudi(con_copia=False)
    via = tmp_path / "perso"
    via.mkdir()
    for roba in list(cassa.file.parent.iterdir()):
        roba.rename(via / roba.name)
    shutil.copyfile(riserva.dove_va(tmp_path / "chiavetta", "finto") / "archivio"
                    / cassa.file.name, cassa.file)
    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_nodo" in _nomi(archivio)
    accesso.chiudi(con_copia=False)
    _c_e_tutto(_in_chiaro(cassa))


def test_a_se_la_copia_nuova_non_riesce_resta_quella_vecchia(tmp_path, monkeypatch):
    cassa = _acceso()
    archivio = accesso.apri("finto", password=PAROLA)
    fuori = _fuori(tmp_path)
    vecchia = riserva.dove_va(fuori, "finto") / "archivio" / cassa.file.name
    vecchia.parent.mkdir(parents=True)
    vecchia.write_bytes(b"la copia completa di prima")
    from officina.sicuro import copia_intera

    monkeypatch.setattr(copia_intera, "_scorri", lambda *_: {})
    fatto = riserva.parti(archivio, fuori, in_sottofondo=False)
    assert fatto["fase"] == "rotta"
    assert vecchia.read_bytes() == b"la copia completa di prima"
    assert [file.name for file in vecchia.parent.iterdir()] == [vecchia.name]


def test_a_una_copia_rovinata_non_si_rimette_e_non_tocca_quello_che_c_e(tmp_path):
    cassa = _acceso()
    archivio = accesso.apri("finto", password=PAROLA)
    fuori = _fuori(tmp_path)
    riserva.parti(archivio, fuori, in_sottofondo=False)
    accesso.chiudi(con_copia=False)
    copia = riserva.dove_va(fuori, "finto") / "archivio" / cassa.file.name
    dati = bytearray(copia.read_bytes())
    dati[len(dati) // 2] ^= 1
    copia.write_bytes(bytes(dati))
    prima = {file: file.read_bytes() for file in cassa.file.parent.rglob("*") if file.is_file()}
    with pytest.raises(ErroreOfficina):
        riserva.rimetti(cassa.posizione, fuori, PAROLA)
    assert {file: file.read_bytes() for file in cassa.file.parent.rglob("*")
            if file.is_file()} == prima


@pytest.mark.parametrize("cade_alla", [1, 2, 3])
def test_a_un_rimetti_interrotto_si_finisce_e_quello_di_prima_resta(
        tmp_path, monkeypatch, cade_alla):
    cassa = _acceso()
    archivio = accesso.apri("finto", password=PAROLA)
    fuori = _fuori(tmp_path)
    riserva.parti(archivio, fuori, in_sottofondo=False)
    accesso.chiudi(con_copia=False)
    (cassa.cartella / "ricevute" / "nuova.jpg").write_bytes(b"arrivata dopo la copia")

    class Spina(BaseException):
        pass

    vera, volte = sempre._rinomina, []

    def rinomina(da, verso):
        volte.append(1)
        if len(volte) == cade_alla:
            raise Spina
        vera(da, verso)

    with monkeypatch.context() as finto:
        finto.setattr(sempre, "_rinomina", rinomina)
        with pytest.raises(Spina):
            riserva.rimetti(cassa.posizione, fuori, PAROLA)
    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_nodo" in _nomi(archivio)
    da_parte = [file for file in cassa.file.parent.rglob("nuova.jpg*")]
    assert any(file.read_bytes() == b"arrivata dopo la copia" for file in da_parte)


@pytest.mark.parametrize("versione_uno", [True, False])
def test_a_si_rimettono_anche_le_copie_esterne_di_prima(tmp_path, monkeypatch, versione_uno):
    dove = _riempi()
    cassa = forziere.Forziere(dove)
    fuori = _fuori(tmp_path)
    arrivo = riserva.dove_va(fuori, "finto") / "archivio" / cassa.file.name
    arrivo.parent.mkdir(parents=True)
    if versione_uno:
        with monkeypatch.context() as finto:
            finto.setattr(forziere, "_cifrato_sempre_possibile", lambda: False)
            cassa.accendi(PAROLA)
        cassa.file.rename(arrivo)
    else:
        cassa.accendi(PAROLA)
        cassa.file.rename(arrivo)
        cassa.posizione.database.rename(
            arrivo.with_name(arrivo.name + riserva.DATABASE_CIFRATO))
        cassa.cartella.rename(tmp_path / "perso")
    riserva.rimetti(cassa.posizione, fuori, PAROLA)
    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_nodo" in _nomi(archivio)
    accesso.chiudi(con_copia=False)
    if versione_uno:
        _c_e_tutto(_in_chiaro(cassa))


def _dentro_la_copia(cassa, file: Path, tipo: str) -> int:
    chiave = sempre.apri_la_busta(cassa.file, PAROLA)
    copia = motore.solo_per_leggere(file, forziere.figlia(chiave, forziere.DATABASE))
    try:
        pagina = copia.execute("SELECT rootpage FROM sqlite_master WHERE type = ? "
                               "AND tbl_name = 'nodi' AND rootpage > 1", (tipo,)).fetchone()[0]
        larga = int(copia.execute("PRAGMA page_size").fetchone()[0])
    finally:
        copia.close()
    return (pagina - 1) * larga + larga // 2


def test_b_un_indice_rovinato_in_una_copia_si_rifa_dalle_righe():
    cassa = _acceso()
    file = next((cassa.cartella / "copie").glob("*.sqlite"))
    dati = bytearray(file.read_bytes())
    dati[_dentro_la_copia(cassa, file, "index")] ^= 1
    file.write_bytes(bytes(dati))
    cassa.spegni(PAROLA)
    with contextlib.closing(sqlite3.connect(cassa.cartella / "copie" / file.name)) as copia:
        assert copia.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert ("SEGRETO_nodo",) in copia.execute("SELECT nome FROM nodi").fetchall()


@pytest.mark.parametrize("quale", ["ricevute/ab/abc.jpg.chiuso", "aiuti/uno.jpg.sicuro",
                                   "copie"])
def test_b_spegnere_si_ferma_finche_un_file_resta_cifrato(quale):
    cassa = _acceso()
    file = cassa.cartella / quale
    if quale == "copie":
        file = next(file.glob("*.sqlite"))
    dati = bytearray(file.read_bytes())
    dove = _dentro_la_copia(cassa, file, "table") if quale == "copie" else len(dati) // 2
    dati[dove] ^= 1
    file.write_bytes(bytes(dati))
    sempre.vecchio(cassa).write_bytes(b"il forziere di prima")
    testa = cassa.file.read_bytes()
    with pytest.raises(ErroreOfficina) as errore:
        cassa.spegni(PAROLA)
    assert file.name in errore.value.messaggio
    assert cassa.file.read_bytes() == testa
    assert file.read_bytes() == bytes(dati)
    assert sempre.vecchio(cassa).read_bytes() == b"il forziere di prima"
    assert "SEGRETO_nodo" in _nomi(accesso.apri("finto", password=PAROLA))


def test_b_un_file_bloccato_un_momento_ferma_lo_spegnimento(monkeypatch):
    cassa = _acceso()
    vera = originali_chiusi._decifra

    def bloccata(chiuso, chiave, verso):
        raise PermissionError(13, "usato da un altro programma")

    with monkeypatch.context() as finto:
        finto.setattr(originali_chiusi, "_decifra", bloccata)
        with pytest.raises(ErroreOfficina):
            cassa.spegni(PAROLA)
    assert originali_chiusi._decifra is vera
    assert cassa.sempre_cifrato
    _c_e_tutto(_in_chiaro(cassa))


def test_c_due_versioni_diverse_si_tengono_tutte_e_due():
    cassa = _acceso()
    chiave = sempre.apri_la_busta(cassa.file, PAROLA)
    chiaro = cassa.cartella / "ricevute" / "ab" / "abc.jpg"
    chiaro.write_bytes(b"un'altra versione")
    originali_chiusi.chiudi(cassa.cartella, chiave)
    dentro = _in_chiaro(cassa)
    trovate = {dati for nome, dati in dentro.items() if nome.startswith("ricevute/")}
    assert trovate == {FOTO, b"un'altra versione"}
    assert dentro["ricevute/ab/abc.jpg"] == b"un'altra versione"


def test_c_un_chiuso_che_non_si_apre_si_tiene():
    cassa = _acceso()
    chiave = sempre.apri_la_busta(cassa.file, PAROLA)
    chiaro = cassa.cartella / "ricevute" / "ab" / "abc.jpg"
    chiuso = chiaro.with_name(chiaro.name + originali_chiusi.CODA)
    rotto = chiuso.read_bytes()[:-3]
    chiuso.write_bytes(rotto)
    chiaro.write_bytes(b"un'altra versione")
    originali_chiusi.chiudi(cassa.cartella, chiave)
    assert rotto in [file.read_bytes() for file in chiuso.parent.iterdir()]
    assert not chiaro.exists()


class Spina(BaseException):
    pass


def _cade_alla_rinomina(monkeypatch, cassa, quale: int) -> None:
    vera, volte = sempre._rinomina, []

    def rinomina(da, verso):
        volte.append(1)
        if len(volte) == quale:
            raise Spina
        vera(da, verso)

    with monkeypatch.context() as finto:
        finto.setattr(sempre, "_rinomina", rinomina)
        with pytest.raises(Spina):
            cassa.accendi(PAROLA)


def test_d_un_giornale_che_non_si_legge_un_momento_non_fa_perdere_l_unica_copia(monkeypatch):
    dove = _riempi()
    cassa = forziere.Forziere(dove)
    _cade_alla_rinomina(monkeypatch, cassa, 2)
    assert not cassa.cartella.exists()
    giornale = sempre._giornale(cassa)
    vera = Path.read_text

    def bloccata(self, *cose, **altre):
        if self == giornale:
            raise PermissionError(13, "bloccato")
        return vera(self, *cose, **altre)

    prima = {file: file.read_bytes() for file in dove.radice.parent.rglob("*") if file.is_file()}
    with monkeypatch.context() as finto:
        finto.setattr(Path, "read_text", bloccata)
        for prova in (lambda: accesso.apri("finto"),
                      lambda: accesso.apri("finto", password=PAROLA),
                      lambda: cassa.accendi(PAROLA)):
            with pytest.raises(ErroreOfficina):
                prova()
            accesso.chiudi(con_copia=False)
    assert {file: file.read_bytes() for file in dove.radice.parent.rglob("*")
            if file.is_file()} == prima
    assert "SEGRETO_nodo" in _nomi(accesso.apri("finto", password=PAROLA))


def test_d_senza_giornale_l_unica_copia_nel_cestino_non_si_tocca(monkeypatch):
    dove = _riempi()
    cassa = forziere.Forziere(dove)
    cestino = forziere._cestino(cassa.cartella)
    cassa.cartella.rename(cestino)
    with pytest.raises(ErroreOfficina):
        accesso.apri("finto")
    accesso.chiudi(con_copia=False)
    assert not cassa.posizione.database.exists()
    assert (cestino / "archivio.sqlite").exists()


@pytest.mark.parametrize("annulla", [False, True])
def test_e_una_cartella_ricreata_dopo_il_crash_non_ferma_e_non_fa_perdere(
        monkeypatch, annulla):
    dove = _riempi()
    cassa = forziere.Forziere(dove)
    _cade_alla_rinomina(monkeypatch, cassa, 2)
    dove.prepara()
    (dove.registro / "2020-01-01.registro").write_text("una riga\n", encoding="utf-8")
    if annulla:
        (sempre._cantiere(cassa) / sempre.SEGNO).unlink()
    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_nodo" in _nomi(archivio)
    assert archivio.leggi_miniatura("ab/una.avif") == MINIATURA
    assert cassa.sempre_cifrato is not annulla
    assert (dove.registro / "2020-01-01.registro").read_text(encoding="utf-8") == "una riga\n"
    assert not forziere._cestino(cassa.cartella).exists()


def _testa_bloccata(finto, cassa, volte: int) -> list:
    vera, fatte = os.replace, []

    def sostituisci(da, verso):
        if Path(verso) == cassa.file and len(fatte) < volte:
            fatte.append(1)
            raise PermissionError(13, "bloccato")
        vera(da, verso)

    finto.setattr(sempre.os, "replace", sostituisci)
    return fatte


def test_f_la_testa_nuova_riprova(monkeypatch):
    cassa = forziere.Forziere(_riempi())
    with monkeypatch.context() as finto:
        fatte = _testa_bloccata(finto, cassa, 3)
        cassa.accendi(PAROLA)
    assert len(fatte) == 3
    assert "SEGRETO_nodo" in _nomi(accesso.apri("finto", password=PAROLA))


def test_f_se_la_testa_non_va_l_accensione_torna_indietro(monkeypatch):
    cassa = forziere.Forziere(_riempi())
    with monkeypatch.context() as finto:
        _testa_bloccata(finto, cassa, 10 ** 6)
        with pytest.raises(ErroreOfficina):
            cassa.accendi(PAROLA)
    assert not cassa.acceso
    assert not sempre._giornale(cassa).exists()
    assert "SEGRETO_nodo" in _nomi(accesso.apri("finto"))


@pytest.mark.parametrize("si_torna_indietro", [True, False])
def test_f_nel_passaggio_dalla_versione_uno_nessuno_scrive_sopra_al_forziere(
        monkeypatch, si_torna_indietro):
    cassa = forziere.Forziere(_riempi())
    with monkeypatch.context() as finto:
        finto.setattr(forziere, "_cifrato_sempre_possibile", lambda: False)
        cassa.accendi(PAROLA)
    uno = cassa.file.read_bytes()
    with monkeypatch.context() as finto:
        _testa_bloccata(finto, cassa, 10 ** 6)
        if si_torna_indietro:
            assert "SEGRETO_nodo" in _nomi(accesso.apri("finto", password=PAROLA))
        else:
            def ferma(_):
                raise PermissionError(13, "bloccato")

            finto.setattr(sempre, "_annulla_lo_scambio", ferma)
            with pytest.raises(sempre.ScambioSospeso):
                accesso.apri("finto", password=PAROLA)
            (cassa.cartella / forziere.MARCATORE_APERTO).write_text("x", encoding="utf-8")
            with pytest.raises(ErroreOfficina):
                cassa.chiudi(PAROLA)
            assert cassa.file.read_bytes() == uno
        accesso.chiudi(con_copia=False)
    archivio = accesso.apri("finto", password=PAROLA)
    assert "SEGRETO_nodo" in _nomi(archivio)
    accesso.chiudi(con_copia=False)
    accesso.apri("finto", password=PAROLA)
    accesso.chiudi(con_copia=False)
    _c_e_tutto(_in_chiaro(cassa))


def test_i_file_in_arrivo_e_i_collegamenti_non_spariscono():
    dove = _riempi()
    solo = dove.radice / "rovinati" / "foto.in-arrivo"
    solo.write_bytes(b"SEGRETO unica copia")
    try:
        (dove.radice / "imparato" / "scorciatoia").symlink_to("punteggi.json")
        collegamenti = True
    except OSError:
        collegamenti = False
    cassa = forziere.Forziere(dove)
    cassa.accendi(PAROLA)
    assert b"SEGRETO" not in b"".join(f.read_bytes() for f in cassa.cartella.rglob("*")
                                      if f.is_file())
    if collegamenti:
        assert os.readlink(dove.radice / "imparato" / "scorciatoia") == "punteggi.json"
    dentro = _in_chiaro(cassa)
    assert dentro["rovinati/foto.in-arrivo"] == b"SEGRETO unica copia"


def test_aprire_senza_il_database_non_ne_crea_uno_vuoto(tmp_path):
    cassa = _acceso()
    cassa.posizione.database.rename(tmp_path / "via.sqlite")
    with pytest.raises(ErroreOfficina):
        accesso.apri("finto", password=PAROLA)
    accesso.chiudi(con_copia=False)
    assert not cassa.posizione.database.exists()
