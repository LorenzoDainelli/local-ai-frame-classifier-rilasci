from __future__ import annotations

import hashlib
import json
from pathlib import Path

from officina import cartelle
from officina.sicuro.dall_archivio import in_lettura, si_apre_a_parte

SETTE = "7b"
TRE = "3b"
IBRIDO = "ibrido"
LUCIDFLUX = "lucidflux"
KANDINSKY = "kandinsky"
BASI = (SETTE, TRE, IBRIDO, LUCIDFLUX, KANDINSKY)
NIENTE = "niente"
FACEME = "faceme"
CODEFORMER = "codeformer"
VOLTI = (NIENTE, FACEME, CODEFORMER)
GUASTI = "guasti.json"
PASSI = "passi.json"
SCHEDA = "scheda.json"
TEMPI = "tempi.json"
IN_CORSO = "in-corso.json"
RIQUADRO = "volto.json"
DIFFERENZE = "differenze.json"
UGUALI = "uguali.json"


def nome_di(base: str, volti: str) -> str:
    return f"{base}+{volti}"


def file_fatto(cartella: Path, base: str, volti: str) -> Path:
    return Path(cartella) / f"{nome_di(base, volti)}.png"


def file_volto(cartella: Path, base: str | None, volti: str | None) -> Path:
    nome = "originale" if base is None else nome_di(base, volti)
    return Path(cartella) / "volto" / f"{nome}.png"


def _testo(posto: Path) -> str:
    if si_apre_a_parte(posto):
        return posto.read_bytes().decode("utf-8")
    return cartelle.leggi_testo(Path(posto))


def leggi_json_severo(posto: Path, vuoto):
    if not posto.exists():
        return vuoto
    dati = json.loads(_testo(posto))
    if not isinstance(dati, type(vuoto)):
        raise TypeError(posto.name)
    return dati


def leggi_json(posto: Path, vuoto):
    try:
        dati = json.loads(_testo(posto))
    except (OSError, ValueError):
        return vuoto
    return dati if isinstance(dati, type(vuoto)) else vuoto


def impronta_del_file(posto: Path) -> str:
    impronta = hashlib.sha256()
    with in_lettura(posto) as aperto:
        for pezzo in iter(lambda: aperto.read(1 << 20), b""):
            impronta.update(pezzo)
    return impronta.hexdigest()


__all__ = ["BASI", "VOLTI", "file_fatto", "file_volto", "impronta_del_file", "leggi_json",
           "leggi_json_severo", "nome_di"]
