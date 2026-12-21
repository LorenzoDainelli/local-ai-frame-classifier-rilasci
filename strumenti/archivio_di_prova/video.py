from __future__ import annotations

import random

from strumenti.archivio_di_prova import commons, selezione

QUOTE = {"persone": 16, "animali": 14, "notte": 8, "movimento": 12, "altro": 10}
DURATA_MINIMA_S = 5.0
DURATA_MASSIMA_S = 180.0
BYTE_MASSIMI_UNO = 300_000_000
BYTE_MASSIMI_TOTALE = 6_000_000_000
BYTE_MINIMI_PER_VIDEO = 2_000_000
FPS_NOMINALI = (24, 25, 30, 50, 60)
MIME_AMMESSI = ("video/webm", "video/ogg")
QUANTI_LIVE = 40
DURATA_LIVE_S = 3.0

OBIETTIVI = {
    "durata:fino_a_10s": 8,
    "durata:fino_a_30s": 14,
    "durata:fino_a_90s": 16,
    "durata:fino_a_180s": 12,
    "risoluzione:480p": 10,
    "risoluzione:720p": 15,
    "risoluzione:1080p": 18,
    "risoluzione:1440p": 3,
    "risoluzione:4K": 8,
    "fps:24": 6,
    "fps:25": 8,
    "fps:30": 10,
    "fps:50": 4,
    "fps:60": 5,
    "orientamento:verticale": 8,
    "orientamento:quadrato": 2,
    "licenza:CC0": 4,
    "licenza:pubblico dominio": 4,
    "licenza:CC BY": 10,
    "licenza:CC BY-SA": 10,
    "titolo:lungo": 6,
    "titolo:accentato": 6,
    "persone": 16,
    "animali": 14,
}

TITOLO_LUNGO_CARATTERI = 45


def classe_durata(secondi: float) -> str:
    for limite in (10, 30, 90, 180):
        if secondi <= limite:
            return f"fino_a_{limite}s"
    return "oltre_180s"


def classe_risoluzione(larghezza: int, altezza: int) -> str:
    corto = min(larghezza, altezza)
    if corto <= 540:
        return "480p"
    if corto <= 800:
        return "720p"
    if corto <= 1200:
        return "1080p"
    if corto <= 1700:
        return "1440p"
    return "4K"


def fps_nominale(fps: float | None) -> int | None:
    if not fps:
        return None
    vicino = min(FPS_NOMINALI, key=lambda n: abs(n - fps))
    return vicino if abs(vicino - fps) <= 0.6 else None


def classe_orientamento(larghezza: int, altezza: int) -> str:
    rapporto = larghezza / altezza
    if rapporto < 0.95:
        return "verticale"
    if rapporto <= 1.05:
        return "quadrato"
    return "orizzontale"


def gruppo_di(voce: dict) -> str:
    testo = " ".join(voce["categorie"] + [voce["descrizione"], voce["titolo_file"]])
    if commons.PAROLE_DI_NOTTE.search(testo):
        return "notte"
    return voce["origini"][0]["gruppo"]


def segni_di(voce: dict) -> list[str]:
    segni = [
        f"gruppo:{voce['gruppo']}",
        f"durata:{classe_durata(voce['durata_s'])}",
        f"risoluzione:{classe_risoluzione(voce['larghezza'], voce['altezza'])}",
        f"orientamento:{classe_orientamento(voce['larghezza'], voce['altezza'])}",
        f"licenza:{voce['licenza'].rsplit(' ', 1)[0] if voce['licenza'][-1].isdigit() else voce['licenza']}",
    ]
    if voce["fps_nominale"]:
        segni.append(f"fps:{voce['fps_nominale']}")
    if len(voce["titolo_file"]) >= TITOLO_LUNGO_CARATTERI:
        segni.append("titolo:lungo")
    if not voce["titolo_file"].isascii():
        segni.append("titolo:accentato")
    if voce["gruppo"] == "persone" or any(o["gruppo"] == "persone" for o in voce["origini"]):
        segni.append("persone")
    if voce["gruppo"] == "animali" or any(o["gruppo"] == "animali" for o in voce["origini"]):
        segni.append("animali")
    return segni


def candidati_da(voci: dict[str, dict]) -> list[dict]:
    candidati = []
    for url, voce in sorted(voci.items()):
        if voce["mime"] not in MIME_AMMESSI:
            continue
        if not DURATA_MINIMA_S <= voce["durata_s"] <= DURATA_MASSIMA_S:
            continue
        if voce["byte"] > BYTE_MASSIMI_UNO or voce["larghezza"] < 320 or voce["altezza"] < 240:
            continue
        if not voce["fps"]:
            continue
        candidato = {**voce, "id": url, "gruppo": gruppo_di(voce),
                     "fps_nominale": fps_nominale(voce["fps"]), "cause": []}
        candidato["segni"] = segni_di(candidato)
        candidati.append(candidato)
    return candidati


def dentro_il_bilancio(candidato: dict, contati: dict, totale: int) -> bool:
    restano = totale - contati["_scelti"] - 1
    return (contati["_byte"] + candidato["byte"] + restano * BYTE_MINIMI_PER_VIDEO
            <= BYTE_MASSIMI_TOTALE)


def scegli_video(candidati: list[dict], seme: int) -> list[dict]:
    return selezione.scegli(candidati, QUOTE, OBIETTIVI, seme, dentro_il_bilancio)


def scegli_live(scelti: list[dict], seme: int) -> list[dict]:
    caso = random.Random(f"live:{seme}")
    leggeri = sorted(scelti, key=lambda v: (v["byte"], v["id"]))
    idonei = [v for v in leggeri if v["durata_s"] >= DURATA_LIVE_S + 2.0]
    presi = caso.sample(idonei, min(QUANTI_LIVE, len(idonei)))
    live = []
    for video in sorted(presi, key=lambda v: v["id"]):
        margine = DURATA_LIVE_S / 2
        istante = round(caso.uniform(margine + 0.5, video["durata_s"] - margine - 0.5), 1)
        live.append({"video": video["id"], "titolo_file": video["titolo_file"],
                     "istante_s": istante, "inizio_s": round(istante - margine, 1),
                     "durata_s": DURATA_LIVE_S})
    return live
