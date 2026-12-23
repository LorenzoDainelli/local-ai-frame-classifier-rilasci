from __future__ import annotations

import sqlite3
import threading
from collections import Counter
from datetime import datetime

from officina.archivio import memoria, motore
from officina.archivio.database import adesso, esegui, inserisci, tutti, uno
from officina.errori import OperazioneNonPermessa
from officina.modello import luoghi, nodi, nomi, stanza_sicura

SEPARATORE = " › "

VICINO_METRI = 200.0

FOTO_BASTANO = 3

ORE_VICINE = 2

SALITA_MASSIMA = 2

SIMILE = 0.6

MEGA = 1024 * 1024

IMPRONTE_TENUTE_MASSIMO = 512 * MEGA

PARTE_DELLA_RAM_PER_LE_IMPRONTE = 32

_impronte_tenute: dict[tuple, dict] = {}
_lucchetto_delle_impronte = threading.Lock()


def per_id(connessione: sqlite3.Connection, posto_id: int) -> sqlite3.Row | None:
    return uno(connessione, "SELECT * FROM posti WHERE id = ?", posto_id)


_ATTIVI = memoria.Ricordo("posti.attivi")
_RIEPILOGO = memoria.Ricordo("posti.riepilogo")


def attivi(connessione: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(_ATTIVI.prendi(connessione, lambda: tutti(
        connessione,
        "SELECT * FROM posti WHERE stato = 'attivo' ORDER BY nome COLLATE NOCASE")))


def antenati(connessione: sqlite3.Connection, posto_id: int) -> list[int]:
    fuori, visti = [], {posto_id}
    riga = per_id(connessione, posto_id)
    while riga is not None and riga["genitore_id"] is not None:
        padre = riga["genitore_id"]
        if padre in visti:
            break
        visti.add(padre)
        fuori.append(padre)
        riga = per_id(connessione, padre)
    return fuori


def discendenti(connessione: sqlite3.Connection, posto_id: int) -> list[int]:
    return [r["id"] for r in tutti(
        connessione,
        "WITH RECURSIVE ramo(id) AS (SELECT id FROM posti WHERE id = ? "
        "UNION ALL SELECT p.id FROM posti p JOIN ramo r ON p.genitore_id = r.id) "
        "SELECT id FROM ramo", posto_id)]


def percorso(connessione: sqlite3.Connection, posto_id: int) -> str:
    catena = [posto_id, *antenati(connessione, posto_id)]
    nomi = [per_id(connessione, x)["nome"] for x in reversed(catena)]
    return SEPARATORE.join(nomi)


def percorso_del_padre(connessione: sqlite3.Connection, posto_id: int) -> str:
    riga = per_id(connessione, posto_id)
    if riga is None or riga["genitore_id"] is None:
        return ""
    return percorso(connessione, riga["genitore_id"])


def crea(connessione: sqlite3.Connection, nome: str,
         genitore_id: int | None = None, da_nodo_id: int | None = None) -> int:
    pulito = nomi.da_salvare(nome)
    if not pulito:
        raise OperazioneNonPermessa("Un luogo ha bisogno di un nome.")
    if genitore_id is not None and per_id(connessione, genitore_id) is None:
        raise OperazioneNonPermessa("Il luogo che lo contiene non c'è più.")
    gia = uno(connessione,
              "SELECT id FROM posti WHERE stato = 'attivo' AND nome = ? "
              "AND ifnull(genitore_id, -1) = ifnull(?, -1)", pulito, genitore_id)
    if gia is not None:
        return gia["id"]
    return inserisci(connessione,
                     "INSERT INTO posti (genitore_id, nome, da_nodo_id, nato_il) "
                     "VALUES (?, ?, ?, ?)", genitore_id, pulito, da_nodo_id, adesso())


def rinomina(connessione: sqlite3.Connection, posto_id: int, nome: str) -> None:
    pulito = nomi.da_salvare(nome)
    if not pulito:
        raise OperazioneNonPermessa("Un luogo ha bisogno di un nome.")
    esegui(connessione, "UPDATE posti SET nome = ? WHERE id = ?", pulito, posto_id)


def sposta(connessione: sqlite3.Connection, posto_id: int,
           genitore_id: int | None) -> None:
    if genitore_id is not None and genitore_id in discendenti(connessione, posto_id):
        raise OperazioneNonPermessa("Un luogo non può stare dentro sé stesso.")
    esegui(connessione, "UPDATE posti SET genitore_id = ? WHERE id = ?",
           genitore_id, posto_id)


def cestina(connessione: sqlite3.Connection, posto_id: int) -> int:
    rami = discendenti(connessione, posto_id)
    for ramo in rami:
        esegui(connessione, "UPDATE posti SET stato = 'cestino' WHERE id = ?", ramo)
    return len(rami)


def di_scatto(connessione: sqlite3.Connection, scatto_id: int) -> list[dict]:
    return [{"posto_id": r["id"], "nome": r["nome"],
             "percorso": percorso_del_padre(connessione, r["id"])}
            for r in tutti(
                connessione,
                "SELECT p.id, p.nome FROM posti_negli_scatti n "
                "JOIN posti p ON p.id = n.posto_id "
                "WHERE n.scatto_id = ? AND p.stato = 'attivo' ORDER BY n.id",
                scatto_id)]


def _stanno_insieme(connessione: sqlite3.Connection, uno_id: int, altro_id: int) -> bool:
    if uno_id == altro_id:
        return True
    su_uno = [uno_id, *antenati(connessione, uno_id)]
    su_altro = [altro_id, *antenati(connessione, altro_id)]
    comune = next((x for x in su_uno if x in su_altro), None)
    if comune is None or per_id(connessione, comune)["genitore_id"] is None:
        return False
    return (su_uno.index(comune) <= SALITA_MASSIMA
            and su_altro.index(comune) <= SALITA_MASSIMA
            and comune not in (uno_id, altro_id))


def metti(connessione: sqlite3.Connection, scatto_id: int, posto_id: int) -> list[int]:
    if per_id(connessione, posto_id) is None:
        raise OperazioneNonPermessa("Questo luogo non c'è più.")
    tolti = []
    for gia in di_scatto(connessione, scatto_id):
        if not _stanno_insieme(connessione, gia["posto_id"], posto_id):
            togli(connessione, scatto_id, gia["posto_id"])
            tolti.append(gia["posto_id"])
    connessione.execute(
        "INSERT OR IGNORE INTO posti_negli_scatti (scatto_id, posto_id, messo_il) "
        "VALUES (?, ?, ?)", (scatto_id, posto_id, adesso()))
    connessione.execute("UPDATE scatti SET posto_non_so = 0 WHERE id = ?", (scatto_id,))
    ricalcola_coordinate(connessione, posto_id)
    for vecchio in tolti:
        ricalcola_coordinate(connessione, vecchio)
    return tolti


def togli(connessione: sqlite3.Connection, scatto_id: int, posto_id: int) -> None:
    connessione.execute(
        "DELETE FROM posti_negli_scatti WHERE scatto_id = ? AND posto_id = ?",
        (scatto_id, posto_id))


def non_so(connessione: sqlite3.Connection, scatto_id: int, acceso: bool = True) -> None:
    if acceso:
        connessione.execute("DELETE FROM posti_negli_scatti WHERE scatto_id = ?",
                            (scatto_id,))
    connessione.execute("UPDATE scatti SET posto_non_so = ? WHERE id = ?",
                        (1 if acceso else 0, scatto_id))


def nessuna_persona(connessione: sqlite3.Connection, scatto_id: int,
                    acceso: bool = True) -> None:
    if acceso:
        connessione.execute("DELETE FROM persone_negli_scatti WHERE scatto_id = ?",
                            (scatto_id,))
    connessione.execute("UPDATE scatti SET nessuna_persona = ? WHERE id = ?",
                        (1 if acceso else 0, scatto_id))


def ricalcola_coordinate(connessione: sqlite3.Connection, posto_id: int) -> None:
    riga = per_id(connessione, posto_id)
    if riga is None or riga["coordinate_da"] in ("a_mano", "scatto"):
        return
    punti = [(r["latitudine"], r["longitudine"]) for r in tutti(
        connessione,
        "SELECT s.latitudine, s.longitudine FROM posti_negli_scatti n "
        "JOIN scatti s ON s.id = n.scatto_id WHERE n.posto_id = ? "
        "AND s.latitudine IS NOT NULL AND s.longitudine IS NOT NULL", posto_id)]
    if len(punti) < FOTO_BASTANO:
        esegui(connessione,
               "UPDATE posti SET latitudine = NULL, longitudine = NULL, "
               "raggio_metri = NULL, coordinate_da = NULL WHERE id = ?", posto_id)
        return
    lat = sum(p[0] for p in punti) / len(punti)
    lon = sum(p[1] for p in punti) / len(punti)
    raggio = max(luoghi.distanza_metri(lat, lon, a, b) for a, b in punti)
    esegui(connessione,
           "UPDATE posti SET latitudine = ?, longitudine = ?, raggio_metri = ?, "
           "coordinate_da = 'foto' WHERE id = ?", lat, lon, raggio, posto_id)


def coordinate(connessione: sqlite3.Connection, posto_id: int) -> dict | None:
    for quale in [posto_id, *antenati(connessione, posto_id)]:
        riga = per_id(connessione, quale)
        if riga is not None and riga["latitudine"] is not None:
            return {"latitudine": riga["latitudine"], "longitudine": riga["longitudine"],
                    "raggio_metri": riga["raggio_metri"] or 0,
                    "da": riga["coordinate_da"] if quale == posto_id else "padre",
                    "padre": None if quale == posto_id else riga["nome"]}
    return None


def metti_coordinate(connessione: sqlite3.Connection, posto_id: int,
                     latitudine: float, longitudine: float,
                     da: str = "a_mano") -> None:
    if not (-90 <= latitudine <= 90 and -180 <= longitudine <= 180):
        raise OperazioneNonPermessa(
            "Queste coordinate non esistono: la prima va da -90 a 90, la seconda "
            "da -180 a 180.")
    esegui(connessione,
           "UPDATE posti SET latitudine = ?, longitudine = ?, raggio_metri = 0, "
           "coordinate_da = ? WHERE id = ?", latitudine, longitudine, da, posto_id)


def coordinate_da_uno_scatto(connessione: sqlite3.Connection, posto_id: int,
                             scatto_id: int) -> None:
    riga = uno(connessione, "SELECT latitudine, longitudine FROM scatti WHERE id = ?",
               scatto_id)
    if riga is None or riga["latitudine"] is None:
        raise OperazioneNonPermessa("Questo scatto non ha il GPS.")
    metti_coordinate(connessione, posto_id, riga["latitudine"], riga["longitudine"],
                     "scatto")


def leggi_coordinate(testo: str) -> tuple[float, float]:
    pezzi = [p for p in (testo or "").replace(";", ",").replace(" ", ",").split(",") if p]
    if len(pezzi) != 2:
        raise OperazioneNonPermessa(
            "Scrivi due numeri separati da una virgola, per esempio 43.77, 11.25.")
    try:
        return float(pezzi[0]), float(pezzi[1])
    except ValueError:
        raise OperazioneNonPermessa(
            "Scrivi due numeri separati da una virgola, per esempio 43.77, 11.25.") from None


def dove_sono(connessione: sqlite3.Connection) -> list[dict]:
    return [{"posto_id": voce["id"], "nome": voce["nome"], "percorso": voce["percorso"]}
            for voce in riepilogo(connessione)
            if voce["coordinate"] is None and (voce["genitore"] is None or voce["propri"])]


def scatti_col_gps(connessione: sqlite3.Connection, quali: list[int],
                   quanti: int = 12) -> dict[int, list[dict]]:
    fuori: dict[int, list[dict]] = {}
    for inizio in range(0, len(quali), 500):
        pezzo = quali[inizio:inizio + 500]
        for riga in connessione.execute(
                "SELECT posto_id, scatto_id, file_id FROM ("
                "SELECT n.posto_id, s.id AS scatto_id, f.id AS file_id, "
                "row_number() OVER (PARTITION BY n.posto_id ORDER BY s.id) AS quale "
                "FROM posti_negli_scatti n JOIN scatti s ON s.id = n.scatto_id "
                "JOIN file_media f ON f.scatto_id = s.id AND f.ruolo = 'principale' "
                f"WHERE n.posto_id IN ({','.join('?' * len(pezzo))}) "
                "AND s.latitudine IS NOT NULL) WHERE quale <= ? ORDER BY posto_id, quale",
                [*pezzo, quanti]):
            fuori.setdefault(riga[0], []).append({"scatto_id": riga[1], "file_id": riga[2]})
    return fuori


def _momento(testo: str | None) -> datetime | None:
    if not testo:
        return None
    try:
        return datetime.fromisoformat(testo.replace("Z", "+00:00"))
    except ValueError:
        return None


def _dal_gps(connessione: sqlite3.Connection, scatto, bottega=None) -> dict | None:
    lat, lon = scatto["latitudine"], scatto["longitudine"]
    if lat is None or lon is None:
        return None
    voti: Counter = Counter()
    for riga in tutti(
            connessione,
            "SELECT n.posto_id, s.latitudine, s.longitudine FROM posti_negli_scatti n "
            "JOIN scatti s ON s.id = n.scatto_id JOIN posti p ON p.id = n.posto_id "
            "WHERE p.stato = 'attivo' AND s.id != ? AND s.latitudine BETWEEN ? AND ? "
            "AND s.longitudine BETWEEN ? AND ?",
            scatto["id"], lat - 0.01, lat + 0.01, lon - 0.015, lon + 0.015):
        if luoghi.distanza_metri(lat, lon, riga["latitudine"], riga["longitudine"]) <= VICINO_METRI:
            voti[riga["posto_id"]] += 1
    if len(voti) > 1:
        scelta = stanza_sicura.scegli(connessione, scatto, voti, bottega)
        if scelta is not None:
            return scelta
    if voti:
        posto_id, quante = voti.most_common(1)[0]
        return {"posto_id": posto_id, "da": "gps",
                "perche": (f"il GPS è vicino a {quante} scatti che hai messo qui" if quante > 1
                           else "il GPS è vicino a uno scatto che hai messo qui")}
    migliore, distanza = None, None
    for riga in attivi(connessione):
        if riga["latitudine"] is None:
            continue
        metri = luoghi.distanza_metri(lat, lon, riga["latitudine"], riga["longitudine"])
        if metri <= (riga["raggio_metri"] or 0) + VICINO_METRI and (
                distanza is None or metri < distanza):
            migliore, distanza = riga["id"], metri
    if migliore is not None:
        return {"posto_id": migliore, "da": "gps",
                "perche": f"il GPS è a {int(distanza)} metri da questo luogo"}
    return None


def _dai_vicini(connessione: sqlite3.Connection, scatto) -> dict | None:
    qui = _momento(scatto["istante_utc"])
    if qui is None or not scatto["giorno"]:
        return None
    migliore, scarto = None, None
    for riga in tutti(
            connessione,
            "SELECT n.posto_id, s.istante_utc FROM posti_negli_scatti n "
            "JOIN scatti s ON s.id = n.scatto_id JOIN posti p ON p.id = n.posto_id "
            "WHERE p.stato = 'attivo' AND s.id != ? AND s.giorno = ?",
            scatto["id"], scatto["giorno"]):
        la = _momento(riga["istante_utc"])
        if la is None:
            continue
        try:
            secondi = abs((la - qui).total_seconds())
        except TypeError:
            continue
        if secondi <= ORE_VICINE * 3600 and (scarto is None or secondi < scarto):
            migliore, scarto = riga["posto_id"], secondi
    if migliore is None:
        return None
    minuti = int(scarto // 60)
    return {"posto_id": migliore, "da": "vicini",
            "perche": ("uno scatto fatto nello stesso momento" if minuti < 1 else
                       f"uno scatto fatto {minuti} minuti prima o dopo")}


def _dall_aspetto(connessione: sqlite3.Connection, scatto_id: int,
                  bottega) -> dict | None:
    from officina.apprendimento import proposte as proposte_mod
    from officina.descrittori import vettori

    if bottega is None or not getattr(bottega, "descrittore", None):
        return None
    impronta = proposte_mod._impronta_di(connessione, scatto_id, bottega.descrittore,
                                         bottega.versione)
    if impronta is None:
        return None
    dove = {r["scatto_id"]: r["posto_id"] for r in tutti(
        connessione,
        "SELECT n.scatto_id, n.posto_id FROM posti_negli_scatti n "
        "JOIN posti p ON p.id = n.posto_id WHERE p.stato = 'attivo' AND n.scatto_id != ?",
        scatto_id)}
    if not dove:
        return None
    elenco, dati = impronte_con_luogo(connessione, bottega.descrittore,
                                      bottega.versione, list(dove))
    if not elenco:
        return None
    vicini = vettori.piu_simili(vettori.matrice(dati), impronta, quante=7)
    voti: Counter = Counter(dove[elenco[i]] for i, punti in vicini if punti >= SIMILE)
    if not voti:
        return None
    posto_id, quante = voti.most_common(1)[0]
    return {"posto_id": posto_id, "da": "aspetto",
            "perche": (f"somiglia a {quante} scatti che hai messo qui" if quante > 1
                       else "somiglia a uno scatto che hai messo qui")}


def peso_delle_impronte_tenute() -> int:
    from officina.miglioria import ram

    libera = ram.libera_all_avvio()
    if not libera:
        return IMPRONTE_TENUTE_MASSIMO // 4
    return min(IMPRONTE_TENUTE_MASSIMO, libera // PARTE_DELLA_RAM_PER_LE_IMPRONTE)


def _giro_delle_impronte(connessione: sqlite3.Connection, descrittore: str,
                         versione: str) -> int | None:
    try:
        riga = uno(connessione, "SELECT giro FROM giri_delle_impronte "
                   "WHERE descrittore = ? AND versione = ?", descrittore, versione)
    except motore.OperationalError:
        return None
    return riga["giro"] if riga else 0


def _di_quale_archivio(connessione: sqlite3.Connection):
    riga = connessione.execute("PRAGMA database_list").fetchone()
    return (riga[2] if riga and riga[2] else id(connessione)), memoria.giro_delle_sentinelle()


def impronte_con_luogo(connessione: sqlite3.Connection, descrittore: str, versione: str,
                       scatti: list[int]) -> tuple[list[int], list[bytes]]:
    from officina.modello import impronte as impronte_mod

    giro = _giro_delle_impronte(connessione, descrittore, versione)
    if giro is None:
        return impronte_mod.passata(connessione, descrittore, versione, "intera",
                                    solo_scatti=sorted(set(scatti)))
    chiave = (_di_quale_archivio(connessione), descrittore, versione)
    with _lucchetto_delle_impronte:
        tenute = _impronte_tenute.get(chiave)
        if tenute is None or tenute["giro"] != giro:
            tenute = {"giro": giro, "righe": {}, "senza": set(), "peso": 0}
            _impronte_tenute.clear()
            _impronte_tenute[chiave] = tenute
        righe, senza = dict(tenute["righe"]), set(tenute["senza"])
    servono = sorted({s for s in scatti if s not in righe and s not in senza})
    if servono:
        elenco, dati = impronte_mod.passata(connessione, descrittore, versione, "intera",
                                            solo_scatti=servono)
        nuove = dict(zip(elenco, dati, strict=True))
        righe.update(nuove)
        senza.update(set(servono) - set(nuove))
        with _lucchetto_delle_impronte:
            if _impronte_tenute.get(chiave) is tenute:
                tenute["righe"].update(nuove)
                tenute["senza"].update(set(servono) - set(nuove))
                tenute["peso"] += sum(len(d) for d in nuove.values())
                if tenute["peso"] > peso_delle_impronte_tenute():
                    _impronte_tenute.pop(chiave, None)
    elenco = sorted(s for s in set(scatti) if s in righe)
    return elenco, [righe[s] for s in elenco]


def proposta(connessione: sqlite3.Connection, scatto_id: int,
             bottega=None) -> dict | None:
    scatto = uno(connessione, "SELECT * FROM scatti WHERE id = ?", scatto_id)
    if scatto is None:
        return None
    for prova in (lambda: _dal_gps(connessione, scatto, bottega),
                  lambda: _dai_vicini(connessione, scatto),
                  lambda: _dall_aspetto(connessione, scatto_id, bottega)):
        trovata = prova()
        if trovata and trovata.get("niente"):
            return None
        if trovata:
            riga = per_id(connessione, trovata["posto_id"])
            trovata["nome"] = riga["nome"]
            trovata["percorso"] = percorso_del_padre(connessione, riga["id"])
            return trovata
    return None


def cerca(connessione: sqlite3.Connection, testo: str, quanti: int = 8) -> list[dict]:
    from officina.web.etichettatura import punteggio

    testo = (testo or "").strip()
    righe = attivi(connessione)
    if testo:
        con_punti = sorted(((punteggio(r["nome"], testo), r) for r in righe),
                           key=lambda c: (-c[0], c[1]["nome"].casefold()))
        righe = [r for p, r in con_punti if p > 0]
    return [{"posto_id": r["id"], "nome": r["nome"],
             "percorso": percorso_del_padre(connessione, r["id"])}
            for r in righe[:quanti]]


def da_un_ramo(connessione: sqlite3.Connection, nodo_id: int,
               con_la_cima: bool = False) -> dict:
    cima = nodi.per_id(connessione, nodo_id)
    if cima is None or cima["stato"] != "attivo":
        raise OperazioneNonPermessa("Questo nodo non c'è più.")
    da_nodo: dict[int, int | None] = {}

    def copia(riga, genitore_posto: int | None) -> None:
        nuovo = crea(connessione, riga["nome"], genitore_posto, da_nodo_id=riga["id"])
        da_nodo[riga["id"]] = nuovo
        for figlio in tutti(connessione,
                            "SELECT * FROM nodi WHERE genitore_id = ? AND stato = 'attivo' "
                            "ORDER BY nome COLLATE NOCASE", riga["id"]):
            copia(figlio, nuovo)

    if con_la_cima:
        copia(cima, None)
    else:
        figli = tutti(connessione,
                      "SELECT * FROM nodi WHERE genitore_id = ? AND stato = 'attivo' "
                      "ORDER BY nome COLLATE NOCASE", nodo_id)
        if not figli:
            copia(cima, None)
        for figlio in figli:
            copia(figlio, None)

    rami = [x for x in da_nodo]
    segnaposto = ",".join("?" * len(rami))
    messi = 0
    toccati: set[int] = set()
    for riga in tutti(
            connessione,
            f"SELECT scatto_id, nodo_id FROM etichette WHERE nodo_id IN ({segnaposto}) "
            f"AND stato = 'si' AND origine = 'utente'", *rami):
        posto_id = da_nodo[riga["nodo_id"]]
        cursore = connessione.execute(
            "INSERT OR IGNORE INTO posti_negli_scatti (scatto_id, posto_id, messo_il) "
            "VALUES (?, ?, ?)", (riga["scatto_id"], posto_id, adesso()))
        messi += cursore.rowcount
        toccati.add(posto_id)
    for riga in tutti(connessione,
                      f"SELECT DISTINCT n.scatto_id FROM posti_negli_scatti n "
                      f"WHERE n.posto_id IN ({','.join('?' * len(da_nodo))})",
                      *da_nodo.values()):
        _tieni_i_piu_precisi(connessione, riga["scatto_id"])
    for posto_id in set(da_nodo.values()):
        ricalcola_coordinate(connessione, posto_id)
    cestinati = nodi.cestina_ramo(connessione, nodo_id)
    return {"luoghi": len(set(da_nodo.values())), "scatti": messi,
            "nodi_cestinati": cestinati}


def _tieni_i_piu_precisi(connessione: sqlite3.Connection, scatto_id: int) -> None:
    messi = [r["posto_id"] for r in tutti(
        connessione, "SELECT posto_id FROM posti_negli_scatti WHERE scatto_id = ?",
        scatto_id)]
    for posto_id in messi:
        if any(posto_id in antenati(connessione, altro) for altro in messi if altro != posto_id):
            togli(connessione, scatto_id, posto_id)


def stato_delle_tre(connessione: sqlite3.Connection, scatto_id: int) -> dict:
    riga = uno(
        connessione,
        """
        SELECT
          EXISTS (SELECT 1 FROM etichette e JOIN nodi n ON n.id = e.nodo_id
                  WHERE e.scatto_id = s.id AND e.stato = 'si' AND n.stato = 'attivo')
            AS tipologia,
          (s.nessuna_persona = 1 OR EXISTS (
              SELECT 1 FROM persone_negli_scatti q JOIN persone p ON p.id = q.persona_id
              WHERE q.scatto_id = s.id AND p.stato = 'attiva')) AS persone,
          (s.posto_non_so = 1 OR EXISTS (
              SELECT 1 FROM posti_negli_scatti q JOIN posti p ON p.id = q.posto_id
              WHERE q.scatto_id = s.id AND p.stato = 'attivo')) AS luogo,
          s.nessuna_persona, s.posto_non_so
        FROM scatti s WHERE s.id = ?
        """, scatto_id)
    if riga is None:
        return {"tipologia": False, "persone": False, "luogo": False,
                "nessuna_persona": False, "non_so": False}
    return {"tipologia": bool(riga["tipologia"]), "persone": bool(riga["persone"]),
            "luogo": bool(riga["luogo"]), "nessuna_persona": bool(riga["nessuna_persona"]),
            "non_so": bool(riga["posto_non_so"])}


NON_FINITO = """
    s.fuori_archivio = 0 AND (
      NOT EXISTS (SELECT 1 FROM etichette e JOIN nodi n ON n.id = e.nodo_id
                  WHERE e.scatto_id = s.id AND e.stato = 'si' AND n.stato = 'attivo')
      OR (s.nessuna_persona = 0 AND NOT EXISTS (
              SELECT 1 FROM persone_negli_scatti q JOIN persone p ON p.id = q.persona_id
              WHERE q.scatto_id = s.id AND p.stato = 'attiva'))
      OR (s.posto_non_so = 0 AND NOT EXISTS (
              SELECT 1 FROM posti_negli_scatti q JOIN posti p ON p.id = q.posto_id
              WHERE q.scatto_id = s.id AND p.stato = 'attivo')))
"""


def riepilogo(connessione: sqlite3.Connection) -> list[dict]:
    return [{**voce, "coordinate": voce["coordinate"] and dict(voce["coordinate"])}
            for voce in _RIEPILOGO.prendi(connessione, lambda: _riepilogo(connessione))]


def _riepilogo(connessione: sqlite3.Connection) -> list[dict]:
    righe = attivi(connessione)
    vivi = {r["id"]: r for r in righe}
    padri = {r["id"]: (r["genitore_id"] if r["genitore_id"] in vivi else None) for r in righe}
    figli: dict[int | None, list[int]] = {}
    for posto_id in sorted(vivi, key=lambda x: vivi[x]["nome"].casefold()):
        figli.setdefault(padri[posto_id], []).append(posto_id)
    suoi: dict[int, dict[int, str]] = {}
    cursore = connessione.cursor()
    cursore.row_factory = None
    for posto_id, scatto_id, giorno in cursore.execute(
            "SELECT n.posto_id, s.id, s.giorno FROM posti_negli_scatti n "
            "JOIN scatti s ON s.id = n.scatto_id WHERE s.fuori_archivio = 0"):
        suoi.setdefault(posto_id, {})[scatto_id] = giorno or ""
    propri = {posto_id: len(scatti) for posto_id, scatti in suoi.items()}
    dal: dict[int, str] = {}
    al: dict[int, str] = {}
    copertina: dict[int, tuple[str, int]] = {}
    quanti: dict[int, int] = {}

    def raccogli(posto_id: int) -> dict[int, str]:
        tutti_qui = suoi.pop(posto_id, {})
        for figlio in figli.get(posto_id, []):
            sotto = raccogli(figlio)
            if len(sotto) > len(tutti_qui):
                tutti_qui, sotto = sotto, tutti_qui
            tutti_qui.update(sotto)
        quanti[posto_id] = len(tutti_qui)
        if tutti_qui:
            copertina[posto_id] = max(zip(tutti_qui.values(), tutti_qui, strict=True))
            giorni = set(tutti_qui.values()) - {""}
            if giorni:
                dal[posto_id], al[posto_id] = min(giorni), max(giorni)
        return tutti_qui

    for cima in figli.get(None, []):
        raccogli(cima)
    file_di: dict[int, int] = {}
    scelti = sorted({c[1] for c in copertina.values()})
    for inizio in range(0, len(scelti), 500):
        pezzo = scelti[inizio:inizio + 500]
        for scatto_id, file_id in cursore.execute(
                f"SELECT scatto_id, min(id) FROM file_media WHERE ruolo = 'principale' "
                f"AND scatto_id IN ({','.join('?' * len(pezzo))}) GROUP BY scatto_id",
                pezzo).fetchall():
            file_di[scatto_id] = file_id
    fuori: list[dict] = []

    def coordinate_di(posto_id: int) -> dict | None:
        quale, visti = posto_id, set()
        while quale is not None and quale not in visti:
            visti.add(quale)
            riga = vivi[quale]
            if riga["latitudine"] is not None:
                return {"latitudine": riga["latitudine"], "longitudine": riga["longitudine"],
                        "raggio_metri": riga["raggio_metri"] or 0,
                        "da": riga["coordinate_da"] if quale == posto_id else "padre",
                        "padre": None if quale == posto_id else riga["nome"]}
            quale = padri[quale]
        return None

    def scendi(padre: int | None, profondita: int, strada: list[str]) -> None:
        for posto_id in figli.get(padre, []):
            riga = vivi[posto_id]
            copia = copertina.get(posto_id)
            fuori.append({
                "id": posto_id, "genitore": padre, "nome": riga["nome"],
                "percorso": SEPARATORE.join(strada), "profondita": profondita,
                "scatti": quanti[posto_id], "propri": propri.get(posto_id, 0),
                "figli": len(figli.get(posto_id, [])),
                "dal": dal.get(posto_id), "al": al.get(posto_id),
                "copertina": file_di.get(copia[1]) if copia else None,
                "coordinate": coordinate_di(posto_id),
            })
            scendi(posto_id, profondita + 1, [*strada, riga["nome"]])

    scendi(None, 0, [])
    return fuori


def _figlio_di_nome(connessione: sqlite3.Connection, padre: int, nome: str,
                    tranne: int) -> int | None:
    for riga in tutti(connessione,
                      "SELECT id, nome FROM posti WHERE genitore_id = ? AND stato = 'attivo' "
                      "AND id != ?", padre, tranne):
        if riga["nome"].casefold() == nome.casefold():
            return riga["id"]
    return None


def _versa(connessione: sqlite3.Connection, da_id: int, verso_id: int,
           toccati: set[int]) -> None:
    scatti_qui = [r["scatto_id"] for r in tutti(
        connessione, "SELECT scatto_id FROM posti_negli_scatti WHERE posto_id = ?", da_id)]
    quando = adesso()
    connessione.executemany(
        "INSERT OR IGNORE INTO posti_negli_scatti (scatto_id, posto_id, messo_il) "
        "VALUES (?, ?, ?)", [(x, verso_id, quando) for x in scatti_qui])
    connessione.execute("DELETE FROM posti_negli_scatti WHERE posto_id = ?", (da_id,))
    toccati.update(scatti_qui)
    for figlio in tutti(connessione,
                        "SELECT id, nome FROM posti WHERE genitore_id = ? AND stato = 'attivo'",
                        da_id):
        gemello = _figlio_di_nome(connessione, verso_id, figlio["nome"], figlio["id"])
        if gemello is None:
            sposta(connessione, figlio["id"], verso_id)
        else:
            _versa(connessione, figlio["id"], gemello, toccati)
    da = per_id(connessione, da_id)
    verso = per_id(connessione, verso_id)
    if (verso["latitudine"] is None and da["latitudine"] is not None
            and da["coordinate_da"] in ("a_mano", "scatto")):
        metti_coordinate(connessione, verso_id, da["latitudine"], da["longitudine"],
                         da["coordinate_da"])
    esegui(connessione, "UPDATE posti SET stato = 'cestino' WHERE id = ?", da_id)
    ricalcola_coordinate(connessione, verso_id)


def unisci(connessione: sqlite3.Connection, da_id: int, verso_id: int) -> dict:
    if da_id == verso_id:
        raise OperazioneNonPermessa("Scegli un altro luogo: è lo stesso.")
    for quale in (da_id, verso_id):
        riga = per_id(connessione, quale)
        if riga is None or riga["stato"] != "attivo":
            raise OperazioneNonPermessa("Questo luogo non c'è più.")
    if verso_id in discendenti(connessione, da_id):
        raise OperazioneNonPermessa(
            "Non si può unire un luogo con uno che sta dentro di lui. "
            "Fai il contrario, oppure spostalo prima.")
    toccati: set[int] = set()
    _versa(connessione, da_id, verso_id, toccati)
    for scatto_id in toccati:
        _tieni_i_piu_precisi(connessione, scatto_id)
    return {"scatti": len(toccati)}


def ramo_vivo(connessione: sqlite3.Connection, posto_id: int) -> list[int]:
    figli: dict[int, list[int]] = {}
    for riga in tutti(connessione, "SELECT id, genitore_id FROM posti WHERE stato = 'attivo'"):
        figli.setdefault(riga["genitore_id"], []).append(riga["id"])
    ramo, coda = [], [posto_id]
    while coda:
        x = coda.pop()
        ramo.append(x)
        coda.extend(figli.get(x, ()))
    return ramo


def numeri_del_ramo(connessione: sqlite3.Connection, posto_id: int, ultimi: int = 12) -> dict:
    ramo = ramo_vivo(connessione, posto_id)
    giorni: dict[int, str | None] = {}
    for blocco in range(0, len(ramo), 500):
        pezzo = ramo[blocco:blocco + 500]
        for riga in connessione.execute(
                "SELECT n.scatto_id, s.giorno FROM posti_negli_scatti n "
                "JOIN scatti s ON s.id = n.scatto_id "
                f"WHERE s.fuori_archivio = 0 AND n.posto_id IN ({','.join('?' * len(pezzo))})", pezzo):
            giorni[riga[0]] = riga[1]
    datati = [g for g in giorni.values() if g]
    per_anno = Counter(g[:4] for g in datati)
    ordinati = sorted(giorni, key=lambda x: (giorni[x] is not None, giorni[x] or "", x), reverse=True)
    scelti, copertine = [], {}
    for blocco in range(0, len(ordinati), 200):
        pezzo = ordinati[blocco:blocco + 200]
        for riga in connessione.execute(
                "SELECT scatto_id, min(id) FROM file_media WHERE ruolo = 'principale' "
                f"AND scatto_id IN ({','.join('?' * len(pezzo))}) GROUP BY scatto_id", pezzo):
            copertine[riga[0]] = riga[1]
        scelti = [{"scatto_id": x, "file_id": copertine[x]} for x in ordinati[:blocco + 200] if x in copertine]
        if len(scelti) >= ultimi:
            break
    return {
        "ramo": ramo,
        "scatti": len(giorni),
        "dal": min(datati) if datati else None,
        "al": max(datati) if datati else None,
        "anni": [{"anno": a, "quanti": per_anno[a]} for a in sorted(per_anno)],
        "ultimi": scelti[:ultimi],
    }


def foto_del_ramo(connessione: sqlite3.Connection, posto_id: int, da: int = 0,
                  quante: int = 120) -> list[dict]:
    return [dict(r) for r in tutti(
        connessione,
        "WITH RECURSIVE ramo(id) AS (SELECT id FROM posti WHERE id = ? "
        "UNION SELECT p.id FROM posti p JOIN ramo r ON p.genitore_id = r.id "
        "WHERE p.stato = 'attivo'), "
        "scelti AS (SELECT s.id, s.genere, s.giorno FROM scatti s "
        "WHERE s.fuori_archivio = 0 AND s.id IN (SELECT n.scatto_id FROM ramo r "
        "JOIN posti_negli_scatti n ON n.posto_id = r.id) "
        "ORDER BY s.giorno IS NULL, s.giorno DESC, s.id DESC LIMIT ? OFFSET ?) "
        "SELECT c.id AS scatto_id, c.genere, c.giorno, (SELECT min(f.id) FROM file_media f "
        "WHERE f.scatto_id = c.id AND f.ruolo = 'principale') AS file_id FROM scelti c "
        "ORDER BY c.giorno IS NULL, c.giorno DESC, c.id DESC", posto_id, quante, da)]
