from __future__ import annotations

import argparse
import io
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gara_volti as gv

DEPOSITO = "gaunernst/face-recognition-eval"
PROVE = gv.PROVE
OGNI_SPECCHIO = 3
RIFLESSI = ("specchio", "specchio piccolo", "specchio buio", "specchio sfocato",
            "specchio difficile")
GRUPPO = 32
PASSO = 0.01


def rifletti(foto, come: str, seme: int):
    import numpy
    from PIL import Image, ImageFilter, ImageOps

    girata = ImageOps.mirror(foto)
    if come == "specchio":
        return girata
    if come == "specchio piccolo":
        return girata.resize((28, 28), Image.BILINEAR).resize((112, 112), Image.BICUBIC)
    if come == "specchio buio":
        caso = numpy.random.default_rng(seme)
        pixel = numpy.asarray(girata, dtype=numpy.float32) * 0.25
        pixel = pixel + caso.normal(0.0, 8.0, pixel.shape)
        return Image.fromarray(pixel.clip(0, 255).astype(numpy.uint8))
    if come == "specchio sfocato":
        return girata.filter(ImageFilter.GaussianBlur(2.0))
    piccola = girata.resize((40, 40), Image.BILINEAR).resize((112, 112), Image.BICUBIC)
    pixel = numpy.asarray(piccola, dtype=numpy.float32) * 0.4
    dentro = io.BytesIO()
    Image.fromarray(pixel.clip(0, 255).astype(numpy.uint8)).save(dentro, "JPEG", quality=25)
    dentro.seek(0)
    return Image.open(dentro).convert("RGB")


def coppie_del_pezzo(quante: int, pezzo: int, pezzi: int) -> list[int]:
    return list(range(pezzo - 1, quante, pezzi))


def prendi(cartella: Path) -> dict[str, Path]:
    from huggingface_hub import HfApi, hf_hub_download

    revisione = HfApi().dataset_info(DEPOSITO).sha
    print("DEPOSITO", DEPOSITO, revisione, flush=True)
    fuori = {}
    for prova in PROVE:
        fuori[prova] = Path(hf_hub_download(DEPOSITO, f"{prova}.bin", repo_type="dataset",
                                            revision=revisione, cache_dir=str(cartella)))
    return fuori


def gareggia(scelti) -> int:
    import numpy

    file = prendi(Path(scelti.cartella))
    percorso, da_dove = gv._modello("ada")
    modello = gv.Riconosce(percorso)
    esito = {"modello": da_dove, "pezzo": scelti.pezzo, "prove": {}}
    inizio = time.monotonic()
    for prova, dove in file.items():
        immagini, uguali = gv.leggi_la_prova(dove)
        mie = coppie_del_pezzo(len(uguali), scelti.pezzo, scelti.pezzi)
        stesse, diverse = [], []
        riflessi = {come: [] for come in RIFLESSI}
        for principio in range(0, len(mie), GRUPPO // 2):
            gruppo = mie[principio:principio + GRUPPO // 2]
            foto = [gv._foto(immagini[2 * n + lato]) for n in gruppo for lato in (0, 1)]
            v = modello.vettori(foto, False)
            simili = numpy.sum(v[0::2] * v[1::2], axis=1).tolist()
            for n, simile in zip(gruppo, simili, strict=True):
                (stesse if uguali[n] else diverse).append(round(simile, 5))
            scelte = [k for k, n in enumerate(gruppo) if n % OGNI_SPECCHIO == 0]
            if not scelte:
                continue
            for come in RIFLESSI:
                altre = [rifletti(foto[2 * k], come, gruppo[k]) for k in scelte]
                w = modello.vettori(altre, False)
                riflessi[come].extend(round(float(x), 5) for x in numpy.sum(
                    v[[2 * k for k in scelte]] * w, axis=1))
        esito["prove"][prova] = {"stessa persona": stesse, "persone diverse": diverse,
                                 **riflessi}
        print(prova, "fatta in", round((time.monotonic() - inizio) / 60, 1), "min",
              flush=True)
    Path(scelti.uscita).write_text(json.dumps(esito, ensure_ascii=False) + "\n",
                                   encoding="utf-8")
    return 0


def unisci(pezzi: list[dict]) -> dict:
    tutto: dict = {"pezzi": len(pezzi), "modello": pezzi[0]["modello"] if pezzi else "",
                   "prove": {}}
    for pezzo in pezzi:
        for prova, gruppi in pezzo["prove"].items():
            dentro = tutto["prove"].setdefault(prova, {})
            for nome, valori in gruppi.items():
                dentro.setdefault(nome, []).extend(valori)
    return tutto


def soglia_sicura(diverse: list[float]) -> float:
    import math

    return round(math.floor(max(diverse) / PASSO + 1) * PASSO, 2)


def sopra(valori: list[float], soglia: float) -> str:
    if not valori:
        return "—"
    quanti = sum(1 for v in valori if v >= soglia)
    return f"{100 * quanti / len(valori):.1f}% ({quanti}/{len(valori)})"


def resoconto(tutto: dict) -> tuple[str, dict]:
    import statistics

    diverse = [v for g in tutto["prove"].values() for v in g["persone diverse"]]
    soglia = soglia_sicura(diverse)
    nomi = ("stessa persona", *RIFLESSI)
    righe = ["# Gara dello specchio (coppie pubbliche controllate, AdaFace del programma)", "",
             f"Modello: {tutto['modello']}. Pezzi: {tutto['pezzi']}.", "",
             (f"Coppie di persone diverse: {len(diverse)}, la più somigliante a "
              f"{max(diverse):.3f}. Soglia sicura (nessuna coppia diversa la raggiunge): "
              f"**{soglia:.2f}**."), "",
             "## Quanti volti della stessa persona superano la soglia", "",
             "| prova | " + " | ".join(nomi) + " | persone diverse sopra |",
             "|---|" + "---|" * (len(nomi) + 1)]
    for prova, gruppi in tutto["prove"].items():
        righe.append(f"| {prova} | " + " | ".join(sopra(gruppi.get(n, []), soglia)
                                                  for n in nomi)
                     + f" | {sopra(gruppi['persone diverse'], soglia)} |")
    righe += ["", "## Le somiglianze in mezzo (mediana e il 99° delle diverse)", "",
              "| prova | diverse 99° | diverse massima | " + " | ".join(
                  f"{n} mediana" for n in nomi) + " |",
              "|---|---|---|" + "---|" * len(nomi)]
    for prova, gruppi in tutto["prove"].items():
        ordinate = sorted(gruppi["persone diverse"])
        novantanove = ordinate[min(len(ordinate) - 1, int(0.99 * len(ordinate)))]
        righe.append(f"| {prova} | {novantanove:.3f} | {ordinate[-1]:.3f} | " + " | ".join(
            f"{statistics.median(gruppi[n]):.3f}" if gruppi.get(n) else "—" for n in nomi)
            + " |")
    return "\n".join(righe) + "\n", {"soglia": soglia, "massima_diversa": max(diverse)}


def main() -> int:
    argomenti = argparse.ArgumentParser()
    argomenti.add_argument("--cartella")
    argomenti.add_argument("--uscita", required=True)
    argomenti.add_argument("--pezzo", type=int, default=1)
    argomenti.add_argument("--pezzi", type=int, default=1)
    argomenti.add_argument("--unisci")
    scelti = argomenti.parse_args()
    if scelti.unisci:
        pezzi = [json.loads(p.read_text(encoding="utf-8"))
                 for p in sorted(Path(scelti.unisci).rglob("*.json"))]
        testo, numeri = resoconto(unisci(pezzi))
        Path(scelti.uscita).write_text(testo, encoding="utf-8")
        Path(scelti.uscita).with_suffix(".json").write_text(
            json.dumps(numeri, indent=2) + "\n", encoding="utf-8")
        return 0
    return gareggia(scelti)


if __name__ == "__main__":
    raise SystemExit(main())
