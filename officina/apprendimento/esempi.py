from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from officina.archivio.database import tutti, uno
from officina.modello import nodi


@dataclass
class Esempi:

    nodo_id: int
    si: list[int]
    no: list[int]
    no_regalati: int = 0
    no_dedotti: int = 0
    scelti_qui: int = field(default=0, compare=False)

    @property
    def scatti(self) -> list[int]:
        return self.si + self.no

    @property
    def risposte(self) -> list[int]:
        return [1] * len(self.si) + [0] * len(self.no)

    @property
    def quanti(self) -> int:
        return len(self.si) + len(self.no)


def di_nodo(connessione: sqlite3.Connection, nodo_id: int,
            con_antenati: bool = True, con_esclusivi: bool = True,
            con_dedotti: bool = True) -> Esempi:
    ramo = nodi.discendenti(connessione, nodo_id) if con_antenati else [nodo_id]
    segnaposti = ",".join("?" * len(ramo))

    si = [riga["scatto_id"] for riga in tutti(
        connessione,
        f"SELECT DISTINCT scatto_id FROM etichette "
        f"WHERE nodo_id IN ({segnaposti}) AND stato = 'si' ORDER BY scatto_id",
        *ramo,
    )]
    detti_si = set(si)

    no = [riga["scatto_id"] for riga in tutti(
        connessione,
        "SELECT DISTINCT scatto_id FROM etichette "
        "WHERE nodo_id = ? AND stato = 'no' ORDER BY scatto_id",
        nodo_id,
    ) if riga["scatto_id"] not in detti_si]

    regalati = 0
    if con_esclusivi:
        gia = detti_si | set(no)
        for scatto_id in _dai_fratelli_esclusivi(connessione, nodo_id):
            if scatto_id not in gia:
                no.append(scatto_id)
                gia.add(scatto_id)
                regalati += 1

    dedotti = 0
    if con_dedotti:
        gia = detti_si | set(no)
        sopra = nodi.antenati(connessione, nodo_id)
        incerti = set()
        if sopra:
            segnaposti = ",".join("?" * len(sopra))
            incerti = {riga["scatto_id"] for riga in tutti(
                connessione,
                f"SELECT DISTINCT scatto_id FROM etichette WHERE stato = 'si' "
                f"AND nodo_id IN ({segnaposti})", *sopra)}
        for riga in tutti(
                connessione,
                "SELECT DISTINCT e.scatto_id FROM etichette e JOIN nodi n ON n.id = e.nodo_id "
                "WHERE e.stato = 'si' AND n.stato = 'attivo' ORDER BY e.scatto_id"):
            scatto_id = riga["scatto_id"]
            if scatto_id not in gia and scatto_id not in incerti:
                no.append(scatto_id)
                gia.add(scatto_id)
                dedotti += 1

    scelti_qui = int(uno(connessione,
                         "SELECT count(DISTINCT scatto_id) AS q FROM etichette "
                         "WHERE nodo_id = ? AND stato = 'si'", nodo_id)["q"])
    return Esempi(nodo_id, si, sorted(no), regalati, dedotti, scelti_qui)


def _dai_fratelli_esclusivi(connessione: sqlite3.Connection,
                            nodo_id: int) -> list[int]:
    riga = nodi.per_id(connessione, nodo_id)
    if riga is None or riga["genitore_id"] is None:
        return []
    genitore = nodi.per_id(connessione, riga["genitore_id"])
    if genitore is None or not genitore["scegline_uno"]:
        return []

    fratelli = [altro["id"] for altro in tutti(
        connessione,
        "SELECT id FROM nodi WHERE genitore_id = ? AND id != ? AND stato = 'attivo'",
        riga["genitore_id"], nodo_id,
    )]
    if not fratelli:
        return []

    rami: list[int] = []
    for fratello in fratelli:
        rami.extend(nodi.discendenti(connessione, fratello))
    segnaposti = ",".join("?" * len(rami))
    return [altro["scatto_id"] for altro in tutti(
        connessione,
        f"SELECT DISTINCT scatto_id FROM etichette "
        f"WHERE nodo_id IN ({segnaposti}) AND stato = 'si' ORDER BY scatto_id",
        *rami,
    )]


def nodi_con_esempi(connessione: sqlite3.Connection,
                    minimo: int = 1, con_dedotti: bool = True) -> list[tuple[int, Esempi]]:
    import numpy

    return [(nodo_id, Esempi(nodo_id, numpy.flatnonzero(si).tolist(),
                             numpy.flatnonzero(no).tolist(), regalati, dedotti, scelti_qui))
            for nodo_id, si, no, regalati, dedotti, scelti_qui
            in maschere_dei_nodi(connessione, minimo, con_dedotti)]


def maschere_dei_nodi(connessione: sqlite3.Connection, minimo: int = 1,
                      con_dedotti: bool = True):
    import numpy

    forma = _com_e_fatto_l_albero(connessione)
    diretti, suoi_no = _etichette_per_nodo(connessione, forma)
    vuoto = numpy.zeros(0, dtype=numpy.int64)
    grande = 1 + max((int(scatti[-1]) for gruppo in (diretti, suoi_no)
                      for scatti in gruppo.values() if scatti.size), default=-1)
    if not grande:
        return

    pezzi: dict[int, list] = {}
    for nodo_id, scatti in diretti.items():
        for quale in _risalendo(forma, nodo_id):
            pezzi.setdefault(quale, []).append(scatti)
    del_ramo = {quale: numpy.unique(numpy.concatenate(suoi)) for quale, suoi in pezzi.items()}

    def maschera(*elenchi) -> numpy.ndarray:
        fuori = numpy.zeros(grande, dtype=bool)
        for scatti in elenchi:
            fuori[scatti] = True
        return fuori

    finiti = maschera(*(scatti for nodo_id, scatti in diretti.items()
                        if forma[nodo_id]["stato"] == "attivo"))
    ci_sono_finiti = con_dedotti and bool(finiti.any())

    for nodo_id in sorted(n for n, dati in forma.items() if dati["stato"] == "attivo"):
        si = maschera(del_ramo.get(nodo_id, vuoto))
        no = maschera(suoi_no.get(nodo_id, vuoto))
        no &= ~si

        regalati = 0
        padre = forma[nodo_id]["genitore"]
        if padre in forma and forma[padre]["scegline_uno"]:
            dai_fratelli = maschera(*(del_ramo.get(fratello, vuoto)
                                      for fratello in forma[padre]["figli"]
                                      if fratello != nodo_id
                                      and forma[fratello]["stato"] == "attivo"))
            nuovi = dai_fratelli & ~si & ~no
            regalati = int(numpy.count_nonzero(nuovi))
            no |= nuovi

        dedotti = 0
        if ci_sono_finiti:
            incerti = maschera(*(diretti.get(quale, vuoto)
                                 for quale in _risalendo(forma, padre, visti={nodo_id})))
            nuovi = finiti & ~si & ~no & ~incerti
            dedotti = int(numpy.count_nonzero(nuovi))
            no |= nuovi

        quanti_si = int(numpy.count_nonzero(si))
        if quanti_si and quanti_si + int(numpy.count_nonzero(no)) >= minimo:
            yield (nodo_id, si, no, regalati, dedotti,
                   int(diretti.get(nodo_id, vuoto).size))


def _risalendo(forma: dict, quale, visti: set | None = None):
    visti = set() if visti is None else set(visti)
    while quale is not None and quale in forma and quale not in visti:
        visti.add(quale)
        yield quale
        quale = forma[quale]["genitore"]


def _com_e_fatto_l_albero(connessione: sqlite3.Connection) -> dict:
    forma = {}
    for riga in tutti(connessione,
                      "SELECT id, genitore_id, stato, scegline_uno FROM nodi"):
        forma[riga["id"]] = {
            "genitore": riga["genitore_id"],
            "stato": riga["stato"],
            "scegline_uno": bool(riga["scegline_uno"]),
            "figli": [],
        }
    for nodo_id, dati in forma.items():
        padre = dati["genitore"]
        if padre in forma:
            forma[padre]["figli"].append(nodo_id)
    return forma


def _etichette_per_nodo(connessione: sqlite3.Connection, forma: dict):
    import numpy

    si: dict[int, list[int]] = {}
    no: dict[int, list[int]] = {}
    for scatto_id, nodo_id, stato in connessione.execute(
            "SELECT scatto_id, nodo_id, stato FROM etichette"):
        if nodo_id in forma:
            (no if stato == "no" else si).setdefault(nodo_id, []).append(scatto_id)
    return tuple({nodo_id: numpy.unique(numpy.asarray(scatti, dtype=numpy.int64))
                  for nodo_id, scatti in gruppo.items()} for gruppo in (si, no))


def quanti_decisi(connessione: sqlite3.Connection) -> int:
    riga = uno(connessione,
               "SELECT count(DISTINCT scatto_id) AS quanti FROM etichette")
    return riga["quanti"] if riga else 0
