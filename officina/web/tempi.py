from __future__ import annotations

import threading
import time
from collections import deque

LENTA = 1.0
ULTIME_LENTE = 40
_lucchetto = threading.Lock()
_per_strada: dict[str, list] = {}
_lente: deque = deque(maxlen=ULTIME_LENTE)
_nella_finestra: dict[str, float] = {}
_dal = time.monotonic()


def azzera() -> None:
    global _dal
    with _lucchetto:
        _per_strada.clear()
        _lente.clear()
        _nella_finestra.clear()
        _dal = time.monotonic()


def segna(metodo: str, strada: str, secondi: float, stato: int) -> None:
    chiave = f"{metodo} {strada}"
    adesso = time.monotonic()
    with _lucchetto:
        voce = _per_strada.setdefault(chiave, [0, 0.0, 0.0, 0])
        voce[0] += 1
        voce[1] += secondi
        voce[2] = max(voce[2], secondi)
        if secondi >= LENTA:
            voce[3] += 1
        if secondi >= LENTA / 2:
            _lente.append((adesso, chiave, secondi, stato))
        _nella_finestra[chiave] = _nella_finestra.get(chiave, 0.0) + secondi


def cronometro(pagina: str):
    orologio = [time.perf_counter()]

    def segna_il_pezzo(nome: str) -> None:
        adesso = time.perf_counter()
        segna("dentro", f"{pagina}: {nome}", adesso - orologio[0], 200)
        orologio[0] = adesso

    return segna_il_pezzo


def prendi_la_finestra() -> dict[str, float]:
    with _lucchetto:
        presi = dict(_nella_finestra)
        _nella_finestra.clear()
    return presi


def resoconto(versione: str, quante: int = 30) -> str:
    adesso = time.monotonic()
    with _lucchetto:
        righe = sorted(_per_strada.items(), key=lambda v: v[1][1], reverse=True)[:quante]
        lente = list(_lente)
        minuti = (adesso - _dal) / 60
    fuori = [f"Tempi delle pagine · {versione} · misurati negli ultimi {minuti:.0f} minuti",
             "richiesta · volte · media ms · la più lenta ms · oltre 1 s"]
    fuori += [f"{chiave} · {n} · {tot / n * 1000:.0f} · {mass * 1000:.0f} · {oltre}"
              for chiave, (n, tot, mass, oltre) in righe]
    if lente:
        fuori.append("")
        fuori.append("Le ultime lente (da quanti secondi fa · richiesta · ms · esito):")
        fuori += [f"{adesso - quando:.0f} s fa · {chiave} · {secondi * 1000:.0f} · {stato}"
                  for quando, chiave, secondi, stato in reversed(lente)]
    from officina.archivio import accesso
    from officina.errori import ArchivioChiuso
    from officina.programma import cronometro, partenza, peso_archivio, scheda_adesso
    from officina.web import copie_piccole

    fuori += ["", scheda_adesso.resoconto()]
    try:
        fuori += ["", peso_archivio.resoconto(accesso.aperto())]
    except ArchivioChiuso:
        fuori += ["", "Peso dell'archivio: archivio chiuso"]
    fuori += ["", copie_piccole.resoconto(), "", cronometro.resoconto(), "", partenza.resoconto()]
    return "\n".join(fuori)
