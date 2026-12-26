from __future__ import annotations

import json

from officina.archivio.database import uno

CHIAVE = "sagome_prova_sul_video:tempi"
PREPARA = "prepara"
ABBASTANZA = 50
RISCALDO = 60.0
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
    noti = [tempi[modo] for modo in lunghi if modo in tempi]
    if PREPARA not in tempi or (lunghi and not noti):
        return None
    medio = sum(noti) / len(noti) if noti else 0.0
    return tempi[PREPARA] * nascoste + sum(tempi.get(modo, medio) * n
                                           for modo, n in lunghi.items())


def misure_di(connessione, file_id: int, chiave: int) -> tuple[int, int]:
    riga = uno(connessione, "SELECT count(*) AS q, max(fotogramma) - min(fotogramma) AS lungo "
               "FROM sagome WHERE file_id = ? AND chiave = ? AND fotogramma >= 0 AND buona = 1",
               int(file_id), int(chiave))
    return (int(riga["q"] or 0), int(riga["lungo"] or 0)) if riga else (0, 0)


def _modo(voce) -> str:
    return voce[0] if isinstance(voce, tuple) else voce


class Conto:

    def __init__(self, tempi: dict[str, float], lunghi: dict, segna,
                 gia_fatti: dict[str, int] | None = None, orologio=None):
        gia_fatti = gia_fatti or {}
        self._tempi = dict(tempi)
        self._orologio = orologio or (lambda: 0.0)
        self._partito = 0.0
        self._misurati: dict[str, tuple[float, int]] = {}
        noti = [tempi[_modo(voce)] for voce in (*lunghi, *gia_fatti) if _modo(voce) in tempi]
        medio = sum(noti) / len(noti) if noti else 1.0
        self._pesi = {voce: n * tempi.get(_modo(voce), medio) for voce, n in lunghi.items()}
        self._lunghi = lunghi
        self._prima = sum(n * tempi.get(modo, medio) for modo, n in gia_fatti.items())
        self._tutto = (self._prima + sum(self._pesi.values())) or 1.0
        self._segna = segna
        self._modo: object = ""
        self._visti: set[tuple[int, int]] = set()

    @property
    def percento(self) -> int:
        return int(100 * self._prima / self._tutto)

    def _con_quello_di_adesso(self) -> dict[str, tuple[float, int]]:
        misurati = dict(self._misurati)
        if self._modo:
            modo = _modo(self._modo)
            secondi, quanti = misurati.get(modo, (0.0, 0))
            misurati[modo] = (secondi + self._orologio() - self._partito,
                              quanti + len(self._visti))
        return misurati

    def tempi_di_adesso(self) -> dict[str, float]:
        buoni = {modo: (secondi, quanti)
                 for modo, (secondi, quanti) in self._con_quello_di_adesso().items()
                 if quanti >= ABBASTANZA and secondi >= RISCALDO}
        attesi = sum(self._tempi[m] * n for m, (_, n) in buoni.items() if m in self._tempi)
        if not attesi:
            return dict(self._tempi)
        rapporto = sum(s for m, (s, _) in buoni.items() if m in self._tempi) / attesi
        return {modo: tempo if modo == PREPARA else tempo * rapporto
                for modo, tempo in self._tempi.items()} | {
                    modo: secondi / quanti for modo, (secondi, quanti) in buoni.items()}

    def comincia(self, modo) -> None:
        self._misurati = self._con_quello_di_adesso()
        self._partito = self._orologio()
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
