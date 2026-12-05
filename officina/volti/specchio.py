from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass

from officina.archivio.database import adesso, tutti
from officina.descrittori import vettori

SOGLIA = 0.42


@dataclass
class Volto:
    fotogramma: int
    area: float
    nitidezza: float
    impronta: bytes | None
    id: int | None = None


def somiglianza(uno: bytes, altro: bytes) -> float:
    a, b = vettori.da_byte(uno), vettori.da_byte(altro)
    if len(a) != len(b):
        return -1.0
    return sum(x * y for x, y in zip(a, b, strict=True))


def di_chi_e_riflesso(volti: list[Volto], soglia: float | None = None) -> list[int | None]:
    soglia = SOGLIA if soglia is None else soglia
    fuori: list[int | None] = [None] * len(volti)
    if soglia <= 0:
        return fuori
    ordine = sorted(range(len(volti)),
                    key=lambda i: (volti[i].id is None, -volti[i].area, -volti[i].nitidezza, i))
    tenuti: list[int] = []
    for i in ordine:
        volto = volti[i]
        migliore, quanto = None, soglia
        if volto.impronta is not None and volto.id is None:
            for k in tenuti:
                altro = volti[k]
                if altro.fotogramma != volto.fotogramma or altro.impronta is None:
                    continue
                ora = somiglianza(volto.impronta, altro.impronta)
                if ora >= quanto:
                    migliore, quanto = k, ora
        if migliore is None:
            tenuti.append(i)
        else:
            fuori[i] = migliore
    return fuori


def salva_riflesso(connessione: sqlite3.Connection, volto_id: int, scatto_id: int,
                   file_id, fotogramma: int, riquadro, area: float, nitidezza: float,
                   sicurezza: float, impronta: bytes | None, modello: str, versione: str,
                   trovato_il: str, persona_prima: int | None = None) -> None:
    connessione.execute(
        """
        INSERT INTO volti_riflessi (volto_id, scatto_id, file_id, fotogramma, riquadro,
                                    area, nitidezza, sicurezza, impronta, modello,
                                    versione, persona_prima, trovato_il, spostato_il)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (volto_id, scatto_id, file_id, fotogramma,
         riquadro if isinstance(riquadro, str) else json.dumps(list(riquadro)),
         area, nitidezza, sicurezza, impronta, modello, versione, persona_prima,
         trovato_il, adesso()))


_GIA_SCELTI = """
    SELECT volto_copertina AS id FROM persone WHERE volto_copertina IS NOT NULL
    UNION SELECT volto_id FROM ritocchi WHERE volto_id IS NOT NULL
    UNION SELECT riga_id FROM persone_tolte WHERE dove = 'volto'
"""


def sistema_gli_scatti(connessione: sqlite3.Connection,
                       soglia: float | None = None) -> int:
    from officina.modello import corpi as corpi_mod

    soglia = SOGLIA if soglia is None else soglia
    if soglia <= 0:
        return 0
    intoccabili = {riga["id"] for riga in tutti(connessione, _GIA_SCELTI)}
    scatti = [riga["scatto_id"] for riga in tutti(
        connessione,
        "SELECT scatto_id FROM volti WHERE impronta IS NOT NULL "
        "GROUP BY scatto_id, fotogramma, modello, versione HAVING count(*) > 1")]
    spostati = 0
    for scatto_id in sorted(set(scatti)):
        righe = [dict(r) for r in tutti(
            connessione, "SELECT * FROM volti WHERE scatto_id = ? ORDER BY id", scatto_id)]
        per_modello: dict[tuple, list[dict]] = {}
        for riga in righe:
            per_modello.setdefault((riga["modello"], riga["versione"]), []).append(riga)
        toccato = False
        for gruppo in per_modello.values():
            volti = [Volto(r["fotogramma"], r["area"], r["nitidezza"], r["impronta"],
                           None if _si_puo_spostare(r, intoccabili) else r["id"])
                     for r in gruppo]
            for i, di in enumerate(di_chi_e_riflesso(volti, soglia)):
                if di is None:
                    continue
                riga, padrone = gruppo[i], gruppo[di]
                salva_riflesso(connessione, padrone["id"], scatto_id, riga["file_id"],
                               riga["fotogramma"], riga["riquadro"], riga["area"],
                               riga["nitidezza"], riga["sicurezza"], riga["impronta"],
                               riga["modello"], riga["versione"], riga["trovato_il"],
                               riga["persona_id"])
                connessione.execute("DELETE FROM volti WHERE id = ?", (riga["id"],))
                spostati += 1
                toccato = True
        if toccato:
            corpi_mod.ricollega(connessione, scatto_id)
    return spostati


def _si_puo_spostare(riga: dict, intoccabili: set[int]) -> bool:
    return riga["deciso_da"] == "sistema" and riga["id"] not in intoccabili
