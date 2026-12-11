from __future__ import annotations

import math
import sqlite3

from officina.archivio.database import (adesso, esegui, inserisci, tutti,
                                        uno, valore)

RAGGIO_METRI = 200.0

METRI_PER_GRADO = 111_320.0


def coordinate_valide(latitudine, longitudine) -> tuple[float | None, float | None]:
    try:
        lat, lon = float(latitudine), float(longitudine)
    except (TypeError, ValueError):
        return None, None
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return None, None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None, None
    return lat, lon


def distanza_metri(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    mezzo = math.radians((lat1 + lat2) / 2)
    dx = (lon2 - lon1) * METRI_PER_GRADO * math.cos(mezzo)
    dy = (lat2 - lat1) * METRI_PER_GRADO
    return math.hypot(dx, dy)


def per_id(connessione: sqlite3.Connection, luogo_id: int) -> sqlite3.Row | None:
    return uno(connessione, "SELECT * FROM luoghi WHERE id = ?", luogo_id)


def elenco(connessione: sqlite3.Connection) -> list[dict]:
    righe = tutti(
        connessione,
        """
        SELECT l.*,
               count(s.id)   AS scatti,
               min(s.giorno) AS dal,
               max(s.giorno) AS al
        FROM luoghi l
        LEFT JOIN scatti s ON s.luogo_id = l.id AND s.fuori_archivio = 0
        GROUP BY l.id
        ORDER BY count(s.id) DESC, l.id
        """)
    return [dict(riga) for riga in righe]


def senza_nome(connessione: sqlite3.Connection) -> int:
    return valore(connessione,
                  "SELECT count(*) FROM luoghi WHERE nome IS NULL OR nome = ''",
                  predefinito=0)


def del_scatto(connessione: sqlite3.Connection, scatto_id: int
               ) -> sqlite3.Row | None:
    return uno(connessione,
               "SELECT l.* FROM luoghi l "
               "JOIN scatti s ON s.luogo_id = l.id WHERE s.id = ?", scatto_id)


def chiama(connessione: sqlite3.Connection, luogo_id: int, nome: str) -> None:
    pulito = (nome or "").strip()
    esegui(connessione, "UPDATE luoghi SET nome = ? WHERE id = ?",
           pulito or None, luogo_id)


def unisci(connessione: sqlite3.Connection, da_id: int, verso_id: int) -> int:
    if da_id == verso_id:
        return 0
    if per_id(connessione, verso_id) is None:
        return 0
    cursore = esegui(connessione,
                     "UPDATE scatti SET luogo_id = ? WHERE luogo_id = ?",
                     verso_id, da_id)
    spostati = cursore.rowcount
    esegui(connessione, "DELETE FROM luoghi WHERE id = ?", da_id)
    _riassesta(connessione, verso_id)
    return spostati


def raggruppa(connessione: sqlite3.Connection,
              raggio: float = RAGGIO_METRI) -> dict:
    conosciuti = [
        {"id": riga["id"], "lat": riga["centro_lat"], "lon": riga["centro_lon"]}
        for riga in tutti(connessione, "SELECT * FROM luoghi")
    ]

    da_sistemare = tutti(
        connessione,
        "SELECT id, latitudine, longitudine FROM scatti "
        "WHERE luogo_id IS NULL AND latitudine IS NOT NULL "
        "AND longitudine IS NOT NULL ORDER BY id")

    conosciuti = [luogo for luogo in conosciuti
                  if coordinate_valide(luogo["lat"], luogo["lon"]) != (None, None)]

    fasce = _Fasce(raggio)
    for luogo in conosciuti:
        fasce.metti(luogo)

    nuovi, sistemati = 0, 0
    for scatto in da_sistemare:
        lat, lon = coordinate_valide(scatto["latitudine"], scatto["longitudine"])
        if lat is None:
            continue
        vicino, quanto = None, None
        for luogo in fasce.vicine(lat):
            quanti_metri = distanza_metri(lat, lon, luogo["lat"], luogo["lon"])
            if quanti_metri <= raggio and (quanto is None or quanti_metri < quanto):
                vicino, quanto = luogo, quanti_metri
        if vicino is None:
            vicino = {"id": inserisci(
                connessione,
                "INSERT INTO luoghi (nome, centro_lat, centro_lon, "
                "raggio_metri, quanti, nato_il) VALUES (NULL, ?, ?, 0, 0, ?)",
                lat, lon, adesso()), "lat": lat, "lon": lon}
            conosciuti.append(vicino)
            fasce.metti(vicino)
            nuovi += 1
        esegui(connessione, "UPDATE scatti SET luogo_id = ? WHERE id = ?",
               vicino["id"], scatto["id"])
        sistemati += 1

    _riassesta_tutti(connessione, [luogo["id"] for luogo in conosciuti])

    senza = valore(connessione,
                   "SELECT count(*) FROM scatti WHERE latitudine IS NULL",
                   predefinito=0)
    return {"sistemati": sistemati, "nuovi": nuovi,
            "luoghi": len(conosciuti), "senza_coordinate": senza}


class _Fasce:

    def __init__(self, raggio: float):
        self.larga = max(raggio, 1.0) / METRI_PER_GRADO
        self._per_fascia: dict[int, list[tuple[int, dict]]] = {}
        self._quanti = 0

    def _fascia(self, lat: float) -> int:
        return math.floor(lat / self.larga)

    def metti(self, luogo: dict) -> None:
        self._per_fascia.setdefault(self._fascia(luogo["lat"]), []).append(
            (self._quanti, luogo))
        self._quanti += 1

    def vicine(self, lat: float) -> list[dict]:
        qui = self._fascia(lat)
        trovati = [voce for fascia in range(qui - 2, qui + 3)
                   for voce in self._per_fascia.get(fascia, ())]
        trovati.sort(key=lambda voce: voce[0])
        return [luogo for _, luogo in trovati]


def _nuovo_centro(righe: list) -> tuple[float, float, float, int] | None:
    righe = [riga for riga in righe
             if coordinate_valide(riga[0], riga[1]) != (None, None)]
    if not righe:
        return None
    lat = sum(r[0] for r in righe) / len(righe)
    lon = sum(r[1] for r in righe) / len(righe)
    raggio = max(distanza_metri(lat, lon, r[0], r[1]) for r in righe)
    return lat, lon, raggio, len(righe)


def _riassesta(connessione: sqlite3.Connection, luogo_id: int) -> None:
    _riassesta_tutti(connessione, [luogo_id])


def _riassesta_tutti(connessione: sqlite3.Connection, quali: list[int]) -> None:
    da_fare = set(quali)
    if not da_fare:
        return
    coordinate: dict[int, list] = {}
    if len(da_fare) == 1:
        righe = connessione.execute(
            "SELECT luogo_id, latitudine, longitudine FROM scatti "
            "WHERE luogo_id = ? AND latitudine IS NOT NULL ORDER BY id", (quali[0],))
    else:
        righe = connessione.execute(
            "SELECT luogo_id, latitudine, longitudine FROM scatti "
            "WHERE luogo_id IS NOT NULL AND latitudine IS NOT NULL "
            "ORDER BY luogo_id, id")
    for luogo_id, latitudine, longitudine in righe:
        if luogo_id in da_fare:
            coordinate.setdefault(luogo_id, []).append((latitudine, longitudine))
    adesso_sono = {riga[0]: tuple(riga[1:]) for riga in connessione.execute(
        "SELECT id, centro_lat, centro_lon, raggio_metri, quanti FROM luoghi")}
    for luogo_id in quali:
        if luogo_id not in adesso_sono:
            continue
        centro = _nuovo_centro(coordinate.get(luogo_id, []))
        if centro is None:
            if adesso_sono[luogo_id][3] != 0:
                esegui(connessione, "UPDATE luoghi SET quanti = 0 WHERE id = ?", luogo_id)
            continue
        if adesso_sono[luogo_id] == centro:
            continue
        esegui(connessione,
               "UPDATE luoghi SET centro_lat = ?, centro_lon = ?, "
               "raggio_metri = ?, quanti = ? WHERE id = ?",
               *centro, luogo_id)
