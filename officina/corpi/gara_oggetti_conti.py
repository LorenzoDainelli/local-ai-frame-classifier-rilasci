from __future__ import annotations

import random

CONDIZIONI = ("originale", "buio", "mosso", "sfocato", "rumore", "compresso", "piccolo",
              "coperto", "di_lato", "molto_difficile")
FACILI = ("originale",)
MOLTO_DIFFICILI = ("molto_difficile",)
GRUPPI = ("facili", "difficili", "molto difficili")
FONTI = ("pubbliche", "galleria", "decise", "video")
SENZA_PREGIUDIZIO = ("pubbliche", "galleria", "video")
VARIANTI = {"p": "solo la prima parola", "t": "tutte le parole dell'oggetto"}
SOGLIE = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7)
ATTUALE = 0.5
FALSI_AL_MASSIMO = 5.0
ESEMPI = (50, 100, 300, 1000)
RIPETIZIONI = 3
VICINO_AL_MEGLIO = 2.0


def lettera(posto: int) -> str:
    fuori = ""
    numero = posto + 1
    while numero:
        numero, resto = divmod(numero - 1, 26)
        fuori = chr(65 + resto) + fuori
    return fuori


def gruppi_di(condizione: str) -> list[str]:
    fuori = ["tutti", condizione, "facili" if condizione in FACILI else "difficili"]
    if condizione in MOLTO_DIFFICILI:
        fuori.append("molto difficili")
    return fuori


def _pct(parte: int, tutto: int) -> float | None:
    return round(100.0 * parte / tutto, 1) if tutto else None


def conta(righe: list[dict], variante: str, soglia: float) -> dict:
    conti: dict[str, list[int]] = {}
    for riga in righe:
        if riga.get("x"):
            continue
        visto = float(riga.get(variante) or 0.0) >= soglia
        for gruppo in gruppi_di(riga["c"]):
            voce = conti.setdefault(gruppo, [0, 0, 0, 0])
            if riga["e"]:
                voce[0] += visto
                voce[1] += 1
            else:
                voce[2] += visto
                voce[3] += 1
    return {g: {"con": v[1], "trovati": v[0], "trovati_pct": _pct(v[0], v[1]),
                "senza": v[3], "falsi": v[2], "falsi_pct": _pct(v[2], v[3])}
            for g, v in conti.items()}


def posto_giusto(righe: list[dict], soglia: float) -> dict:
    conti: dict[str, list[int]] = {}
    for riga in righe:
        if riga.get("x") or not riga["e"] or riga.get("l") is None:
            continue
        for gruppo in gruppi_di(riga["c"]):
            voce = conti.setdefault(gruppo, [0, 0])
            voce[0] += float(riga["l"]) >= soglia
            voce[1] += 1
    return {g: {"quante": v[1], "giuste_pct": _pct(v[0], v[1])} for g, v in conti.items()}


def consigliata(righe: list[dict], variante: str) -> float | None:
    scelta = None
    for soglia in SOGLIE:
        difficili = conta(righe, variante, soglia).get("difficili")
        if not difficili or difficili["falsi_pct"] is None or difficili["trovati_pct"] is None:
            continue
        if difficili["falsi_pct"] > FALSI_AL_MASSIMO:
            continue
        if scelta is None or difficili["trovati_pct"] >= scelta[1]:
            scelta = (soglia, difficili["trovati_pct"])
    return None if scelta is None else scelta[0]


def _senza_pregiudizio(righe: list[dict]) -> list[dict]:
    giuste = [r for r in righe if r["f"] in SENZA_PREGIUDIZIO]
    return giuste or righe


def riassunto(righe: list[dict], oggetti: list[int]) -> dict:
    fuori: dict = {"righe": len(righe), "saltate": {}, "varianti": {}}
    for riga in righe:
        if riga.get("x"):
            fuori["saltate"][riga["x"]] = fuori["saltate"].get(riga["x"], 0) + 1
    per_oggetto = {o: [r for r in righe if r["o"] == o] for o in oggetti}
    for variante in VARIANTI:
        scelta = consigliata(_senza_pregiudizio(righe), variante)
        soglie = sorted({ATTUALE, *([scelta] if scelta is not None else [])})
        voce: dict = {"consigliata": scelta, "fonti": {}, "oggetti": {}}
        for fonte in FONTI:
            proprie = [r for r in righe if r["f"] == fonte]
            if not proprie:
                continue
            voce["fonti"][fonte] = {
                "soglie": {str(s): conta(proprie, variante, s) for s in SOGLIE},
                "consigliata": consigliata(proprie, variante)}
        for oggetto, proprie in per_oggetto.items():
            if not proprie:
                continue
            sua = consigliata(_senza_pregiudizio(proprie), variante)
            voce["oggetti"][str(oggetto)] = {
                "consigliata": sua,
                "fonti": {f: {str(s): conta([r for r in proprie if r["f"] == f], variante, s)
                              for s in sorted({*soglie, *([sua] if sua else [])})}
                          for f in FONTI if any(r["f"] == f for r in proprie)}}
        fuori["varianti"][variante] = voce
    pubbliche = [r for r in righe if r["f"] == "pubbliche"]
    fuori["posto_giusto"] = {str(s): posto_giusto(pubbliche, s) for s in SOGLIE}
    return fuori


def basta_da(punti: dict) -> int | None:
    valori = {int(n): v["giusti_pct"] for n, v in punti.items()
              if v.get("giusti_pct") is not None}
    if not valori:
        return None
    meglio = max(valori.values())
    return min(n for n, v in valori.items() if v >= meglio - VICINO_AL_MEGLIO)


def curva(addestra: list, prova: list[tuple[int, dict]], tara, proponi,
          misure=ESEMPI, ripetizioni: int = RIPETIZIONI) -> dict:
    quante = sorted({*[n for n in misure if n <= len(addestra)], len(addestra)})
    punti: dict = {}
    for numero in quante:
        if numero <= 0:
            continue
        giri = 1 if numero == len(addestra) else ripetizioni
        conti: dict[str, list[int]] = {}
        non_basta = 0
        for giro in range(giri):
            scelti = (list(addestra) if numero == len(addestra)
                      else random.Random(f"{numero}|{giro}").sample(list(addestra), numero))
            taratura = tara(scelti)
            if isinstance(taratura, str):
                non_basta += 1
                continue
            for figlio_vero, per_condizione in prova:
                for condizione, vettore in per_condizione.items():
                    figlio, _sicurezza = proponi(taratura, vettore)
                    voce = conti.setdefault(condizione, [0, 0, 0])
                    voce[0] += figlio is not None and figlio == figlio_vero
                    voce[1] += figlio is not None
                    voce[2] += 1
        per_condizione = {c: {"giusti_pct": _pct(v[0], v[2]), "proposti_pct": _pct(v[1], v[2]),
                              "precisione_pct": _pct(v[0], v[1]), "quante": v[2]}
                          for c, v in conti.items()}
        difficili = [v for c, v in conti.items() if c not in FACILI]
        somma = [sum(v[i] for v in difficili) for i in range(3)]
        originale = per_condizione.get("originale", {})
        punti[str(numero)] = {
            "giri": giri, "non_basta": non_basta,
            "giusti_pct": originale.get("giusti_pct"),
            "precisione_pct": originale.get("precisione_pct"),
            "proposti_pct": originale.get("proposti_pct"),
            "difficili_giusti_pct": _pct(somma[0], somma[2]),
            "difficili_precisione_pct": _pct(somma[0], somma[1]),
            "condizioni": per_condizione}
    return {"punti": punti, "basta_da": basta_da(punti)}


def _n(valore, segno: str = "%") -> str:
    return "-" if valore is None else f"{valore}{segno}"


def _cella(voce: dict | None) -> str:
    if not voce:
        return "-"
    return (f"{_n(voce.get('trovati_pct'))} di {voce.get('con', 0)} · falsi "
            f"{_n(voce.get('falsi_pct'))} di {voce.get('senza', 0)}")


def dettagli(numeri: dict, tutto: dict | None, figli: dict) -> str:
    righe = ["# Gara degli oggetti", ""]
    for chiave, valore in numeri.items():
        righe.append(f"{chiave}: {valore}")
    if tutto:
        righe += ["", f"risposte: {tutto['righe']} · saltate: "
                  + (", ".join(f"{k} {v}" for k, v in sorted(tutto["saltate"].items())) or "0")]
        for variante, nome in VARIANTI.items():
            voce = tutto["varianti"].get(variante)
            if not voce:
                continue
            righe += ["", f"## {variante} ({nome}) · soglia consigliata {_n(voce['consigliata'], '')}"]
            for fonte, dati in voce["fonti"].items():
                righe.append(f"- {fonte} (consigliata {_n(dati['consigliata'], '')}):")
                for soglia in SOGLIE:
                    presenza = dati["soglie"][str(soglia)]
                    righe.append(f"  {soglia}: " + " | ".join(
                        f"{g} {_cella(presenza.get(g))}" for g in GRUPPI))
            for oggetto, dati in voce["oggetti"].items():
                pezzi = []
                for fonte, per_soglia in dati["fonti"].items():
                    for soglia, presenza in per_soglia.items():
                        pezzi.append(f"{fonte}@{soglia} facili {_cella(presenza.get('facili'))}"
                                     f" / difficili {_cella(presenza.get('difficili'))}")
                righe.append(f"- {oggetto} (consigliata {_n(dati['consigliata'], '')}): "
                             + " ; ".join(pezzi))
        righe += ["", "posto giusto (pubbliche, sovrapposizione almeno 0.5):"]
        for soglia, gruppi in tutto["posto_giusto"].items():
            righe.append(f"  {soglia}: " + " | ".join(
                f"{g} {_n((gruppi.get(g) or {}).get('giuste_pct'))} di "
                f"{(gruppi.get(g) or {}).get('quante', 0)}" for g in GRUPPI))
    if figli:
        righe += ["", "## figli dagli esempi"]
        for oggetto, voce in figli.items():
            if voce.get("motivo"):
                righe.append(f"- {oggetto}: {voce['motivo']} (esempi {voce.get('esempi', 0)}, "
                             f"figli {voce.get('figli', 0)})")
                continue
            righe.append(f"- {oggetto}: esempi {voce['esempi']} · figli {voce['figli']} · "
                         f"in prova {voce['prova']} · basta da {_n(voce['basta_da'], '')}")
            for numero, punto in voce["punti"].items():
                righe.append(f"  {numero}: giusti {_n(punto['giusti_pct'])} · precisione "
                             f"{_n(punto['precisione_pct'])} · difficili "
                             f"{_n(punto['difficili_giusti_pct'])} · giri {punto['giri']}"
                             f" · non basta {punto['non_basta']}")
    return "\n".join(righe)
