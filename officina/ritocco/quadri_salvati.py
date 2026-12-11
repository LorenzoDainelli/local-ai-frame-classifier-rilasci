from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

from officina import registro
from officina.errori import ErroreOfficina

USO = "fotogrammi delle sagome"
CARTELLA = "sagome"
FIRMA = b"OFSG1"
SAM = "sam"
PAGINA = "pagina"


def _segno(chiave: str) -> str:
    return hashlib.sha256(chiave.encode()).hexdigest()[:40]


def _cartella(archivio) -> Path:
    return Path(archivio.dove.miniature) / CARTELLA


def _percorso(archivio, quale: str, chiave: str, misura: int | None = None) -> Path:
    coda = f"-{misura}" if misura is not None else ""
    return _cartella(archivio) / f"{quale}-{_segno(chiave)}{coda}.pacco"


def impacchetta(dati: dict, quadri: list[bytes]) -> bytes:
    testa = json.dumps({**dati, "lunghezze": [len(q) for q in quadri]}).encode()
    return b"".join([FIRMA, struct.pack("<I", len(testa)), testa, *quadri])


def spacchetta(pacco: bytes) -> tuple[dict, list[bytes]] | None:
    if not pacco.startswith(FIRMA) or len(pacco) < len(FIRMA) + 4:
        return None
    inizio = len(FIRMA) + 4
    (lunga,) = struct.unpack("<I", pacco[len(FIRMA):inizio])
    try:
        dati = json.loads(pacco[inizio:inizio + lunga])
    except ValueError:
        return None
    lunghezze = dati.pop("lunghezze", None)
    if not isinstance(lunghezze, list):
        return None
    quadri, dove = [], inizio + lunga
    for quanto in lunghezze:
        quadri.append(pacco[dove:dove + quanto])
        dove += quanto
    if dove != len(pacco):
        return None
    return dati, quadri


def salva(archivio, quale: str, chiave: str, dati: dict, quadri: list[bytes],
          misura: int | None = None) -> bool:
    from officina.sicuro import cache_cifrata

    try:
        cache_cifrata.scrivi_file(archivio.dove, USO, _percorso(archivio, quale, chiave, misura),
                                  impacchetta(dati, quadri))
    except (OSError, ErroreOfficina) as guasto:
        registro.avviso("sagome.fotogrammi_non_salvati", **registro.dove_si_e_rotto(guasto))
        return False
    return True


def carica(archivio, quale: str, chiave: str,
           misura: int | None = None) -> tuple[dict, list[bytes]] | None:
    from officina.sicuro import cache_cifrata

    percorso = _percorso(archivio, quale, chiave, misura)
    if not cache_cifrata.c_e(percorso):
        return None
    try:
        pacco = cache_cifrata.leggi_file(archivio.dove, USO, percorso)
    except (OSError, ErroreOfficina):
        return None
    letto = spacchetta(pacco)
    if letto is None:
        cache_cifrata.butta(percorso)
    return letto


def butta(archivio, *chiavi: str) -> int:
    from officina.sicuro import cache_cifrata

    cartella = _cartella(archivio)
    if not cartella.is_dir():
        return 0
    buttati = 0
    for chiave in {c for c in chiavi if c}:
        segno = _segno(chiave)
        for percorso in cartella.glob(f"*-{segno}*.pacco"):
            cache_cifrata.butta(percorso)
            buttati += 1
        for percorso in cartella.glob(f"*-{segno}*.pacco{cache_cifrata.CODA}"):
            cache_cifrata.butta(percorso.with_name(percorso.name[:-len(cache_cifrata.CODA)]))
            buttati += 1
    return buttati


def c_e(archivio, chiave: str) -> bool:
    cartella = _cartella(archivio)
    return cartella.is_dir() and any(cartella.glob(f"*-{_segno(chiave)}*"))
