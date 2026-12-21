from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
PERCORSO = "officina/programma/novita.json"
SEGNO = re.compile(r"<!-- novita (\d+) -->")

MANCA = "Manca la voce delle novità per questa versione"


class NovitaSbagliate(Exception):
    pass


def numero_piu_alto(testo: str) -> int:
    try:
        voci = json.loads(testo)
        numeri = [voce["numero"] for voce in voci]
    except (ValueError, TypeError, KeyError) as errore:
        raise NovitaSbagliate("il file delle novità non si legge") from errore
    if not numeri or not all(isinstance(n, int) and not isinstance(n, bool) for n in numeri):
        raise NovitaSbagliate("il file delle novità non ha voci con un numero")
    return max(numeri)


def segno(numero: int) -> str:
    return f"<!-- novita {numero} -->"


def numero_pubblicato(note: str) -> int | None:
    trovati = SEGNO.findall(note)
    return int(trovati[-1]) if trovati else None


def controlla(file: Path, note_dell_ultimo: str) -> tuple[bool, list[str]]:
    adesso = numero_piu_alto(file.read_text(encoding="utf-8"))
    prima = numero_pubblicato(note_dell_ultimo)
    if prima is None:
        riga = (f"L'ultimo rilascio non dice quale voce delle novità aveva: passo, "
                f"e questa esce con la voce {adesso}.")
        return True, [riga]
    if adesso > prima:
        return True, [f"Voce delle novità {adesso}, l'ultimo rilascio aveva la {prima}."]
    riga = (f"{MANCA}: l'ultimo rilascio aveva già la voce {prima}; "
            f"aggiungi la voce {prima + 1} in {PERCORSO}.")
    return False, [riga]


def principale(argv: list[str] | None = None) -> int:
    scelte = argparse.ArgumentParser()
    scelte.add_argument("--file", default=str(RADICE / PERCORSO))
    scelte.add_argument("--note-dell-ultimo", default="")
    scelte.add_argument("--segno", action="store_true")
    detti = scelte.parse_args(argv)
    try:
        if detti.segno:
            print(segno(numero_piu_alto(Path(detti.file).read_text(encoding="utf-8"))))
            return 0
        note = Path(detti.note_dell_ultimo).read_text(encoding="utf-8") if detti.note_dell_ultimo else ""
        a_posto, righe = controlla(Path(detti.file), note)
    except (OSError, NovitaSbagliate) as errore:
        print(f"{MANCA}: {errore}", file=sys.stderr)
        return 1
    for riga in righe:
        print(riga, file=sys.stdout if a_posto else sys.stderr)
    return 0 if a_posto else 1


if __name__ == "__main__":
    sys.exit(principale())
