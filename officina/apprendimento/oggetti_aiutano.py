from __future__ import annotations

import math
import sqlite3
import threading
from dataclasses import dataclass, field

from officina.archivio import memoria
from officina.archivio.database import tutti, uno
from officina.modello import oggetti as oggetti_mod

PRIMA_SE_COLLEGATO = 0.9

MINIMO_CON_L_OGGETTO = 3

ATTRITO = 4.0

MASSIMA_SPINTA = 3.0


@dataclass(frozen=True)
class Presenze:

    scatti_di: dict[int, frozenset[int]] = field(default_factory=dict)
    nomi: dict[int, str] = field(default_factory=dict)
    collegati: dict[int, frozenset[int]] = field(default_factory=dict)

    def nello_scatto(self, scatto_id: int) -> set[int]:
        return {oggetto_id for oggetto_id, dove in self.scatti_di.items() if scatto_id in dove}

    def collegati_a(self, nodo_id: int) -> frozenset[int]:
        return self.collegati.get(nodo_id, frozenset())


@dataclass(frozen=True)
class Spinta:

    oggetto_id: int
    nome: str
    spinta: float
    quota: float
    si: int
    decisi: int
    collegato: bool


def firma(connessione: sqlite3.Connection) -> tuple:
    trovati = uno(connessione, "SELECT count(*) AS q, max(cambiato_il) AS m FROM oggetti_trovati")
    elenco = uno(connessione, "SELECT count(*) AS q, max(cambiato_il) AS m FROM oggetti")
    legami = uno(connessione, "SELECT count(*) AS q, total(oggetto_id * 1000003 + nodo_id) AS t "
                              "FROM oggetti_nodi")
    return (trovati["q"], trovati["m"], elenco["q"], elenco["m"], legami["q"], legami["t"])


def leggi(connessione: sqlite3.Connection) -> Presenze:
    righe = tutti(connessione, "SELECT id, nome, genitore_id FROM oggetti")
    nomi = {riga["id"]: riga["nome"] for riga in righe}
    genitore = {riga["id"]: riga["genitore_id"] for riga in righe}
    da_guardare: set[int] = set()
    for riga in tutti(connessione, "SELECT DISTINCT oggetto_id, figlio_id FROM oggetti_trovati "
                                   "WHERE stato != 'no'"):
        for partenza in (riga["oggetto_id"], riga["figlio_id"]):
            passi = 0
            while partenza is not None and partenza not in da_guardare \
                    and passi <= oggetti_mod.PROFONDITA_MASSIMA:
                da_guardare.add(partenza)
                partenza = genitore.get(partenza)
                passi += 1
    scatti_di = {}
    for oggetto_id in sorted(da_guardare & nomi.keys()):
        dove = oggetti_mod.scatti_con(connessione, oggetto_id, oggetti_mod.SICUREZZA_MOSTRATA)
        if dove:
            scatti_di[oggetto_id] = frozenset(dove)
    collegati: dict[int, set[int]] = {}
    for riga in tutti(connessione, "SELECT oggetto_id, nodo_id FROM oggetti_nodi"):
        collegati.setdefault(riga["nodo_id"], set()).add(riga["oggetto_id"])
    return Presenze(scatti_di=scatti_di, nomi=nomi,
                    collegati={nodo: frozenset(quali) for nodo, quali in collegati.items()})


class Tenute:

    def __init__(self):
        self._ricordo = memoria.Ricordo("la firma degli oggetti")
        self._lucchetto = threading.Lock()
        self._firma: tuple | None = None
        self._presenze = Presenze()

    def prendi(self, connessione: sqlite3.Connection) -> Presenze:
        adesso = self._ricordo.prendi(connessione, lambda: firma(connessione))
        with self._lucchetto:
            if adesso == self._firma:
                return self._presenze
        presenze = leggi(connessione)
        with self._lucchetto:
            self._firma, self._presenze = adesso, presenze
        return presenze


def _logit(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return math.log(p / (1.0 - p))


def migliore(presenze: Presenze, presenti: set[int], nodo_id: int,
             esempi_si: list[int], esempi_no: list[int]) -> Spinta | None:
    if not presenti:
        return None
    decisi_tutti = len(esempi_si) + len(esempi_no)
    base = len(esempi_si) / decisi_tutti if decisi_tutti else None
    if base is not None and (base <= 0 or base >= 1):
        return None
    collegati = presenze.collegati_a(nodo_id)
    si_set, no_set = set(esempi_si), set(esempi_no)
    scelta: Spinta | None = None
    for oggetto_id in sorted(presenti):
        collegato = oggetto_id in collegati
        dove = presenze.scatti_di.get(oggetto_id, frozenset())
        si = len(si_set & dove)
        decisi = si + len(no_set & dove)
        if not collegato and (base is None or decisi < MINIMO_CON_L_OGGETTO):
            continue
        prima = PRIMA_SE_COLLEGATO if collegato else base
        quota = (si + ATTRITO * prima) / (decisi + ATTRITO)
        riferimento = base if base is not None else 0.5
        spinta = max(-MASSIMA_SPINTA, min(MASSIMA_SPINTA, _logit(quota) - _logit(riferimento)))
        voce = Spinta(oggetto_id=oggetto_id, nome=presenze.nomi.get(oggetto_id, ""),
                      spinta=spinta, quota=quota, si=si, decisi=decisi, collegato=collegato)
        if scelta is None or abs(voce.spinta) > abs(scelta.spinta):
            scelta = voce
    return scelta


def spingi(punteggio: float, spinta: float) -> float:
    return 1.0 / (1.0 + math.exp(-(_logit(punteggio) + spinta)))


def perche(voce: Spinta | None) -> str:
    if voce is None or not voce.spinta:
        return ""
    nome = f"«{voce.nome}»" if voce.nome else "questo oggetto"
    verso = "Tira dentro" if voce.spinta > 0 else "Tira fuori"
    if voce.decisi:
        conto = (f"di {voce.decisi} scatti decisi con {nome}, {voce.si} "
                 f"{'ha' if voce.si == 1 else 'hanno'} questo nodo")
        if voce.collegato:
            return f"{verso}: hai collegato {nome} a questo nodo, e {conto}."
        return f"{verso}: {conto}."
    return f"{verso}: qui c'è {nome}, che hai collegato a questo nodo."
