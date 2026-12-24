from __future__ import annotations

import hashlib
import shutil
import threading
import time
from pathlib import Path

from officina import registro
from officina.archivio.accesso import Archivio
from officina.archivio.database import tutti
from officina.errori import ErroreOfficina
from officina.immagini import compatibile, fotogrammi
from officina.modello import file_media
from officina.sicuro import blocchi, cache_cifrata, dall_archivio

ACCESE = "copie_galleria"
LATO = 960
SECONDI = 15
BIT_AL_SECONDO = 2_000_000
SPAZIO_DA_LASCIARE = 10_000_000_000
OGNI_QUANTO_SI_GUARDA = 0.25

DA_COPIARE = """
    SELECT f.id, f.impronta, f.durata_ms,
           coalesce(
               (SELECT r.impronta_copia FROM ritoccate r
                WHERE r.file_id = f.id AND r.stato = 'fatta'),
               (SELECT m.impronta_migliorata FROM migliorie m
                WHERE m.file_id = f.id AND m.stato = 'approvata'
                ORDER BY m.id DESC LIMIT 1),
               f.impronta) AS mostrata
    FROM file_media f JOIN scatti s ON s.id = f.scatto_id
    WHERE f.genere = 'video' AND f.ruolo IN ('principale', 'movimento')
      AND s.fuori_archivio = 0
    ORDER BY s.data_locale DESC, f.id DESC
"""

_basta = threading.Event()
_saltati: set[tuple[int, str]] = set()
_adesso = {"poco_spazio": False}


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


def _al_massimo(durata_ms: int | None) -> int:
    secondi = SECONDI if not durata_ms else min(SECONDI, durata_ms / 1000)
    return int(secondi * BIT_AL_SECONDO / 8)


def _righe(archivio: Archivio) -> list:
    with archivio.lettura() as connessione:
        return tutti(connessione, DA_COPIARE)


def _liberi(archivio: Archivio) -> int:
    return shutil.disk_usage(archivio.dove.miniature).free


def come_va(archivio: Archivio) -> dict:
    righe = _righe(archivio)
    mancano = [riga for riga in righe if not c_e(archivio, riga["mostrata"])]
    non_riescono = sum((riga["id"], riga["mostrata"]) in _saltati for riga in mancano)
    servono = sum(_al_massimo(riga["durata_ms"]) for riga in mancano)
    liberi = _liberi(archivio)
    return {
        "accese": bool(archivio.impostazione(ACCESE)),
        "totale": len(righe),
        "pronte": len(righe) - len(mancano),
        "saltate": non_riescono,
        "servono": servono,
        "liberi": liberi,
        "ci_sta": liberi - servono >= SPAZIO_DA_LASCIARE,
        "poco_spazio": _adesso["poco_spazio"],
        "si_puo": compatibile.si_puo_fare(),
    }


def accendi(archivio: Archivio) -> None:
    archivio.imposta(ACCESE, True)
    _saltati.clear()
    _adesso["poco_spazio"] = False
    _basta.clear()


def spegni(archivio: Archivio) -> None:
    archivio.imposta(ACCESE, False)
    _basta.set()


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


def un_giro(archivio: Archivio, freno) -> int:
    if not archivio.impostazione(ACCESE) or not compatibile.si_puo_fare():
        return 0
    _basta.clear()
    guardato = [0.0]

    def al_passo(_millisecondi: int) -> None:
        adesso = time.monotonic()
        if adesso - guardato[0] < OGNI_QUANTO_SI_GUARDA:
            return
        guardato[0] = adesso
        if _basta.is_set() or freno():
            raise _Interrotta

    fatte = 0
    av = fotogrammi.decodificatore()
    for riga in _righe(archivio):
        if _basta.is_set() or freno():
            break
        segno = (riga["id"], riga["mostrata"])
        if segno in _saltati or c_e(archivio, riga["mostrata"]):
            continue
        if not cache_cifrata.copie_aperte(archivio.dove) and cache_cifrata.copie_cifrate(
                archivio.dove):
            break
        _adesso["poco_spazio"] = _liberi(archivio) < SPAZIO_DA_LASCIARE
        if _adesso["poco_spazio"]:
            break
        try:
            with archivio.lettura() as connessione:
                percorso, migliorata = file_media.da_mostrare(connessione, riga["id"],
                                                              anche_dall_archivio=True)
            if percorso is None:
                _saltati.add(segno)
                continue
            impronta = chiave(riga, percorso, migliorata)
            if impronta != riga["mostrata"] and c_e(archivio, impronta):
                _saltati.add(segno)
                continue
            _una(archivio, impronta, percorso, al_passo)
            fatte += 1
            if impronta != riga["mostrata"]:
                _saltati.add(segno)
        except (_Interrotta, dall_archivio.DaRifare):
            break
        except (ErroreOfficina, OSError, ValueError, av.FFmpegError) as errore:
            if not cache_cifrata.copie_aperte(archivio.dove) and cache_cifrata.copie_cifrate(
                    archivio.dove):
                break
            _saltati.add(segno)
            registro.avviso("copia_galleria_non_riuscita", **registro.dove_si_e_rotto(errore))
    if fatte:
        registro.evento("copie_galleria.fatte", quante=fatte)
    return fatte
