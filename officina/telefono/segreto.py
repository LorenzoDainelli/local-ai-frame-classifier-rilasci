from __future__ import annotations

import json
import secrets
import sqlite3

from officina.archivio.database import adesso, esegui, leggi_stato, scrivi_stato

CHIAVE = "segreto_dei_telefoni"
LUNGHEZZA = 32


def se_c_e(connessione: sqlite3.Connection) -> bytes | None:
    gia = leggi_stato(connessione, CHIAVE)
    if not isinstance(gia, str):
        return None
    try:
        letto = bytes.fromhex(gia)
    except ValueError:
        return None
    return letto if len(letto) == LUNGHEZZA else None


def del_archivio(connessione: sqlite3.Connection) -> bytes:
    gia = se_c_e(connessione)
    if gia:
        return gia
    nuovo = secrets.token_hex(LUNGHEZZA)
    esegui(connessione,
           "INSERT INTO stato (chiave, valore, aggiornato_il) VALUES (?, ?, ?) "
           "ON CONFLICT(chiave) DO NOTHING",
           CHIAVE, json.dumps(nuovo), adesso())
    scritto = se_c_e(connessione)
    if scritto:
        return scritto
    scrivi_stato(connessione, CHIAVE, nuovo)
    return bytes.fromhex(nuovo)


def dell_archivio_aperto(archivio) -> bytes:
    with archivio.scrittura_di_servizio() as connessione:
        return del_archivio(connessione)
