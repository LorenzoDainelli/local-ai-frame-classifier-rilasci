from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from strumenti.archivio_di_prova import dati_oi, finzioni, misure, selezione

OBIETTIVI = {
    "con_sagome": 300,
    "difficile": 210,
    "causa:buio": 40,
    "causa:sfocato": 40,
    "causa:piccoli": 40,
    "causa:coperti_o_tagliati": 40,
    "causa:gruppi": 40,
    "proporzione:molto_verticale": 30,
    "proporzione:verticale": 120,
    "proporzione:quadrata": 60,
    "proporzione:orizzontale": 180,
    "proporzione:molto_larga": 30,
    "proporzione:panoramica": 20,
    "etichette:poche": 30,
    "etichette:molte": 60,
    "titolo:lungo": 30,
    "titolo:accentato": 40,
    "ruotata": 8,
    "folla": 40,
}


def costruisci_candidati(riserva: dict[str, list[str]], immagini: dict, etichette: dict,
                         riquadri: dict, sagome: dict, note: dict, soglie: dict) -> list[dict]:
    candidati = []
    for gruppo, identificatori in riserva.items():
        for identificatore in sorted(set(identificatori)):
            if identificatore not in note:
                continue
            pixel = note[identificatore]
            fonte = immagini[identificatore]
            suoi_riquadri = riquadri.get(identificatore, [])
            mostrate = selezione.misure_mostrate(pixel["larghezza"], pixel["altezza"],
                                                 fonte["rotazione"])
            misurato = {
                "luminanza": pixel["luminanza"],
                "nitidezza": pixel["nitidezza"],
                "riquadri_piccoli": misure.riquadri_piccoli(suoi_riquadri),
                "riquadri_coperti_o_tagliati": misure.riquadri_coperti_o_tagliati(suoi_riquadri),
                "riquadri_di_gruppo": misure.riquadri_di_gruppo(suoi_riquadri),
            }
            candidato = {
                "id": identificatore,
                "gruppo": gruppo,
                "proporzione": selezione.classe_proporzione(*mostrate),
                "misure_mostrate": list(mostrate),
                "cause": selezione.cause_di(misurato, soglie),
                "misurato": misurato,
                "sagome": identificatore in sagome,
                "quante_etichette": len(etichette[identificatore]),
                "titolo": fonte["titolo"],
                "rotazione": fonte["rotazione"],
                "persone": selezione.volti_e_persone(suoi_riquadri),
            }
            candidato["segni"] = selezione.segni_di(candidato, soglie)
            candidati.append(candidato)
    return candidati


def prepara(elenchi: Path, cartella: Path, seme: int) -> dict:
    nomi = dati_oi.carica_nomi(elenchi)
    immagini = dati_oi.carica_immagini(elenchi)
    etichette = dati_oi.carica_etichette(elenchi, nomi)
    riquadri = dati_oi.carica_riquadri(elenchi, nomi)
    sagome = dati_oi.carica_sagome(elenchi, nomi)
    note = json.loads((cartella / "misure.json").read_text())
    piano = json.loads((cartella / "piano_misure.json").read_text())

    conteggi_persone = [n for n in (selezione.volti_e_persone(v) for v in riquadri.values()) if n]
    conteggi_etichette = [len(v) for v in etichette.values()]
    soglie = selezione.calcola_soglie(piano["taratura"], note, riquadri, immagini,
                                      conteggi_persone, conteggi_etichette)
    candidati = costruisci_candidati(piano["riserva"], immagini, etichette, riquadri,
                                     sagome, note, soglie)
    scelti = selezione.scegli(candidati, dati_oi.QUOTE, OBIETTIVI, seme,
                              selezione.tetto_dei_difficili)
    return {"nomi": nomi, "immagini": immagini, "etichette": etichette,
            "riquadri": riquadri, "sagome": sagome, "note": note, "piano": piano,
            "soglie": soglie, "candidati": candidati, "scelti": scelti}


def riassunto(candidati: list[dict], scelti: list[dict]) -> dict:
    segni = Counter(s for c in scelti for s in c["segni"])
    disponibili = Counter(s for c in candidati for s in c["segni"])
    return {
        "scelti": len(scelti),
        "per_segno": {k: [segni.get(k, 0), disponibili.get(k, 0), OBIETTIVI.get(k)]
                      for k in sorted(set(segni) | set(disponibili))},
    }


def lato_e_finzioni(seme: int, identificatore: str, buio: bool, eventi: list[dict]) -> dict:
    return {**finzioni.data_e_luogo(seme, identificatore, buio, eventi),
            "lato_lungo_finale": finzioni.lato_lungo_finale(seme, identificatore)}
