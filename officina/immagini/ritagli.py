from __future__ import annotations

import hashlib
from pathlib import Path

from officina import registro
from officina.archivio.database import tutti
from officina.immagini import consegna
from officina.sicuro import cache_cifrata

RICETTA = 1
LATO_CHE_SI_TIENE = 400
SEGNO = "v-"
CODE = {"image/avif": "avif", "image/jpeg": "jpg"}


def _di_chi(madre: str) -> str:
    return hashlib.blake2b(f"{madre}:ritagli".encode(), digest_size=16).hexdigest()


def nome(madre: str, chiave: str) -> str:
    suo = _di_chi(madre)
    quale = hashlib.blake2b(f"{RICETTA}:{chiave}".encode(), digest_size=16).hexdigest()
    return f"{suo[:2]}/{SEGNO}{suo}-{quale}.{CODE[consegna.formato_scelto()[1]]}"


def leggi(archivio, madre: str | None, chiave: str, lato: int) -> tuple[bytes, str] | None:
    if not madre or lato > LATO_CHE_SI_TIENE:
        return None
    dati = archivio.leggi_miniatura(nome(madre, chiave))
    return (dati, consegna.formato_scelto()[1]) if dati else None


def scrivi(archivio, madre: str | None, chiave: str, lato: int, dati: bytes) -> None:
    if not madre or lato > LATO_CHE_SI_TIENE:
        return
    try:
        archivio.scrivi_miniatura(nome(madre, chiave), dati)
    except OSError as guasto:
        registro.avviso("ritagli.non_salvato", tipo=registro.tipo_di(guasto))


def _dentro(cartella: Path, inizio: str) -> list[Path]:
    try:
        return [uno for uno in cartella.iterdir() if uno.name.startswith(inizio)]
    except OSError:
        return []


def _butta(percorso: Path) -> None:
    cache_cifrata.butta(percorso.with_name(percorso.name.removesuffix(cache_cifrata.CODA)))


def butta(archivio, madre: str) -> int:
    suo = _di_chi(madre)
    trovati = _dentro(Path(archivio.dove.miniature) / suo[:2], f"{SEGNO}{suo}-")
    for uno in trovati:
        _butta(uno)
    return len(trovati)


def butta_gli_orfani(archivio) -> int:
    miniature = Path(archivio.dove.miniature)
    trovati = [uno for cartella in _dentro(miniature, "") if len(cartella.name) == 2
               for uno in _dentro(cartella, SEGNO)]
    if not trovati:
        return 0
    with archivio.lettura() as connessione:
        vivi = {_di_chi(riga["impronta"]) for riga in tutti(
            connessione, "SELECT impronta FROM file_media WHERE impronta IS NOT NULL")}
    orfani = [uno for uno in trovati if uno.name[len(SEGNO):].split("-", 1)[0] not in vivi]
    for uno in orfani:
        _butta(uno)
    if orfani:
        registro.evento("ritagli.orfani_tolti", quanti=len(orfani))
    return len(orfani)


__all__ = ["butta", "butta_gli_orfani", "leggi", "nome", "scrivi"]
