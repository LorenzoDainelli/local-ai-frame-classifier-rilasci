from __future__ import annotations

import hashlib
import shutil
import time
from pathlib import Path

from officina import registro
from officina.archivio.accesso import Archivio
from officina.archivio.database import tutti
from officina.errori import ErroreOfficina
from officina.immagini import compatibile, fotogrammi
from officina.modello import file_media
from officina.sicuro import blocchi, cache_cifrata, dall_archivio

LATO = 960
SECONDI = 15
BIT_AL_SECONDO = 2_000_000
SPAZIO_DA_LASCIARE = 10_000_000_000
OGNI_QUANTO_SI_GUARDA = 0.25
SI_RIPROVA_DOPO = 6 * 3600.0

DA_COPIARE = """
    SELECT f.id, f.impronta,
           0 AS da_parte,
           coalesce(
               (SELECT r.impronta_copia FROM ritoccate r
                WHERE r.file_id = f.id AND r.stato = 'fatta'),
               (SELECT m.impronta_migliorata FROM migliorie m
                WHERE m.file_id = f.id AND m.stato = 'approvata'
                ORDER BY m.id DESC LIMIT 1),
               f.impronta) AS mostrata
    FROM file_media f JOIN scatti s ON s.id = f.scatto_id
    WHERE f.genere = 'video' AND f.ruolo IN ('principale', 'movimento')
      AND s.fuori_archivio = 0 AND s.evidenziato = 0
    ORDER BY s.data_locale DESC, f.id DESC
"""

DA_PARTE = """
    SELECT f.id, f.impronta,
           1 AS da_parte,
           coalesce(
               (SELECT r.impronta_copia FROM ritoccate r
                WHERE r.file_id = f.id AND r.stato = 'fatta'),
               (SELECT m.impronta_migliorata FROM migliorie m
                WHERE m.file_id = f.id AND m.stato = 'approvata'
                ORDER BY m.id DESC LIMIT 1),
               f.impronta) AS mostrata
    FROM file_media f JOIN scatti s ON s.id = f.scatto_id
    WHERE f.genere = 'video' AND f.ruolo IN ('principale', 'movimento')
      AND s.evidenziato = 1
"""

FUORI = """
    SELECT f.id, f.impronta,
           1 AS da_parte,
           coalesce(
               (SELECT r.impronta_copia FROM ritoccate r
                WHERE r.file_id = f.id AND r.stato = 'fatta'),
               (SELECT m.impronta_migliorata FROM migliorie m
                WHERE m.file_id = f.id AND m.stato = 'approvata'
                ORDER BY m.id DESC LIMIT 1),
               f.impronta) AS mostrata
    FROM file_media f JOIN scatti s ON s.id = f.scatto_id
    WHERE f.genere = 'video' AND f.ruolo IN ('principale', 'movimento')
      AND s.fuori_archivio = 1 AND s.evidenziato = 0
"""

_saltati: set[tuple[int, str]] = set()
_tolti: set[tuple[int, str]] = set()
_rimandati: dict[tuple[int, str], float] = {}


def _rimandato(riga) -> bool:
    quando = _rimandati.get((riga["id"], riga["mostrata"]))
    return quando is not None and 0 <= time.time() - quando < SI_RIPROVA_DOPO


def _rimanda(riga) -> None:
    _rimandati[(riga["id"], riga["mostrata"])] = time.time()


class _Interrotta(Exception):
    pass


def chiave(riga, percorso, migliorata: str | None) -> str:
    return migliorata or getattr(percorso, "blake2b", None) or riga["impronta"]


def _dove(archivio: Archivio, impronta: str) -> Path:
    segno = hashlib.blake2b(
        f"{impronta}:video:galleria:{LATO}:{SECONDI}:{BIT_AL_SECONDO}".encode(),
        digest_size=16).hexdigest()
    return archivio.percorso_copia_video(f"{segno[:2]}/{segno}.mp4")


def c_e(archivio: Archivio, impronta: str) -> bool:
    return cache_cifrata.copia_c_e(archivio.dove, _dove(archivio, impronta))


def pronta(archivio: Archivio, impronta: str) -> Path | None:
    dove = _dove(archivio, impronta)
    if (cache_cifrata.copie_cifrate(archivio.dove)
            and not blocchi.e_a_blocchi(cache_cifrata.cifrato(dove))):
        return None
    return cache_cifrata.copia_da_guardare(archivio.dove, dove)


def _righe(archivio: Archivio) -> list:
    with archivio.lettura() as connessione:
        return [riga for quale in (DA_COPIARE, DA_PARTE, FUORI)
                for riga in tutti(connessione, quale)]


def _liberi(archivio: Archivio) -> int:
    return shutil.disk_usage(archivio.dove.miniature).free


def come_va(archivio: Archivio) -> dict:
    righe = [riga for riga in _righe(archivio) if not riga["da_parte"]]
    mancano = [riga for riga in righe if not c_e(archivio, riga["mostrata"])]
    return {
        "totale": len(righe),
        "pronte": len(righe) - len(mancano),
        "saltate": sum((riga["id"], riga["mostrata"]) in _saltati for riga in mancano),
    }


def _mancano(archivio: Archivio, righe: list) -> list:
    return [riga for riga in righe
            if not riga["da_parte"] and (riga["id"], riga["mostrata"]) not in _saltati
            and not _rimandato(riga) and not c_e(archivio, riga["mostrata"])]


def c_e_da_fare(archivio: Archivio) -> bool:
    if not compatibile.si_puo_fare() or _chiuse(archivio):
        return False
    righe = _righe(archivio)
    if any(riga["da_parte"] and (riga["id"], riga["mostrata"]) not in _tolti
           and not _rimandato(riga) for riga in righe):
        return True
    return bool(_mancano(archivio, righe)) and _liberi(archivio) >= SPAZIO_DA_LASCIARE


def salta_la_prossima(archivio: Archivio) -> None:
    mancano = _mancano(archivio, _righe(archivio))
    if mancano:
        _saltati.add((mancano[0]["id"], mancano[0]["mostrata"]))


def _una(archivio: Archivio, impronta: str, percorso, al_passo) -> None:
    dove = _dove(archivio, impronta)
    temporaneo = cache_cifrata.copia_da_fare(archivio.dove, dove)
    temporaneo.parent.mkdir(parents=True, exist_ok=True)
    try:
        with dall_archivio.attento(percorso):
            compatibile.ricodifica_un_pezzo(percorso, temporaneo, al_passo, LATO, SECONDI,
                                            BIT_AL_SECONDO)
        cache_cifrata.copia_salva(archivio.dove, dove, temporaneo)
    finally:
        temporaneo.unlink(missing_ok=True)


def _chiuse(archivio: Archivio) -> bool:
    return (cache_cifrata.copie_cifrate(archivio.dove)
            and not cache_cifrata.copie_aperte(archivio.dove))


def _da_mostrare(archivio: Archivio, riga) -> tuple:
    with archivio.lettura() as connessione:
        percorso, migliorata = file_media.da_mostrare(connessione, riga["id"],
                                                      anche_dall_archivio=True)
    return percorso, None if percorso is None else chiave(riga, percorso, migliorata)


def _togli_quelle_da_parte(archivio: Archivio, righe: list, freno) -> int:
    in_uso = {riga["mostrata"] for riga in righe if not riga["da_parte"]}
    _tolti.intersection_update((riga["id"], riga["mostrata"])
                               for riga in righe if riga["da_parte"])
    tolte = 0
    for riga in righe:
        segno = (riga["id"], riga["mostrata"])
        if not riga["da_parte"] or segno in _tolti or _rimandato(riga):
            continue
        if freno() or _chiuse(archivio):
            break
        impronte = {riga["mostrata"]}
        try:
            impronte.add(_da_mostrare(archivio, riga)[1])
        except dall_archivio.DaRifare:
            _rimanda(riga)
            continue
        except (ErroreOfficina, OSError, ValueError) as errore:
            registro.avviso("copia_galleria_da_parte", **registro.dove_si_e_rotto(errore))
        restano = False
        for impronta in impronte - in_uso - {None}:
            if c_e(archivio, impronta):
                cache_cifrata.copia_butta(archivio.dove, _dove(archivio, impronta))
                rimasta = c_e(archivio, impronta)
                restano = restano or rimasta
                tolte += not rimasta
        _saltati.discard(segno)
        if restano:
            _rimanda(riga)
        else:
            _tolti.add(segno)
    return tolte


def un_giro(archivio: Archivio, freno, lascia_passare=lambda: None,
            a_che_punto=lambda _pronte, _totale: None) -> int:
    if not compatibile.si_puo_fare() or _chiuse(archivio):
        return 0
    guardato = [0.0]

    def al_passo(_millisecondi: int) -> None:
        adesso = time.monotonic()
        if adesso - guardato[0] < OGNI_QUANTO_SI_GUARDA:
            return
        guardato[0] = adesso
        if freno():
            raise _Interrotta

    righe = _righe(archivio)
    tolte = _togli_quelle_da_parte(archivio, righe, freno)
    fatte = 0
    av = fotogrammi.decodificatore()
    mancano = _mancano(archivio, righe)
    totale = sum(not riga["da_parte"] for riga in righe)
    for quale, riga in enumerate(mancano):
        if freno():
            break
        a_che_punto(totale - len(mancano) + quale, totale)
        segno = (riga["id"], riga["mostrata"])
        if c_e(archivio, riga["mostrata"]):
            continue
        lascia_passare()
        if freno() or _chiuse(archivio) or _liberi(archivio) < SPAZIO_DA_LASCIARE:
            break
        try:
            percorso, impronta = _da_mostrare(archivio, riga)
            if percorso is None or impronta != riga["mostrata"] and c_e(archivio, impronta):
                _saltati.add(segno)
                continue
            _una(archivio, impronta, percorso, al_passo)
            fatte += 1
            if impronta != riga["mostrata"]:
                _saltati.add(segno)
        except _Interrotta:
            break
        except dall_archivio.DaRifare:
            if _chiuse(archivio):
                break
            _rimanda(riga)
        except (ErroreOfficina, OSError, ValueError, av.FFmpegError) as errore:
            if _chiuse(archivio):
                break
            _saltati.add(segno)
            registro.avviso("copia_galleria_non_riuscita", **registro.dove_si_e_rotto(errore))
    if fatte or tolte:
        registro.evento("copie_galleria.fatte", quante=fatte, tolte=tolte)
    return fatte
