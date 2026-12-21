from __future__ import annotations

import contextlib
import hashlib
import os
import secrets
from pathlib import Path

from officina import forziere, registro
from officina.errori import ErroreOfficina

CARTELLE = ("ricevute", "rovinati")
CODA = ".chiuso"
FIRMA = b"OFCR1\x00"
PREFISSO = 4
USO = "originali chiusi\x00"
PEZZO = 4 * 1024 * 1024
IN_ARRIVO = ".in-arrivo"


def _chiave(chiave: bytes, nome: str) -> bytes:
    return forziere.figlia(chiave, forziere.FILE + USO + nome)


def _nome(radice: Path, file: Path) -> str:
    return file.relative_to(radice).as_posix()


def _file(radice: Path, chiusi: bool):
    for cartella in CARTELLE:
        base = radice / cartella
        if not base.is_dir():
            continue
        for file in sorted(base.rglob("*")):
            if not file.is_file() or file.is_symlink() or file.name.endswith(IN_ARRIVO):
                continue
            if file.name.endswith(CODA) == chiusi:
                yield file


def _impronta_del_chiaro(file: Path) -> str:
    calcolo = hashlib.sha256()
    with open(file, "rb") as dentro:
        while pezzo := dentro.read(PEZZO):
            calcolo.update(pezzo)
    return calcolo.hexdigest()


def _cifra(chiaro: Path, chiuso: Path, chiave: bytes) -> str:
    AESGCM = forziere._aead()
    prefisso = secrets.token_bytes(PREFISSO)
    calcolo = hashlib.sha256()
    with open(chiaro, "rb") as dentro, open(chiuso, "wb") as fuori:
        fuori.write(FIRMA + prefisso)
        flusso = forziere._Cifrante(fuori, AESGCM(chiave), prefisso)
        while pezzo := dentro.read(PEZZO):
            calcolo.update(pezzo)
            flusso.write(pezzo)
        flusso.finisci()
        fuori.flush()
        os.fsync(fuori.fileno())
    return calcolo.hexdigest()


def _decifra(chiuso: Path, chiave: bytes, verso: Path | None) -> str:
    AESGCM = forziere._aead()
    calcolo = hashlib.sha256()
    with open(chiuso, "rb") as dentro:
        if dentro.read(len(FIRMA)) != FIRMA:
            raise ErroreOfficina(NON_TORNA)
        prefisso = dentro.read(PREFISSO)
        flusso = forziere._Decifrante(dentro, AESGCM(chiave), prefisso)
        with contextlib.ExitStack() as pila:
            fuori = pila.enter_context(open(verso, "wb")) if verso is not None else None
            while pezzo := flusso.read(PEZZO):
                calcolo.update(pezzo)
                if fuori is not None:
                    fuori.write(pezzo)
            flusso.fino_in_fondo()
            if dentro.read(1):
                raise ErroreOfficina(NON_TORNA)
            if fuori is not None:
                fuori.flush()
                os.fsync(fuori.fileno())
    return calcolo.hexdigest()


NON_TORNA = ("Un originale chiuso nel forziere non si rilegge bene. Non l'ho cancellato: "
             "resta com'era.")


def chiudi(radice: Path, chiave: bytes) -> int:
    fatti = 0
    for chiaro in list(_file(radice, chiusi=False)):
        chiuso = chiaro.with_name(chiaro.name + CODA)
        provvisorio = chiuso.with_name(chiuso.name + IN_ARRIVO)
        nome = _nome(radice, chiaro)
        figlia = _chiave(chiave, nome)
        try:
            scritto = _cifra(chiaro, provvisorio, figlia)
            if _decifra(provvisorio, figlia, None) != scritto:
                raise ErroreOfficina(NON_TORNA)
            os.replace(provvisorio, chiuso)
            if _impronta_del_chiaro(chiaro) != scritto:
                chiuso.unlink(missing_ok=True)
                registro.avviso("forziere.originale_cambiato_mentre_chiudevo")
                continue
            chiaro.unlink()
            fatti += 1
        except (OSError, ErroreOfficina) as errore:
            provvisorio.unlink(missing_ok=True)
            registro.avviso("forziere.originale_non_chiuso", tipo=registro.tipo_di(errore))
    return fatti


def apri(radice: Path, chiave: bytes) -> int:
    fatti = 0
    for chiuso in list(_file(radice, chiusi=True)):
        chiaro = chiuso.with_name(chiuso.name[:-len(CODA)])
        nome = _nome(radice, chiaro)
        figlia = _chiave(chiave, nome)
        provvisorio = chiaro.with_name(chiaro.name + IN_ARRIVO)
        try:
            if chiaro.exists():
                if _decifra(chiuso, figlia, None) == _impronta_del_chiaro(chiaro):
                    chiuso.unlink()
                else:
                    registro.avviso("forziere.originale_doppio_tenuto")
                continue
            scritto = _decifra(chiuso, figlia, provvisorio)
            if _impronta_del_chiaro(provvisorio) != scritto:
                raise ErroreOfficina(NON_TORNA)
            os.replace(provvisorio, chiaro)
            chiuso.unlink()
            fatti += 1
        except (OSError, ErroreOfficina) as errore:
            provvisorio.unlink(missing_ok=True)
            registro.avviso("forziere.originale_non_aperto", tipo=registro.tipo_di(errore))
    return fatti
