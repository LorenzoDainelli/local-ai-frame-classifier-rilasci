from __future__ import annotations

import copy
import json
import sqlite3
from collections import Counter
from dataclasses import dataclass

from officina.archivio import memoria
from officina.archivio.database import tutti, uno

_conti_tenuti = memoria.Ricordo("i conti delle cartelle")


@dataclass
class Conto:
    cartella_id: int
    percorso: str
    attiva: bool
    file: int
    spariscono: int
    restano: int
    tagli: int = 0
    tagli_bloccati: int = 0


SOLI_QUI = (
    "SELECT f.id FROM file_media f WHERE EXISTS (SELECT 1 FROM percorsi p "
    "WHERE p.file_id = f.id AND p.cartella_id = ?) "
    "AND NOT EXISTS (SELECT 1 FROM percorsi q WHERE q.file_id = f.id "
    "AND (q.cartella_id IS NULL OR q.cartella_id <> ?))")


def _soli_qui(connessione: sqlite3.Connection, cartella_id: int) -> list[int]:
    return [riga["id"] for riga in tutti(connessione, SOLI_QUI, cartella_id, cartella_id)]


def conta(connessione: sqlite3.Connection, cartella_id: int) -> Conto | None:
    cartella = uno(connessione, "SELECT * FROM cartelle_sorgente WHERE id = ?", cartella_id)
    if cartella is None:
        return None
    soli = _soli_qui(connessione, cartella_id)
    tutti_qui = uno(
        connessione,
        "SELECT count(DISTINCT f.scatto_id) AS scatti, count(DISTINCT f.id) AS file "
        "FROM file_media f JOIN percorsi p ON p.file_id = f.id WHERE p.cartella_id = ?",
        cartella_id)
    solo_qui = set(soli)
    tutto_qui: dict[int, bool] = {}
    for riga in tutti(
            connessione,
            "SELECT f.scatto_id, f.id FROM file_media f WHERE f.scatto_id IN ("
            "SELECT g.scatto_id FROM file_media g WHERE g.id IN (SELECT value FROM json_each(?)))",
            json.dumps(soli)):
        tutto_qui[riga["scatto_id"]] = tutto_qui.get(riga["scatto_id"], True) and riga["id"] in solo_qui
    spariscono = sum(tutto_qui.values())
    conto = Conto(cartella_id=cartella_id, percorso=cartella["percorso"],
                  attiva=bool(cartella["attiva"]), file=tutti_qui["file"],
                  spariscono=spariscono,
                  restano=max(tutti_qui["scatti"] - spariscono, 0))
    return _con_i_tagli(connessione, {cartella_id: conto})[cartella_id]


PER_FILE = (
    "WITH per_file AS (SELECT file_id, min(cartella_id) AS sola FROM percorsi "
    "GROUP BY file_id HAVING count(*) = count(cartella_id) "
    "AND min(cartella_id) = max(cartella_id)) ")

CARTELLA_DI_OGNI_SCATTO = (
    PER_FILE + "SELECT f.scatto_id, min(pf.sola) AS sola FROM file_media f "
    "LEFT JOIN per_file pf ON pf.file_id = f.id "
    "WHERE f.scatto_id IN (SELECT value FROM json_each(?)) GROUP BY f.scatto_id "
    "HAVING count(*) = count(pf.sola) AND min(pf.sola) = max(pf.sola)")


def tagli_che_restano(connessione: sqlite3.Connection) -> dict[int, list[int]]:
    from officina.modello import tolti

    legami = tolti.legami_dei_tagli(connessione)
    if not legami:
        return {}
    scatti = {s for legame in legami for s in legame}
    sola = {riga["scatto_id"]: riga["sola"] for riga in tutti(
        connessione, CARTELLA_DI_OGNI_SCATTO, json.dumps(sorted(scatti)))}
    fuori: dict[int, set[int]] = {}
    for taglio, originale in legami:
        cartella = sola.get(originale)
        if cartella is not None and sola.get(taglio) != cartella:
            fuori.setdefault(cartella, set()).add(taglio)
    return {cartella: sorted(tagli) for cartella, tagli in fuori.items()}


def _con_i_tagli(connessione: sqlite3.Connection, conti: dict[int, Conto]) -> dict[int, Conto]:
    from officina.modello import tolti

    for cartella_id, tagli in tagli_che_restano(connessione).items():
        conto = conti.get(cartella_id)
        if conto is not None:
            conto.tagli = len(tagli)
            conto.tagli_bloccati = len(tolti.bloccati(connessione, tagli))
    return conti


OGNI_PERCORSO = "SELECT file_id, cartella_id FROM percorsi"
OGNI_FILE = "SELECT id, scatto_id FROM file_media WHERE scatto_id IS NOT NULL"


def _la_sola(coppie) -> dict[int, int | None]:
    sola: dict[int, int | None] = {}
    for chi, cartella in coppie:
        sola[chi] = cartella if sola.get(chi, cartella) == cartella else None
    return sola


def _numeri_delle_cartelle(connessione: sqlite3.Connection) -> dict[int, tuple[int, int, int]]:
    cursore = connessione.cursor()
    cursore.row_factory = None
    percorsi = cursore.execute(OGNI_PERCORSO).fetchall()
    scatto_di = dict(cursore.execute(OGNI_FILE).fetchall())
    file_di: dict[int, set[int]] = {}
    for file_id, cartella in percorsi:
        if cartella is not None:
            file_di.setdefault(cartella, set()).add(file_id)
    del_file = _la_sola(percorsi)
    dello_scatto = _la_sola((scatto, del_file.get(file_id))
                            for file_id, scatto in scatto_di.items())
    spariscono = Counter(dello_scatto.values())
    return {cartella: (len({scatto_di[f] for f in file if f in scatto_di}), len(file),
                       spariscono[cartella]) for cartella, file in file_di.items()}


def conti(connessione: sqlite3.Connection) -> dict[int, Conto]:
    return copy.deepcopy(_conti_tenuti.prendi(connessione, lambda: _conti_da_capo(connessione)))


def _conti_da_capo(connessione: sqlite3.Connection) -> dict[int, Conto]:
    cartelle = tutti(connessione, "SELECT id, percorso, attiva FROM cartelle_sorgente")
    if not cartelle:
        return {}
    numeri = _numeri_delle_cartelle(connessione)
    fuori = {}
    for cartella in cartelle:
        scatti, file, via = numeri.get(cartella["id"], (0, 0, 0))
        fuori[cartella["id"]] = Conto(
            cartella_id=cartella["id"], percorso=cartella["percorso"],
            attiva=bool(cartella["attiva"]), file=file, spariscono=via,
            restano=max(scatti - via, 0))
    return _con_i_tagli(connessione, fuori)


def tolte_con_scatti(connessione: sqlite3.Connection) -> list[Conto]:
    righe = tutti(
        connessione,
        "SELECT c.id FROM cartelle_sorgente c WHERE c.attiva = 0 "
        "AND EXISTS (SELECT 1 FROM percorsi p WHERE p.cartella_id = c.id) ORDER BY c.id")
    return [conto for riga in righe if (conto := conta(connessione, riga["id"]))]


def annulla(connessione: sqlite3.Connection, cartella_id: int,
            anche_i_tagli: bool = False) -> int:
    from officina.modello import tolti

    if anche_i_tagli:
        tolti.togli_i_tagli(connessione, tagli_che_restano(connessione).get(cartella_id, []))
    soli = _soli_qui(connessione, cartella_id)
    toccati = [riga["scatto_id"] for riga in tutti(
        connessione,
        "SELECT DISTINCT scatto_id FROM file_media WHERE scatto_id IS NOT NULL "
        "AND id IN (SELECT value FROM json_each(?))", json.dumps(soli))]
    _rimetti_gli_originali(connessione, soli)
    connessione.execute("DELETE FROM percorsi WHERE cartella_id = ?", (cartella_id,))
    connessione.execute("DELETE FROM file_media WHERE id IN (SELECT value FROM json_each(?))",
                        (json.dumps(soli),))
    vuoti = [riga["id"] for riga in tutti(
        connessione,
        "SELECT s.id FROM scatti s WHERE s.id IN (SELECT value FROM json_each(?)) "
        "AND NOT EXISTS (SELECT 1 FROM file_media f WHERE f.scatto_id = s.id)",
        json.dumps(toccati))]
    connessione.execute("DELETE FROM scatti WHERE id IN (SELECT value FROM json_each(?))",
                        (json.dumps(vuoti),))
    for scatto_id in set(toccati) - set(vuoti):
        _rimetti_in_piedi(connessione, scatto_id)
    connessione.execute("DELETE FROM cartelle_sorgente WHERE id = ?", (cartella_id,))
    return len(vuoti)


def _rimetti_in_piedi(connessione: sqlite3.Connection, scatto_id: int) -> None:
    rimasti = tutti(connessione, "SELECT id, genere, ruolo FROM file_media WHERE scatto_id = ? "
                    "ORDER BY id", scatto_id)
    if any(riga["ruolo"] == "principale" for riga in rimasti):
        if not any(riga["ruolo"] == "movimento" for riga in rimasti):
            connessione.execute(
                "UPDATE scatti SET genere = 'foto' WHERE id = ? AND genere = 'live'", (scatto_id,))
        return
    primo = rimasti[0]
    connessione.execute("UPDATE file_media SET ruolo = 'principale' WHERE id = ?", (primo["id"],))
    connessione.execute("UPDATE scatti SET genere = ? WHERE id = ?",
                        ("video" if primo["genere"] == "video" else "foto", scatto_id))


def _rimetti_gli_originali(connessione: sqlite3.Connection, soli: list[int]) -> None:
    from officina.doppioni.decisioni import _disfa

    for riga in tutti(connessione,
                      "SELECT firma FROM doppioni_decisi WHERE scelta = 'tenuto' "
                      "AND tenuto_id IN (SELECT value FROM json_each(?))", json.dumps(soli)):
        _disfa(connessione, riga["firma"])
