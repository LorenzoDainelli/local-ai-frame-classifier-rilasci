from __future__ import annotations

import sqlite3
from pathlib import Path

try:
    from sqlcipher3 import dbapi2 as _cifrato
except ImportError:
    _cifrato = None

HMAC_DELLE_PAGINE = "HMAC_SHA256"
KDF_DELLE_PAGINE = "PBKDF2_HMAC_SHA256"
PAGINA = 4096
LUNGHEZZA_CHIAVE = 32
ISTRUZIONI_TENUTE = 8192

MANCA = (
    "Per tenere l'archivio cifrato anche mentre il programma è aperto serve la "
    "libreria «sqlcipher3-wheels», che non è installata. Si mette con:\n\n"
    "    pip install sqlcipher3-wheels\n\n"
    "Non ho toccato niente: l'archivio è ancora com'era.")


def _impostazioni_di_partenza() -> None:
    if _cifrato is None:
        return
    prova = _cifrato.connect(":memory:")
    try:
        prova.execute("PRAGMA cipher_log_level = NONE")
        prova.execute(f"PRAGMA cipher_default_page_size = {PAGINA}")
        prova.execute(f"PRAGMA cipher_default_hmac_algorithm = {HMAC_DELLE_PAGINE}")
        prova.execute(f"PRAGMA cipher_default_kdf_algorithm = {KDF_DELLE_PAGINE}")
    finally:
        prova.close()


_impostazioni_di_partenza()


def _di_tutti(nome: str) -> tuple:
    if _cifrato is None:
        return (getattr(sqlite3, nome),)
    return (getattr(sqlite3, nome), getattr(_cifrato, nome))


Error = _di_tutti("Error")
DatabaseError = _di_tutti("DatabaseError")
OperationalError = _di_tutti("OperationalError")
IntegrityError = _di_tutti("IntegrityError")
Connessioni = (sqlite3.Connection,) + (() if _cifrato is None else (_cifrato.Connection,))
Righe = (sqlite3.Row,) + (() if _cifrato is None else (_cifrato.Row,))


def c_e_la_cifratura() -> bool:
    return _cifrato is not None


def versione_della_cifratura() -> str | None:
    if _cifrato is None:
        return None
    prova = _cifrato.connect(":memory:")
    try:
        riga = prova.execute("PRAGMA cipher_version").fetchone()
    finally:
        prova.close()
    return riga[0] if riga else None


def serve_la_cifratura() -> None:
    from officina.errori import ErroreOfficina

    if _cifrato is None:
        raise ErroreOfficina(MANCA, codice="manca_sqlcipher")


def e_cifrata(connessione) -> bool:
    return _cifrato is not None and isinstance(connessione, _cifrato.Connection)


def metti_la_chiave(connessione, chiave: bytes) -> None:
    if len(chiave) != LUNGHEZZA_CHIAVE:
        raise ValueError("chiave della lunghezza sbagliata")
    connessione.execute("PRAGMA cipher_log_level = NONE")
    connessione.execute(f"PRAGMA key = \"x'{bytes(chiave).hex()}'\"")
    connessione.execute(f"PRAGMA cipher_page_size = {PAGINA}")
    connessione.execute(f"PRAGMA cipher_hmac_algorithm = {HMAC_DELLE_PAGINE}")
    connessione.execute(f"PRAGMA cipher_kdf_algorithm = {KDF_DELLE_PAGINE}")
    connessione.execute("PRAGMA cipher_memory_security = OFF")
    connessione.execute("PRAGMA temp_store = MEMORY")


def connetti(percorso, chiave: bytes | None = None, **parametri):
    if chiave is None:
        return sqlite3.connect(percorso, **parametri)
    serve_la_cifratura()
    parametri.pop("uri", None)
    parametri.setdefault("cached_statements", ISTRUZIONI_TENUTE)
    connessione = _cifrato.connect(str(percorso), **parametri)
    try:
        metti_la_chiave(connessione, chiave)
    except BaseException:
        connessione.close()
        raise
    return connessione


def riga_per(connessione):
    return _cifrato.Row if e_cifrata(connessione) else sqlite3.Row


def chiave_per(percorso) -> bytes | None:
    from officina import forziere

    return forziere.chiave_del_database(Path(percorso))


def apri(percorso, **parametri):
    return connetti(percorso, chiave_per(percorso), **parametri)


def si_legge(connessione) -> None:
    connessione.execute("SELECT count(*) FROM sqlite_master").fetchone()


def _chiave_in_sql(chiave: bytes | None) -> str:
    return "''" if chiave is None else f"\"x'{bytes(chiave).hex()}'\""


def _nome(testo: str) -> str:
    return '"' + testo.replace('"', '""') + '"'


INTERNE = ("sqlite_sequence", "sqlite_stat1", "sqlite_stat4")


def _tabelle(connessione, schema: str) -> list[tuple[str, str]]:
    return [(riga[0], riga[1]) for riga in connessione.execute(
        f"SELECT name, sql FROM {schema}.sqlite_master WHERE type = 'table' "
        "AND sql IS NOT NULL ORDER BY name").fetchall()]


def _colonne(connessione, schema: str, tabella: str) -> list[str]:
    return [riga[1] for riga in connessione.execute(
        f"PRAGMA {schema}.table_xinfo({_nome(tabella)})").fetchall() if riga[6] in (0, 1)]


def _senza_rowid(connessione, schema: str, tabella: str) -> bool:
    riga = connessione.execute(
        f"SELECT 1 FROM {schema}.pragma_index_list(?) WHERE origin = 'pk'",
        (tabella,)).fetchone()
    if riga is None:
        return False
    try:
        connessione.execute(f"SELECT rowid FROM {schema}.{_nome(tabella)} LIMIT 0")
    except Error:
        return True
    return False


def esporta(da: Path, verso: Path, chiave_da: bytes | None,
            chiave_verso: bytes | None, tranne: dict | None = None, fermati=None) -> None:
    serve_la_cifratura()
    for coda in ("", "-wal", "-shm", "-journal"):
        Path(str(verso) + coda).unlink(missing_ok=True)
    arrivo = _cifrato.connect(str(verso), isolation_level=None)
    try:
        arrivo.execute("PRAGMA cipher_log_level = NONE")
        if chiave_verso is not None:
            metti_la_chiave(arrivo, chiave_verso)
        arrivo.execute("PRAGMA temp_store = MEMORY")
        arrivo.execute("PRAGMA journal_mode = DELETE")
        scritta = str(da).replace("'", "''")
        arrivo.execute(f"ATTACH DATABASE '{scritta}' AS sorgente KEY {_chiave_in_sql(chiave_da)}")
        si_legge_lo_schema(arrivo, "sorgente")
        vuoto = arrivo.execute("PRAGMA sorgente.auto_vacuum").fetchone()[0]
        arrivo.execute(f"PRAGMA main.auto_vacuum = {int(vuoto)}")
        if fermati is not None:
            arrivo.set_progress_handler(fermati, 200_000)
        arrivo.execute("BEGIN")
        try:
            _copia_dentro(arrivo, tranne or {})
            arrivo.execute("COMMIT")
        except BaseException:
            arrivo.set_progress_handler(None, 0)
            if arrivo.in_transaction:
                arrivo.execute("ROLLBACK")
            raise
        arrivo.set_progress_handler(None, 0)
        arrivo.execute("DETACH DATABASE sorgente")
    finally:
        arrivo.close()
    _fsync(verso)


def si_legge_lo_schema(connessione, schema: str = "main") -> None:
    connessione.execute(f"SELECT count(*) FROM {schema}.sqlite_master").fetchone()


def _dove(tranne: dict, tabella: str) -> str:
    condizione = tranne.get(tabella)
    return f" WHERE ({condizione}) IS NOT TRUE" if condizione else ""


def _copia_dentro(arrivo, tranne: dict) -> None:
    oggetti = arrivo.execute(
        "SELECT type, name, sql FROM sorgente.sqlite_master WHERE sql IS NOT NULL "
        "ORDER BY rowid").fetchall()
    for tipo, nome, sql in oggetti:
        if tipo == "table" and nome not in INTERNE:
            arrivo.execute(sql)
    for tipo, nome, _ in oggetti:
        if tipo != "table" or nome in INTERNE:
            continue
        colonne = _colonne(arrivo, "sorgente", nome)
        elenco = ", ".join(_nome(c) for c in colonne)
        if _senza_rowid(arrivo, "sorgente", nome):
            arrivo.execute(f"INSERT INTO main.{_nome(nome)} ({elenco}) "
                           f"SELECT {elenco} FROM sorgente.{_nome(nome)}{_dove(tranne, nome)}")
        else:
            arrivo.execute(f"INSERT INTO main.{_nome(nome)} (rowid, {elenco}) "
                           f"SELECT rowid, {elenco} FROM sorgente.{_nome(nome)}"
                           f"{_dove(tranne, nome)}")
    interne = {nome for tipo, nome, _ in oggetti if tipo == "table" and nome in INTERNE}
    if "sqlite_sequence" in interne:
        arrivo.execute("DELETE FROM main.sqlite_sequence")
        arrivo.execute("INSERT INTO main.sqlite_sequence SELECT * FROM sorgente.sqlite_sequence")
    for tipo, nome, sql in oggetti:
        if tipo in ("index", "view", "trigger"):
            arrivo.execute(sql)
    statistiche = [nome for nome in ("sqlite_stat1", "sqlite_stat4") if nome in interne]
    if statistiche:
        arrivo.execute("PRAGMA main.analysis_limit = 1")
        arrivo.execute("ANALYZE main")
        arrivo.execute("PRAGMA main.analysis_limit = 0")
    for statistica in ("sqlite_stat1", "sqlite_stat4"):
        if arrivo.execute("SELECT 1 FROM main.sqlite_master WHERE name = ?",
                          (statistica,)).fetchone() is None:
            continue
        arrivo.execute(f"DELETE FROM main.{statistica}")
        if statistica in interne:
            arrivo.execute(f"INSERT INTO main.{statistica} SELECT * FROM sorgente.{statistica}")
    for nome in ("user_version", "application_id"):
        valore = arrivo.execute(f"PRAGMA sorgente.{nome}").fetchone()[0]
        arrivo.execute(f"PRAGMA main.{nome} = {int(valore)}")


def solo_per_leggere(percorso: Path, chiave: bytes | None):
    serve_la_cifratura()
    connessione = _cifrato.connect(str(percorso), isolation_level=None)
    connessione.execute("PRAGMA cipher_log_level = NONE")
    if chiave is not None:
        metti_la_chiave(connessione, chiave)
    connessione.execute("PRAGMA query_only = ON")
    return connessione


class Diversi(Exception):
    pass


def _valore_esatto(valore):
    if isinstance(valore, float):
        import struct

        return ("r", struct.pack("<d", valore))
    return (type(valore).__name__, valore)


def peso_pieno(percorso: Path, chiave: bytes | None) -> int:
    connessione = solo_per_leggere(percorso, chiave)
    try:
        pagine, vuote, grande = (
            int(connessione.execute(f"PRAGMA {nome}").fetchone()[0])
            for nome in ("page_count", "freelist_count", "page_size"))
        return max(0, pagine - vuote) * grande
    finally:
        connessione.close()


def confronta(uno: Path, chiave_uno: bytes | None, due: Path,
              chiave_due: bytes | None, letti=None, tranne: dict | None = None) -> int:
    prima = solo_per_leggere(uno, chiave_uno)
    seconda = solo_per_leggere(due, chiave_due)
    righe = 0
    try:
        prima.execute("BEGIN")
        seconda.execute("BEGIN")
        schema = ("SELECT type, name, tbl_name, sql FROM sqlite_master "
                  "WHERE name NOT IN ('sqlite_stat1', 'sqlite_stat4') ORDER BY type, name")
        if prima.execute(schema).fetchall() != seconda.execute(schema).fetchall():
            raise Diversi("lo schema non è uguale")
        for nome in ("user_version", "application_id"):
            if (prima.execute(f"PRAGMA {nome}").fetchone()[0]
                    != seconda.execute(f"PRAGMA {nome}").fetchone()[0]):
                raise Diversi(nome)
        for nome, _ in _tabelle(prima, "main"):
            if nome in ("sqlite_stat1", "sqlite_stat4"):
                continue
            righe += _confronta_la_tabella(prima, seconda, nome, letti,
                                           _dove(tranne or {}, nome))
        prima.execute("COMMIT")
        seconda.execute("COMMIT")
    finally:
        prima.close()
        seconda.close()
    return righe


def _confronta_la_tabella(prima, seconda, nome: str, letti=None, dove: str = "") -> int:
    colonne = _colonne(prima, "main", nome)
    elenco = ", ".join(_nome(c) for c in colonne)
    if _senza_rowid(prima, "main", nome):
        ordine = ", ".join(str(n) for n in range(1, len(colonne) + 1))
        inizio, fine = f"SELECT {elenco} FROM {_nome(nome)}", f" ORDER BY {ordine}"
    else:
        inizio, fine = f"SELECT rowid, {elenco} FROM {_nome(nome)}", " ORDER BY rowid"
    a = prima.execute(inizio + dove + fine)
    b = seconda.execute(inizio + fine)
    contate = 0
    while True:
        pezzo_a = a.fetchmany(2000)
        pezzo_b = b.fetchmany(2000)
        if len(pezzo_a) != len(pezzo_b):
            raise Diversi(f"righe diverse nella tabella {nome}")
        if not pezzo_a:
            return contate
        for riga_a, riga_b in zip(pezzo_a, pezzo_b, strict=True):
            if tuple(map(_valore_esatto, riga_a)) != tuple(map(_valore_esatto, riga_b)):
                raise Diversi(f"una riga diversa nella tabella {nome}")
        contate += len(pezzo_a)
        if letti is not None:
            letti(sum(len(v) for riga in pezzo_a for v in riga if isinstance(v, (bytes, str))))


def _fsync(percorso: Path) -> None:
    import os

    with open(percorso, "rb+") as file:
        os.fsync(file.fileno())
