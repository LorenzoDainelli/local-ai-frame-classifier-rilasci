from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[2]
if str(RADICE) not in sys.path:
    sys.path.insert(0, str(RADICE))

from strumenti.archivio_di_prova import assembla, campioni, dati_oi, dimensioni, misure

SEME = 20261221


def _carica(elenchi: Path):
    nomi = dati_oi.carica_nomi(elenchi)
    immagini = dati_oi.carica_immagini(elenchi)
    etichette = dati_oi.carica_etichette(elenchi, nomi)
    sagome = dati_oi.carica_sagome(elenchi, nomi)
    return nomi, immagini, etichette, sagome


def passo_dimensioni(argomenti) -> None:
    elenchi, cartella = Path(argomenti.elenchi), Path(argomenti.cartella)
    immagini = dati_oi.carica_immagini(elenchi)
    note = dimensioni.leggi_tutte(sorted(immagini), cartella / "dimensioni.json")
    print("dimensioni lette:", len(note), "su", len(immagini))


def passo_misura(argomenti) -> None:
    elenchi, cartella = Path(argomenti.elenchi), Path(argomenti.cartella)
    _, immagini, etichette, sagome = _carica(elenchi)
    note_dimensioni = json.loads((cartella / "dimensioni.json").read_text())
    taratura = campioni.campione_di_taratura(sorted(immagini), SEME)
    riserva = campioni.costruisci_riserva(immagini, etichette, sagome, note_dimensioni, SEME)
    piano = {"taratura": taratura, "riserva": riserva}
    cartella.mkdir(parents=True, exist_ok=True)
    (cartella / "piano_misure.json").write_text(json.dumps(piano))
    tutte = sorted(set(taratura) | {i for v in riserva.values() for i in v})
    print("da misurare:", len(tutte))
    note = misure.misura_tutte(tutte, cartella)
    print("misurate:", len(note))


def passo_assembla(argomenti) -> None:
    risultato = assembla.assembla(Path(argomenti.elenchi), Path(argomenti.cartella), SEME,
                                    argomenti.solo_salvate)
    assembla.scrivi(risultato, Path(argomenti.uscita))
    print("foto:", len(risultato["foto"]), "video:", len(risultato["video"]),
          "live:", len(risultato["live"]))


def principale() -> None:
    analizzatore = argparse.ArgumentParser()
    analizzatore.add_argument("passo", choices=["dimensioni", "misura", "assembla"])
    analizzatore.add_argument("--elenchi", required=True)
    analizzatore.add_argument("--cartella", required=True)
    analizzatore.add_argument("--uscita", default=str(RADICE / "officina" / "finto" / "pubblici.json"))
    analizzatore.add_argument("--solo-salvate", action="store_true")
    argomenti = analizzatore.parse_args()
    if argomenti.passo == "dimensioni":
        passo_dimensioni(argomenti)
    if argomenti.passo == "misura":
        passo_misura(argomenti)
    if argomenti.passo == "assembla":
        passo_assembla(argomenti)


if __name__ == "__main__":
    principale()
