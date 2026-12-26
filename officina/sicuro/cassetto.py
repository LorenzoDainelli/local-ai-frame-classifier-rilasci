from __future__ import annotations

import contextlib
import hashlib
import io
import threading
from pathlib import Path

from officina import registro
from officina.sicuro import cache_cifrata
from officina.sicuro.dall_archivio import CHIUSO_ADESSO, ChiusoSulDisco, da_rifare

USO = "prove del miglioramento"
CARTELLE = ("stampa-veloce", "confronto-pezzi", "gara-motori")
CODA = ".sicuro"
_in_uso: dict[str, int] = {}
_serratura = threading.RLock()


class _Letto(io.BytesIO):

    @property
    def dimensione(self) -> int:
        return len(self.getbuffer())


def _stato(dove):
    if getattr(dove, "radice", None) is None:
        return cache_cifrata.SPENTA, None
    return cache_cifrata.stato(dove, USO)


def _nome(radice: Path, posto: Path) -> str:
    return Path(posto).relative_to(radice).as_posix()


def _chiuso(radice: Path, posto: Path, chiave: bytes) -> Path:
    nome = hashlib.blake2b(_nome(radice, posto).encode("utf-8"), key=bytes(chiave),
                           digest_size=16).hexdigest()
    return Path(posto).with_name(nome + CODA)


def posto(dove, radice: Path, file: Path) -> Path:
    file = Path(file)
    stato, chiave = _stato(dove)
    if stato != cache_cifrata.APERTA or file.is_file():
        return file
    chiuso = _chiuso(radice, file, chiave)
    if not chiuso.is_file():
        return file
    return ChiusoSulDisco(file).con(chiuso, lambda: _Letto(_leggi(radice, file, chiave)))


def _leggi(radice: Path, file: Path, chiave: bytes) -> bytes:
    dati = _apri(_nome(radice, file), _chiuso(radice, file, chiave), chiave)
    if dati is None:
        raise OSError("il file chiuso non si legge")
    return dati


def _apri(nome: str, chiuso: Path, chiave: bytes) -> bytes | None:
    dentro = cache_cifrata.decifra(chiave, USO, chiuso.read_bytes(), USO)
    if dentro is None:
        return None
    scritto, _, dati = dentro.partition(b"\x00")
    return dati if scritto.decode("utf-8") == nome else None


def scrivi(dove, radice: Path, file: Path, dati: bytes) -> None:
    from officina.sicuro import sempre

    stato, chiave = _stato(dove)
    if stato == cache_cifrata.CHIUSA:
        raise da_rifare(CHIUSO_ADESSO)
    file = Path(file)
    file.parent.mkdir(parents=True, exist_ok=True)
    if stato != cache_cifrata.APERTA:
        sempre._scrivi_sicuro(file, dati)
        return
    nome = _nome(radice, file)
    chiuso = _chiuso(radice, file, chiave)
    dentro = nome.encode("utf-8") + b"\x00" + bytes(dati)
    sempre._scrivi_sicuro(chiuso, cache_cifrata.cifra(chiave, USO, dentro, USO))
    if _apri(nome, chiuso, chiave) != bytes(dati):
        raise OSError("la copia cifrata non si rilegge uguale")
    file.unlink(missing_ok=True)


def chiudi(dove, radice: Path, file: Path) -> Path:
    if (_stato(dove)[0] == cache_cifrata.APERTA and Path(file).is_file()):
        scrivi(dove, radice, file, Path(file).read_bytes())
    return posto(dove, radice, file)


def butta(dove, radice: Path, file: Path) -> None:
    Path(file).unlink(missing_ok=True)
    stato, chiave = _stato(dove)
    if stato == cache_cifrata.APERTA:
        _chiuso(radice, file, chiave).unlink(missing_ok=True)


def _in_chiaro(radice: Path) -> list[Path]:
    return [file for file in sorted(Path(radice).rglob("*"))
            if file.is_file() and not file.is_symlink()
            and not file.name.endswith((CODA, CODA + ".tmp"))]


def chiudi_tutto(dove, radice: Path) -> int:
    radice = Path(radice)
    fatti = 0
    with _serratura:
        if _in_uso.get(str(radice)) or not radice.is_dir():
            return 0
        if _stato(dove)[0] != cache_cifrata.APERTA:
            return 0
        for file in _in_chiaro(radice):
            try:
                scrivi(dove, radice, file, file.read_bytes())
            except OSError as guasto:
                registro.avviso("cassetto.non_chiuso", **registro.dove_si_e_rotto(guasto))
                continue
            fatti += 1
    return fatti


def chiudi_gli_avanzi(dove) -> int:
    fatti = sum(chiudi_tutto(dove, Path(dove.modelli) / nome) for nome in CARTELLE)
    if fatti:
        registro.evento("cassetto.chiusi", quanti=fatti)
    return fatti


@contextlib.contextmanager
def al_lavoro(dove, radice: Path):
    chiave = str(Path(radice))
    with _serratura:
        _in_uso[chiave] = _in_uso.get(chiave, 0) + 1
    try:
        yield
    finally:
        with _serratura:
            _in_uso[chiave] -= 1
        chiudi_tutto(dove, radice)


def per_il_lavoro(dove, radice: Path, file: Path) -> Path:
    from officina.sicuro import sempre

    trovato = posto(dove, radice, file)
    if isinstance(trovato, ChiusoSulDisco):
        sempre._scrivi_sicuro(Path(file), trovato.read_bytes())
    return Path(file)


def riapri_tutto(dove, chiave_dei_file: bytes) -> int:
    from officina.sicuro import sempre

    chiave = cache_cifrata.chiave_del_forziere(chiave_dei_file)
    fatti = 0
    for cartella in CARTELLE:
        radice = Path(dove.modelli) / cartella
        for chiuso in sorted(radice.rglob("*" + CODA)):
            dentro = cache_cifrata.decifra(chiave, USO, chiuso.read_bytes(), USO)
            if dentro is None:
                registro.avviso("cassetto.non_si_apre")
                continue
            nome, _, dati = dentro.partition(b"\x00")
            file = radice / nome.decode("utf-8")
            if not file.is_file():
                sempre._scrivi_sicuro(file, dati)
            chiuso.unlink()
            fatti += 1
    return fatti
