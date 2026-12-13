from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
ATTESA = 90.0
PASSI = ("importa", "torcia", "processo", "piattaforma")

FIGLIO = r"""
import os, sys, threading, time
sys.path.insert(0, {radice!r})
from officina.miglioria import stanza, stanza_accesa
entrata = stanza.entrata_tutta_mia() if {cura!r} == "con" else sys.stdin
stanza_accesa.Smistatore(entrata)
time.sleep(2)
passo = {passo!r}
if passo == "importa":
    from officina.miglioria import rete
    rete.chiudi()
    from officina.descrittori import torcia
    from officina.errori import ErroreOfficina
    from officina.miglioria import catena
    from officina.sicuro.dall_archivio import attento
    torcia.Freno(100)
elif passo == "torcia":
    import torch
    torch.zeros(1)
elif passo == "processo":
    import subprocess
    subprocess.run([sys.executable, "-c", "pass"], check=True)
else:
    import platform
    platform.uname()
    platform.machine()
os.write(1, b"fatto\n")
os._exit(0)
"""


def una(passo: str, cura: str) -> dict:
    codice = FIGLIO.format(radice=str(RADICE), cura=cura, passo=passo)
    inizio = time.perf_counter()
    figlio = subprocess.Popen([sys.executable, "-c", codice], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    riga: list[bytes] = []
    lettore = threading.Thread(target=lambda: riga.append(figlio.stdout.readline()),
                               daemon=True)
    lettore.start()
    lettore.join(ATTESA)
    secondi = round(time.perf_counter() - inizio, 1)
    finito = bool(riga) and riga[0].strip() == b"fatto"
    if figlio.poll() is None:
        figlio.kill()
    errore = b""
    try:
        _, errore = figlio.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        pass
    return {"passo": passo, "cura": cura, "esito": "fatto" if finito else "bloccato",
            "secondi": secondi, "errore": errore.decode("utf-8", "replace")[-400:]}


def main() -> int:
    esiti = [una(passo, cura) for cura in ("senza", "con") for passo in PASSI]
    for esito in esiti:
        print(f"{esito['cura']:6} {esito['passo']:12} {esito['esito']:9} {esito['secondi']} s")
        if esito["errore"].strip() and esito["esito"] != "fatto":
            print("   ", esito["errore"].strip().splitlines()[-1])
    Path("prova-entrata.json").write_text(json.dumps(esiti, indent=1), encoding="utf-8")
    return 0 if all(e["esito"] == "fatto" for e in esiti if e["cura"] == "con") else 1


if __name__ == "__main__":
    raise SystemExit(main())
