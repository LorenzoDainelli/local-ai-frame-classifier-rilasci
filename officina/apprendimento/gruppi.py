from __future__ import annotations

import sqlite3
from typing import Sequence

from officina.archivio import memoria
from officina.archivio.database import tutti

SECONDI_DI_RAFFICA = 4

PEZZO = 900


ORE_DELLA_FOTOCAMERA = ("exif", "xmp", "quicktime")

COLONNE = "id, istante_utc, data_locale, origine_data"


def quando_sono_stati_fatti(connessione: sqlite3.Connection,
                            scatti: Sequence[int] | None = None
                            ) -> dict[int, float | None]:
    if scatti is None:
        righe = tutti(connessione, f"SELECT {COLONNE} FROM scatti")
    elif not scatti:
        return {}
    else:
        scatti = list(dict.fromkeys(scatti))
        righe = []
        for inizio in range(0, len(scatti), PEZZO):
            pezzo = scatti[inizio:inizio + PEZZO]
            segnaposti = ",".join("?" * len(pezzo))
            righe.extend(tutti(
                connessione,
                f"SELECT {COLONNE} FROM scatti WHERE id IN ({segnaposti})",
                *pezzo))
    return {riga["id"]: _quando(riga) for riga in righe}


def _quando(riga) -> float | None:
    if riga["istante_utc"]:
        return _in_secondi(riga["istante_utc"])
    if riga["origine_data"] in ORE_DELLA_FOTOCAMERA:
        return _in_secondi(riga["data_locale"])
    return None


def _in_secondi(istante: str | None) -> float | None:
    if not istante:
        return None
    from datetime import datetime, timezone
    try:
        momento = datetime.fromisoformat(istante.replace("Z", "+00:00"))
    except ValueError:
        return None
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.timestamp()


_raffiche = memoria.Ricordo("le raffiche di tutto l'archivio")


def raffiche_di_tutti(connessione: sqlite3.Connection) -> dict[int, int]:
    return _raffiche.prendi(
        connessione, lambda: _a_raffiche(quando_sono_stati_fatti(connessione)))


def _a_raffiche(quando: dict[int, float | None]) -> dict[int, int]:
    in_ordine = sorted((s for s, t in quando.items() if t is not None),
                       key=lambda s: (quando[s], s))
    gruppo_di: dict[int, int] = {}
    numero = 0
    precedente: float | None = None
    for scatto_id in in_ordine:
        istante = quando[scatto_id]
        if precedente is None or istante - precedente > SECONDI_DI_RAFFICA:
            numero += 1
        gruppo_di[scatto_id] = numero
        precedente = istante
    return gruppo_di


def per_divisione(connessione: sqlite3.Connection,
                  scatti: Sequence[int],
                  quando: dict[int, float | None] | None = None) -> dict[int, int]:
    if not scatti:
        return {}
    if quando is None:
        di_tutti = raffiche_di_tutti(connessione)
        presenti = {s for s in scatti if s in di_tutti}
        presenti.update(quando_sono_stati_fatti(
            connessione, [s for s in scatti if s not in di_tutti]))
        numero = max(di_tutti.values(), default=0)
        fuori: dict[int, int] = {}
        for scatto_id in sorted(presenti):
            if scatto_id in di_tutti:
                fuori[scatto_id] = di_tutti[scatto_id]
            else:
                numero += 1
                fuori[scatto_id] = numero
        return fuori

    in_ordine = sorted(
        (s for s in dict.fromkeys(scatti) if s in quando),
        key=lambda s: (quando[s] is None, quando[s] or 0.0, s))

    gruppo_di: dict[int, int] = {}
    numero = 0
    precedente: float | None = None
    for scatto_id in in_ordine:
        istante = quando[scatto_id]
        if istante is None or precedente is None or \
                abs(istante - precedente) > SECONDI_DI_RAFFICA:
            numero += 1
        gruppo_di[scatto_id] = numero
        precedente = istante
    return gruppo_di


def a_fette(gruppi: Sequence[int], quante: int = 5) -> list[list[int]]:
    distinti = sorted(set(gruppi))
    if not distinti:
        return []
    quante = max(2, min(quante, len(distinti)))
    fetta_del_gruppo = {gruppo: indice % quante for indice, gruppo in enumerate(distinti)}
    fette: list[list[int]] = [[] for _ in range(quante)]
    for posizione, gruppo in enumerate(gruppi):
        fette[fetta_del_gruppo[gruppo]].append(posizione)
    return [fetta for fetta in fette if fetta]
