from __future__ import annotations

import contextlib
import json
import os
import threading
import time
from pathlib import Path

OGNI = 15.0
ALTRO = "altro"
MINIMO_DA_MOSTRARE = 0.01
QUANTI_DA_MOSTRARE = 5


class Cronometro:

    def __init__(self, posto: Path | None, ogni: float = OGNI, orologio=time.perf_counter):
        self.posto = Path(posto) if posto is not None else None
        self.ogni = ogni
        self.orologio = orologio
        self.secondi: dict[str, float] = {}
        self.scatti = 0
        self._inizio: float | None = None
        self._salvato = 0.0
        self._pila = threading.local()

    def comincia(self) -> None:
        self._inizio = self.orologio()
        self._salvato = self._inizio

    def _figli(self) -> list:
        pila = getattr(self._pila, "valori", None)
        if pila is None:
            pila = self._pila.valori = []
        return pila

    @contextlib.contextmanager
    def passo(self, nome: str):
        pila = self._figli()
        partito = self.orologio()
        pila.append(0.0)
        try:
            yield
        finally:
            dentro = pila.pop()
            passati = self.orologio() - partito
            self.secondi[nome] = self.secondi.get(nome, 0.0) + max(0.0, passati - dentro)
            if pila:
                pila[-1] += passati

    def scorri(self, pezzi, nome: str):
        giro = iter(pezzi)
        while True:
            with self.passo(nome):
                try:
                    pezzo = next(giro)
                except StopIteration:
                    return
            yield pezzo

    def aggiungi(self, nome: str, secondi: float) -> None:
        if secondi > 0:
            self.secondi[nome] = self.secondi.get(nome, 0.0) + secondi

    def scatto_fatto(self) -> None:
        self.fatti(self.scatti + 1)

    def fatti(self, scatti: int) -> None:
        self.scatti = scatti
        if self.orologio() - self._salvato >= self.ogni:
            self.salva()

    def salva(self) -> None:
        if self.posto is None or self._inizio is None:
            return
        adesso = self.orologio()
        self._salvato = adesso
        dati = {"scatti": self.scatti, "totale": round(adesso - self._inizio, 3),
                "secondi": {nome: round(valore, 3) for nome, valore in self.secondi.items()}}
        provvisorio = self.posto.with_name(self.posto.name + ".nuovo")
        try:
            self.posto.parent.mkdir(parents=True, exist_ok=True)
            provvisorio.write_text(json.dumps(dati), encoding="utf-8")
            os.replace(provvisorio, self.posto)
        except OSError:
            pass


def passo(cronometro: Cronometro | None, nome: str):
    if cronometro is None:
        return contextlib.nullcontext()
    return cronometro.passo(nome)


def da_mostrare(posto: Path, etichette: dict[str, str]) -> str | None:
    try:
        scritto = json.loads(Path(posto).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(scritto, dict):
        return None
    totale = scritto.get("totale")
    secondi = scritto.get("secondi")
    scatti = scritto.get("scatti")
    if not isinstance(totale, (int, float)) or totale <= 0 or not isinstance(secondi, dict) \
            or not isinstance(scatti, int) or scatti <= 0:
        return None
    parti = {nome: float(valore) for nome, valore in secondi.items()
             if nome in etichette and isinstance(valore, (int, float)) and valore > 0}
    resto = totale - sum(parti.values())
    if resto > 0:
        parti[ALTRO] = resto
    ordinate = sorted(parti.items(), key=lambda voce: -voce[1])
    pezzi = []
    for nome, valore in ordinate[:QUANTI_DA_MOSTRARE]:
        quota = valore / totale
        if quota < MINIMO_DA_MOSTRARE:
            break
        etichetta = etichette.get(nome, "Altro")
        pezzi.append(f"{etichetta} {round(quota * 100)}%")
    if not pezzi:
        return None
    per_scatto = f"{totale / scatti:.2f}".replace(".", ",")
    return (f"Dove va il tempo, sugli ultimi {scatti} scatti ({per_scatto} secondi l'uno): "
            + " · ".join(pezzi) + ".")
