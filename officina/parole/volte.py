from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field

SALTO_MINIMO = 0.04
SALTI_MINIMI_PROVATI = (0.02, 0.025, 0.03, 0.035, 0.04, 0.045, 0.05, 0.06, 0.07, 0.08, 0.1, 0.12)
BUCO_MASSIMO_MS = 250
DISTANZA_MINIMA_MS = 250
LISCIATURA_MS = 50
VICINO_AL_SALTO_MS = 500
SALITA_DELLA_TESTA = 0.5
PUNTI_MINIMI = 8
TOCCA_IL_FONDO = 0.985
MARGINE_SICURO = 1.5
QUASI = 0.6


@dataclass(frozen=True)
class Conteggio:
    volte: int
    istanti_ms: list[int] = field(default_factory=list)
    forza: list[float] = field(default_factory=list)
    sicuro: bool = False
    dubbi: list[str] = field(default_factory=list)


@dataclass
class _Punto:
    t: int
    testa: float
    piedi: float
    alta: float


def _pulisci(punti: Sequence[Sequence[float]]) -> list[_Punto]:
    visti: dict[int, _Punto] = {}
    for t, _x, y, _w, h in punti:
        if h is None or y is None or t is None or h <= 0:
            continue
        visti[int(t)] = _Punto(int(t), float(y), float(y) + float(h), float(h))
    return [visti[t] for t in sorted(visti)]


def _pezzi(punti: list[_Punto]) -> list[list[_Punto]]:
    pezzi: list[list[_Punto]] = []
    for punto in punti:
        if pezzi and punto.t - pezzi[-1][-1].t <= BUCO_MASSIMO_MS:
            pezzi[-1].append(punto)
        else:
            pezzi.append([punto])
    return pezzi


def _liscia(tempi: list[int], valori: list[float]) -> list[float]:
    fuori = []
    da = 0
    for i, t in enumerate(tempi):
        while tempi[da] < t - LISCIATURA_MS:
            da += 1
        a = i
        while a + 1 < len(tempi) and tempi[a + 1] <= t + LISCIATURA_MS:
            a += 1
        fuori.append(statistics.median(valori[da:a + 1]))
    return fuori


@dataclass(frozen=True)
class _Cima:
    indice: int
    rilievo: float
    sinistra: int
    destra: int


def _cime(valori: list[float]) -> list[_Cima]:
    cime = []
    n = len(valori)
    i = 1
    while i < n - 1:
        if valori[i] > valori[i - 1]:
            j = i
            while j + 1 < n and valori[j + 1] == valori[i]:
                j += 1
            if j + 1 < n and valori[j + 1] < valori[i]:
                cime.append((i + j) // 2)
            i = j + 1
        else:
            i += 1
    fuori = []
    for indice in cime:
        alto = valori[indice]
        sinistra = indice
        k = indice - 1
        while k >= 0 and valori[k] <= alto:
            if valori[k] < valori[sinistra]:
                sinistra = k
            k -= 1
        destra = indice
        k = indice + 1
        while k < n and valori[k] <= alto:
            if valori[k] < valori[destra]:
                destra = k
            k += 1
        base = max(valori[sinistra], valori[destra])
        fuori.append(_Cima(indice, alto - base, sinistra, destra))
    return fuori


def _appoggi(tempi: list[int], piedi: list[float], indice: int) -> tuple[int, int]:
    t = tempi[indice]
    prima = [k for k in range(indice) if tempi[k] >= t - VICINO_AL_SALTO_MS]
    dopo = [k for k in range(indice + 1, len(tempi)) if tempi[k] <= t + VICINO_AL_SALTO_MS]
    sinistra = min(prima, key=lambda k: piedi[k]) if prima else indice
    destra = min(dopo, key=lambda k: piedi[k]) if dopo else indice
    return sinistra, destra


def conta(punti: Sequence[Sequence[float]], salto_minimo: float = SALTO_MINIMO) -> Conteggio | None:
    puliti = _pulisci(punti)
    if len(puliti) < PUNTI_MINIMI:
        return None
    dubbi: list[str] = []
    pezzi = [p for p in _pezzi(puliti) if len(p) >= 3]
    if len(pezzi) > 1 or len(pezzi) == 0 or len(pezzi[0]) < len(puliti):
        dubbi.append("buchi")
    if not pezzi:
        return None
    piedi_fuori = statistics.median(p.piedi for p in puliti) >= TOCCA_IL_FONDO
    if piedi_fuori:
        dubbi.append("piedi_fuori")
    soglia = salto_minimo * (MARGINE_SICURO if piedi_fuori else 1.0)
    tenute: list[tuple[int, float]] = []
    quasi = 0
    for pezzo in pezzi:
        alta = statistics.median(p.alta for p in pezzo)
        tempi = [p.t for p in pezzo]
        testa = _liscia(tempi, [-p.testa / alta for p in pezzo])
        piedi = testa if piedi_fuori else _liscia(tempi, [-p.piedi / alta for p in pezzo])
        for cima in _cime(piedi):
            prima, dopo = _appoggi(tempi, piedi, cima.indice)
            salita_testa = testa[cima.indice] - (testa[prima] + testa[dopo]) / 2
            if cima.rilievo >= soglia and salita_testa >= SALITA_DELLA_TESTA * cima.rilievo:
                tenute.append((tempi[cima.indice], cima.rilievo))
            elif cima.rilievo >= QUASI * soglia:
                quasi += 1
    scelte: list[tuple[int, float]] = []
    for t, rilievo in sorted(tenute, key=lambda x: -x[1]):
        if all(abs(t - altro) >= DISTANZA_MINIMA_MS for altro, _ in scelte):
            scelte.append((t, rilievo))
    scelte.sort()
    if quasi:
        dubbi.append("quasi_salti")
    deboli = any(rilievo < MARGINE_SICURO * soglia for _, rilievo in scelte)
    if deboli:
        dubbi.append("salti_deboli")
    return Conteggio(
        volte=len(scelte),
        istanti_ms=[t for t, _ in scelte],
        forza=[round(rilievo / soglia, 2) for _, rilievo in scelte],
        sicuro=not dubbi,
        dubbi=dubbi,
    )


def impara_il_salto(esempi: Sequence[tuple[Sequence[Sequence[float]], int]]) -> float:
    if not esempi:
        return SALTO_MINIMO
    migliore = None
    for salto in SALTI_MINIMI_PROVATI:
        errore = 0
        for punti, giuste in esempi:
            fatto = conta(punti, salto)
            errore += abs((fatto.volte if fatto else 0) - giuste)
        chiave = (errore, abs(salto - SALTO_MINIMO))
        if migliore is None or chiave < migliore[0]:
            migliore = (chiave, salto)
    return migliore[1]
