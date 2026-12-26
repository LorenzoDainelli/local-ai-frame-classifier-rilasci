from __future__ import annotations

import contextlib
import io
import os
from dataclasses import dataclass, field
from pathlib import Path, PurePath

from officina.errori import DaRifare, perche_saltato

TROVATA = "trovata"
CHIUSO = "chiuso"
SI_APRE = "si_apre"
NON_C_E = "non_c_e"
SENZA_ARCHIVIO = "senza_archivio"
NON_ESCE = "Una foto presa dall'Archivio sicuro non esce da questo programma."
PERSA = "persa_nell_archivio"
CHIUSO_ADESSO = "sicuro_chiuso"
DIVERSA = "versione_diversa"


@dataclass(frozen=True)
class Misure:
    st_size: int
    st_mtime: float = 0.0
    st_mtime_ns: int = 0
    st_ctime: float = 0.0


@dataclass(frozen=True, eq=False)
class DallArchivio:
    numero: str
    nome: str
    dimensione: int
    blake2b: str
    intero: bool
    diversa: bool
    _prendi: object = field(repr=False)
    _guasti: list = field(default_factory=list, repr=False)

    @property
    def guasto(self) -> str | None:
        return self.guasto_da(0)

    def guasto_da(self, segno: int) -> str | None:
        nuovi = self._guasti[segno:]
        if PERSA in nuovi:
            return PERSA
        return nuovi[0] if nuovi else None

    def segno(self) -> int:
        return len(self._guasti)

    def segna_guasto(self, codice: str | None) -> None:
        self._guasti.append(codice or "guasto")

    @property
    def name(self) -> str:
        return PurePath(self.nome).name

    @property
    def suffix(self) -> str:
        return PurePath(self.nome).suffix

    @property
    def stem(self) -> str:
        return PurePath(self.nome).stem

    def exists(self) -> bool:
        return True

    def is_file(self) -> bool:
        return True

    def stat(self) -> Misure:
        return Misure(self.dimensione)

    def apri(self):
        try:
            return self._prendi(self)
        except Exception as errore:
            self.segna_guasto(getattr(errore, "codice", None))
            raise

    def __str__(self) -> str:
        return f"«{self.name}» dall'Archivio sicuro"

    def __reduce__(self):
        raise TypeError(NON_ESCE)


@dataclass(frozen=True)
class Ricerca:
    perche: str
    trovata: DallArchivio | None = None

    @property
    def diversa(self) -> bool:
        return self.trovata is not None and self.trovata.diversa


def da_rifare(codice: str) -> DaRifare:
    codice = PERSA if codice == PERSA else CHIUSO_ADESSO
    testo = perche_saltato(codice)
    return DaRifare(testo[:1].upper() + testo[1:] + ".", codice=codice)


@contextlib.contextmanager
def attento(percorso):
    if not isinstance(percorso, DallArchivio):
        yield percorso
        return
    segno = percorso.segno()
    try:
        yield percorso
    except DaRifare:
        raise
    except Exception as errore:
        guasto = percorso.guasto_da(segno)
        if guasto is not None:
            raise da_rifare(guasto) from errore
        raise
    guasto = percorso.guasto_da(segno)
    if guasto is not None:
        raise da_rifare(guasto)


class ChiusoSulDisco(type(Path())):

    def con(self, chiuso: Path, prendi) -> ChiusoSulDisco:
        self._chiuso = Path(chiuso)
        self._prendi = prendi
        self._quanto = None
        return self

    def with_segments(self, *pezzi) -> Path:
        return Path(*pezzi)

    def _in_chiaro(self) -> bool:
        return getattr(self, "_prendi", None) is None or os.path.lexists(self)

    def apri(self):
        if self._in_chiaro():
            return open(self, "rb")
        return io.BufferedReader(self._prendi(), buffer_size=256 * 1024)

    @property
    def dimensione(self) -> int:
        if self._in_chiaro():
            return os.stat(self).st_size
        if self._quanto is None:
            with self._prendi() as dentro:
                self._quanto = dentro.dimensione
        return self._quanto

    def exists(self, **altro) -> bool:
        return self._in_chiaro() and os.path.exists(self) or self._chiuso_c_e()

    def _chiuso_c_e(self) -> bool:
        return getattr(self, "_prendi", None) is not None and self._chiuso.is_file()

    def is_file(self, **altro) -> bool:
        return os.path.isfile(self) or self._chiuso_c_e()

    def stat(self, **altro):
        if self._in_chiaro():
            return os.stat(self, **altro)
        visto = os.stat(self._chiuso)
        return Misure(self.dimensione, visto.st_mtime, visto.st_mtime_ns, visto.st_ctime)

    def open(self, mode: str = "r", *altro, **resto):
        if self._in_chiaro() or mode != "rb":
            return open(self, mode, *altro, **resto)
        return self.apri()

    def read_bytes(self) -> bytes:
        with self.apri() as dentro:
            return dentro.read()

    def __reduce__(self):
        if getattr(self, "_prendi", None) is not None:
            raise TypeError(NON_ESCE_DAL_FORZIERE)
        return Path, self.parts


NON_ESCE_DAL_FORZIERE = "Un file chiuso nel forziere non esce da questo programma."


class DaScrivere(type(Path())):

    def con(self, nuovo) -> DaScrivere:
        self._nuovo = nuovo
        return self

    def with_segments(self, *pezzi) -> Path:
        return Path(*pezzi)

    def nuovo(self):
        return self._nuovo(self)


class InMemoria:

    name = "in memoria"

    def __init__(self, dati: bytes):
        self._dati = dati

    def apri(self):
        return io.BytesIO(self._dati)


class InCorso:

    def __init__(self, file):
        self._file = file
        self.name = file.name

    def apri(self):
        from officina.sicuro.blocchi import Vista

        return Vista(self._file)

    def open(self, mode: str = "rb"):
        return self.apri()

    def finisci(self) -> None:
        self._file.finisci()

    def chiudi(self) -> None:
        self._file.close()

    def exists(self) -> bool:
        return False


def si_apre_a_parte(percorso) -> bool:
    return isinstance(percorso, (DallArchivio, ChiusoSulDisco, InMemoria, InCorso))


def in_lettura(percorso):
    if si_apre_a_parte(percorso):
        return percorso.apri()
    return open(percorso, "rb")


def per_av(percorso):
    if si_apre_a_parte(percorso):
        return percorso.apri()
    return contextlib.nullcontext(str(percorso))


ELENCHI = frozenset({"concat", "concatf", "hls", "applehttp", "dash", "webm_dash_manifest",
                     "sdp", "imf"})
NON_SI_LEGGE = "Questo video non si riesce a leggere."


def apri_av(av, sorgente):
    contenitore = av.open(sorgente)
    formato = getattr(getattr(contenitore, "format", None), "name", "") or ""
    if ELENCHI & set(str(formato).split(",")) or _senza_decodificatore(contenitore):
        contenitore.close()
        raise av.error.InvalidDataError(1094995529, NON_SI_LEGGE)
    return contenitore


def _senza_decodificatore(contenitore) -> bool:
    return any(getattr(traccia, "type", "") == "video"
               and getattr(traccia, "codec_context", True) is None
               for traccia in getattr(contenitore, "streams", ()))


@contextlib.contextmanager
def scrivi_av(av, verso, **come):
    if not isinstance(verso, DaScrivere):
        with av.open(str(verso), "w", **come) as fuori:
            yield fuori
        return
    from officina.sicuro.blocchi import Vista

    come.setdefault("format", "mp4")
    with verso.nuovo() as file:
        with av.open(Vista(file), "w", io_open=lambda *_: Vista(file), **come) as fuori:
            yield fuori
        file.finisci()


__all__ = ["CHIUSO", "CHIUSO_ADESSO", "ChiusoSulDisco", "DIVERSA", "DaScrivere", "DallArchivio", "Misure", "NON_C_E",
           "PERSA", "Ricerca", "SENZA_ARCHIVIO", "SI_APRE", "TROVATA", "attento",
           "da_rifare", "in_lettura", "per_av", "scrivi_av", "si_apre_a_parte"]
