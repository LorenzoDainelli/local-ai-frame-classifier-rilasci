from __future__ import annotations

import contextlib
import hashlib
import os
import secrets
import stat
import time
from pathlib import Path

from officina import forziere, registro
from officina.errori import ErroreOfficina

CARTELLE = ("ricevute", "rovinati", ".in-revisione", "giusti-in-arrivo")
CODA = ".chiuso"
NON_SI_APRE = ".chiuso-che-non-si-apre"
FIRMA = b"OFCR1\x00"
PREFISSO = 4
USO = "originali chiusi\x00"
PEZZO = 4 * 1024 * 1024
IN_ARRIVO = ".in-arrivo"


def _chiave(chiave: bytes, nome: str) -> bytes:
    return forziere.figlia(chiave, forziere.FILE + USO + nome)


def _nome(radice: Path, file: Path) -> str:
    return file.relative_to(radice).as_posix()


def e_un_originale(relativo: tuple[str, ...]) -> bool:
    return len(relativo) > 1 and relativo[0] in CARTELLE


def e_cifrato(file: Path) -> bool:
    with open(file, "rb") as dentro:
        return dentro.read(len(FIRMA)) == FIRMA


def _provvisorio(file: Path) -> Path:
    return file.with_name(f"{file.name}.{secrets.token_hex(4)}{IN_ARRIVO}")


def _e_provvisorio(file: Path) -> bool:
    pezzi = file.name.rsplit(".", 2)
    if len(pezzi) == 3 and file.name.endswith(IN_ARRIVO) and len(pezzi[1]) == 8:
        return True
    return file.name.endswith(CODA + IN_ARRIVO)


def _file(radice: Path, chiusi: bool):
    for cartella in CARTELLE:
        base = radice / cartella
        if not base.is_dir():
            continue
        for file in sorted(base.rglob("*")):
            if (not file.is_file() or file.is_symlink() or _e_provvisorio(file)
                    or file.name.endswith(NON_SI_APRE)):
                continue
            if file.name.endswith(CODA) == chiusi:
                yield file


def impronta_del_chiaro(file: Path) -> str:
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


def _stessa_ora(da: Path, verso: Path) -> None:
    visto = os.stat(da)
    with contextlib.suppress(OSError):
        os.utime(verso, ns=(visto.st_atime_ns, visto.st_mtime_ns))


def togli(file: Path) -> None:
    try:
        file.unlink()
    except PermissionError:
        os.chmod(file, stat.S_IREAD | stat.S_IWRITE)
        file.unlink()


def cifra_verificato(chiaro: Path, chiuso: Path, chiave: bytes, nome: str) -> str:
    figlia = _chiave(chiave, nome)
    provvisorio = _provvisorio(chiuso)
    try:
        scritto = _cifra(chiaro, provvisorio, figlia)
        if _decifra(provvisorio, figlia, None) != scritto:
            raise ErroreOfficina(NON_TORNA)
        if impronta_del_chiaro(chiaro) != scritto:
            raise ErroreOfficina(NON_TORNA)
        _stessa_ora(chiaro, provvisorio)
        os.replace(provvisorio, chiuso)
        return scritto
    finally:
        provvisorio.unlink(missing_ok=True)


def decifra_verificato(chiuso: Path, chiaro: Path, chiave: bytes, nome: str) -> str:
    provvisorio = _provvisorio(chiaro)
    try:
        scritto = _decifra(chiuso, _chiave(chiave, nome), provvisorio)
        if impronta_del_chiaro(provvisorio) != scritto:
            raise ErroreOfficina(NON_TORNA)
        _stessa_ora(chiuso, provvisorio)
        os.replace(provvisorio, chiaro)
        return scritto
    finally:
        provvisorio.unlink(missing_ok=True)


def nome_libero(file: Path) -> Path:
    numero = 1
    while True:
        numero += 1
        posto = file.with_name(f"{file.stem}~{numero}{file.suffix}")
        if not os.path.lexists(posto) and not os.path.lexists(posto.with_name(posto.name + CODA)):
            return posto


def _fai_posto(radice: Path, chiaro: Path, chiuso: Path, chiave: bytes) -> bool:
    if not chiuso.exists():
        return True
    figlia = _chiave(chiave, _nome(radice, chiaro))
    try:
        dentro = _decifra(chiuso, figlia, None)
    except ErroreOfficina:
        posto = chiaro.with_name(f"{chiaro.name}.{time.time_ns()}{NON_SI_APRE}")
        os.rename(chiuso, posto)
        registro.avviso("forziere.originale_rovinato_tenuto")
        return True
    if dentro == impronta_del_chiaro(chiaro):
        togli(chiaro)
        return False
    altro = nome_libero(chiaro)
    provvisorio = _provvisorio(altro.with_name(altro.name + CODA))
    figlia_nuova = _chiave(chiave, _nome(radice, altro))
    try:
        _ricifra(chiuso, figlia, provvisorio, figlia_nuova)
        if _decifra(provvisorio, figlia_nuova, None) != dentro:
            raise ErroreOfficina(NON_TORNA)
        os.replace(provvisorio, altro.with_name(altro.name + CODA))
    finally:
        provvisorio.unlink(missing_ok=True)
    registro.avviso("forziere.originale_doppio_tenuto")
    return True


def _ricifra(da: Path, chiave_da: bytes, verso: Path, chiave_verso: bytes) -> None:
    AESGCM = forziere._aead()
    prefisso = secrets.token_bytes(PREFISSO)
    with open(da, "rb") as dentro, open(verso, "wb") as fuori:
        if dentro.read(len(FIRMA)) != FIRMA:
            raise ErroreOfficina(NON_TORNA)
        lettura = forziere._Decifrante(dentro, AESGCM(chiave_da), dentro.read(PREFISSO))
        fuori.write(FIRMA + prefisso)
        scrittura = forziere._Cifrante(fuori, AESGCM(chiave_verso), prefisso)
        while pezzo := lettura.read(PEZZO):
            scrittura.write(pezzo)
        lettura.fino_in_fondo()
        scrittura.finisci()
        fuori.flush()
        os.fsync(fuori.fileno())


def _segno(file: Path) -> tuple:
    visto = os.stat(file)
    return visto.st_size, visto.st_mtime_ns, visto.st_ino


def chiudi_uno(radice: Path, chiaro: Path, chiave: bytes, al_suo_posto: bool = False) -> bool:
    chiuso = chiaro.with_name(chiaro.name + CODA)
    if not al_suo_posto and not _fai_posto(radice, chiaro, chiuso, chiave):
        return True
    prima = _segno(chiaro)
    cifra_verificato(chiaro, chiuso, chiave, _nome(radice, chiaro))
    if _segno(chiaro) != prima:
        registro.avviso("forziere.originale_cambiato_mentre_chiudevo")
        return False
    togli(chiaro)
    return True


def chiudi(radice: Path, chiave: bytes) -> int:
    fatti = 0
    for chiaro in list(_file(radice, chiusi=False)):
        try:
            fatti += chiudi_uno(radice, chiaro, chiave)
        except (OSError, ErroreOfficina) as errore:
            registro.avviso("forziere.originale_non_chiuso", tipo=registro.tipo_di(errore))
    return fatti


def apri(radice: Path, chiave: bytes) -> int:
    fatti = 0
    for chiuso in list(_file(radice, chiusi=True)):
        chiaro = chiuso.with_name(chiuso.name[:-len(CODA)])
        nome = _nome(radice, chiaro)
        try:
            if chiaro.exists():
                if _decifra(chiuso, _chiave(chiave, nome), None) == impronta_del_chiaro(chiaro):
                    chiuso.unlink()
                else:
                    registro.avviso("forziere.originale_doppio_tenuto")
                continue
            decifra_verificato(chiuso, chiaro, chiave, nome)
            chiuso.unlink()
            fatti += 1
        except (OSError, ErroreOfficina) as errore:
            registro.avviso("forziere.originale_non_aperto", tipo=registro.tipo_di(errore))
    return fatti
