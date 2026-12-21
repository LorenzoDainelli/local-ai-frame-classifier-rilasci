from __future__ import annotations

import html
import json
import re
import time
import urllib.parse
from pathlib import Path

from strumenti.archivio_di_prova import rete

API = "https://commons.wikimedia.org/w/api.php"
PAUSA = 3.0
SOLO_URL = "https://upload.wikimedia.org/"

CATEGORIE = {
    "animali": [("Videos of dogs", 100), ("Videos of cats", 100), ("Videos of horses", 100),
                ("Videos of fish", 100), ("Videos of animals", 50)],
    "persone": [("Videos of people", 100), ("Videos of children", 100)],
    "movimento": [("Videos of trains", 50)],
    "notte": [("Videos of fireworks", 50)],
    "altro": [("Videos of waterfalls", 100)],
}

PAROLE_DI_NOTTE = re.compile(
    r"\b(night|nighttime|nightlife|dusk|fireworks?|aurora|neon|noche|nuit|notte|nacht)\b",
    re.IGNORECASE)


def _tutto_il_testo(valore) -> str:
    testo = re.sub(r"<[^>]+>", "", str(valore or ""))
    return re.sub(r"\s+", " ", html.unescape(testo)).strip()


def _cerca_nome(elenco, nome: str):
    if isinstance(elenco, list):
        for voce in elenco:
            if isinstance(voce, dict) and voce.get("name") == nome:
                return voce.get("value")
    return None


def _frequenza(metadati) -> float | None:
    video = _cerca_nome(metadati, "video")
    if not isinstance(video, list):
        return None
    valore = _cerca_nome(video, "frame_rate")
    try:
        return float(valore) if valore else None
    except (TypeError, ValueError):
        return None


def _codec(metadati) -> str | None:
    video = _cerca_nome(metadati, "video")
    if not isinstance(video, list):
        return None
    valore = _cerca_nome(video, "dataformat")
    return str(valore) if valore else None


def licenza_ammessa(breve: str) -> str | None:
    testo = breve.strip()
    if re.match(r"^CC0", testo, re.IGNORECASE):
        return "CC0"
    if re.match(r"^(Public domain|PD\b|No restrictions)", testo, re.IGNORECASE):
        return "pubblico dominio"
    trovata = re.match(r"^CC[ -]BY[ -]SA[ -]([0-9.]+)", testo, re.IGNORECASE)
    if trovata:
        return f"CC BY-SA {trovata.group(1)}"
    trovata = re.match(r"^CC[ -]BY[ -]([0-9.]+)\s*$", testo, re.IGNORECASE)
    if trovata:
        return f"CC BY {trovata.group(1)}"
    trovata = re.match(r"^CC[ -]BY[ -]([0-9.]+)[ ,(]", testo, re.IGNORECASE)
    if trovata:
        return f"CC BY {trovata.group(1)}"
    return None


def leggi_voce(pagina: dict) -> dict | None:
    info = (pagina.get("imageinfo") or [None])[0]
    if not info or info.get("mediatype") != "VIDEO":
        return None
    estese = info.get("extmetadata") or {}

    def estesa(nome: str) -> str:
        return _tutto_il_testo((estese.get(nome) or {}).get("value"))

    licenza = licenza_ammessa(estesa("LicenseShortName"))
    if licenza is None or estesa("Restrictions"):
        return None
    autore = estesa("Artist")
    if not autore:
        return None
    url = info["url"].split("?")[0]
    if not url.startswith(SOLO_URL):
        return None
    metadati = info.get("metadata")
    return {
        "titolo_file": pagina["title"].removeprefix("File:"),
        "url": url,
        "pagina": info["descriptionurl"],
        "sha1": info["sha1"],
        "byte": int(info["size"]),
        "durata_s": round(float(info.get("duration") or 0.0), 3),
        "larghezza": int(info["width"]),
        "altezza": int(info["height"]),
        "fps": _frequenza(metadati),
        "codec": _codec(metadati),
        "mime": info.get("mime"),
        "autore": autore,
        "licenza": licenza,
        "licenza_scritta": estesa("LicenseShortName"),
        "url_licenza": estesa("LicenseUrl") or None,
        "categorie": [c for c in estesa("Categories").split("|") if c],
        "descrizione": estesa("ImageDescription"),
    }


def _chiedi(parametri: dict) -> dict:
    corpo = urllib.parse.urlencode({**parametri, "format": "json"})
    risposta = json.loads(rete.leggi_json(f"{API}?{corpo}"))
    time.sleep(PAUSA)
    return risposta


def voci_della_categoria(titolo: str, quante: int, cartella: Path) -> list[dict]:
    archivio = cartella / "commons" / (re.sub(r"\W+", "_", titolo) + ".json")
    if archivio.exists():
        return json.loads(archivio.read_text())
    voci: list[dict] = []
    continua: dict = {}
    while len(voci) < quante:
        risposta = _chiedi({
            "action": "query", "generator": "categorymembers",
            "gcmtitle": f"Category:{titolo}", "gcmtype": "file", "gcmlimit": 50,
            "prop": "imageinfo",
            "iiprop": "url|size|sha1|mime|mediatype|extmetadata|metadata",
            **continua,
        })
        for pagina in (risposta.get("query", {}).get("pages") or {}).values():
            voce = leggi_voce(pagina)
            if voce:
                voci.append(voce)
        if "continue" not in risposta:
            break
        continua = risposta["continue"]
    archivio.parent.mkdir(parents=True, exist_ok=True)
    archivio.write_text(json.dumps(voci, ensure_ascii=False))
    return voci


def tutte_le_voci(cartella: Path, solo_salvate: bool = False) -> dict[str, dict]:
    risultato: dict[str, dict] = {}
    for gruppo, categorie in CATEGORIE.items():
        for titolo, quante in categorie:
            archivio = cartella / "commons" / (re.sub(r"\W+", "_", titolo) + ".json")
            if solo_salvate and not archivio.exists():
                continue
            for voce in voci_della_categoria(titolo, quante, cartella):
                esistente = risultato.setdefault(voce["url"], {**voce, "origini": []})
                esistente["origini"].append({"gruppo": gruppo, "categoria": titolo})
    return risultato
