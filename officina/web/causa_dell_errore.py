from __future__ import annotations

import statistics
from itertools import pairwise

from officina.ritocco import segui

DOPPIE = "doppie"
QUADRUPLE = "quadruple"
ANDATA = "andata"
RITORNO = "ritorno"
SCELTE = "scelte"
ACCORDO = "accordo"
PASSAGGI = (DOPPIE, ANDATA, RITORNO, SCELTE, QUADRUPLE)
CHI_AGGIUNGE = (DOPPIE, SCELTE, QUADRUPLE)
ERRORE_BASSO = 0.05
VICINANZA = segui.DISTANZA_GUIDE
SPAZIO_FRA_SCELTE = 25
SALTO = 0.15
ACCANTO = 2
FASCE = (5, 15, 50, 100)
QUANTI_PEGGIORI = 10
PARTE_SOSPETTA = 0.1


def quanto_sbaglia(uno: dict) -> float:
    if not uno["c_e"]:
        return 1.0 if uno["inventato"] else 0.0
    return min(1.0, uno["troppo"] + uno["manca"])


def media(esiti: dict[int, dict], quali) -> dict | None:
    scelti = [esiti[f] for f in quali if f in esiti and esiti[f]["c_e"]]
    if not scelti:
        return None
    return {"con": len(scelti), "persi": sum(1 for e in scelti if not e["trovato"]),
            **{k: round(sum(e[k] for e in scelti) / len(scelti), 4)
               for k in ("iou", "troppo", "manca")}}


def serve(conto: dict | None) -> bool:
    return bool(conto) and (conto["persi"] > 0
                            or conto["troppo"] + conto["manca"] >= ERRORE_BASSO)


def _lontana_da(f: int, altre, quanto: int) -> bool:
    return all(abs(f - altra) >= quanto for altra in altre)


def a_meta(tenute, candidati) -> list[int]:
    ferme = sorted(int(f) for f in tenute)
    libere = sorted(int(f) for f in candidati if _lontana_da(int(f), ferme, VICINANZA))
    if not ferme or not libere:
        return []
    confini = [*([libere[0]] if libere[0] < ferme[0] else []), *ferme,
               *([libere[-1]] if libere[-1] > ferme[-1] else [])]
    fuori = []
    for prima, dopo in pairwise(confini):
        dentro = [f for f in libere if prima <= f <= dopo]
        if dentro:
            fuori.append(min(dentro, key=lambda f, m=(prima + dopo) / 2: (abs(f - m), f)))
    return fuori


def andata_e_ritorno(tenute: dict[int, bytes], nascoste: list[int]) -> tuple[list, list]:
    ferme = sorted(f for f, dati in tenute.items() if dati)
    andata, ritorno = [], []
    for prima, dopo in pairwise(ferme):
        dentro = [f for f in nascoste if prima < f < dopo]
        if dentro:
            andata.append(segui.Tratto(prima, prima + 1, max(dentro), ()))
            ritorno.append(segui.Tratto(dopo, min(dentro), dopo - 1, ()))
    return andata, ritorno


def dove_non_sono_d_accordo(accordo: dict[int, float], tenute, quante: int) -> list[int]:
    scelte: list[int] = []
    for f in sorted(accordo, key=lambda f: (accordo[f], f)):
        if len(scelte) == quante:
            break
        if _lontana_da(f, tenute, VICINANZA) and _lontana_da(f, scelte, SPAZIO_FRA_SCELTE):
            scelte.append(f)
    return sorted(scelte)


def segnale(esiti: dict[int, dict], accordo: dict[int, float]) -> dict | None:
    visti = [f for f in accordo if f in esiti]
    tutto = sum(quanto_sbaglia(esiti[f]) for f in visti)
    if not visti or not tutto:
        return None
    quanti = max(1, round(len(visti) * PARTE_SOSPETTA))
    sospetti = sorted(visti, key=lambda f: (accordo[f], f))[:quanti]
    migliori = sorted((quanto_sbaglia(esiti[f]) for f in visti), reverse=True)[:quanti]
    return {"fotogrammi": len(visti), "guardati": quanti,
            "accordo": round(statistics.fmean(accordo[f] for f in visti), 4),
            "errore_preso": round(sum(quanto_sbaglia(esiti[f]) for f in sospetti) / tutto, 4),
            "al_massimo": round(sum(migliori) / tutto, 4)}


def _aree(risposte: dict[int, bytes]) -> dict[int, tuple[float, float]]:
    from officina.ritocco import maschere

    fuori = {}
    for f, dati in risposte.items():
        aperta = maschere.apri(dati) if dati else None
        if aperta is None or not aperta.maschera.any():
            continue
        righe = aperta.maschera.any(axis=1).nonzero()[0]
        fuori[f] = (float(aperta.maschera.sum()) / (aperta.larghezza * aperta.altezza),
                    float(righe[-1] - righe[0] + 1) / aperta.altezza)
    return fuori


def salti(risposte: dict[int, bytes]) -> dict | None:
    aree = _aree(risposte)
    ordine = sorted(aree)
    coppie = []
    for prima, dopo in pairwise(ordine):
        if dopo - prima <= ACCANTO:
            cambi = [abs(a - b) / min(a, b)
                     for a, b in zip(aree[prima], aree[dopo], strict=True)]
            coppie.append((dopo, *cambi))
    if not coppie:
        return None
    grandi = sorted((c for c in coppie if c[1] > SALTO), key=lambda c: (-c[1], c[0]))
    ordinati = sorted(c[1] for c in coppie)
    return {"coppie": len(coppie), "cambio_medio": round(statistics.fmean(ordinati), 4),
            "cambio_di_mezzo": round(statistics.median(ordinati), 4),
            "salti": len(grandi),
            "dove": [[f, round(area, 4), round(alta, 4)]
                     for f, area, alta in grandi[:QUANTI_PEGGIORI]]}


def _piu_vicina(f: int, tenute: dict[int, bytes]) -> int | None:
    return min((t for t, dati in tenute.items() if dati),
               key=lambda t: (abs(t - f), t), default=None)


def per_distanza(esiti: dict[int, dict], tenute: dict[int, bytes]) -> list[list]:
    lontano = {f: abs(f - vicina) for f in esiti
               if (vicina := _piu_vicina(f, tenute)) is not None}
    fuori, sotto = [], 0
    for fino in (*FASCE, None):
        dentro = [f for f, d in lontano.items() if d > sotto and (fino is None or d <= fino)]
        conto = media(esiti, dentro)
        if conto:
            fuori.append([sotto + 1, fino, conto])
        sotto = fino or sotto
    return fuori


def per_sagoma(esiti: dict[int, dict], tenute: dict[int, bytes]) -> list[list]:
    di_chi: dict[int, list[int]] = {}
    for f in esiti:
        vicina = _piu_vicina(f, tenute)
        if vicina is not None:
            di_chi.setdefault(vicina, []).append(f)
    return [[t, conto] for t in sorted(di_chi) if (conto := media(esiti, di_chi[t]))]


def peggiori(esiti: dict[int, dict], tenute: dict[int, bytes]) -> list[list]:
    con = [f for f, e in esiti.items() if e["c_e"]]
    scelti: list[int] = []
    for f in sorted(con, key=lambda f: (-quanto_sbaglia(esiti[f]), esiti[f]["iou"], f)):
        if len(scelti) == QUANTI_PEGGIORI:
            break
        if _lontana_da(f, scelti, VICINANZA):
            scelti.append(f)
    return [[f, esiti[f]["troppo"], esiti[f]["manca"], _piu_vicina(f, tenute)] for f in scelti]


def senza_scheda(risposte: dict[int, bytes], tenute: dict[int, bytes],
                 esiti: dict[int, dict]) -> dict:
    return {"salti": salti(risposte), "distanze": per_distanza(esiti, tenute),
            "sagome": per_sagoma(esiti, tenute), "peggiori": peggiori(esiti, tenute)}


def _numeri(conto: dict) -> str:
    return " · ".join(f"{k} {conto.get(k)}" for k in ("con", "iou", "troppo", "manca", "persi"))


def dettagli(causa: dict) -> list[str]:
    if not causa:
        return []
    righe = [f"  da dove viene l'errore (sul modo {causa.get('modo')}, solo misura):"]
    if causa.get("non_serve"):
        return [*righe, "    errore basso: non serve cercare"]
    salti_ = causa.get("salti")
    if salti_:
        righe.append(f"    tue sagome vicine: coppie {salti_['coppie']} · cambio medio "
                     f"{salti_['cambio_medio']} · di mezzo {salti_['cambio_di_mezzo']} · "
                     f"salti oltre {SALTO:g}: {salti_['salti']}")
        righe.extend(f"      fotogramma {f} · area {area} · altezza {alta}"
                     for f, area, alta in salti_["dove"])
    for da, a, conto in causa.get("distanze") or []:
        righe.append(f"    distanza {da}-{a or 'oltre'}: {_numeri(conto)}")
    for tenuta, conto in causa.get("sagome") or []:
        righe.append(f"    vicino alla sagoma {tenuta}: {_numeri(conto)}")
    for f, troppo, manca, vicina in causa.get("peggiori") or []:
        righe.append(f"    peggiore {f}: troppo {troppo} · manca {manca} · sagoma {vicina}")
    if causa.get("segnale"):
        righe.append("    andata contro ritorno: " + " · ".join(
            f"{k} {v}" for k, v in causa["segnale"].items()))
    for nome, dati in (causa.get("prove") or {}).items():
        righe.append(f"    {nome}: sagome {dati['tenute']} · in più "
                     f"{', '.join(str(f) for f in dati['in_piu']) or 'nessuna'}")
    for nome, conto in (causa.get("confronto") or {}).items():
        righe.append(f"    stessi fotogrammi, {nome}: {_numeri(conto)}")
    return righe
