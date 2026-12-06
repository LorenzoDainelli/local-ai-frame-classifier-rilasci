from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from officina.archivio.database import adesso, inserisci, tutti, uno
from officina.errori import OperazioneNonPermessa

LUNGHEZZA_MASSIMA = 300
FRASI_MASSIME = 40
VOLTE_MASSIME = 999

_SOLO = re.compile(r"(\d{1,3})")
_O_PIU = re.compile(r"(\d{1,3})\s*(?:o\s+più|o\s+piu|\+|e\s+oltre|o\s+di\s+più)")
_FRA = re.compile(r"(?:da\s+)?(\d{1,3})\s*(?:-|–|a|fino\s+a)\s*(\d{1,3})")


@dataclass(frozen=True)
class Volte:
    da: int | None
    a: int | None

    @property
    def c_e(self) -> bool:
        return self.da is not None

    def contiene(self, quante: int) -> bool:
        if self.da is None:
            return False
        return quante >= self.da and (self.a is None or quante <= self.a)

    @property
    def larghezza(self) -> int:
        if self.da is None:
            return VOLTE_MASSIME + 1
        return (self.a if self.a is not None else VOLTE_MASSIME) - self.da

    def a_parole(self) -> str:
        if self.da is None:
            return ""
        if self.a is None:
            return f"{self.da} o più"
        if self.a == self.da:
            return str(self.da)
        return f"da {self.da} a {self.a}"


def leggi_le_volte(testo: str | None) -> Volte:
    pulito = " ".join((testo or "").strip().lower().split())
    if not pulito:
        return Volte(None, None)
    trovato = _O_PIU.fullmatch(pulito)
    if trovato:
        return Volte(_numero(trovato.group(1)), None)
    trovato = _FRA.fullmatch(pulito)
    if trovato:
        da, a = _numero(trovato.group(1)), _numero(trovato.group(2))
        if a < da:
            raise OperazioneNonPermessa(f"«{testo.strip()}»: il secondo numero è più piccolo del primo.")
        return Volte(da, a)
    trovato = _SOLO.fullmatch(pulito)
    if trovato:
        numero = _numero(trovato.group(1))
        return Volte(numero, numero)
    raise OperazioneNonPermessa(
        f"«{testo.strip()}» non è un numero che capisco. Scrivi per esempio 3, «2 o più» o «da 2 a 4».")


def _numero(testo: str) -> int:
    numero = int(testo)
    if numero > VOLTE_MASSIME:
        raise OperazioneNonPermessa(f"Al massimo {VOLTE_MASSIME} volte.")
    return numero


def _pulisci(testo: str) -> str:
    pulito = " ".join((testo or "").split())
    if not pulito:
        raise OperazioneNonPermessa("La frase è vuota.")
    if len(pulito) > LUNGHEZZA_MASSIMA:
        raise OperazioneNonPermessa(f"La frase è troppo lunga: al massimo {LUNGHEZZA_MASSIMA} lettere.")
    return pulito


def _c_e_il_nodo(connessione: sqlite3.Connection, nodo_id: int) -> sqlite3.Row:
    riga = uno(connessione, "SELECT * FROM nodi WHERE id = ?", nodo_id)
    if riga is None:
        raise OperazioneNonPermessa("Questo nodo non c'è più.")
    return riga


def del_nodo(connessione: sqlite3.Connection, nodo_id: int) -> dict:
    riga = _c_e_il_nodo(connessione, nodo_id)
    frasi = tutti(connessione,
                  "SELECT id, testo, contro FROM frasi_dei_nodi WHERE nodo_id = ? ORDER BY id",
                  nodo_id)
    figli = tutti(connessione,
                  "SELECT id, nome, volte_da, volte_a FROM nodi WHERE genitore_id = ? "
                  "AND stato = 'attivo' ORDER BY nome COLLATE NOCASE, id", nodo_id)
    return {
        "nodo_id": nodo_id,
        "si": [{"id": f["id"], "testo": f["testo"]} for f in frasi if not f["contro"]],
        "no": [{"id": f["id"], "testo": f["testo"]} for f in frasi if f["contro"]],
        "conta_le_volte": bool(riga["conta_le_volte"]),
        "figli": [{"nodo_id": f["id"], "nome": f["nome"],
                   "volte": Volte(f["volte_da"], f["volte_a"]).a_parole()} for f in figli],
    }


def aggiungi(connessione: sqlite3.Connection, nodo_id: int, testo: str,
             contro: bool = False) -> int:
    _c_e_il_nodo(connessione, nodo_id)
    pulito = _pulisci(testo)
    gia = uno(connessione,
              "SELECT id FROM frasi_dei_nodi WHERE nodo_id = ? AND contro = ? AND testo = ?",
              nodo_id, 1 if contro else 0, pulito)
    if gia is not None:
        return gia["id"]
    quante = uno(connessione, "SELECT count(*) AS q FROM frasi_dei_nodi WHERE nodo_id = ?",
                 nodo_id)["q"]
    if quante >= FRASI_MASSIME:
        raise OperazioneNonPermessa(
            f"Questo nodo ha già {FRASI_MASSIME} frasi: togline una prima di aggiungerne altre.")
    return inserisci(connessione,
                     "INSERT INTO frasi_dei_nodi (nodo_id, testo, contro, creato_il) "
                     "VALUES (?, ?, ?, ?)", nodo_id, pulito, 1 if contro else 0, adesso())


def togli(connessione: sqlite3.Connection, nodo_id: int, frase_id: int) -> None:
    connessione.execute("DELETE FROM frasi_dei_nodi WHERE id = ? AND nodo_id = ?",
                        (frase_id, nodo_id))


def conta_le_volte(connessione: sqlite3.Connection, nodo_id: int, acceso: bool) -> None:
    _c_e_il_nodo(connessione, nodo_id)
    connessione.execute("UPDATE nodi SET conta_le_volte = ? WHERE id = ?",
                        (1 if acceso else 0, nodo_id))


def metti_le_volte(connessione: sqlite3.Connection, nodo_id: int, testo: str) -> Volte:
    riga = _c_e_il_nodo(connessione, nodo_id)
    if riga["genitore_id"] is None:
        raise OperazioneNonPermessa("Un nodo in cima all'albero non ha un numero di volte.")
    volte = leggi_le_volte(testo)
    connessione.execute("UPDATE nodi SET volte_da = ?, volte_a = ? WHERE id = ?",
                        (volte.da, volte.a, nodo_id))
    return volte


def con_le_frasi(connessione: sqlite3.Connection) -> set[int]:
    return {riga["nodo_id"] for riga in tutti(
        connessione, "SELECT DISTINCT nodo_id FROM frasi_dei_nodi WHERE contro = 0")}


def il_figlio_per(connessione: sqlite3.Connection, nodo_id: int, quante: int) -> int | None:
    figli = tutti(connessione,
                  "SELECT id, volte_da, volte_a FROM nodi WHERE genitore_id = ? "
                  "AND stato = 'attivo' AND volte_da IS NOT NULL ORDER BY id", nodo_id)
    adatti = [(Volte(f["volte_da"], f["volte_a"]), f["id"]) for f in figli]
    adatti = [(v.larghezza, i) for v, i in adatti if v.contiene(quante)]
    if not adatti:
        return None
    return min(adatti)[1]


def copia(connessione: sqlite3.Connection, da_id: int, a_id: int) -> None:
    riga = _c_e_il_nodo(connessione, da_id)
    connessione.execute(
        "UPDATE nodi SET conta_le_volte = ?, volte_da = ?, volte_a = ? WHERE id = ?",
        (riga["conta_le_volte"], riga["volte_da"], riga["volte_a"], a_id))
    connessione.execute(
        "INSERT OR IGNORE INTO frasi_dei_nodi (nodo_id, testo, contro, creato_il) "
        "SELECT ?, testo, contro, ? FROM frasi_dei_nodi WHERE nodo_id = ? ORDER BY id",
        (a_id, adesso(), da_id))


def unisci(connessione: sqlite3.Connection, da_id: int, a_id: int) -> None:
    connessione.execute(
        "INSERT OR IGNORE INTO frasi_dei_nodi (nodo_id, testo, contro, creato_il) "
        "SELECT ?, testo, contro, creato_il FROM frasi_dei_nodi WHERE nodo_id = ? ORDER BY id",
        (a_id, da_id))
    connessione.execute("DELETE FROM frasi_dei_nodi WHERE nodo_id = ?", (da_id,))
    da = _c_e_il_nodo(connessione, da_id)
    a = _c_e_il_nodo(connessione, a_id)
    if da["conta_le_volte"] and not a["conta_le_volte"]:
        connessione.execute("UPDATE nodi SET conta_le_volte = 1 WHERE id = ?", (a_id,))
    if da["volte_da"] is not None and a["volte_da"] is None:
        connessione.execute("UPDATE nodi SET volte_da = ?, volte_a = ? WHERE id = ?",
                            (da["volte_da"], da["volte_a"], a_id))
