from __future__ import annotations

import statistics
from bisect import bisect_left
from itertools import pairwise

from officina.ritocco import segui

DOPPIE = "doppie"
QUADRUPLE = "quadruple"
ANDATA = "andata"
RITORNO = "ritorno"
SCELTE = "scelte"
ACCORDO = "accordo"
GIUDICE = "giudice"
DA_SAM = "da_sam"
PASSAGGI = (DOPPIE, GIUDICE, ANDATA, RITORNO, SCELTE, QUADRUPLE)
TUTTI = (*PASSAGGI, DA_SAM)
CHI_AGGIUNGE = (DOPPIE, SCELTE, QUADRUPLE)
ERRORE_BASSO = 0.05
VICINANZA = segui.DISTANZA_GUIDE
SPAZIO_FRA_SCELTE = 25
SALTO = 0.15
ACCANTO = 2
FASCE = (5, 15, 50, 100)
QUANTI_PEGGIORI = 10
PARTE_SOSPETTA = 0.1
TUE, SAM = "tue", "sam"
CONFRONTA_ENTRO = 50
STRETTA = 0.85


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


def salti(risposte: dict[int, bytes], aree: dict | None = None) -> dict | None:
    aree = _aree(risposte) if aree is None else aree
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


def piu_vicina(f: int, tenute: dict[int, bytes]) -> int | None:
    return min((t for t, dati in tenute.items() if dati),
               key=lambda t: (abs(t - f), t), default=None)


def per_distanza(esiti: dict[int, dict], tenute: dict[int, bytes]) -> list[list]:
    lontano = {f: abs(f - vicina) for f in esiti
               if (vicina := piu_vicina(f, tenute)) is not None}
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
        vicina = piu_vicina(f, tenute)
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
    return [[f, esiti[f]["troppo"], esiti[f]["manca"], piu_vicina(f, tenute)] for f in scelti]


def _area_attesa(f: int, di_sam: list[int], aree: dict) -> float | None:
    posto = bisect_left(di_sam, f)
    vicine = [g for g in di_sam[max(0, posto - 1):posto + 1] if abs(g - f) <= CONFRONTA_ENTRO]
    if not vicine:
        return None
    if len(vicine) == 1:
        return aree[vicine[0]][0]
    prima, dopo = vicine
    parte = (f - prima) / (dopo - prima)
    return aree[prima][0] * (1 - parte) + aree[dopo][0] * parte


def _rapporti(tue: set[int], aree: dict) -> dict[int, float]:
    di_sam = sorted(f for f in aree if f not in tue)
    return {f: aree[f][0] / attesa for f in sorted(tue & set(aree))
            if (attesa := _area_attesa(f, di_sam, aree))}


def le_strette(tue: set[int], risposte: dict[int, bytes]) -> set[int]:
    return {f for f, quanto in _rapporti(tue, _aree(risposte)).items() if quanto < STRETTA}


def partenze_di_sam(tue: set[int], risposte: dict[int, bytes],
                    tenute: dict[int, bytes]) -> dict[int, int]:
    libere = [f for f, dati in risposte.items() if dati and f not in tue and f not in tenute]
    fuori: dict[int, int] = {}
    for f in sorted(f for f, dati in tenute.items() if dati and f in tue):
        vicine = [g for g in libere
                  if abs(g - f) <= CONFRONTA_ENTRO and g not in fuori.values()]
        if vicine:
            fuori[f] = min(vicine, key=lambda g, f=f: (abs(g - f), g))
    return fuori


def tue_contro_sam(tue: set[int], aree: dict) -> dict | None:
    rapporti = _rapporti(tue, aree)
    if not rapporti:
        return None
    gruppi: list[list[int]] = []
    for f in (f for f, quanto in rapporti.items() if quanto < STRETTA):
        if gruppi and f - gruppi[-1][-1] <= ACCANTO:
            gruppi[-1].append(f)
        else:
            gruppi.append([f])
    strette = [[g[0], g[-1], len(g), round(statistics.median(rapporti[f] for f in g), 4)]
               for g in gruppi]
    accanto = [aree[a][0] / aree[b][0] if a in tue else aree[b][0] / aree[a][0]
               for a, b in pairwise(sorted(aree))
               if b - a <= ACCANTO and (a in tue) != (b in tue)]
    return {"confrontate": len(rapporti),
            "rapporto_di_mezzo": round(statistics.median(rapporti.values()), 4),
            "accanto": len(accanto),
            "rapporto_accanto": round(statistics.median(accanto), 4) if accanto else None,
            "quante_strette": sum(g[2] for g in strette),
            "strette": sorted(strette, key=lambda g: (-g[2] * (1 - g[3]), g[0]))
            [:QUANTI_PEGGIORI]}


def di_chi_sono(tue: set[int], risposte: dict[int, bytes], tenute: dict[int, bytes],
                esiti_dei_modi: dict[str, dict[int, dict]], aree: dict) -> dict:
    con = [f for f, dati in risposte.items() if dati]
    gruppi = {TUE: [f for f in con if f in tue], SAM: [f for f in con if f not in tue]}
    return {"sagome": {chi: len(quali) for chi, quali in gruppi.items()},
            "tenute": {str(f): TUE if f in tue else SAM for f, dati in tenute.items() if dati},
            "modi": {modo: conti for modo, esiti in esiti_dei_modi.items()
                     if (conti := {chi: conto for chi, quali in gruppi.items()
                                   if (conto := media(esiti, quali))})},
            "contro": tue_contro_sam(tue, aree)}


def senza_scheda(risposte: dict[int, bytes], tenute: dict[int, bytes],
                 esiti: dict[int, dict], tue: set[int] | None = None,
                 dei_modi: dict[str, dict[int, dict]] | None = None) -> dict:
    aree = _aree(risposte)
    return {"di_chi": di_chi_sono(tue or set(), risposte, tenute, dei_modi or {}, aree),
            "salti": salti(risposte, aree), "distanze": per_distanza(esiti, tenute),
            "sagome": per_sagoma(esiti, tenute), "peggiori": peggiori(esiti, tenute)}


def _numeri(conto: dict) -> str:
    return " · ".join(f"{k} {conto.get(k)}" for k in ("con", "iou", "troppo", "manca", "persi"))


def _righe_di_chi(di_chi: dict | None) -> list[str]:
    if not di_chi:
        return []
    righe = ["    chi ha fatto le sagome: " + " · ".join(
        f"{chi} {quante}" for chi, quante in di_chi["sagome"].items())]
    righe.append("    sagome tenute: " + " · ".join(
        f"{f} {chi}" for f, chi in di_chi["tenute"].items()))
    righe.extend(f"    {modo}, sulle {chi}: {_numeri(conto)}"
                 for modo, conti in di_chi["modi"].items() for chi, conto in conti.items())
    contro = di_chi.get("contro")
    if contro:
        righe.append("    grandezza delle tue contro quelle di sam: " + " · ".join(
            f"{k} {contro[k]}" for k in ("confrontate", "rapporto_di_mezzo", "accanto",
                                         "rapporto_accanto", "quante_strette")))
        righe.extend(f"      strette da {da} a {a} · quante {quante} · rapporto {quanto}"
                     for da, a, quante, quanto in contro["strette"])
    return righe


def _coppie(dati: dict) -> str:
    return " · ".join(f"{k} {v}" for k, v in dati.items())


def _righe_del_giudice(giudice: dict | None) -> list[str]:
    if not giudice:
        return []
    righe = ["    giudice sull'immagine, prova su sagome note: " + _coppie(giudice["specchio"])
             + f" · affidabile {'sì' if giudice['affidabile'] else 'no'}"]
    righe.extend(f"      chi ha ragione, {dove}: {_coppie(conto)}"
                 for dove, conto in giudice["conti"].items())
    righe.extend(f"      {quale} da {da} a {a} · pagina Sagome da {da + 1} a {a + 1} · "
                 f"quante {quante} · pezzo {quanto}"
                 for quale, tratti_ in giudice["tratti"].items()
                 for da, a, quante, quanto in tratti_)
    righe.extend(f"      pezzo in più vicino alla sagoma {tenuta}: {_coppie(dove)}"
                 for tenuta, dove in giudice["dove"])
    return righe


def dettagli(causa: dict) -> list[str]:
    if not causa:
        return []
    righe = [f"  da dove viene l'errore (sul modo {causa.get('modo')}, solo misura):"]
    if causa.get("non_serve"):
        return [*righe, "    errore basso: non serve cercare"]
    righe.extend(_righe_di_chi(causa.get("di_chi")))
    righe.extend(f"    {modo}, {quali}: {_numeri(conto)}"
                 for quali, modi in (causa.get("senza") or {}).items()
                 for modo, conto in modi.items())
    righe.extend(_righe_del_giudice(causa.get("giudice")))
    da_sam = causa.get("da_sam")
    if da_sam:
        righe.append("    partendo da sagome di sam: " + " · ".join(
            f"{prima} diventa {dopo}" for prima, dopo in da_sam["cambi"]))
        righe.extend(f"      {nome}: {_numeri(conto)}" for nome, conto in da_sam["conti"].items())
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
