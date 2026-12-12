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
GARA_MOTORI = "gara-motori"
PROVA_VELOCE = "prova-veloce"
MEZZI = "mezzi"
CACHE = ".cache"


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


def _scaricamenti_a_meta(modelli: Path) -> tuple[Path, ...]:
    radice = modelli / "miglioria"
    try:
        motori = sorted(p for p in radice.iterdir()
                        if p.is_dir() and not p.name.endswith(".nuova"))
    except OSError:
        return ()
    return tuple(motore / scaricamento.PESI / CACHE for motore in motori
                 if _pronto(modelli, motore.name))


def _pronto(modelli: Path, nome: str) -> bool:
    try:
        return scaricamento.e_in_casa(modelli, nome)
    except OSError:
        return False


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
        Vecchio("gimmvfi", "GIMM-VFI", "i 120 FPS aspettano il sistema nuovo",
                (scaricamento.dove(modelli, "gimmvfi"),), modelli),
        Vecchio("ldfvfi", "LDF-VFI", "i 120 FPS aspettano il sistema nuovo",
                (scaricamento.dove(modelli, "ldfvfi"),), modelli),
        Vecchio("gara_120", "Gara dei 120 FPS", "non serve più",
                (modelli / GARA_120,), modelli),
        Vecchio("gara_motori", "Gara dei motori", "è finita: ha vinto Kandinsky",
                (modelli / GARA_MOTORI,), modelli),
        Vecchio("prova_veloce", "Prova del miglioramento più veloce",
                "è finita: quello che hai acceso resta acceso",
                (modelli / PROVA_VELOCE,), modelli),
        Vecchio("a_meta", "Scaricamenti rimasti a metà",
                "il modello è già pronto: questi pezzi non servono",
                _scaricamenti_a_meta(modelli), modelli),
        Vecchio("mezzi", "Foto a metà di LucidFlux", "LucidFlux non c'è più",
                (Path(cartella_miniature) / MEZZI,), Path(cartella_miniature)),
    )


def _collegato(posto: Path) -> bool:
    incrocio = getattr(os.path, "isjunction", None)
    return posto.is_symlink() or bool(incrocio and incrocio(posto))


def _dentro(posto: Path, base: Path) -> bool:
    radice_scritta = Path(os.path.abspath(base))
    try:
        relativo = Path(os.path.abspath(posto)).relative_to(radice_scritta)
    except ValueError:
        return False
    if not relativo.parts:
        return False
    passo = radice_scritta
    for parte in relativo.parts:
        passo = passo / parte
        if _collegato(passo):
            return False
    try:
        vero = os.path.normcase(os.path.realpath(posto))
        radice = os.path.normcase(os.path.realpath(base))
        return vero != radice and os.path.commonpath([vero, radice]) == radice
    except (OSError, ValueError):
        return False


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
