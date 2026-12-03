from __future__ import annotations

import dataclasses
import os
from pathlib import Path

import pytest

from officina.errori import ErroreOfficina
from officina.miglioria import attesa, coda, scambio, sopra
from officina.modello import file_media
from officina.ritocco import copia
from officina.sicuro.accoglienza import AGGIUNGI
from officina.sicuro.dall_archivio import CHIUSO, SENZA_ARCHIVIO, SI_APRE
from prove import test_miglioria_mostra_dall_archivio as mostra
from prove import test_ritocco_dall_archivio as ritocco_di_prova
from prove.test_miglioria import _riga
from prove.test_miglioria_coda_dall_archivio import FOTO, _gira, _scatto_di
from prove.test_miglioria_dall_archivio import _mai_in_chiaro
from prove.test_miglioria_scambio_dall_archivio import _Accoglie, _eventi, _percorsi
from prove.test_ritocco_dall_archivio import (_estratta, _impronta, _metti,
                                              _mai_fuori_dal_cestino, _misure, _ritoccata,
                                              _storia)

pytest.importorskip("av")

costo_leggero = ritocco_di_prova.costo_leggero
casa = ritocco_di_prova.casa
cartella = ritocco_di_prova.cartella
importato = ritocco_di_prova.importato
solo_nell_archivio = ritocco_di_prova.solo_nell_archivio
pronta = ritocco_di_prova.pronta
scena = ritocco_di_prova.scena

DATI = mostra.MIGLIORATA[FOTO]


def _da_rivedere(scena):
    _metti(scena)
    with scena.archivio.scrittura() as connessione:
        esito = coda.metti(connessione, [_scatto_di(scena.archivio, "mare.jpg")], True)
    assert esito.messi == 1 and esito.con_ritocchi == 1
    _gira(scena.archivio, mostra._vera)
    [riga] = _riga(scena.archivio, coda.DA_RIVEDERE)
    assert riga["percorso_originale"] == str(scena.base)
    assert Path(riga["in_revisione"]).read_bytes() == DATI
    return riga


def _di(scena, miglioria_id: int):
    with scena.archivio.lettura() as connessione:
        return coda.per_id(connessione, miglioria_id)


def _accanto(scena) -> Path:
    return scena.base.parent / copia.CARTELLA / scena.scatto.name


def _fermato(fare) -> ErroreOfficina:
    with pytest.raises(scambio.ScambioFermato) as preso:
        fare()
    return preso.value


def _niente_toccato(scena, riga, ritoccata: dict, mosse: int, tmp_path) -> None:
    adesso = _di(scena, riga["id"])
    assert adesso["stato"] == coda.DA_RIVEDERE
    assert adesso["percorso_spostato"] is None and adesso["percorso_migliorata"] is None
    assert adesso["in_revisione"] == riga["in_revisione"]
    assert Path(riga["in_revisione"]).read_bytes() == DATI
    assert dict(_ritoccata(scena)) == ritoccata
    assert len(scena.casa.cestino.mosse) == mosse
    assert not os.path.lexists(scena.scatto) and not os.path.lexists(scena.base)
    estratti = _estratta(scena, tmp_path, "intatto")
    assert estratti[f"foto/s/{attesa.ORIGINALI}/mare.jpg"] == scena.dati[FOTO]
    assert _impronta(estratti["foto/s/mare.jpg"]) == ritoccata["impronta_copia"]
    assert not [nome for nome in estratti if f"/{copia.CARTELLA}/" in nome]


def _prima(scena, riga) -> tuple[dict, int]:
    return dict(_ritoccata(scena)), len(scena.casa.cestino.mosse)


def _finito_bene(scena, riga, ritoccata: dict, tmp_path, percorsi) -> None:
    accanto = _accanto(scena)
    dopo = _di(scena, riga["id"])
    assert dopo["stato"] == coda.APPROVATA and dopo["nell_archivio"] == 1
    assert dopo["percorso_spostato"] == str(scena.base)
    assert dopo["percorso_migliorata"] == str(accanto)
    assert dopo["in_revisione"] is None and dopo["guasto"] is None and dopo["decisa_il"]
    assert not os.path.lexists(riga["in_revisione"])
    nuova = _ritoccata(scena)
    assert nuova["stato"] == copia.FATTA and nuova["nell_archivio"] == 1
    assert (nuova["base_e"], nuova["miglioria_id"]) == (copia.MIGLIORATA, riga["id"])
    assert nuova["percorso_base"] == str(accanto)
    assert nuova["percorso_copia"] == str(scena.scatto)
    assert nuova["impronta_base"] == _impronta(DATI) and nuova["dimensione_base"] is None
    assert nuova["da_rifare"] == 0
    assert nuova["impronta_copia"] not in (None, ritoccata["impronta_copia"], _impronta(DATI))
    assert _percorsi(scena.archivio, scena.file_id) == percorsi
    assert not os.path.lexists(scena.scatto) and not os.path.lexists(scena.base)
    assert not os.path.lexists(accanto)
    _mai_in_chiaro(tmp_path, scena.dati[FOTO])
    estratti = _estratta(scena, tmp_path)
    assert estratti[f"foto/s/{attesa.ORIGINALI}/mare.jpg"] == scena.dati[FOTO]
    assert estratti[f"foto/s/{attesa.ORIGINALI}/{copia.CARTELLA}/mare.jpg"] == DATI
    nuova_copia = estratti["foto/s/mare.jpg"]
    assert _impronta(nuova_copia) == nuova["impronta_copia"]
    assert _misure(nuova_copia) == _misure(DATI)
    assert _storia(scena, FOTO)[-2:] == [(ritoccata["impronta_copia"], False),
                                         (nuova["impronta_copia"], True)]
    _mai_fuori_dal_cestino(scena, tmp_path, DATI, nuova_copia)


def test_il_si_su_uno_scatto_ritoccato_mette_la_migliorata_sotto_il_ritocco_nell_archivio(
        scena, tmp_path, monkeypatch):
    riga = _da_rivedere(scena)
    ritoccata, mosse = _prima(scena, riga)
    percorsi = _percorsi(scena.archivio, scena.file_id)
    spia = _Accoglie(scena, monkeypatch)
    eventi = _eventi(monkeypatch)
    assert scambio.approva(scena.archivio, riga["id"]) == _accanto(scena)
    assert spia.chieste[0] == {
        "come": AGGIUNGI, "nuova": riga["in_revisione"], "verso": str(_accanto(scena)),
        "base": str(scena.base), "impronta_nuova": _impronta(DATI),
        "impronta_base": _impronta(scena.dati[FOTO])}
    assert len(spia.chieste) == 2 and spia.chieste[1]["come"] != AGGIUNGI
    assert scena.casa.cestino.mosse[mosse] == riga["in_revisione"]
    nomi = [nome for nome, _ in eventi]
    assert nomi.index("miglioria.scambio_sopra_inizio") < nomi.index(
        "miglioria.scambio_sopra_fatto")
    assert ("miglioria.scambio_sopra_fatto", {"miglioria": riga["id"], "nell_archivio": True,
                                              "gia_fatto": False}) in eventi
    _finito_bene(scena, riga, ritoccata, tmp_path, percorsi)


@pytest.mark.parametrize("forzata", [CHIUSO, SI_APRE])
def test_con_l_archivio_chiuso_il_si_non_parte_e_chiede_di_aprirlo(scena, tmp_path,
                                                                   forzata):
    riga = _da_rivedere(scena)
    ritoccata, mosse = _prima(scena, riga)
    scena.situazione.forzata = forzata
    errore = _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    assert errore.codice == scambio.SICURO_CHIUSO
    assert str(errore) == ("«mare.jpg» c'è solo nell'Archivio sicuro, che è chiuso: aprilo "
                           "e riprova. Nessun file è stato toccato.")
    scena.situazione.forzata = None
    _niente_toccato(scena, riga, ritoccata, mosse, tmp_path)
    assert _di(scena, riga["id"])["guasto"] is None


def test_senza_archivio_non_si_scambia(scena, tmp_path):
    riga = _da_rivedere(scena)
    ritoccata, mosse = _prima(scena, riga)
    scena.situazione.forzata = SENZA_ARCHIVIO
    errore = _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    assert str(errore) == ("L'originale «mare.jpg» non è più dov'era: lo scambio non parte. "
                           "Nessun file è stato toccato.")
    scena.situazione.forzata = None
    _niente_toccato(scena, riga, ritoccata, mosse, tmp_path)


def test_con_la_copia_ritoccata_sul_disco_non_si_mescola(scena, tmp_path, monkeypatch):
    riga = _da_rivedere(scena)
    ritoccata, mosse = _prima(scena, riga)
    scena.scatto.parent.mkdir(parents=True, exist_ok=True)
    scena.scatto.write_bytes(b"sul disco")
    spia = _Accoglie(scena, monkeypatch)
    errore = _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    assert str(errore) == sopra.MESCOLATI.format(nome="mare.jpg")
    assert spia.chieste == []
    assert scena.scatto.read_bytes() == b"sul disco"
    scena.scatto.unlink()
    _niente_toccato(scena, riga, ritoccata, mosse, tmp_path)


@pytest.mark.parametrize("come", ["file", "ritoccata"])
def test_un_originale_cambiato_nel_programma_non_si_scambia(scena, tmp_path, monkeypatch,
                                                            come):
    riga = _da_rivedere(scena)
    with scena.archivio.scrittura() as connessione:
        if come == "file":
            connessione.execute("UPDATE file_media SET impronta = ? WHERE id = ?",
                                ("cd" * 32, scena.file_id))
        else:
            connessione.execute("UPDATE ritoccate SET impronta_base = ? WHERE file_id = ?",
                                ("cd" * 32, scena.file_id))
    ritoccata, mosse = _prima(scena, riga)
    spia = _Accoglie(scena, monkeypatch)
    errore = _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    assert str(errore) == ("«mare.jpg» non è più il file che era stato migliorato: lo "
                           "scambio non parte. Nessun file è stato toccato.")
    assert spia.chieste == []
    adesso = _di(scena, riga["id"])
    assert adesso["stato"] == coda.DA_RIVEDERE and adesso["percorso_migliorata"] is None
    assert adesso["guasto"] is None
    assert dict(_ritoccata(scena)) == ritoccata
    assert len(scena.casa.cestino.mosse) == mosse


@pytest.mark.parametrize("quale", ["originale", "copia"])
@pytest.mark.parametrize("come", ["sparita", "diversa"])
def test_se_nell_archivio_non_c_e_com_era_non_si_scambia(scena, tmp_path, monkeypatch,
                                                         quale, come):
    riga = _da_rivedere(scena)
    ritoccata, mosse = _prima(scena, riga)
    cercata = (_impronta(scena.dati[FOTO]) if quale == "originale"
               else ritoccata["impronta_copia"])

    def cambia(sua_impronta, ricerca):
        if sua_impronta != cercata:
            return ricerca
        if come == "sparita":
            return type(ricerca)(ricerca.perche)
        return type(ricerca)(ricerca.perche,
                             dataclasses.replace(ricerca.trovata, diversa=True))

    with monkeypatch.context() as finto:
        mostra._cerca(scena, finto, cambia)
        spia = _Accoglie(scena, finto)
        errore = _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    atteso = (sopra.ORIGINALE_PERSO if quale == "originale" else sopra.COPIA_PERSA)
    assert str(errore) == atteso.format(nome="mare.jpg")
    assert spia.chieste == []
    _niente_toccato(scena, riga, ritoccata, mosse, tmp_path)


def test_se_l_archivio_non_risponde_mentre_cerca_non_si_scambia(scena, tmp_path,
                                                                monkeypatch):
    riga = _da_rivedere(scena)
    ritoccata, mosse = _prima(scena, riga)

    def muto(*argomenti, **piu):
        raise ErroreOfficina("occupato", codice="occupato")

    with monkeypatch.context() as finto:
        finto.setattr(file_media, "cerca_uguale", muto)
        errore = _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    assert str(errore) == sopra.MUTO and errore.codice == "occupato"
    _niente_toccato(scena, riga, ritoccata, mosse, tmp_path)


@pytest.mark.parametrize("forzata", [CHIUSO, SI_APRE])
def test_se_l_archivio_si_chiude_mentre_cerca_chiede_di_aprirlo(scena, tmp_path,
                                                               monkeypatch, forzata):
    from officina.sicuro.dall_archivio import Ricerca

    riga = _da_rivedere(scena)
    ritoccata, mosse = _prima(scena, riga)
    with monkeypatch.context() as finto:
        finto.setattr(file_media, "cerca_uguale", lambda *a, **p: Ricerca(forzata))
        errore = _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    assert errore.codice == scambio.SICURO_CHIUSO
    assert _di(scena, riga["id"])["guasto"] is None
    _niente_toccato(scena, riga, ritoccata, mosse, tmp_path)


@pytest.mark.parametrize("modo, guasto, codice", [
    ("chiuso", scambio.CHIUSO_ORA, scambio.SICURO_CHIUSO),
    ("occupato", scambio.MUTO_ORA, "occupato"),
    ("rifiuto", "c'è già un file", "c_e_gia"),
    ("muto", scambio.NON_PRESA_DALL_ARCHIVIO, scambio.ScambioFermato.codice)])
def test_se_l_archivio_non_la_prende_torna_da_rivedere_col_motivo(
        scena, tmp_path, monkeypatch, modo, guasto, codice):
    riga = _da_rivedere(scena)
    ritoccata, mosse = _prima(scena, riga)
    finto = monkeypatch.context().__enter__()
    spia = _Accoglie(scena, finto)
    spia.modo = {"chiuso": ErroreOfficina("chiuso", codice=scambio.SICURO_CHIUSO),
                 "occupato": ErroreOfficina("occupato", codice="occupato"),
                 "rifiuto": None, "muto": "muto"}[modo]
    if modo == "rifiuto":
        def prima(richiesta):
            spia.modo = None
            return {"stato": "errore", "errore": "c'è già un file", "codice": "c_e_gia",
                    "scritto": False, "esito": None}

        spia.vero = prima
    errore = _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    assert errore.codice == codice
    adesso = _di(scena, riga["id"])
    assert adesso["stato"] == coda.DA_RIVEDERE and adesso["guasto"] == guasto
    assert adesso["percorso_spostato"] is None and adesso["percorso_migliorata"] is None
    assert Path(riga["in_revisione"]).read_bytes() == DATI
    assert dict(_ritoccata(scena)) == ritoccata
    assert len(scena.casa.cestino.mosse) == mosse
    finto.undo()
    _niente_toccato(scena, riga, ritoccata, mosse, tmp_path)


@pytest.mark.parametrize("modo", ["a_meta", "a_meta_con_esito", "senza_esito", "rotto"])
def test_fermato_a_meta_resta_in_scambio_e_si_finisce_dopo_senza_toccare_l_originale(
        scena, tmp_path, monkeypatch, modo):
    riga = _da_rivedere(scena)
    ritoccata, mosse = _prima(scena, riga)
    percorsi = _percorsi(scena.archivio, scena.file_id)
    spia = _Accoglie(scena, monkeypatch)
    spia.modo = RuntimeError("rotto") if modo == "rotto" else modo
    _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    adesso = _di(scena, riga["id"])
    assert adesso["stato"] == coda.IN_SCAMBIO and adesso["nell_archivio"] == 1
    assert adesso["guasto"] == scambio.A_META
    assert adesso["percorso_spostato"] == str(scena.base)
    assert Path(riga["in_revisione"]).read_bytes() == DATI
    assert dict(_ritoccata(scena)) == ritoccata
    assert len(scena.casa.cestino.mosse) == mosse
    assert _fermato(lambda: scambio.rifiuta(scena.archivio, riga["id"]))
    spia.modo = None
    eventi = _eventi(monkeypatch)
    esito = scambio.ripara(scena.archivio)
    assert esito["scambi_finiti"] == 1 and esito["scambi_fermi"] == 0
    gia = modo != "rotto"
    assert ("miglioria.scambio_sopra_fatto", {"miglioria": riga["id"], "nell_archivio": True,
                                              "gia_fatto": gia}) in eventi
    aggiunte = [chiesta for chiesta in spia.chieste if chiesta.get("come") == AGGIUNGI]
    assert len(aggiunte) == 2 and aggiunte[0] == aggiunte[1]
    assert not [chiesta for chiesta in spia.chieste if "spostato" in chiesta]
    _finito_bene(scena, riga, ritoccata, tmp_path, percorsi)


def test_riprovando_con_l_archivio_chiuso_resta_in_scambio(scena, monkeypatch):
    riga = _da_rivedere(scena)
    spia = _Accoglie(scena, monkeypatch)
    spia.modo = "a_meta"
    _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    spia.modo = ErroreOfficina("chiuso", codice=scambio.SICURO_CHIUSO)
    errore = _fermato(lambda: scambio.porta_a_termine(scena.archivio, riga["id"]))
    assert errore.codice == scambio.SICURO_CHIUSO
    adesso = _di(scena, riga["id"])
    assert adesso["stato"] == coda.IN_SCAMBIO and adesso["guasto"] == scambio.CHIUSO_DOPO
    spia.modo = None
    assert scambio.porta_a_termine(scena.archivio, riga["id"]) == _accanto(scena)
    assert _di(scena, riga["id"])["stato"] == coda.APPROVATA


@pytest.mark.parametrize("come", ["file", "base"])
def test_riprovando_con_l_originale_cambiato_resta_in_scambio(scena, monkeypatch, come):
    riga = _da_rivedere(scena)
    spia = _Accoglie(scena, monkeypatch)
    spia.modo = RuntimeError("rotto")
    _fermato(lambda: scambio.approva(scena.archivio, riga["id"]))
    with scena.archivio.scrittura() as connessione:
        if come == "file":
            connessione.execute("UPDATE file_media SET impronta = ? WHERE id = ?",
                                ("cd" * 32, scena.file_id))
        else:
            connessione.execute("UPDATE ritoccate SET base_e = ? WHERE file_id = ?",
                                (copia.MIGLIORATA, scena.file_id))
    ritoccata, _ = _prima(scena, riga)
    spia.modo = None
    errore = _fermato(lambda: scambio.porta_a_termine(scena.archivio, riga["id"]))
    assert str(errore) == ("«mare.jpg» non è più il file che era stato migliorato: lo "
                           "scambio non parte. Nessun file è stato toccato.")
    adesso = _di(scena, riga["id"])
    assert adesso["stato"] == coda.IN_SCAMBIO
    assert adesso["guasto"] == "l'originale nel programma non è più quello migliorato"
    assert [c for c in spia.chieste if c.get("come") == AGGIUNGI] == spia.chieste[:1]
    assert dict(_ritoccata(scena)) == ritoccata


def test_se_il_ritocco_non_si_rifa_subito_si_rifa_dopo(scena, tmp_path, monkeypatch):
    riga = _da_rivedere(scena)
    ritoccata, _ = _prima(scena, riga)
    percorsi = _percorsi(scena.archivio, scena.file_id)
    vera = copia.rifai

    def ferma(archivio, file_id):
        raise copia.RitoccoFermato("fermo")

    monkeypatch.setattr(copia, "rifai", ferma)
    assert scambio.approva(scena.archivio, riga["id"]) == _accanto(scena)
    adesso = _ritoccata(scena)
    assert adesso["base_e"] == copia.MIGLIORATA and adesso["da_rifare"] == 1
    assert adesso["impronta_copia"] == ritoccata["impronta_copia"]
    monkeypatch.setattr(copia, "rifai", vera)
    assert sopra.rifai_i_lasciati(scena.archivio) == 1
    _finito_bene(scena, riga, ritoccata, tmp_path, percorsi)


def test_con_l_originale_sul_disco_lo_scambio_sopra_resta_sul_disco(importato, monkeypatch):
    from prove.test_miglioria_sopra import _pronta as _pronta_sopra
    from prove.test_miglioria_sopra import _ritocca

    _ritocca(importato)
    riga = _pronta_sopra(importato)
    from officina.programma import archivio_sicuro

    monkeypatch.setattr(archivio_sicuro, "per_le_foto", lambda: pytest.fail())
    scambio.approva(importato, riga["id"])
    with importato.lettura() as connessione:
        adesso = coda.per_id(connessione, riga["id"])
    assert adesso["stato"] == coda.APPROVATA and adesso["nell_archivio"] == 0
    assert Path(riga["percorso_originale"]).is_file()


def test_se_l_archivio_sceglie_un_altro_nome_si_ricorda_quello(scena, tmp_path, monkeypatch):
    riga = _da_rivedere(scena)
    altro = _accanto(scena).with_name("mare (1).jpg")
    spia = _Accoglie(scena, monkeypatch)
    vero = spia.vero

    def rinomina(richiesta, *piu):
        if richiesta.get("come") == AGGIUNGI:
            richiesta = {**richiesta, "verso": str(altro)}
        return vero(richiesta, *piu)

    spia.vero = rinomina
    assert scambio.approva(scena.archivio, riga["id"]) == altro
    assert _di(scena, riga["id"])["percorso_migliorata"] == str(altro)
    nuova = _ritoccata(scena)
    assert nuova["percorso_base"] == str(altro) and nuova["da_rifare"] == 0
    estratti = _estratta(scena, tmp_path)
    assert estratti[f"foto/s/{attesa.ORIGINALI}/{copia.CARTELLA}/mare (1).jpg"] == DATI
    assert estratti[f"foto/s/{attesa.ORIGINALI}/mare.jpg"] == scena.dati[FOTO]
