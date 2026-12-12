from __future__ import annotations

import sqlite3
from collections import Counter

from officina.archivio import copie

GB = 1024 ** 3
MB = 1024 ** 2


def _gb(byte: float) -> str:
    return f"{byte / GB:.2f}"


def _per_tabella(connessione: sqlite3.Connection) -> list[tuple[str, int, int]]:
    tabelle = [riga[0] for riga in connessione.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    fuori = []
    for tabella in tabelle:
        colonne = [riga[1] for riga in connessione.execute(f'PRAGMA table_info("{tabella}")')
                   if (riga[2] or "").upper() in {"BLOB", "TEXT", ""}]
        somma = " + ".join(f'coalesce(sum(length("{colonna}")), 0)' for colonna in colonne) or "0"
        righe, byte = connessione.execute(f'SELECT count(*), {somma} FROM "{tabella}"').fetchone()
        fuori.append((tabella, int(righe), int(byte)))
    return sorted(fuori, key=lambda t: t[2], reverse=True)


def _copie(posizione) -> list[str]:
    tutte = copie.elenco(posizione)
    if not tutte:
        return ["Copie di riserva: nessuna"]
    totale = sum(copia.byte for copia in tutte)
    motivi = Counter(copia.motivo for copia in tutte)
    fuori = [(f"Copie di riserva: {len(tutte)} · in tutto GB {_gb(totale)} · "
              f"se ne tengono {copie.LE_PIU_RECENTI} recenti + "
              f"una per settimana per {copie.SETTIMANE} settimane"),
             f"la più nuova {tutte[0].quando} · la più vecchia {tutte[-1].quando}",
             "per motivo: " + " · ".join(f"{motivo} {n}" for motivo, n in motivi.most_common())]
    return fuori


def resoconto(archivio) -> str:
    fuori = ["Peso dell'archivio"]
    posizione = archivio.dove
    try:
        fuori.append(f"Database: GB {_gb(posizione.database.stat().st_size)}")
    except OSError:
        fuori.append("Database: non trovato")
    try:
        with archivio.lettura() as connessione:
            pagina = connessione.execute("PRAGMA page_size").fetchone()[0]
            pagine = connessione.execute("PRAGMA page_count").fetchone()[0]
            libere = connessione.execute("PRAGMA freelist_count").fetchone()[0]
            fuori.append(f"pagine {pagine} da {pagina} byte · libere {libere} "
                         f"(GB {_gb(libere * pagina)} vuoti dentro il file)")
            fuori.append("tabella · righe · MB di dati")
            fuori += [f"{tabella} · {righe} · {byte / MB:.1f}"
                      for tabella, righe, byte in _per_tabella(connessione)[:25]]
    except sqlite3.Error as errore:
        fuori.append(f"lettura non riuscita: {type(errore).__name__}")
    try:
        fuori += _copie(posizione)
    except OSError as errore:
        fuori.append(f"Copie di riserva: non lette ({type(errore).__name__})")
    return "\n".join(fuori)
