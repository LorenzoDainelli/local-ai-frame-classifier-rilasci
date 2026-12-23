from __future__ import annotations

import threading
import time
from collections import deque

QUANTE_PAUSE = 12
CALMA = "aspetto qualche secondo di calma dopo l'ultimo gesto"
SEGUE = "una sagoma si sta ancora seguendo"
OCCUPATO = "sam risponde a un altro lavoro"
SCHEDA_DI = "la scheda ce l'ha"


class Diario:

    def __init__(self, orologio=time.monotonic, ora=time.strftime):
        self._orologio = orologio
        self._ora = ora
        self._lucchetto = threading.Lock()
        self._pause: deque[dict] = deque(maxlen=QUANTE_PAUSE)

    def comincia(self) -> None:
        adesso = self._orologio()
        with self._lucchetto:
            self._pause.append({"ora": self._ora("%H:%M:%S"), "da": adesso, "visto": adesso,
                                "finita": False, "motivi": {}})

    def segna(self, motivo: str) -> None:
        adesso = self._orologio()
        with self._lucchetto:
            if not self._pause or self._pause[-1]["finita"]:
                return
            pausa = self._pause[-1]
            pausa["motivi"][motivo] = pausa["motivi"].get(motivo, 0.0) + adesso - pausa["visto"]
            pausa["visto"] = adesso

    def finisci(self) -> None:
        with self._lucchetto:
            if self._pause:
                self._pause[-1].update(finita=True, visto=self._orologio())

    @property
    def aperta(self) -> bool:
        with self._lucchetto:
            return bool(self._pause) and not self._pause[-1]["finita"]

    def righe(self) -> list[str]:
        adesso = self._orologio()
        with self._lucchetto:
            pause = [{**p, "motivi": dict(p["motivi"])} for p in self._pause]
        fuori = []
        for p in reversed(pause):
            fine = p["visto"] if p["finita"] else adesso
            motivi = " · ".join(f"{m} {s:.0f} s" for m, s in
                                sorted(p["motivi"].items(), key=lambda voce: -voce[1]))
            fuori.append(f"  {p['ora']} · {fine - p['da']:.0f} s · "
                         f"{'finita' if p['finita'] else 'ancora aperta'} · {motivi or 'niente'}")
        return fuori


def motivo(al_clic, turno, seguono, calma: float) -> str:
    in_mano = al_clic.in_mano()
    if in_mano:
        return "sam: " + ", ".join(sorted({tipo for tipo, _ in in_mano}))
    if al_clic.da_quanto_fermo() < calma:
        return CALMA
    if seguono():
        return SEGUE
    if al_clic.occupato:
        return OCCUPATO
    return f"{SCHEDA_DI} {turno.chi.cosa if turno.chi is not None else 'nessuno'}"


def _del_seguito() -> list[str]:
    from officina.web import seguire, seguire_sagome

    seguitore = seguire_sagome.seguitore
    gira = "si" if seguitore.sta_girando() else "no"
    prepara = "si" if seguire.inseguitore.preparazione.sta_lavorando else "no"
    righe = [f"  seguito: gira {gira} · il video si prepara {prepara}"]
    for stato in seguitore.in_ballo():
        righe.append(f"  sagoma {stato.get('stato')} · {stato.get('fatti', 0)} di "
                     f"{stato.get('quanti', 0)} · attesa {stato.get('attesa') or 'no'}")
    return righe


def resoconto(diario: Diario, al_clic, turno) -> str:
    from officina.programma import finestra_ferma

    righe = ["pause della prova · ora · durata · perché"]
    righe += diario.righe() or ["  nessuna da quando il programma è aperto"]
    in_mano = [f"{tipo} da {secondi:.0f} s" for tipo, secondi in al_clic.in_mano()]
    righe.append(f"  adesso: scheda di {turno.chi.cosa if turno.chi is not None else 'nessuno'} · "
                 f"qualcuno aspetta {'si' if turno.qualcuno_aspetta else 'no'} · "
                 f"sam occupato {'si' if al_clic.occupato else 'no'} · "
                 f"in mano {', '.join(in_mano) or 'niente'}")
    righe += _del_seguito()
    if diario.aperta:
        righe.append("  cosa fanno i fili:")
        righe += [f"    {riga}" for riga in finestra_ferma.cosa_fanno_i_fili()]
    return "\n".join(righe)
