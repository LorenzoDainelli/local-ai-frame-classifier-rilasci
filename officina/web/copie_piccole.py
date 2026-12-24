from __future__ import annotations

import threading

from officina import registro
from officina.immagini import copie_galleria
from officina.web import in_disparte
from officina.web.strade import comune

NOME = "copie_galleria"
DI_LA = "officina.web.copie_piccole:di_la"
CADUTE_AL_MASSIMO = 5

_basta = threading.Event()
_cadute = [0]


def parti(archivio) -> bool:
    lavoro = comune.lavoro_copie_piccole
    if (lavoro.sta_lavorando or _cadute[0] >= CADUTE_AL_MASSIMO
            or not copie_galleria.c_e_da_fare(archivio)):
        return False
    _basta.clear()
    if not in_disparte.A_PARTE:
        return lavoro.parti(lambda: _gira(archivio), NOME)
    return in_disparte.lancia(lavoro, NOME, archivio.dove.nome, DI_LA, (racconta(),),
                              ferma_con="officina.web.copie_piccole:ferma_di_la",
                              racconta="officina.web.copie_piccole:racconta",
                              applica="officina.web.copie_piccole:applica")


def _gira(archivio) -> None:
    from officina.programma import riposo

    riposo.questo_filo_per_ultimo()
    copie_galleria.un_giro(archivio, _basta.is_set, a_che_punto=_segna)


def _segna(pronte: int, totale: int) -> None:
    comune.lavoro_copie_piccole.a_che_punto_a_pezzi(pronte, totale)


def di_la(archivio, saputo: dict):
    applica(saputo)
    comune.lavoro_copie_piccole.parti(lambda: _gira(archivio), NOME)
    return comune.lavoro_copie_piccole


def ferma_di_la() -> None:
    _basta.set()


def racconta() -> dict:
    return {"saltati": sorted(copie_galleria._saltati), "tolti": sorted(copie_galleria._tolti)}


def applica(saputo: dict) -> None:
    for tenuti, nuovi in ((copie_galleria._saltati, saputo["saltati"]),
                          (copie_galleria._tolti, saputo["tolti"])):
        nuovi = {tuple(segno) for segno in nuovi}
        tenuti.intersection_update(nuovi)
        tenuti.update(nuovi)


def ferma() -> None:
    _basta.set()
    in_disparte.ferma(NOME)


def dopo(archivio, prima: int) -> None:
    if comune.lavoro_copie_piccole.guasto != in_disparte.SI_E_CHIUSA:
        return
    pronte = copie_galleria.come_va(archivio)["pronte"]
    _cadute[0] = 1 if pronte > prima else _cadute[0] + 1
    copie_galleria.salta_la_prossima(archivio)
    registro.avviso("copie_galleria.caduta", volte=_cadute[0])
