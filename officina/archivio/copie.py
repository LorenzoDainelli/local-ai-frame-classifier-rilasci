from __future__ import annotations

import os
import re
import shutil
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from officina import registro
from officina.archivio import motore
from officina.archivio.database import ora_a_parole
from officina.errori import DatabaseIncoerente
from officina.impostazioni import Posizione

LE_PIU_RECENTI = 3
SETTIMANE = 4
QUANTE_SE_NE_TENGONO = LE_PIU_RECENTI + SETTIMANE
UN_GIORNO = 24 * 3600
UNA_SETTIMANA = 7 * UN_GIORNO
PRIMO_LUNEDI = 4 * 24 * 3600
MOTIVO_AMMESSO = re.compile(r"^[a-z_]{1,24}$")
IN_ARRIVO = ".in-arrivo"
ROTTO = ".rotto-"
COMPAGNI = ("", "-wal", "-shm", "-journal")
PEZZO_DELLA_COPIA = 64 * 1024 * 1024
CACHE_DEL_CONTROLLO_KIB = 1024 * 1024
MAPPA_DEL_CONTROLLO_MASSIMA = 64 * 1024 ** 3


@dataclass(frozen=True)
class Copia:
    percorso: Path
    istante: str
    motivo: str
    byte: int
    nato_il: float = 0.0

    @property
    def nome(self) -> str:
        return self.percorso.name

    @property
    def quando(self) -> str:
        return ora_a_parole(self.istante)


def _nome_copia(motivo: str, dentro: Path | None = None) -> str:
    if not MOTIVO_AMMESSO.match(motivo):
        motivo = "manuale"
    istante = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    nome = f"{istante}.{motivo}.sqlite"
    if dentro is None:
        return nome
    contatore = 1
    while (dentro / nome).exists():
        nome = f"{istante}-{contatore}.{motivo}.sqlite"
        contatore += 1
    return nome


def verifica(percorso: Path) -> None:
    if not percorso.exists() or percorso.stat().st_size == 0:
        raise DatabaseIncoerente(f"La copia {percorso.name} è vuota o non esiste.")
    prova = motore.apri(percorso)
    try:
        prova.execute(f"PRAGMA cache_size = -{CACHE_DEL_CONTROLLO_KIB}")
        prova.execute(f"PRAGMA mmap_size = "
                      f"{min(percorso.stat().st_size, MAPPA_DEL_CONTROLLO_MASSIMA)}")
        esito = prova.execute("PRAGMA integrity_check").fetchone()
        if not esito or esito[0] != "ok":
            raise DatabaseIncoerente(
                f"La copia {percorso.name} non è integra: il programma non la "
                "considera un backup valido."
            )
        tabelle = prova.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
        ).fetchone()[0]
        if tabelle == 0:
            raise DatabaseIncoerente(f"La copia {percorso.name} non contiene tabelle.")
    except motore.DatabaseError as errore:
        raise DatabaseIncoerente(
            f"La copia {percorso.name} non si riesce nemmeno ad aprire: "
            "non è un backup su cui contare."
        ) from errore
    finally:
        prova.close()


def _togli_con_i_compagni(percorso: Path) -> None:
    for resto in COMPAGNI:
        Path(str(percorso) + resto).unlink(missing_ok=True)


def _passo(nome: str) -> None:
    cronometro = sys.modules.get("officina.programma.cronometro")
    if cronometro is not None:
        cronometro.passo(nome)


def _file_del_database(da: sqlite3.Connection) -> Path | None:
    for _, nome, file in da.execute("PRAGMA database_list").fetchall():
        if nome == "main":
            return Path(file) if file else None
    return None


def _copia_dritta(da: sqlite3.Connection, provvisoria: Path) -> bool:
    if not isinstance(da, motore.Connessioni):
        return False
    file = _file_del_database(da)
    if file is None or not file.exists():
        return False
    mia = not da.in_transaction
    if mia:
        da.execute("BEGIN")
    try:
        da.execute("SELECT count(*) FROM sqlite_master").fetchone()
        modo = da.execute("PRAGMA journal_mode").fetchone()[0].lower()
        diario = Path(str(file) + "-wal")
        if modo == "wal" and diario.exists() and diario.stat().st_size > 0:
            return False
        with open(file, "rb") as sorgente, open(provvisoria, "wb") as arrivo:
            while True:
                pezzo = sorgente.read(PEZZO_DELLA_COPIA)
                if not pezzo:
                    break
                arrivo.write(pezzo)
            arrivo.flush()
            os.fsync(arrivo.fileno())
        return True
    finally:
        if mia:
            da.execute("COMMIT")


def _copia_verificata(da: sqlite3.Connection, destinazione: Path) -> None:
    provvisoria = Path(str(destinazione) + IN_ARRIVO)
    try:
        if not _copia_dritta(da, provvisoria):
            _togli_con_i_compagni(provvisoria)
            dentro = motore.apri(provvisoria)
            try:
                da.backup(dentro)
            finally:
                dentro.close()
        _passo("copia del database")
        verifica(provvisoria)
        _passo("controllo della copia")
        os.replace(provvisoria, destinazione)
    finally:
        _togli_con_i_compagni(provvisoria)


def pulisci_i_resti(posizione: Posizione) -> int:
    resti = list(posizione.copie.glob("*" + IN_ARRIVO + "*"))
    resti += [Path(str(posizione.database) + IN_ARRIVO + compagno) for compagno in COMPAGNI]
    tolti = 0
    for resto in resti:
        try:
            resto.unlink()
        except FileNotFoundError:
            continue
        except OSError:
            registro.errore("copie.resto_non_tolto")
            continue
        tolti += 1
    if tolti:
        registro.evento("copie.resti_tolti", quanti=tolti)
    return tolti


def fai_copia(connessione: sqlite3.Connection, posizione: Posizione,
              motivo: str = "chiusura") -> Copia:
    posizione.copie.mkdir(parents=True, exist_ok=True)
    destinazione = posizione.copie / _nome_copia(motivo, posizione.copie)
    _copia_verificata(connessione, destinazione)
    peso = destinazione.stat().st_size
    nato_il = destinazione.stat().st_mtime
    registro.evento("copie.fatta", byte=peso)
    pota(posizione)

    istante, motivo_letto, _ = destinazione.name.split(".", 2)
    return Copia(destinazione, istante, motivo_letto, peso, nato_il)


INTESTAZIONE_CHE_CAMBIA = ((24, 28), (40, 44), (92, 96))
PEZZO_DA_CONFRONTARE = 8 * 1024 * 1024


def _uguali_tranne_i_contatori(uno: Path, due: Path) -> bool:
    if motore.chiave_per(uno) is not None or motore.chiave_per(due) is not None:
        return False
    if uno.stat().st_size != due.stat().st_size:
        return False
    with open(uno, "rb") as a, open(due, "rb") as b:
        primo = True
        while True:
            pezzo_a = a.read(PEZZO_DA_CONFRONTARE)
            pezzo_b = b.read(PEZZO_DA_CONFRONTARE)
            if primo:
                pezzo_a, pezzo_b = bytearray(pezzo_a), bytearray(pezzo_b)
                for inizio, fine in INTESTAZIONE_CHE_CAMBIA:
                    pezzo_a[inizio:fine] = pezzo_b[inizio:fine] = bytes(fine - inizio)
                primo = False
            if pezzo_a != pezzo_b:
                return False
            if not pezzo_a:
                return True


def _ultima_uguale(posizione: Posizione) -> Copia | None:
    diario = Path(str(posizione.database) + "-wal")
    if diario.exists() and diario.stat().st_size > 0:
        return None
    tutte = elenco(posizione)
    if not tutte or tutte[0].nome == prenotata(posizione):
        return None
    ultima = tutte[0]
    try:
        if not _uguali_tranne_i_contatori(posizione.database, ultima.percorso):
            return None
    except OSError:
        return None
    return ultima


def copia_prima_dell_aggiornamento(connessione: sqlite3.Connection,
                                   posizione: Posizione) -> tuple[Copia, bool]:
    motivo = "prima_aggiornamento"
    uguale = _ultima_uguale(posizione)
    if uguale is None:
        return fai_copia(connessione, posizione, motivo), False
    if uguale.motivo == motivo:
        registro.evento("copie.riusata", byte=uguale.byte)
        return uguale, True
    nome = f"{uguale.istante}.{motivo}.sqlite"
    contatore = 1
    while (posizione.copie / nome).exists():
        nome = f"{uguale.istante}-{contatore}.{motivo}.sqlite"
        contatore += 1
    nuovo = posizione.copie / nome
    os.replace(uguale.percorso, nuovo)
    os.utime(nuovo, (uguale.nato_il, uguale.nato_il))
    registro.evento("copie.riusata", byte=uguale.byte)
    return Copia(nuovo, uguale.istante, motivo, uguale.byte, uguale.nato_il), True


def elenco(posizione: Posizione) -> list[Copia]:
    trovate = []
    for percorso in posizione.copie.glob("*.sqlite"):
        pezzi = percorso.name.split(".")
        if len(pezzi) < 3:
            continue
        try:
            informazioni = percorso.stat()
        except OSError:
            continue
        trovate.append(Copia(percorso, pezzi[0], pezzi[1],
                             informazioni.st_size, informazioni.st_mtime))
    return sorted(trovate, key=lambda c: (c.nato_il, c.istante), reverse=True)


def da_tenere(tutte: list[Copia], adesso: float) -> set[str]:
    limite = adesso + UN_GIORNO
    del_futuro = [copia for copia in tutte if copia.nato_il > limite]
    normali = [copia for copia in tutte if copia.nato_il <= limite]
    tenute = _da_tenere_fra(normali, adesso)
    if del_futuro:
        tenute |= _da_tenere_fra(del_futuro, del_futuro[0].nato_il)
        tenute |= _da_tenere_fra(tutte, del_futuro[0].nato_il)
    return tenute


def _da_tenere_fra(copie: list[Copia], adesso: float) -> set[str]:
    questa = _settimana(adesso)
    prime = {_settimana(copia.nato_il): copia.nome for copia in copie}
    return ({copia.nome for copia in copie[:LE_PIU_RECENTI]}
            | {nome for settimana, nome in prime.items()
               if questa - SETTIMANE < settimana <= questa})


def _settimana(istante: float) -> int:
    return int((istante - PRIMO_LUNEDI) // UNA_SETTIMANA)


def pota(posizione: Posizione, adesso: float | None = None) -> int:
    tutte = elenco(posizione)
    tenute = da_tenere(tutte, time.time() if adesso is None else adesso)
    tenuta = prenotata(posizione)
    tolte = 0
    for vecchia in tutte:
        if vecchia.nome in tenute or vecchia.nome == tenuta:
            continue
        try:
            vecchia.percorso.unlink(missing_ok=True)
        except PermissionError:
            registro.avviso("copie.potatura_rimandata")
            continue
        tolte += 1
    if tolte:
        registro.evento("copie.potate", quante=tolte)
    return tolte


GUASTI = (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)


def database_rovinato(errore: BaseException) -> bool:
    if isinstance(errore, DatabaseIncoerente):
        return True
    if not isinstance(errore, motore.DatabaseError):
        return False
    codice = getattr(errore, "sqlite_errorcode", None)
    if codice is None:
        parole = str(errore).lower()
        return "not a database" in parole or "malformed" in parole
    return codice & 0xFF in GUASTI


def _metti_da_parte(database: Path) -> Path:
    istante = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    verso = Path(f"{database}{ROTTO}{istante}")
    contatore = 1
    while verso.exists():
        verso = Path(f"{database}{ROTTO}{istante}-{contatore}")
        contatore += 1
    for compagno in ("-wal", "-shm"):
        accanto = Path(str(database) + compagno)
        if accanto.exists():
            shutil.copy2(accanto, Path(str(verso) + compagno))
    shutil.copy2(database, verso)
    return verso


def ripristina(posizione: Posizione, nome: str) -> Copia:
    sorgente = posizione.copie / nome
    verifica(sorgente)

    if posizione.database.exists():
        rete = posizione.copie / _nome_copia("prima_del_ripristino", posizione.copie)
        try:
            vecchia = motore.apri(posizione.database)
            try:
                _copia_verificata(vecchia, rete)
            finally:
                vecchia.close()
        except (*motore.DatabaseError, DatabaseIncoerente) as errore:
            if not database_rovinato(errore):
                raise
            _metti_da_parte(posizione.database)
            registro.avviso("copie.database_rotto_messo_da_parte")

    arrivo = Path(str(posizione.database) + IN_ARRIVO)
    try:
        shutil.copy2(sorgente, arrivo)
        verifica(arrivo)
        for compagno in ("-wal", "-shm"):
            Path(str(posizione.database) + compagno).unlink(missing_ok=True)
        os.replace(arrivo, posizione.database)
    finally:
        _togli_con_i_compagni(arrivo)
    verifica(posizione.database)

    registro.evento("copie.ripristinata")
    pezzi = sorgente.name.split(".")
    informazioni = sorgente.stat()
    return Copia(sorgente, pezzi[0], pezzi[1], informazioni.st_size, informazioni.st_mtime)


def ripristina_l_ultima_buona(posizione: Posizione) -> Copia:
    for copia in elenco(posizione):
        try:
            verifica(copia.percorso)
        except DatabaseIncoerente:
            registro.avviso("copie.rovinata_saltata")
            continue
        return ripristina(posizione, copia.nome)
    raise DatabaseIncoerente(NESSUNA_BUONA)


NESSUNA_BUONA = ("Nessuna delle copie di sicurezza accanto all'archivio si apre. Non ho cambiato "
                 "niente. Se hai una copia esterna, è il momento di usarla.")
PRENOTAZIONE = "da_rimettere.txt"


def prenotata(posizione: Posizione) -> str | None:
    try:
        nome = (posizione.copie / PRENOTAZIONE).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return nome or None


def prenota(posizione: Posizione, nome: str) -> Copia:
    scelta = next((copia for copia in elenco(posizione) if copia.nome == nome), None)
    if scelta is None:
        raise DatabaseIncoerente("Quella copia non c'è più: ricarica la pagina.")
    verifica(scelta.percorso)
    (posizione.copie / PRENOTAZIONE).write_text(scelta.nome, encoding="utf-8")
    registro.evento("copie.prenotata")
    return scelta


def disdici(posizione: Posizione) -> None:
    (posizione.copie / PRENOTAZIONE).unlink(missing_ok=True)


def rimetti_se_prenotata(posizione: Posizione) -> Copia | None:
    nome = prenotata(posizione)
    if nome is None:
        return None
    if nome not in {copia.nome for copia in elenco(posizione)}:
        disdici(posizione)
        registro.errore("copie.prenotata_sparita")
        return None
    try:
        return ripristina(posizione, nome)
    finally:
        disdici(posizione)
