from __future__ import annotations

import random

from strumenti.archivio_di_prova import dati_oi, selezione

TARATURA = 1000
PER_GRUPPO = {"persone": 1200, "animali": 450, "citta": 450, "natura": 450,
              "cibo_oggetti": 450}
RUOTATE_IN_PIU = 60
ESTREME_IN_PIU = 90
CLASSI_ESTREME = ("molto_verticale", "molto_larga", "panoramica")


def classe_etichette(quante: int) -> str:
    if quante <= 2:
        return "poche"
    if quante <= 8:
        return "medie"
    return "molte"


def campione_di_taratura(identificatori: list[str], seme: int) -> list[str]:
    caso = random.Random(f"taratura:{seme}")
    return sorted(caso.sample(sorted(identificatori), TARATURA))


def costruisci_riserva(immagini: dict, etichette: dict, sagome: dict,
                       dimensioni: dict, seme: int) -> dict[str, list[str]]:
    strati: dict[tuple[str, bool, str], list[str]] = {}
    gruppi: dict[str, str] = {}
    for identificatore in sorted(immagini):
        voci = etichette.get(identificatore)
        if not voci:
            continue
        gruppo = dati_oi.gruppo_di(voci)
        if gruppo is None:
            continue
        gruppi[identificatore] = gruppo
        chiave = (gruppo, identificatore in sagome, classe_etichette(len(voci)))
        strati.setdefault(chiave, []).append(identificatore)

    caso = random.Random(f"riserva:{seme}")
    scelte: dict[str, list[str]] = {g: [] for g in PER_GRUPPO}
    for gruppo, totale in PER_GRUPPO.items():
        suoi = {k: v for k, v in strati.items() if k[0] == gruppo}
        parte = totale // len(suoi)
        presi: set[str] = set()
        for chiave in sorted(suoi):
            elenco = suoi[chiave]
            presi.update(caso.sample(elenco, min(parte, len(elenco))))
        resto = sorted(i for k in suoi for i in suoi[k] if i not in presi)
        mancano = totale - len(presi)
        if mancano > 0:
            presi.update(caso.sample(resto, min(mancano, len(resto))))
        scelte[gruppo] = sorted(presi)

    gia = {x for v in scelte.values() for x in v}
    for classe in CLASSI_ESTREME:
        estreme = sorted(
            i for i in gruppi
            if i in dimensioni and i not in gia
            and selezione.classe_proporzione(*selezione.misure_mostrate(
                dimensioni[i][0], dimensioni[i][1], immagini[i]["rotazione"])) == classe)
        for identificatore in caso.sample(estreme, min(ESTREME_IN_PIU, len(estreme))):
            scelte[gruppi[identificatore]].append(identificatore)
            gia.add(identificatore)

    ruotate = sorted(i for i in gruppi
                     if immagini[i]["rotazione"] in (90, 180, 270)
                     and i not in gia)
    for identificatore in caso.sample(ruotate, min(RUOTATE_IN_PIU, len(ruotate))):
        scelte[gruppi[identificatore]].append(identificatore)
    return scelte
