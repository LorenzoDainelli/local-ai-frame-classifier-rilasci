from __future__ import annotations

import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path

from officina.miglioria import scaricamento

CONTROLLATO = ".controllato"
DIT_3B = "seedvr2_ema_3b_fp16.safetensors"
NITIDO = "seedvr2_ema_7b_sharp_fp16.safetensors"
APPOGGIO_3B = scaricamento.PESI + ".3b"
GARA_PELLE = "gara-pelle"
GARA_120 = "gara-120"
DATI = "dati"
WIDER = "wider"
MEZZI = "mezzi"


@dataclass(frozen=True)
class Vecchio:
    chiave: str
    nome: str
    perche: str
    posti: tuple[Path, ...]
    base: Path


@dataclass(frozen=True)
class Trovato:
    chiave: str
    nome: str
    perche: str
    byte: int


def _con_segno(posto: Path) -> tuple[Path, Path]:
    return posto, posto.with_name(posto.name + CONTROLLATO)


def elenco(cartella_modelli: Path, cartella_miniature: Path) -> tuple[Vecchio, ...]:
    modelli = Path(cartella_modelli)
    seedvr2 = scaricamento.dove(modelli)
    pesi = seedvr2 / scaricamento.PESI
    return (
        Vecchio("lucidflux", "LucidFlux", "ha perso la gara dei motori",
                (scaricamento.dove(modelli, "lucidflux"),), modelli),
        Vecchio("codeformer", "CodeFormer", "il ritocco dei volti non si usa più",
                (scaricamento.dove(modelli, "codeformer"),), modelli),
        Vecchio("faceme", "FaceMe", "il ritocco dei volti non si usa più",
                (scaricamento.dove(modelli, "faceme"),), modelli),
        Vecchio("seedvr2_3b", "SeedVR2 3B", "serviva solo alla gara dei motori",
                (*_con_segno(pesi / DIT_3B), seedvr2 / APPOGGIO_3B), modelli),
        Vecchio("seedvr2_nitido", "SeedVR2 7B nitido", "serviva solo alla gara della pelle",
                _con_segno(pesi / NITIDO), modelli),
        Vecchio("gara_pelle", "Gara della pelle", "la gara non c'è più",
                (modelli / GARA_PELLE,), modelli),
        Vecchio("volti_wider", "Foto pubbliche della prova dei volti",
                "la prova dei volti non c'è più",
                (modelli / GARA_120 / DATI / WIDER,), modelli),
        Vecchio("mezzi", "Foto a metà di LucidFlux", "LucidFlux non c'è più",
                (Path(cartella_miniature) / MEZZI,), Path(cartella_miniature)),
    )


def _dentro(posto: Path, base: Path) -> bool:
    try:
        vero = Path(os.path.realpath(posto))
        radice = Path(os.path.realpath(base))
    except OSError:
        return False
    return vero != radice and radice in vero.parents and vero == Path(os.path.abspath(posto))


def _peso(posto: Path) -> int:
    try:
        info = posto.lstat()
    except OSError:
        return 0
    if stat.S_ISLNK(info.st_mode):
        return 0
    if stat.S_ISREG(info.st_mode):
        return info.st_size
    if not stat.S_ISDIR(info.st_mode):
        return 0
    totale = 0
    for radice, cartelle, file in os.walk(posto, followlinks=False):
        cartelle[:] = [c for c in cartelle if not os.path.islink(os.path.join(radice, c))]
        for nome in file:
            try:
                info = os.lstat(os.path.join(radice, nome))
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                totale += info.st_size
    return totale


def _sicuri(vecchio: Vecchio) -> list[Path]:
    return [p for p in vecchio.posti
            if p.exists() and not p.is_symlink() and _dentro(p, vecchio.base)]


def trovati(cartella_modelli: Path, cartella_miniature: Path) -> list[Trovato]:
    fuori = []
    for vecchio in elenco(cartella_modelli, cartella_miniature):
        posti = _sicuri(vecchio)
        if posti:
            fuori.append(Trovato(vecchio.chiave, vecchio.nome, vecchio.perche,
                                 sum(_peso(p) for p in posti)))
    return fuori


def _sblocca_e_riprova(funzione, percorso, _errore) -> None:
    os.chmod(percorso, stat.S_IWRITE | stat.S_IREAD)
    funzione(percorso)


def _butta(posto: Path) -> None:
    if posto.is_dir():
        shutil.rmtree(posto, onexc=_sblocca_e_riprova)
    else:
        try:
            posto.unlink()
        except PermissionError:
            os.chmod(posto, stat.S_IWRITE | stat.S_IREAD)
            posto.unlink()


def libera(cartella_modelli: Path, cartella_miniature: Path) -> tuple[int, list[str]]:
    liberati = 0
    rimasti = []
    for vecchio in elenco(cartella_modelli, cartella_miniature):
        for posto in _sicuri(vecchio):
            peso = _peso(posto)
            try:
                _butta(posto)
            except OSError:
                rimasti.append(vecchio.nome)
                liberati += peso - _peso(posto)
                continue
            liberati += peso
    return liberati, sorted(set(rimasti))


__all__ = ["DIT_3B", "NITIDO", "Trovato", "Vecchio", "elenco", "libera", "trovati"]
