from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

from officina import registro
from officina.programma import carta

OGNI_QUANTO = 2.0
FERMA_DA = 2.0
OCCHIATA = 0.5
RISCRIVE_OGNI = 5.0
OLTRE_DORMIVA = 120.0
QUANTE_NE_TIENE = 5
FILI_AL_MASSIMO = 25
PASSI_PER_FILO = 5
_file = threading.RLock()


def file_delle_ferme() -> Path:
    return carta.casa() / "finestra_ferma.json"


def lette() -> list[dict]:
    try:
        with _file:
            dentro = json.loads(file_delle_ferme().read_text(encoding="utf-8"))
        return [v for v in dentro if isinstance(v, dict)] if isinstance(dentro, list) else []
    except (OSError, ValueError):
        return []


def cosa_fanno_i_fili() -> list[str]:
    nomi = {filo.ident: filo.name for filo in threading.enumerate()}
    mio = threading.get_ident()
    fuori = []
    for numero, quadro in list(sys._current_frames().items()):
        nome = nomi.get(numero, "senza nome")
        if numero == mio or nome.startswith("finestra-ferma"):
            continue
        passi = []
        while quadro is not None and len(passi) < PASSI_PER_FILO:
            passi.append(f"{Path(quadro.f_code.co_filename).stem}.{quadro.f_code.co_name}:"
                         f"{quadro.f_lineno}")
            quadro = quadro.f_back
        fuori.append(f"{nome}: {' < '.join(passi)}")
    return sorted(fuori)[:FILI_AL_MASSIMO]


def resoconto() -> str:
    ferme = lette()
    if not ferme:
        return "Finestra ferma: mai, da quando si misura."
    fuori = ["Finestra ferma (non rispondeva nemmeno a X e –) · quando · secondi"]
    for voce in reversed(ferme):
        coda = "" if voce.get("finita") else " o più, poi il programma è stato chiuso"
        fuori.append(f"{voce.get('quando')} · {voce.get('secondi')}{coda}"
                     + (" · fermo tutto il programma, non solo la finestra (o il computer dormiva)"
                        if voce.get("tutto_fermo") else ""))
        fuori += [f"  {riga}" for riga in voce.get("fili") or []]
    return "\n".join(fuori)


class Guardia:

    def __init__(self, tocca, ogni: float = OGNI_QUANTO, ferma_da: float = FERMA_DA,
                 occhiata: float = OCCHIATA):
        self._tocca = tocca
        self._ogni, self._ferma_da, self._occhiata = ogni, ferma_da, occhiata
        self._fermo = threading.Event()
        self._lucchetto = threading.Lock()
        self._dal: float | None = None
        self._voce: dict | None = None

    def parti(self) -> None:
        for nome, lavoro in (("finestra-ferma-bussa", self._bussa),
                             ("finestra-ferma-guarda", self._guarda)):
            threading.Thread(target=lavoro, name=nome, daemon=True).start()

    def ferma(self) -> None:
        self._fermo.set()

    def _bussa(self) -> None:
        while not self._fermo.wait(self._ogni):
            partita = time.monotonic()
            with self._lucchetto:
                self._dal = partita
            try:
                self._tocca()
            except (AttributeError, RuntimeError, OSError) as guasto:
                registro.avviso("programma.finestra_non_toccata",
                                **registro.dove_si_e_rotto(guasto))
            with self._lucchetto:
                self._dal = None
                voce, self._voce = self._voce, None
                if voce is not None:
                    voce["secondi"] = round(time.monotonic() - partita, 1)
                    voce["finita"] = True
                    self._scrivi(voce)
            if voce is not None:
                registro.avviso("programma.finestra_ferma", secondi=voce["secondi"])

    def _guarda(self) -> None:
        prima = time.monotonic()
        scritta = 0.0
        while not self._fermo.wait(self._occhiata):
            adesso = time.monotonic()
            saltati, prima = adesso - prima - self._occhiata, adesso
            if saltati >= self._ferma_da:
                if saltati < OLTRE_DORMIVA:
                    with self._lucchetto:
                        self._scrivi({"quando": time.strftime("%Y-%m-%d %H:%M:%S"),
                                      "secondi": round(saltati, 1), "finita": True,
                                      "fili": cosa_fanno_i_fili(), "tutto_fermo": True})
                continue
            with self._lucchetto:
                if self._dal is None or adesso - self._dal < self._ferma_da:
                    continue
                if self._voce is None:
                    self._voce = {"quando": time.strftime("%Y-%m-%d %H:%M:%S"),
                                  "finita": False, "fili": cosa_fanno_i_fili()}
                elif adesso - scritta < RISCRIVE_OGNI:
                    continue
                self._voce["secondi"] = round(adesso - self._dal, 1)
                self._scrivi(self._voce)
                scritta = adesso

    def _scrivi(self, voce: dict) -> None:
        with _file:
            altre = [v for v in lette() if v.get("quando") != voce["quando"]]
            try:
                file_delle_ferme().write_text(
                    json.dumps([*altre, voce][-QUANTE_NE_TIENE:], ensure_ascii=False),
                    encoding="utf-8")
            except OSError:
                pass
