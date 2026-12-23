from __future__ import annotations

import json

from officina.archivio.database import uno

CHIAVE = "sagome_prova_sul_video:tempi"
PREPARA = "prepara"
ABBASTANZA = 50
PASSI = 10000


def salvati(archivio) -> dict[str, float]:
    try:
        letti = json.loads(archivio.impostazione(CHIAVE) or "{}")
        return {str(k): float(v) for k, v in letti.items() if float(v) > 0}
    except (AttributeError, TypeError, ValueError):
        return {}


def ricorda(archivio, cosa: str, secondi: float, quanti: int) -> None:
    if quanti < ABBASTANZA or secondi <= 0:
        return
    archivio.imposta(CHIAVE, json.dumps(
        {**salvati(archivio), cosa: round(secondi / quanti, 5)}, sort_keys=True))


def lungo(tratti: list) -> int:
    return sum(int(t.fine) - int(t.inizio) + 1 for t in tratti)


def previsti(tempi: dict[str, float], nascoste: int, lunghi: dict[str, int]) -> float | None:
    if PREPARA not in tempi or any(modo not in tempi for modo in lunghi):
        return None
    return tempi[PREPARA] * nascoste + sum(tempi[modo] * n for modo, n in lunghi.items())


def misure_di(connessione, file_id: int, chiave: int) -> tuple[int, int]:
    riga = uno(connessione, "SELECT count(*) AS q, max(fotogramma) - min(fotogramma) AS lungo "
               "FROM sagome WHERE file_id = ? AND chiave = ? AND fotogramma >= 0 AND buona = 1",
               int(file_id), int(chiave))
    return (int(riga["q"] or 0), int(riga["lungo"] or 0)) if riga else (0, 0)


def _modo(voce) -> str:
    return voce[0] if isinstance(voce, tuple) else voce


class Conto:

    def __init__(self, tempi: dict[str, float], lunghi: dict, segna):
        noti = [tempi[_modo(voce)] for voce in lunghi if _modo(voce) in tempi]
        medio = sum(noti) / len(noti) if noti else 1.0
        self._pesi = {voce: n * tempi.get(_modo(voce), medio) for voce, n in lunghi.items()}
        self._lunghi = lunghi
        self._tutto = sum(self._pesi.values()) or 1.0
        self._segna = segna
        self._prima = 0.0
        self._modo: object = ""
        self._visti: set[tuple[int, int]] = set()

    def comincia(self, modo) -> None:
        self._prima += self._pesi.get(self._modo, 0.0)
        self._modo = modo
        self._visti = set()
        self._scrivi()

    def arrivati(self, voci) -> None:
        self._visti.update((int(voce[1]), int(voce[0])) for voce in voci)
        self._scrivi()

    def _scrivi(self) -> None:
        parte = min(1.0, len(self._visti) / max(1, self._lunghi[self._modo]))
        fatto = self._prima + self._pesi[self._modo] * parte
        self._segna(round(PASSI * fatto / self._tutto), PASSI)
