from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

CITTA = [
    ("Roma", 41.9028, 12.4964, "Europe/Rome", 5),
    ("Milano", 45.4642, 9.1900, "Europe/Rome", 5),
    ("Firenze", 43.7696, 11.2558, "Europe/Rome", 4),
    ("Napoli", 40.8518, 14.2681, "Europe/Rome", 3),
    ("Torino", 45.0703, 7.6869, "Europe/Rome", 3),
    ("Bologna", 44.4949, 11.3426, "Europe/Rome", 3),
    ("Venezia", 45.4408, 12.3155, "Europe/Rome", 3),
    ("Palermo", 38.1157, 13.3615, "Europe/Rome", 2),
    ("Genova", 44.4056, 8.9463, "Europe/Rome", 2),
    ("Trieste", 45.6495, 13.7768, "Europe/Rome", 2),
    ("Bari", 41.1171, 16.8719, "Europe/Rome", 2),
    ("Cagliari", 39.2238, 9.1217, "Europe/Rome", 2),
    ("Siena", 43.3188, 11.3308, "Europe/Rome", 2),
    ("Verona", 45.4384, 10.9916, "Europe/Rome", 2),
    ("Parigi", 48.8566, 2.3522, "Europe/Paris", 2),
    ("Londra", 51.5072, -0.1276, "Europe/London", 2),
    ("Berlino", 52.5200, 13.4050, "Europe/Berlin", 2),
    ("Madrid", 40.4168, -3.7038, "Europe/Madrid", 1),
    ("Lisbona", 38.7223, -9.1393, "Europe/Lisbon", 1),
    ("Vienna", 48.2082, 16.3738, "Europe/Vienna", 1),
    ("Praga", 50.0755, 14.4378, "Europe/Prague", 1),
    ("Amsterdam", 52.3676, 4.9041, "Europe/Amsterdam", 1),
    ("Atene", 37.9838, 23.7275, "Europe/Athens", 1),
    ("Istanbul", 41.0082, 28.9784, "Europe/Istanbul", 1),
    ("Reykjavik", 64.1466, -21.9426, "Atlantic/Reykjavik", 1),
    ("New York", 40.7128, -74.0060, "America/New_York", 1),
    ("San Francisco", 37.7749, -122.4194, "America/Los_Angeles", 1),
    ("Citta del Messico", 19.4326, -99.1332, "America/Mexico_City", 1),
    ("Rio de Janeiro", -22.9068, -43.1729, "America/Sao_Paulo", 1),
    ("Tokyo", 35.6762, 139.6503, "Asia/Tokyo", 1),
    ("Singapore", 1.3521, 103.8198, "Asia/Singapore", 1),
    ("Dubai", 25.2048, 55.2708, "Asia/Dubai", 1),
    ("Marrakech", 31.6295, -7.9811, "Africa/Casablanca", 1),
    ("Citta del Capo", -33.9249, 18.4241, "Africa/Johannesburg", 1),
    ("Sydney", -33.8688, 151.2093, "Australia/Sydney", 1),
]

PRIMO_GIORNO = date(2015, 1, 1)
ULTIMO_GIORNO = date(2026, 12, 18)
QUANTI_EVENTI = 90
QUOTA_IN_EVENTI = 0.65
QUOTA_SENZA_DATA = 0.05
QUOTA_CON_LUOGO = 0.60
RAGGIO_GRADI = 0.03


def _caso(seme: int, *parti) -> random.Random:
    return random.Random(":".join([str(seme), *map(str, parti)]))


def _citta_a_caso(caso: random.Random) -> tuple:
    return caso.choices(CITTA, weights=[c[4] for c in CITTA])[0]


def costruisci_eventi(seme: int) -> list[dict]:
    caso = _caso(seme, "eventi")
    giorni = (ULTIMO_GIORNO - PRIMO_GIORNO).days
    eventi = []
    for numero in range(QUANTI_EVENTI):
        citta = _citta_a_caso(caso)
        eventi.append({
            "giorno": PRIMO_GIORNO + timedelta(days=caso.randrange(giorni)),
            "citta": citta,
            "peso": 1.0 / (1 + numero) ** 0.8,
        })
    return eventi


def _ora(caso: random.Random, buio: bool) -> tuple[int, int, int]:
    if buio:
        ora = caso.choice([0, 1, 2, 3, 4, 5, 19, 20, 21, 22, 23])
    else:
        ora = caso.randrange(7, 19)
    return ora, caso.randrange(60), caso.randrange(60)


def data_e_luogo(seme: int, identificatore: str, buio: bool,
                 eventi: list[dict]) -> dict:
    caso = _caso(seme, "elemento", identificatore)
    senza_data = caso.random() < QUOTA_SENZA_DATA
    in_evento = caso.random() < QUOTA_IN_EVENTI
    con_luogo = caso.random() < QUOTA_CON_LUOGO

    if in_evento:
        evento = caso.choices(eventi, weights=[e["peso"] for e in eventi])[0]
        giorno, citta = evento["giorno"], evento["citta"]
    else:
        giorno = PRIMO_GIORNO + timedelta(days=caso.randrange((ULTIMO_GIORNO - PRIMO_GIORNO).days))
        citta = _citta_a_caso(caso)

    risultato: dict = {"data": None, "fuso_minuti": None, "luogo": None}
    if not senza_data:
        ora, minuto, secondo = _ora(caso, buio)
        locale = datetime.combine(giorno, time(ora, minuto, secondo))
        scarto = locale.replace(tzinfo=ZoneInfo(citta[3])).utcoffset()
        risultato["data"] = locale.strftime("%Y-%m-%dT%H:%M:%S")
        risultato["fuso_minuti"] = int(scarto.total_seconds() // 60)
    if con_luogo:
        risultato["luogo"] = {
            "nome": citta[0],
            "latitudine": round(max(-89.9, min(89.9, citta[1] + caso.uniform(-RAGGIO_GRADI, RAGGIO_GRADI))), 5),
            "longitudine": round(citta[2] + caso.uniform(-RAGGIO_GRADI, RAGGIO_GRADI), 5),
        }
    return risultato


LATI_PICCOLI = (256, 320, 480, 640)
LATI_GRANDI = (2048, 3024, 4032)
QUOTA_PICCOLE = 0.10
QUOTA_GRANDI = 0.08


def lato_lungo_finale(seme: int, identificatore: str) -> int:
    caso = _caso(seme, "misura", identificatore)
    punto = caso.random()
    if punto < QUOTA_PICCOLE:
        return caso.choice(LATI_PICCOLI)
    if punto < QUOTA_PICCOLE + QUOTA_GRANDI:
        return caso.choice(LATI_GRANDI)
    return 1024


def firma_stabile(*parti) -> str:
    return hashlib.sha256(":".join(map(str, parti)).encode()).hexdigest()[:12]
