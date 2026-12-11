from __future__ import annotations

import json
import sqlite3

from officina.archivio import memoria

QUANTI_VICINI = 60

QUANTE = 3

SOGLIA = 0.35

_CONTI = memoria.Ricordi("indizi_persone.conti", quanti_al_massimo=64)

_DEL_POSTO = (
    "SELECT count(DISTINCT n.scatto_id) FROM posti_negli_scatti l "
    "JOIN persone_negli_scatti n ON n.scatto_id = l.scatto_id "
    "WHERE l.posto_id = ?")
_PERSONE_DEL_POSTO = (
    "SELECT n.persona_id, count(DISTINCT n.scatto_id) FROM posti_negli_scatti l "
    "JOIN persone_negli_scatti n ON n.scatto_id = l.scatto_id "
    "JOIN persone p ON p.id = n.persona_id AND p.stato = 'attiva' "
    "WHERE l.posto_id = ?")
_DELL_AMICO = "SELECT count(*) FROM persone_negli_scatti WHERE persona_id = ?"
_CON_L_AMICO = (
    "SELECT b.persona_id, count(*) FROM persone_negli_scatti a "
    "JOIN persone_negli_scatti b ON b.scatto_id = a.scatto_id "
    "AND b.persona_id != a.persona_id "
    "JOIN persone p ON p.id = b.persona_id AND p.stato = 'attiva' "
    "WHERE a.persona_id = ?")


_VICINI = {
    ("istante_utc", "prima"):
        "SELECT s.id, abs(julianday(COALESCE(s.istante_utc, s.data_locale)) - ?) * 24 "
        "FROM scatti s WHERE s.istante_utc <= ? AND s.id != ? "
        "AND EXISTS (SELECT 1 FROM persone_negli_scatti n WHERE n.scatto_id = s.id) "
        "ORDER BY s.istante_utc DESC LIMIT ?",
    ("istante_utc", "dopo"):
        "SELECT s.id, abs(julianday(COALESCE(s.istante_utc, s.data_locale)) - ?) * 24 "
        "FROM scatti s WHERE s.istante_utc >= ? AND s.id != ? "
        "AND EXISTS (SELECT 1 FROM persone_negli_scatti n WHERE n.scatto_id = s.id) "
        "ORDER BY s.istante_utc ASC LIMIT ?",
    ("giorno", "prima"):
        "SELECT s.id, abs(julianday(COALESCE(s.istante_utc, s.data_locale)) - ?) * 24 "
        "FROM scatti s WHERE s.giorno <= ? AND s.id != ? "
        "AND COALESCE(s.istante_utc, s.data_locale) IS NOT NULL "
        "AND EXISTS (SELECT 1 FROM persone_negli_scatti n WHERE n.scatto_id = s.id) "
        "ORDER BY s.giorno DESC LIMIT ?",
    ("giorno", "dopo"):
        "SELECT s.id, abs(julianday(COALESCE(s.istante_utc, s.data_locale)) - ?) * 24 "
        "FROM scatti s WHERE s.giorno >= ? AND s.id != ? "
        "AND COALESCE(s.istante_utc, s.data_locale) IS NOT NULL "
        "AND EXISTS (SELECT 1 FROM persone_negli_scatti n WHERE n.scatto_id = s.id) "
        "ORDER BY s.giorno ASC LIMIT ?",
}


def _vicini_nel_tempo(connessione: sqlite3.Connection, scatto_id: int) -> list[tuple[int, float]]:
    riga = connessione.execute(
        "SELECT istante_utc, giorno, julianday(COALESCE(istante_utc, data_locale)) "
        "FROM scatti WHERE id = ?", (scatto_id,)).fetchone()
    if not riga or riga[2] is None:
        return []
    colonna, perno = ("istante_utc", riga[0]) if riga[0] else ("giorno", riga[1])
    if not perno:
        return []
    trovati: dict[int, float] = {}
    for verso in ("prima", "dopo"):
        for vicino_id, ore in connessione.execute(
                _VICINI[(colonna, verso)], (riga[2], perno, scatto_id, QUANTI_VICINI)):
            if ore is not None:
                trovati[vicino_id] = float(ore)
    return sorted(trovati.items(), key=lambda coppia: coppia[1])[:QUANTI_VICINI]


def _ore_a_parole(ore: float) -> str:
    if ore < 1 / 60:
        return "nello stesso momento"
    if ore < 1:
        return f"{max(1, round(ore * 60))} minuti prima o dopo"
    if ore < 48:
        return f"{round(ore)} ore prima o dopo"
    giorni = ore / 24
    if giorni < 60:
        return f"{round(giorni)} giorni prima o dopo"
    return f"{round(giorni / 30)} mesi prima o dopo"


def _nomi_attivi(connessione: sqlite3.Connection, quali: list[int]) -> dict[int, str | None]:
    return dict(connessione.execute(
        "SELECT id, nome FROM persone WHERE stato = 'attiva' "
        "AND id IN (SELECT value FROM json_each(?))", (json.dumps(quali),)).fetchall())


def proposte(connessione: sqlite3.Connection, scatto_id: int,
             gia: set[int], compagni: set[int] | None = None,
             quante: int = QUANTE) -> list[dict]:
    fuori = []
    in_fila = [(persona_id, punteggio, perche) for persona_id, (punteggio, perche) in sorted(
        punteggi(connessione, scatto_id, gia, compagni).items(), key=lambda x: -x[1][0])
        if punteggio >= SOGLIA]
    nomi = _nomi_attivi(connessione, [persona_id for persona_id, _, _ in in_fila])
    for persona_id, punteggio, perche in in_fila:
        if persona_id not in nomi:
            continue
        fuori.append({"persona_id": persona_id, "nome": nomi[persona_id] or "senza nome",
                      "punteggio": round(punteggio, 3), "perche": perche})
        if len(fuori) >= quante:
            break
    return fuori


def _senza_questo(connessione: sqlite3.Connection, chiave: tuple, del_totale: str,
                  per_persona: str, colonna: str | None, quale: int,
                  scatto_id: int) -> tuple[int, list[tuple[int, int]]]:
    def in_tutto() -> tuple[int, list[tuple[int, int]]]:
        totale = connessione.execute(del_totale, (quale,)).fetchone()[0]
        righe = connessione.execute(
            per_persona + " GROUP BY 1 ORDER BY 1", (quale,)).fetchall()
        return int(totale), [(int(persona), int(volte)) for persona, volte in righe]

    totale, tutte = _CONTI.prendi(connessione, chiave, in_tutto)
    dove = colonna or "scatto_id"
    qui = connessione.execute(
        del_totale + f" AND {dove} = ?", (quale, scatto_id)).fetchone()[0]
    dove = colonna or "a.scatto_id"
    togli = dict(connessione.execute(
        per_persona + f" AND {dove} = ? GROUP BY 1", (quale, scatto_id)).fetchall())
    restano = [(persona, volte - togli.get(persona, 0)) for persona, volte in tutte]
    return int(totale) - int(qui), [(persona, volte) for persona, volte in restano if volte > 0]


def punteggi(connessione: sqlite3.Connection, scatto_id: int, gia: set[int],
             compagni: set[int] | None = None) -> dict[int, tuple[float, str]]:
    punti: dict[int, float] = {}
    motivi: dict[int, list[tuple[float, str]]] = {}

    def aggiungi(persona_id: int, quanto: float, perche: str) -> None:
        if persona_id in gia or quanto <= 0:
            return
        punti[persona_id] = punti.get(persona_id, 0.0) + quanto
        motivi.setdefault(persona_id, []).append((quanto, perche))

    vicini = _vicini_nel_tempo(connessione, scatto_id)
    if vicini:
        migliore: dict[int, float] = {}
        presenti: dict[int, list[int]] = {}
        for vicino_id, persona_id in connessione.execute(
                "SELECT n.scatto_id, n.persona_id FROM persone_negli_scatti n JOIN persone p "
                "ON p.id = n.persona_id WHERE n.scatto_id IN (SELECT value FROM json_each(?)) "
                "AND p.stato = 'attiva' ORDER BY n.scatto_id, n.persona_id",
                (json.dumps([vicino_id for vicino_id, _ in vicini]),)):
            presenti.setdefault(vicino_id, []).append(persona_id)
        for vicino_id, ore in vicini:
            for persona_id in presenti.get(vicino_id, ()):
                peso = 1.0 / (1.0 + ore / 2.0)
                aggiungi(persona_id, peso * 0.6, "")
                if persona_id not in migliore or ore < migliore[persona_id]:
                    migliore[persona_id] = ore
        for persona_id, ore in migliore.items():
            if persona_id in motivi:
                quanto = sum(q for q, p in motivi[persona_id] if not p)
                motivi[persona_id] = [(quanto, f"c'è in uno scatto di {_ore_a_parole(ore)}")]

    for (posto_id,) in connessione.execute(
            "SELECT posto_id FROM posti_negli_scatti WHERE scatto_id = ?", (scatto_id,)):
        totale, per_persona = _senza_questo(
            connessione, ("posto", posto_id), _DEL_POSTO, _PERSONE_DEL_POSTO,
            "l.scatto_id", posto_id, scatto_id)
        if not totale:
            continue
        nome_posto = connessione.execute(
            "SELECT nome FROM posti WHERE id = ?", (posto_id,)).fetchone()
        for persona_id, volte in per_persona:
            quota = volte / totale
            aggiungi(persona_id, quota * 0.5 * min(1.0, totale / 5),
                     f"a «{nome_posto[0] if nome_posto else 'questo luogo'}» c'è "
                     f"{volte} volte su {totale}")

    for amico_id in sorted(compagni or ()):
        insieme, per_persona = _senza_questo(
            connessione, ("amico", amico_id), _DELL_AMICO, _CON_L_AMICO,
            None, amico_id, scatto_id)
        if not insieme:
            continue
        nome_amico = connessione.execute(
            "SELECT nome FROM persone WHERE id = ?", (amico_id,)).fetchone()
        for persona_id, volte in per_persona:
            quota = volte / insieme
            aggiungi(persona_id, quota * 0.5 * min(1.0, insieme / 5),
                     f"sta con {nome_amico[0] if nome_amico and nome_amico[0] else 'chi c’è'} "
                     f"{volte} volte su {insieme}")

    return {persona_id: (min(1.0, punteggio), max(motivi[persona_id], key=lambda x: x[0])[1])
            for persona_id, punteggio in punti.items()}
