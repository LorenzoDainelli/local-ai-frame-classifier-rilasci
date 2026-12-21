from __future__ import annotations

import functools
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

CARTELLA = Path(__file__).parent


def adesso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


MESI = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno",
        "luglio", "agosto", "settembre", "ottobre", "novembre", "dicembre")


def ora_di_qui(istante: str | None) -> datetime | None:
    testo = str(istante or "").strip()
    if not testo:
        return None
    try:
        momento = datetime.strptime(testo[:15], "%Y%m%d-%H%M%S")
    except ValueError:
        try:
            momento = datetime.fromisoformat(testo.replace("Z", "+00:00"))
        except ValueError:
            return None
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.astimezone()


def ora_a_parole(istante: str | None) -> str:
    qui = ora_di_qui(istante)
    if qui is None:
        return str(istante or "")
    return f"{qui.day} {MESI[qui.month - 1]} {qui.year}, {qui:%H:%M}"


MEGA = 1024 * 1024
MEMORIA_PRINCIPALE = (64 * MEGA, 512 * MEGA, 32)
MEMORIA_LETTORE = (16 * MEGA, 128 * MEGA, 256)


@functools.lru_cache(maxsize=1)
def _ram_libera_all_avvio() -> int | None:
    from officina.miglioria import ram

    try:
        return ram.libera()
    except (OSError, ValueError, AttributeError):
        return None


def memoria_per(principale: bool, libera: int | None = None) -> int:
    minimo, massimo, parte = MEMORIA_PRINCIPALE if principale else MEMORIA_LETTORE
    if libera is None:
        libera = _ram_libera_all_avvio()
    if not libera:
        return minimo
    return max(minimo, min(massimo, libera // parte))


def memoria_cifrata_per(percorso: Path, principale: bool,
                        libera: int | None = None) -> int:
    di_solito = memoria_per(principale, libera)
    try:
        peso = Path(percorso).stat().st_size
    except OSError:
        peso = 0
    voluta = int(peso * MARGINE_DELLA_CACHE_CIFRATA) + MINIMO_IN_PIU_CIFRATO
    if libera is None:
        libera = _ram_libera_all_avvio()
    tetto = (libera // PARTE_MASSIMA_CIFRATA) if libera else voluta
    return max(di_solito, min(voluta, tetto))


MARGINE_DELLA_CACHE_CIFRATA = 1.25
MINIMO_IN_PIU_CIFRATO = 64 * MEGA
PARTE_MASSIMA_CIFRATA = 2


def connetti(percorso: Path, principale: bool = False) -> sqlite3.Connection:
    from officina.archivio import motore

    percorso.parent.mkdir(parents=True, exist_ok=True)
    chiave = motore.chiave_per(percorso)
    connessione = motore.connetti(
        percorso,
        chiave,
        check_same_thread=False,
        isolation_level=None,
        timeout=30.0,
    )
    connessione.row_factory = motore.riga_per(connessione)
    connessione.execute("PRAGMA journal_mode = WAL")
    connessione.execute("PRAGMA foreign_keys = ON")
    connessione.execute("PRAGMA synchronous = FULL")
    connessione.execute("PRAGMA busy_timeout = 30000")
    connessione.execute("PRAGMA temp_store = MEMORY")
    memoria = (memoria_per(principale) if chiave is None
               else memoria_cifrata_per(percorso, principale))
    connessione.execute(f"PRAGMA cache_size = -{memoria // 1024}")
    return connessione


def non_ha_mai_guardato(connessione: sqlite3.Connection) -> bool:
    riga = connessione.execute(
        "SELECT count(*) AS q FROM sqlite_master "
        "WHERE type = 'table' AND name = 'sqlite_stat1'").fetchone()
    return not (riga["q"] if riga else 0)


def impara_com_e_fatto(connessione: sqlite3.Connection) -> None:
    connessione.execute("ANALYZE")


RIGHE_PER_LE_STATISTICHE = 1000


def ripassa_com_e_fatto(connessione: sqlite3.Connection) -> None:
    connessione.execute(f"PRAGMA analysis_limit = {RIGHE_PER_LE_STATISTICHE}")
    connessione.execute("PRAGMA optimize")


def istruzioni(testo: str):
    pezzo = []
    dentro_apici = False
    for riga in testo.splitlines():
        if not dentro_apici:
            senza_commento = []
            i = 0
            while i < len(riga):
                if riga[i] == "'":
                    dentro_apici = not dentro_apici
                elif not dentro_apici and riga[i:i + 2] == "--":
                    break
                senza_commento.append(riga[i])
                i += 1
            riga = "".join(senza_commento)
        pezzo.append(riga)
        unite = "\n".join(pezzo)
        while ";" in unite and not dentro_apici:
            prima, _, dopo = unite.partition(";")
            if prima.strip():
                yield prima.strip()
            unite = dopo
            pezzo = [dopo]
    resto = "\n".join(pezzo).strip()
    if resto:
        yield resto


def crea_da_zero(connessione: sqlite3.Connection) -> None:
    testo = (CARTELLA / "schema.sql").read_text(encoding="utf-8")
    for istruzione in istruzioni(testo):
        connessione.execute(istruzione)


def uno(connessione: sqlite3.Connection, sql: str, *parametri) -> sqlite3.Row | None:
    return connessione.execute(sql, parametri).fetchone()


def tutti(connessione: sqlite3.Connection, sql: str, *parametri) -> list[sqlite3.Row]:
    return connessione.execute(sql, parametri).fetchall()


def valore(connessione: sqlite3.Connection, sql: str, *parametri, predefinito=None):
    riga = uno(connessione, sql, *parametri)
    return riga[0] if riga is not None and riga[0] is not None else predefinito


def esegui(connessione: sqlite3.Connection, sql: str, *parametri) -> sqlite3.Cursor:
    return connessione.execute(sql, parametri)


def inserisci(connessione: sqlite3.Connection, sql: str, *parametri) -> int:
    return connessione.execute(sql, parametri).lastrowid


def leggi_impostazione(connessione: sqlite3.Connection, chiave: str, predefinito=None):
    riga = uno(connessione, "SELECT valore FROM impostazioni WHERE chiave = ?", chiave)
    if riga is None:
        return predefinito
    try:
        return json.loads(riga["valore"])
    except json.JSONDecodeError:
        return predefinito


def scrivi_impostazione(connessione: sqlite3.Connection, chiave: str, valore_nuovo,
                        quando: str | None = None) -> None:
    connessione.execute(
        "INSERT INTO impostazioni (chiave, valore, cambiata_il) VALUES (?, ?, ?) "
        "ON CONFLICT(chiave) DO UPDATE SET valore = excluded.valore, "
        "cambiata_il = excluded.cambiata_il",
        (chiave, json.dumps(valore_nuovo, ensure_ascii=False), quando or adesso()),
    )


def scrivi_valore_di_partenza(connessione: sqlite3.Connection, chiave: str,
                              valore) -> None:
    connessione.execute(
        "INSERT INTO impostazioni (chiave, valore, cambiata_il) VALUES (?, ?, NULL) "
        "ON CONFLICT(chiave) DO UPDATE SET valore = excluded.valore, "
        "cambiata_il = NULL",
        (chiave, json.dumps(valore, ensure_ascii=False)),
    )


def leggi_stato(connessione: sqlite3.Connection, chiave: str, predefinito=None):
    riga = uno(connessione, "SELECT valore FROM stato WHERE chiave = ?", chiave)
    if riga is None:
        return predefinito
    try:
        return json.loads(riga["valore"])
    except json.JSONDecodeError:
        return predefinito


def scrivi_stato(connessione: sqlite3.Connection, chiave: str, valore_nuovo) -> None:
    scritto = json.dumps(valore_nuovo, ensure_ascii=False)
    riga = connessione.execute(
        "SELECT valore FROM stato WHERE chiave = ?", (chiave,)).fetchone()
    if riga is not None and riga[0] == scritto:
        return
    connessione.execute(
        "INSERT INTO stato (chiave, valore, aggiornato_il) VALUES (?, ?, ?) "
        "ON CONFLICT(chiave) DO UPDATE SET valore = excluded.valore, "
        "aggiornato_il = excluded.aggiornato_il",
        (chiave, scritto, adesso()),
    )
