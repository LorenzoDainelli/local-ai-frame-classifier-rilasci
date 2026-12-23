from __future__ import annotations

import http.client
import json
import re
import subprocess
import threading
import time
import urllib.request
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlsplit

ENTRO = 60.0
FINESTRA = 20.0
MINIMO = 3.0
INSIEME = 8
TROPPO_GRANDE = 20 * 10 ** 6
PROGRESSO = re.compile(r"^\s*Progress\s+(?P<fatti>\d+)\s+of\s+(?P<totale>\d+)")


def nome_del_file(indirizzo: str) -> str:
    return unquote(urlsplit(indirizzo).path.rsplit("/", 1)[-1])


def chiedi_il_peso(indirizzo: str) -> int:
    if not indirizzo.startswith("https://"):
        raise ValueError("indirizzo senza https")
    domanda = urllib.request.Request(indirizzo, method="HEAD")
    with urllib.request.urlopen(domanda, timeout=10) as risposta:
        return int(risposta.headers["Content-Length"])


def a_vuoto(comando: list[str], rapporto: Path, apri: Callable[[list[str]], subprocess.Popen],
            fermati: threading.Event, entro: float = ENTRO) -> list[dict] | None:
    processo = apri([*comando, "--dry-run", "--report", str(rapporto)])
    orologio = threading.Timer(entro, processo.kill)
    orologio.daemon = True
    orologio.start()
    try:
        for riga in processo.stdout:
            preso = PROGRESSO.match(riga)
            if fermati.is_set() or (preso and int(preso["totale"]) > TROPPO_GRANDE):
                return None
        if processo.wait() != 0:
            return None
        return json.loads(rapporto.read_text(encoding="utf-8"))["install"]
    except (OSError, ValueError, KeyError):
        return None
    finally:
        orologio.cancel()
        if processo.poll() is None:
            processo.kill()
            processo.wait()


def versioni(voci: list[dict]) -> dict[str, str]:
    return {v["metadata"]["name"].strip().lower().replace("_", "-"): v["metadata"]["version"]
            for v in voci}


def pesi(voci: list[dict], peso: Callable[[str], int] = chiedi_il_peso) -> dict[str, int] | None:
    indirizzi = [voce["download_info"]["url"] for voce in voci]
    try:
        with ThreadPoolExecutor(INSIEME) as insieme:
            return dict(zip(map(nome_del_file, indirizzi), insieme.map(peso, indirizzi),
                            strict=True))
    except (OSError, ValueError, TypeError, http.client.HTTPException):
        return None


class Conto:

    def __init__(self, orologio: Callable[[], float] = time.monotonic) -> None:
        self._orologio = orologio
        self._lucchetto = threading.Lock()
        self._piano: dict[str, dict[str, int]] | None = None
        self._finiti: dict[str, int] = {}
        self._chiave = ""
        self._arrivati: dict[str, int] = {}
        self._campioni: deque[tuple[float, int]] = deque()

    def pianifica(self, piano: dict[str, dict[str, int]] | None) -> None:
        with self._lucchetto:
            self._piano = piano

    def comincia(self, chiave: str) -> None:
        with self._lucchetto:
            self._chiave = chiave
            self._finiti.pop(chiave, None)
            self._arrivati = {}
            self._campioni.clear()

    def arrivato(self, file: str, fatti: int) -> None:
        with self._lucchetto:
            nome = unquote(file)
            self._arrivati[nome] = max(fatti, self._arrivati.get(nome, 0))
            adesso = self._orologio()
            self._campioni.append((adesso, self._fatti()))
            while len(self._campioni) > 2 and self._campioni[1][0] < adesso - FINESTRA:
                self._campioni.popleft()

    def intero(self, file: str) -> None:
        nome = unquote(file)
        with self._lucchetto:
            peso = ((self._piano or {}).get(self._chiave) or {}).get(nome, 0)
        self.arrivato(nome, peso)

    def finisci(self) -> None:
        with self._lucchetto:
            previsti = (self._piano or {}).get(self._chiave)
            self._finiti[self._chiave] = (sum(previsti.values()) if previsti is not None
                                          else sum(self._arrivati.values()))
            self._arrivati = {}
            self._campioni.clear()
            self._chiave = ""

    def _fatti(self) -> int:
        adesso = sum(self._arrivati.values())
        previsti = (self._piano or {}).get(self._chiave)
        if previsti is not None:
            adesso = min(adesso, sum(previsti.values()))
        return sum(self._finiti.values()) + adesso

    def come_va(self) -> dict:
        with self._lucchetto:
            totale = sum(sum(p.values()) for p in (self._piano or {}).values())
            fatti = self._fatti()
            manca = None
            if self._campioni and totale:
                primo, da = self._campioni[0]
                passati = self._orologio() - primo
                if passati >= MINIMO and fatti > da:
                    manca = round((totale - fatti) * passati / (fatti - da))
            return {"fatti": fatti, "totale": totale, "manca": manca,
                    "percento": min(99, int(fatti * 100 / totale)) if totale else 0}
