from __future__ import annotations

import contextlib
import os
import sqlite3
import threading
from typing import Callable, TypeVar

from officina.archivio import motore

Cosa = TypeVar("Cosa")


_sentinelle: dict[str, sqlite3.Connection] = {}
_lucchetto_delle_sentinelle = threading.Lock()
_giro = [0]


def _file_di(connessione: sqlite3.Connection) -> str:
    try:
        riga = connessione.execute("PRAGMA database_list").fetchone()
    except motore.Error:
        return ""
    return (riga[2] or "") if riga else ""


def _versione_condivisa(dove: str) -> int | None:
    with _lucchetto_delle_sentinelle:
        sentinella = _sentinelle.get(dove)
        try:
            if sentinella is None:
                if not os.path.isfile(dove):
                    return None
                sentinella = motore.apri(dove, check_same_thread=False, timeout=30.0)
                _sentinelle[dove] = sentinella
            return int(sentinella.execute("PRAGMA data_version").fetchone()[0])
        except motore.Error:
            vecchia = _sentinelle.pop(dove, None)
            if vecchia is not None:
                with contextlib.suppress(*motore.Error):
                    vecchia.close()
            return None


def chiudi_le_sentinelle(dove: str | None = None) -> None:
    with _lucchetto_delle_sentinelle:
        quali = list(_sentinelle) if dove is None else [
            chiave for chiave in _sentinelle if os.path.normcase(os.path.abspath(chiave))
            == os.path.normcase(os.path.abspath(dove))]
        _giro[0] += 1
        for chiave in quali:
            with contextlib.suppress(*motore.Error):
                _sentinelle.pop(chiave).close()


def giro_delle_sentinelle() -> int:
    return _giro[0]


def versione_dell_archivio(dove: str) -> tuple | None:
    versione = _versione_condivisa(dove)
    if versione is None:
        return None
    return ("archivio", dove, _giro[0], versione)


def com_e_adesso(connessione: sqlite3.Connection) -> int | tuple:
    if not connessione.in_transaction:
        dove = _file_di(connessione)
        if dove:
            versione = _versione_condivisa(dove)
            if versione is not None:
                return ("archivio", dove, _giro[0], versione)
    scritte = connessione.total_changes
    altri = connessione.execute("PRAGMA data_version").fetchone()[0]
    return scritte * 1_000_003 + int(altri)


def _di_chi(connessione: sqlite3.Connection, segno) -> object:
    return segno[1] if isinstance(segno, tuple) else id(connessione)


def _e_suo(tenuto, connessione: sqlite3.Connection, segno) -> bool:
    return tenuto is not None and tenuto[1] == segno and (
        isinstance(segno, tuple) or tenuto[0] is connessione)


CONNESSIONI_AL_MASSIMO = 16


def _tieni(tenuti: dict, chiave, valore) -> None:
    tenuti.pop(chiave, None)
    tenuti[chiave] = valore
    while len(tenuti) > CONNESSIONI_AL_MASSIMO:
        tenuti.pop(next(iter(tenuti)))


class Ricordo:

    __slots__ = ("nome", "_tenuti", "_lucchetto")

    def __init__(self, nome: str):
        self.nome = nome
        self._tenuti: dict[int, tuple[sqlite3.Connection, int, object]] = {}
        self._lucchetto = threading.Lock()

    def prendi(self, connessione: sqlite3.Connection,
               calcola: Callable[[], Cosa]) -> Cosa:
        segno = com_e_adesso(connessione)
        chiave = _di_chi(connessione, segno)
        tenuto = self._tenuti.get(chiave)
        if _e_suo(tenuto, connessione, segno):
            return tenuto[2]            # type: ignore[index]
        risposta = calcola()
        with self._lucchetto:
            _tieni(self._tenuti, chiave, (connessione, segno, risposta))
        return risposta

    def scorda(self) -> None:
        with self._lucchetto:
            self._tenuti = {}


class Ricordi:

    __slots__ = ("nome", "quanti_al_massimo", "_per_connessione", "_lucchetto")

    def __init__(self, nome: str, quanti_al_massimo: int = 12):
        self.nome = nome
        self.quanti_al_massimo = quanti_al_massimo
        self._per_connessione: dict[int, tuple[sqlite3.Connection, int, dict]] = {}
        self._lucchetto = threading.Lock()

    def prendi(self, connessione: sqlite3.Connection, chiave,
               calcola: Callable[[], Cosa]) -> Cosa:
        segno = com_e_adesso(connessione)
        di_chi = _di_chi(connessione, segno)
        with self._lucchetto:
            suo = self._per_connessione.get(di_chi)
            if not _e_suo(suo, connessione, segno):
                suo = (connessione, segno, {})
                _tieni(self._per_connessione, di_chi, suo)
            tenuti = suo[2]
            if chiave in tenuti:
                tenuti[chiave] = tenuti.pop(chiave)
                return tenuti[chiave]
        risposta = calcola()
        with self._lucchetto:
            tenuti[chiave] = risposta
            while len(tenuti) > self.quanti_al_massimo:
                tenuti.pop(next(iter(tenuti)))
        return risposta

    def scorda(self) -> None:
        with self._lucchetto:
            self._per_connessione = {}
