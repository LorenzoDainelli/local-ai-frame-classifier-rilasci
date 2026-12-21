from __future__ import annotations

import threading
import time

from officina import registro
from officina.archivio import database, motore
from officina.errori import ErroreOfficina

RIGHE_PER_VOLTA = 5000
LETTORI_AL_MASSIMO = 2
PARTE_DELLA_RAM = 2

_lucchetto = threading.Lock()
_stato = {"giro": 0, "pronto": False, "secondi": None, "lettori": 0}


def pronto() -> bool:
    return bool(_stato["pronto"])


def come_va() -> dict:
    return dict(_stato)


def quanti_lettori(peso: int, libera: int | None) -> int:
    if peso <= 0:
        return 1
    if not libera:
        return 1
    return max(1, min(LETTORI_AL_MASSIMO, (libera // PARTE_DELLA_RAM) // peso))


def parti(archivio) -> threading.Thread:
    with _lucchetto:
        _stato["giro"] += 1
        _stato["pronto"] = False
        giro = _stato["giro"]
    filo = threading.Thread(target=_gira, args=(archivio, giro),
                            name="archivio-in-memoria", daemon=True)
    filo.start()
    return filo


def ferma() -> None:
    with _lucchetto:
        _stato["giro"] += 1
        _stato["pronto"] = False


def _ancora(archivio, giro: int) -> bool:
    return _stato["giro"] == giro and archivio.e_aperto


def _gira(archivio, giro: int) -> None:
    inizio = time.monotonic()
    try:
        peso = archivio.dove.database.stat().st_size
    except OSError:
        peso = 0
    quanti = quanti_lettori(peso, database._ram_libera_all_avvio())
    pronti = threading.Barrier(quanti)
    fili = [threading.Thread(target=_scalda_un_lettore, args=(archivio, giro, pronti),
                             name=f"archivio-in-memoria-{numero}", daemon=True)
            for numero in range(quanti)]
    try:
        for filo in fili:
            filo.start()
        _scalda_la_principale(archivio, giro)
        for filo in fili:
            filo.join()
    except (*motore.Error, OSError, RuntimeError, ErroreOfficina) as guasto:
        registro.avviso("archivio.memoria_non_riempita", **registro.dove_si_e_rotto(guasto))
        return
    if not _ancora(archivio, giro):
        return
    secondi = time.monotonic() - inizio
    with _lucchetto:
        if _stato["giro"] == giro:
            _stato.update(pronto=True, secondi=round(secondi, 3), lettori=quanti)
    registro.evento("archivio.in_memoria", secondi=round(secondi, 3), lettori=quanti,
                    byte=peso)


def _esegui(connessione, ancora) -> None:
    passi = pezzi(connessione)
    risposta = None
    while ancora():
        try:
            sql, parametri = passi.send(risposta)
        except StopIteration:
            return
        risposta = connessione.execute(sql, parametri).fetchone()


def _scalda_un_lettore(archivio, giro: int, pronti: threading.Barrier) -> None:
    try:
        with archivio.lettura() as connessione:
            try:
                pronti.wait(timeout=30)
            except threading.BrokenBarrierError:
                pass
            _esegui(connessione, lambda: _ancora(archivio, giro))
    except (*motore.Error, RuntimeError, ErroreOfficina) as guasto:
        registro.avviso("archivio.memoria_non_riempita", **registro.dove_si_e_rotto(guasto))


def _scalda_la_principale(archivio, giro: int) -> None:
    passi = None
    risposta = None
    while _ancora(archivio, giro):
        with archivio._lucchetto:
            if not _ancora(archivio, giro):
                return
            connessione = archivio.connessione
            if passi is None:
                passi = pezzi(connessione)
            try:
                sql, parametri = passi.send(risposta)
            except StopIteration:
                return
            risposta = connessione.execute(sql, parametri).fetchone()


def _nome(testo: str) -> str:
    return '"' + testo.replace('"', '""') + '"'


PRIMO = -(2 ** 63)


def pezzi(connessione):
    oggetti = connessione.execute(
        "SELECT type, name, tbl_name FROM sqlite_master "
        "WHERE type IN ('table', 'index') AND rootpage > 0 ORDER BY type DESC, name").fetchall()
    for tipo, nome, tabella in oggetti:
        if tipo == "index":
            yield (f"SELECT count(*) FROM {_nome(tabella)} INDEXED BY {_nome(nome)}", ())
            continue
        colonne = [riga[1] for riga in connessione.execute(
            f"PRAGMA table_xinfo({_nome(nome)})").fetchall() if riga[6] in (0, 1)]
        tocca = " + ".join(f"ifnull(length(substr({_nome(c)}, 1, 1)), 0)" for c in colonne) or "0"
        if motore._senza_rowid(connessione, "main", nome):
            yield (f"SELECT sum({tocca}) FROM {_nome(nome)}", ())
            continue
        da = PRIMO
        while True:
            sql = (f"SELECT max(r), sum(t) FROM (SELECT rowid AS r, {tocca} AS t "
                   f"FROM {_nome(nome)} WHERE rowid >= ? ORDER BY rowid LIMIT ?)")
            riga = yield (sql, (da, RIGHE_PER_VOLTA))
            if riga is None or riga[0] is None:
                break
            da = int(riga[0]) + 1
