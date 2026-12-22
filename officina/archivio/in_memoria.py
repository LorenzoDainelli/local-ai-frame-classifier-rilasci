from __future__ import annotations

import threading
import time

from officina import registro
from officina.archivio import database, motore
from officina.errori import ErroreOfficina

RIGHE_PER_VOLTA = 5000
LETTORI_AL_MASSIMO = 2
PARTE_DELLA_RAM = 2
QUIETE = 0.3
DI_OGNI_PAGINA = ("scatti", "file_media", "etichette", "percorsi")
PAGINA_LUNGA = 10.0
RESPIRO = 0.02

_lucchetto = threading.Lock()
_stato = {"giro": 0, "pronto": False, "secondi": None, "lettori": 0, "ceduto": 0}


class Pagine:

    def __init__(self):
        self._serratura = threading.Lock()
        self._in_corso: dict[int, float] = {}
        self._ultima = 0.0
        self._numero = 0
        self._chi_scalda = None
        self.attento = False

    def comincia(self) -> int:
        with self._serratura:
            self._numero += 1
            self._in_corso[self._numero] = time.monotonic()
            if self._chi_scalda is not None:
                self._chi_scalda.interrupt()
            return self._numero

    def finisce(self, numero: int) -> None:
        with self._serratura:
            self._in_corso.pop(numero, None)
            self._ultima = time.monotonic()

    def _ferme(self) -> bool:
        ora = time.monotonic()
        return ora - self._ultima >= QUIETE and all(
            ora - da >= PAGINA_LUNGA for da in self._in_corso.values())

    def ferme(self) -> bool:
        with self._serratura:
            return self._ferme()

    def appena_aperto(self) -> None:
        with self._serratura:
            self._ultima = time.monotonic()
            self.attento = True

    def smetti(self) -> None:
        with self._serratura:
            self.attento = False
            if self._chi_scalda is not None:
                self._chi_scalda.interrupt()

    def scalda(self, connessione, sql: str, parametri: tuple):
        with self._serratura:
            if not self._ferme():
                return False, None
            self._chi_scalda = connessione
        try:
            return True, connessione.execute(sql, parametri).fetchone()
        except motore.OperationalError as guasto:
            if "interrupt" not in str(guasto).lower():
                raise
            return False, None
        finally:
            with self._serratura:
                self._chi_scalda = None


pagine = Pagine()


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
        _stato["ceduto"] = 0
    _subito(archivio)
    pagine.appena_aperto()
    filo = threading.Thread(target=_gira, args=(archivio, giro),
                            name="archivio-in-memoria", daemon=True)
    filo.start()
    return filo


def _subito(archivio) -> None:
    try:
        with archivio.lettore_da_scaldare(set(), []) as connessione:
            for tabella in DI_OGNI_PAGINA:
                connessione.execute(
                    f"SELECT count(*) FROM {_nome(tabella)} NOT INDEXED").fetchone()
                for riga in connessione.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = ? "
                        "AND rootpage > 0",
                        (tabella,)).fetchall():
                    connessione.execute(f"SELECT count(*) FROM {_nome(tabella)} "
                                        f"INDEXED BY {_nome(riga[0])}").fetchone()
    except (*motore.Error, OSError, RuntimeError, ErroreOfficina) as guasto:
        registro.avviso("archivio.memoria_non_riempita", **registro.dove_si_e_rotto(guasto))


def ferma() -> None:
    with _lucchetto:
        _stato["giro"] += 1
        _stato["pronto"] = False
    pagine.smetti()


def _ancora(archivio, giro: int) -> bool:
    return _stato["giro"] == giro and archivio.e_aperto


def _gira(archivio, giro: int) -> None:
    inizio = time.monotonic()
    try:
        peso = archivio.dove.database.stat().st_size
    except OSError:
        peso = 0
    quanti = quanti_lettori(peso, database._ram_libera_all_avvio())
    fatti: set[int] = set()
    try:
        for _ in range(quanti):
            _scalda_un_lettore(archivio, giro, fatti)
        _scalda(archivio, giro, archivio.principale_da_scaldare)
    except (*motore.Error, OSError, RuntimeError, ErroreOfficina) as guasto:
        registro.avviso("archivio.memoria_non_riempita", **registro.dove_si_e_rotto(guasto))
        return
    if not _ancora(archivio, giro):
        return
    secondi = time.monotonic() - inizio
    with _lucchetto:
        if _stato["giro"] == giro:
            _stato.update(pronto=True, secondi=round(secondi, 3), lettori=quanti)
            pagine.attento = False
    registro.evento("archivio.in_memoria", secondi=round(secondi, 3), lettori=quanti,
                    byte=peso, ceduto=_stato["ceduto"])


def _scalda_un_lettore(archivio, giro: int, fatti: set[int]) -> None:
    quale: list = []

    def prendi():
        return archivio.lettore_da_scaldare(fatti, quale)

    _scalda(archivio, giro, prendi)
    fatti.update(id(uno) for uno in quale)


def _scalda(archivio, giro: int, prendi) -> None:
    passi = None
    domanda = None
    while _ancora(archivio, giro):
        if not pagine.ferme():
            time.sleep(RESPIRO)
            continue
        with prendi() as connessione:
            if connessione is None:
                time.sleep(RESPIRO)
                continue
            if passi is None:
                passi = pezzi(connessione)
                domanda = next(passi, None)
            while domanda is not None and _ancora(archivio, giro):
                fatto, riga = pagine.scalda(connessione, *domanda)
                if not fatto:
                    _stato["ceduto"] += 1
                    break
                try:
                    domanda = passi.send(riga)
                except StopIteration:
                    domanda = None
                if prendi == archivio.principale_da_scaldare:
                    break
        if domanda is None:
            return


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
