from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

from officina import registro

FORNITORE = "DmlExecutionProvider"
FILE = "volti-sulla-scheda.json"
PROVE = 30
SCARTO_DEL_RIQUADRO = 0.002
SCARTO_DELLA_SICUREZZA = 0.005
SCARTO_DELLA_NITIDEZZA = 0.02
SOMIGLIANZA_MINIMA = 0.99995

VERSIONE_DELLA_PROVA = "2"
ROTTURE_MASSIME = 3
CODICE_DI_WINDOWS = re.compile(r"\b(?:0x)?([89A-Fa-f][0-9A-Fa-f]{7})\b")
NODO = re.compile(r"running (\w+) node")

SCHEDA = "scheda"
PROCESSORE = "processore"
IN_PROVA = "in_prova"
NON_SI_USA = "non_si_usa"


def chiave(versione_del_motore: str, versione_dei_modelli: str, esame=None) -> str:
    if esame is None:
        from officina.programma import scheda as scheda_del_computer

        esame = scheda_del_computer.con_nvml()
    nomi = ",".join(s.nome for s in esame.schede) if esame else "?"
    driver = (esame.driver if esame else None) or "?"
    return (f"{versione_del_motore}|{versione_dei_modelli}|{driver}|{nomi}"
            f"|prova{VERSIONE_DELLA_PROVA}")


def dettaglio_del_guasto(guasto: BaseException) -> str:
    testo = str(guasto)
    parti = [type(guasto).__name__]
    nodo = NODO.search(testo)
    if nodo:
        parti.append(nodo.group(1))
    codici = list(dict.fromkeys(c.upper() for c in CODICE_DI_WINDOWS.findall(testo)))
    parti.extend(codici[:3])
    return " ".join(parti)


def _somiglianza(una, altra) -> float:
    if una is None or altra is None:
        return 1.0 if una is altra else 0.0
    prodotto = sum(a * b for a, b in zip(una, altra, strict=True))
    norme = math.sqrt(sum(a * a for a in una)) * math.sqrt(sum(b * b for b in altra))
    return prodotto / norme if norme else 0.0


def perche_diverse(prima: list, dopo: list) -> str | None:
    if len(prima) != len(dopo):
        return "quanti"
    for una, altra in zip(prima, dopo, strict=True):
        if max(abs(a - b) for a, b in zip(una.riquadro, altra.riquadro, strict=True)) \
                > SCARTO_DEL_RIQUADRO:
            return "riquadro"
        if abs(una.sicurezza - altra.sicurezza) > SCARTO_DELLA_SICUREZZA:
            return "sicurezza"
        if abs(una.nitidezza - altra.nitidezza) > SCARTO_DELLA_NITIDEZZA * max(
                abs(una.nitidezza), abs(altra.nitidezza), 1e-9):
            return "nitidezza"
        if (una.impronta is None) != (altra.impronta is None) or (
                una.impronta is not None and len(una.impronta) != len(altra.impronta)):
            return "impronta"
        if _somiglianza(una.impronta, altra.impronta) < SOMIGLIANZA_MINIMA:
            return "impronta"
    return None


def nei_modelli(cartella_modelli: Path) -> Path:
    from officina.volti.rilevatore import dove_stanno

    return dove_stanno(cartella_modelli) / FILE


def _scrivi(posto: Path, dati: dict) -> None:
    posto = Path(posto)
    provvisorio = posto.with_name(posto.name + ".nuovo")
    try:
        posto.parent.mkdir(parents=True, exist_ok=True)
        provvisorio.write_text(json.dumps(dati), encoding="utf-8")
        os.replace(provvisorio, posto)
    except OSError:
        pass


def non_si_usa(posto: Path, chiave_: str, motivo: str) -> None:
    _scrivi(posto, {"chiave": chiave_, "esito": NON_SI_USA, "motivo": motivo})


def da_mostrare(posto: Path) -> str | None:
    try:
        scritto = json.loads(Path(posto).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(scritto, dict):
        return None
    esito = scritto.get("esito")
    motivo = scritto.get("motivo")
    processore = scritto.get("secondi_processore") or 0
    sulla = scritto.get("secondi_scheda") or 0
    if esito == IN_PROVA:
        volte = scritto.get("volte") or 0
        return (f"Prova della scheda video: {volte} di {PROVE} foto con volti confrontate. "
                "Finché non finisce lavora il processore.")
    if esito == NON_SI_USA:
        if motivo == "non_parte":
            return "Sul processore: la scheda video non è partita per i volti."
        return "Sul processore: il programma non trova la scheda video per i volti."
    if esito == SCHEDA:
        if processore and sulla:
            volte = f"{processore / sulla:.1f}".replace(".", ",")
            return f"Sulla scheda video: stessi volti del processore, {volte} volte più veloce."
        return "Sulla scheda video: stessi volti del processore, più veloce."
    if esito == PROCESSORE:
        if motivo == "uguali_ma_non_piu_veloce":
            return "Sul processore: la scheda video trova gli stessi volti ma non è più veloce."
        if motivo == "guasto":
            frase = "Sul processore: la scheda video si è rotta durante la prova"
            volte = scritto.get("volte")
            if isinstance(volte, int):
                frase += f", dopo {volte} foto con volti uguali"
            dettaglio = scritto.get("dettaglio")
            if isinstance(dettaglio, str) and dettaglio:
                frase += f". Dettaglio tecnico: {dettaglio}"
            rotture = scritto.get("rotture")
            if isinstance(rotture, int) and rotture < ROTTURE_MASSIME:
                frase += (f". Rotta {rotture} {'volta' if rotture == 1 else 'volte'} su "
                          f"{ROTTURE_MASSIME}: la prova si rifà al prossimo avvio dei volti")
            return frase + "."
        return "Sul processore: la scheda video non trovava esattamente gli stessi volti."
    return None


class Prova:

    def __init__(self, posto: Path, chiave_: str):
        self.posto = Path(posto)
        self.chiave = chiave_
        self.esito: str | None = None
        self.volte = 0
        self.secondi_processore = 0.0
        self.secondi_scheda = 0.0
        self._prima = True
        try:
            scritto = json.loads(self.posto.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            scritto = None
        self.rotture = 0
        if isinstance(scritto, dict) and scritto.get("chiave") == chiave_ \
                and scritto.get("esito") in (SCHEDA, PROCESSORE):
            rotture = scritto.get("rotture")
            if scritto.get("motivo") == "guasto" and isinstance(rotture, int) \
                    and rotture < ROTTURE_MASSIME:
                self.rotture = rotture
            else:
                self.esito = scritto["esito"]

    def comincia(self) -> None:
        if not self.decisa:
            self._a_che_punto()

    def _a_che_punto(self) -> None:
        _scrivi(self.posto, {"chiave": self.chiave, "esito": IN_PROVA, "volte": self.volte})

    @property
    def decisa(self) -> bool:
        return self.esito is not None

    def guasta(self, codice: str, dettaglio: str | None = None) -> None:
        self.rotture += 1
        self._decidi(PROCESSORE, codice, dettaglio)

    def segna(self, sul_processore: list, sulla_scheda: list,
              secondi_processore: float, secondi_scheda: float) -> None:
        if self.decisa:
            return
        motivo = perche_diverse(sul_processore, sulla_scheda)
        if motivo is not None:
            self._decidi(PROCESSORE, motivo)
            return
        if self._prima:
            self._prima = False
            return
        self.secondi_processore += secondi_processore
        self.secondi_scheda += secondi_scheda
        if sul_processore:
            self.volte += 1
            if self.volte < PROVE:
                self._a_che_punto()
        if self.volte >= PROVE:
            if self.secondi_scheda < self.secondi_processore:
                self._decidi(SCHEDA, "uguali_e_piu_veloce")
            else:
                self._decidi(PROCESSORE, "uguali_ma_non_piu_veloce")

    def _decidi(self, esito: str, motivo: str, dettaglio: str | None = None) -> None:
        self.esito = esito
        dati = {"chiave": self.chiave, "esito": esito, "motivo": motivo,
                "volte": self.volte,
                "secondi_processore": round(self.secondi_processore, 3),
                "secondi_scheda": round(self.secondi_scheda, 3)}
        if dettaglio:
            dati["dettaglio"] = dettaglio
        if self.rotture:
            dati["rotture"] = self.rotture
        registro.evento("volti.scheda", esito=registro.Parola(esito),
                        motivo=registro.Parola(motivo), volte=self.volte,
                        secondi_processore=dati["secondi_processore"],
                        secondi_scheda=dati["secondi_scheda"])
        _scrivi(self.posto, dati)
