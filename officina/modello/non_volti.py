from __future__ import annotations

import json
import sqlite3

from officina.archivio.database import adesso, tutti, uno
from officina.errori import OperazioneNonPermessa

COLONNE = ("scatto_id, file_id, fotogramma, riquadro, area, nitidezza, sicurezza, impronta, "
           "modello, versione, deciso_da, trovato_il")


def elenco(connessione: sqlite3.Connection) -> list[dict]:
    return [{**dict(riga), "riquadro": json.loads(riga["riquadro"])} for riga in tutti(
        connessione, "SELECT id, riquadro FROM non_volti ORDER BY tolto_il DESC, id DESC")]


def nello_scatto(connessione: sqlite3.Connection, scatto_id: int) -> list:
    return tutti(connessione, "SELECT fotogramma, riquadro FROM non_volti WHERE scatto_id = ?",
                 scatto_id)


def _ricollega(connessione: sqlite3.Connection, scatti) -> None:
    from officina.modello import corpi

    for scatto_id in sorted(set(scatti)):
        corpi.ricollega(connessione, scatto_id)


def segna(connessione: sqlite3.Connection, volti: list[int]) -> int:
    trovati = [riga for volto in sorted(set(volti)) if (riga := uno(
        connessione, "SELECT id, scatto_id, persona_id FROM volti WHERE id = ?", volto))]
    if not trovati:
        raise OperazioneNonPermessa("Non hai scelto nessun volto.")
    ora = adesso()
    for riga in trovati:
        connessione.execute(
            f"INSERT INTO non_volti ({COLONNE}, persona_prima, tolto_il) "
            f"SELECT {COLONNE}, persona_id, ? FROM volti WHERE id = ?", (ora, riga["id"]))
        connessione.execute("DELETE FROM volti WHERE id = ?", (riga["id"],))
    for persona_id in {riga["persona_id"] for riga in trovati} - {None}:
        connessione.execute(
            "DELETE FROM persone WHERE id = ? AND nome IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM volti WHERE persona_id = persone.id) "
            "AND NOT EXISTS (SELECT 1 FROM persone_negli_scatti WHERE persona_id = persone.id) "
            "AND NOT EXISTS (SELECT 1 FROM corpi_delle_persone WHERE persona_id = persone.id "
            "AND risposta = 'si')", (persona_id,))
    _ricollega(connessione, (riga["scatto_id"] for riga in trovati))
    return len(trovati)


def rimetti(connessione: sqlite3.Connection, quale: int) -> int:
    from officina.modello import persone

    riga = uno(connessione, "SELECT n.scatto_id, p.id AS persona FROM non_volti n "
               "LEFT JOIN persone p ON p.id = n.persona_prima AND p.stato IN ('attiva', 'ignora') "
               "WHERE n.id = ?", quale)
    if riga is None:
        raise OperazioneNonPermessa("Questa faccia è già tornata al suo posto.")
    persona = riga["persona"] or persone.crea(connessione)
    volto = connessione.execute(
        f"INSERT INTO volti ({COLONNE}, persona_id) SELECT {COLONNE}, ? FROM non_volti "
        "WHERE id = ?", (persona, quale)).lastrowid
    connessione.execute("DELETE FROM non_volti WHERE id = ?", (quale,))
    _ricollega(connessione, [riga["scatto_id"]])
    return volto


__all__ = ["elenco", "nello_scatto", "rimetti", "segna"]
