from __future__ import annotations

import hashlib
import math
from collections import defaultdict

import numpy as np

from strumenti.archivio_di_prova import misure

PERCENTILE_ESTREMO = 10

CLASSI_PROPORZIONE = ("molto_verticale", "verticale", "quadrata", "orizzontale",
                      "molto_larga", "panoramica")

LIMITE_DIFFICILI_MASSIMO = 0.40

ETICHETTE_PERSONA = ("Person", "Man", "Woman", "Boy", "Girl", "Human face", "Child", "Baby")


def classe_proporzione(larghezza: int, altezza: int) -> str:
    rapporto = larghezza / altezza
    if rapporto < 0.66:
        return "molto_verticale"
    if rapporto < 0.95:
        return "verticale"
    if rapporto <= 1.05:
        return "quadrata"
    if rapporto <= 1.78:
        return "orizzontale"
    if rapporto < 2.0:
        return "molto_larga"
    return "panoramica"


def misure_mostrate(larghezza: int, altezza: int, rotazione: int | None) -> tuple[int, int]:
    if rotazione in (90, 270):
        return altezza, larghezza
    return larghezza, altezza


def volti_e_persone(riquadri: list[dict]) -> int:
    return sum(1 for r in riquadri if r["etichetta"] in ETICHETTE_PERSONA)


def _soglia_alta(valori: list[int], percentile: float) -> int:
    return max(1, math.ceil(float(np.percentile(valori, percentile))))


def calcola_soglie(identificatori_taratura: list[str], note: dict[str, dict],
                   riquadri: dict[str, list[dict]], immagini: dict[str, dict],
                   conteggi_persone: list[int], conteggi_etichette: list[int]) -> dict:
    basso = PERCENTILE_ESTREMO
    alto = 100 - PERCENTILE_ESTREMO
    luminanze = [note[i]["luminanza"] for i in identificatori_taratura]
    nitidezze = [note[i]["nitidezza"] for i in identificatori_taratura]
    piccoli = [misure.riquadri_piccoli(riquadri.get(i, [])) for i in identificatori_taratura]
    coperti = [misure.riquadri_coperti_o_tagliati(riquadri.get(i, []))
               for i in identificatori_taratura]
    gruppi = [misure.riquadri_di_gruppo(riquadri.get(i, [])) for i in identificatori_taratura]
    titoli = [len(v["titolo"]) for v in immagini.values()]
    return {
        "campione_di_taratura": len(identificatori_taratura),
        "percentile_basso": basso,
        "percentile_alto": alto,
        "buio_luminanza_massima": round(float(np.percentile(luminanze, basso)), 3),
        "sfocato_nitidezza_massima": round(float(np.percentile(nitidezze, basso)), 3),
        "piccoli_riquadri_minimi": _soglia_alta(piccoli, alto),
        "coperti_o_tagliati_minimi": _soglia_alta(coperti, alto),
        "gruppi_minimi": _soglia_alta(gruppi, alto),
        "riquadro_piccolo_area_massima": misure.SOGLIA_PICCOLO,
        "folla_persone_minime": _soglia_alta(conteggi_persone, alto),
        "etichette_molte_minime": _soglia_alta(conteggi_etichette, alto),
        "titolo_lungo_caratteri": _soglia_alta(titoli, 95),
        "lato_di_misura": misure.LATO_DI_MISURA,
    }


def cause_di(misurato: dict, soglie: dict) -> list[str]:
    cause = []
    if misurato["luminanza"] <= soglie["buio_luminanza_massima"]:
        cause.append("buio")
    if misurato["nitidezza"] <= soglie["sfocato_nitidezza_massima"]:
        cause.append("sfocato")
    if misurato["riquadri_piccoli"] >= soglie["piccoli_riquadri_minimi"]:
        cause.append("piccoli")
    if misurato["riquadri_coperti_o_tagliati"] >= soglie["coperti_o_tagliati_minimi"]:
        cause.append("coperti_o_tagliati")
    if misurato["riquadri_di_gruppo"] >= soglie["gruppi_minimi"]:
        cause.append("gruppi")
    return cause


def segni_di(candidato: dict, soglie: dict) -> list[str]:
    segni = [f"gruppo:{candidato['gruppo']}", f"proporzione:{candidato['proporzione']}"]
    segni += [f"causa:{c}" for c in candidato["cause"]]
    if candidato["cause"]:
        segni.append("difficile")
    if candidato["sagome"]:
        segni.append("con_sagome")
    quante = candidato["quante_etichette"]
    if quante <= 2:
        segni.append("etichette:poche")
    if quante >= soglie["etichette_molte_minime"]:
        segni.append("etichette:molte")
    if len(candidato["titolo"]) >= soglie["titolo_lungo_caratteri"]:
        segni.append("titolo:lungo")
    if not candidato["titolo"].isascii():
        segni.append("titolo:accentato")
    if candidato["rotazione"] in (90, 180, 270):
        segni.append("ruotata")
    if candidato["persone"] >= soglie["folla_persone_minime"]:
        segni.append("folla")
    return segni


def _rumore(seme: int, identificatore: str) -> float:
    digest = hashlib.sha256(f"{seme}:{identificatore}".encode()).digest()
    return int.from_bytes(digest[:4], "big") / 2 ** 32


def scegli(candidati: list[dict], quote: dict[str, int], obiettivi: dict[str, int],
           seme: int, ammesso=None) -> list[dict]:
    totale = sum(quote.values())
    contati: dict[str, int] = defaultdict(int)
    per_gruppo = {g: 0 for g in quote}
    scelti: list[dict] = []
    liberi = sorted(candidati, key=lambda c: c["id"])
    rumori = {c["id"]: _rumore(seme, c["id"]) for c in liberi}

    while len(scelti) < totale and liberi:
        migliore, miglior_punteggio = None, -1.0
        for candidato in liberi:
            gruppo = candidato["gruppo"]
            if per_gruppo[gruppo] >= quote[gruppo]:
                continue
            if ammesso is not None and not ammesso(candidato, contati, totale):
                continue
            punteggio = 0.0
            for segno in candidato["segni"]:
                obiettivo = obiettivi.get(segno)
                if obiettivo and contati[segno] < obiettivo:
                    punteggio += (obiettivo - contati[segno]) / obiettivo
            punteggio += rumori[candidato["id"]] * 1e-3
            if punteggio > miglior_punteggio:
                migliore, miglior_punteggio = candidato, punteggio
        if migliore is None:
            break
        liberi.remove(migliore)
        scelti.append(migliore)
        per_gruppo[migliore["gruppo"]] += 1
        for segno in migliore["segni"]:
            contati[segno] += 1
        contati["_byte"] += migliore.get("byte", 0)
        contati["_scelti"] += 1
    return scelti


def tetto_dei_difficili(candidato: dict, contati: dict, totale: int) -> bool:
    if not candidato["cause"]:
        return True
    return contati["difficile"] < int(totale * LIMITE_DIFFICILI_MASSIMO)
