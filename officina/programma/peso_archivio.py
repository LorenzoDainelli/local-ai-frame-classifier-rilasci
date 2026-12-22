from __future__ import annotations

import sqlite3
import time
from collections import Counter

from officina.archivio import copie, motore

GB = 1024 ** 3
MB = 1024 ** 2
SECONDI_PER_LE_TABELLE = 1.0
PASSI_TRA_UN_CONTROLLO = 10_000


def _gb(byte: float) -> str:
    return f"{byte / GB:.2f}"


def _per_tabella(connessione: sqlite3.Connection,
                 secondi: float) -> tuple[list[tuple[str, int, int]], int]:
    tabelle = [riga[0] for riga in connessione.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    scade = time.monotonic() + secondi
    fuori = []
    connessione.set_progress_handler(lambda: time.monotonic() >= scade, PASSI_TRA_UN_CONTROLLO)
    try:
        for tabella in tabelle:
            if time.monotonic() >= scade:
                break
            try:
                colonne = [riga[1] for riga in connessione.execute(f'PRAGMA table_info("{tabella}")')
                           if (riga[2] or "").upper() in {"BLOB", "TEXT", ""}]
                somma = " + ".join(f'coalesce(sum(length("{colonna}")), 0)'
                                   for colonna in colonne) or "0"
                righe, byte = connessione.execute(
                    f'SELECT count(*), {somma} FROM "{tabella}"').fetchone()
            except motore.OperationalError:
                if time.monotonic() < scade:
                    raise
                break
            fuori.append((tabella, int(righe), int(byte)))
    finally:
        connessione.set_progress_handler(None, 0)
    return sorted(fuori, key=lambda t: t[2], reverse=True), len(tabelle)


def _pesi_delle_pagine(connessione: sqlite3.Connection) -> dict[str, int] | None:
    try:
        return {nome: int(byte) for nome, byte in connessione.execute(
            "SELECT name, sum(pgsize) FROM dbstat GROUP BY name")}
    except motore.OperationalError:
        return None


def pesa_tutto(archivio) -> str:
    partita = time.monotonic()
    with archivio.lettura() as connessione:
        pagina = connessione.execute("PRAGMA page_size").fetchone()[0]
        pagine = connessione.execute("PRAGMA page_count").fetchone()[0]
        libere = connessione.execute("PRAGMA freelist_count").fetchone()[0]
        di_chi = {nome: (tipo, tabella) for nome, tipo, tabella in connessione.execute(
            "SELECT name, type, tbl_name FROM sqlite_master WHERE type IN ('table', 'index')")}
        pesi = _pesi_delle_pagine(connessione)
        contate = _per_tabella(connessione, float("inf"))[0]
        divise = _impronte_divise(connessione, getattr(getattr(archivio, "dove", None),
                                                       "modelli", None))
    righe = {tabella: quante for tabella, quante, _ in contate}
    dati = {tabella: byte for tabella, _, byte in contate}
    tabelle = sorted(righe)
    fuori = ["Peso di tutto il database",
             (f"pagine {pagine} da {pagina} byte · GB {_gb(pagine * pagina)} · "
              f"libere {libere} (GB {_gb(libere * pagina)} vuoti dentro il file)")]
    if pesi is not None:
        indici: dict[str, int] = {}
        for nome, byte in pesi.items():
            tipo, tabella = di_chi.get(nome, ("table", nome))
            if tipo == "index":
                indici[tabella] = indici.get(tabella, 0) + byte
        voci = [(tabella, righe[tabella], pesi.get(tabella, 0), indici.get(tabella, 0),
                 dati[tabella]) for tabella in tabelle]
        voci.sort(key=lambda voce: voce[2] + voce[3], reverse=True)
        fuori.append("misurato: pagine vere sul disco")
        fuori.append("tabella · righe · MB della tabella · MB dei suoi indici · MB di dati")
        fuori += [f"{tabella} · {quante} · {byte / MB:.1f} · {indice / MB:.1f} · {dentro / MB:.1f}"
                  for tabella, quante, byte, indice, dentro in voci]
    else:
        voci = sorted(((tabella, righe[tabella], dati[tabella]) for tabella in tabelle),
                      key=lambda voce: voce[2], reverse=True)
        fuori.append("misurato: solo i dati dentro le righe (indici e spazio delle pagine esclusi)")
        fuori.append("tabella · righe · MB di dati")
        fuori += [f"{tabella} · {quante} · {byte / MB:.1f}" for tabella, quante, byte in voci]
    fuori += divise
    fuori.append(f"letto per intero in {time.monotonic() - partita:.0f} s")
    return "\n".join(fuori)


def _in_uso(connessione: sqlite3.Connection, cartella_modelli) -> dict[str, list[str]]:
    from pathlib import Path

    from officina import ricerca
    from officina.apprendimento import proposte

    usi: dict[str, list[str]] = {}
    try:
        nome, versione = proposte.scegli_descrittore(connessione)
    except (*motore.Error, ValueError):
        nome, versione = None, None
    if nome:
        usi.setdefault(f"{nome} {versione}", []).append("proposte")
    if cartella_modelli is not None:
        try:
            parole, _avviso = ricerca.per_le_parole(connessione, Path(cartella_modelli))
        except (*motore.Error, OSError, ValueError):
            parole = None
        if parole:
            usi.setdefault(f"parole:{parole}", []).append("parole")
    return usi


def _impronte_divise(connessione: sqlite3.Connection, cartella_modelli) -> list[str]:
    usi = _in_uso(connessione, cartella_modelli)
    righe = connessione.execute(
        "SELECT i.descrittore, i.versione, "
        "CASE WHEN i.inquadratura = 'intera' THEN 'intera' "
        "WHEN i.inquadratura GLOB 'griglia_*' THEN 'griglia' ELSE i.inquadratura END, "
        "s.genere, count(*), total(length(i.valori)), count(DISTINCT i.scatto_id) "
        "FROM impronte i JOIN scatti s ON s.id = i.scatto_id "
        "GROUP BY 1, 2, 3, 4 ORDER BY 6 DESC").fetchall()
    fuori = [("impronte divise: modello · versione · tipo · foto o video · righe · MB · scatti · "
              "usato per")]
    for descrittore, versione, tipo, genere, quante, byte, scatti in righe:
        uso = usi.get(f"{descrittore} {versione}", []) + usi.get(f"parole:{descrittore}", [])
        fuori.append(f"{descrittore} · {versione} · {tipo} · {genere} · {quante} · "
                     f"{byte / MB:.1f} · {scatti} · {', '.join(uso) or '-'}")
    fuori.append("aspetti divisi: modello · righe · MB")
    fuori += [f"{modello} · {quante} · {byte / MB:.1f}" for modello, quante, byte in
              connessione.execute(
                  "SELECT modello, count(*), total(length(vettore)) + "
                  "total(coalesce(length(visibili), 0)) FROM aspetti "
                  "GROUP BY modello ORDER BY 3 DESC").fetchall()]
    return fuori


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
            misurate, quante = _per_tabella(connessione, SECONDI_PER_LE_TABELLE)
            if len(misurate) < quante:
                fuori.append(f"tabelle misurate: {len(misurate)} di {quante} "
                             f"(le altre no, per rispondere entro {SECONDI_PER_LE_TABELLE:g} s)")
            fuori.append("tabella · righe · MB di dati")
            fuori += [f"{tabella} · {righe} · {byte / MB:.1f}"
                      for tabella, righe, byte in misurate[:25]]
    except motore.Error as errore:
        fuori.append(f"lettura non riuscita: {type(errore).__name__}")
    try:
        fuori += _copie(posizione)
    except OSError as errore:
        fuori.append(f"Copie di riserva: non lette ({type(errore).__name__})")
    return "\n".join(fuori)
