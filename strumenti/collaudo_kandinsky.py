from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ENTRATA = (256, 192)
VOLUTA = (1000, 750)
MINIMO_DB = 22.0
SOLO_SCHEDA = "requires BF16 CUDA autocast"


def _psnr(uno, altro) -> float:
    import numpy as np

    errore = np.mean((uno.astype(np.float64) - altro.astype(np.float64)) ** 2)
    return 99.0 if errore == 0 else round(10 * math.log10(255.0 ** 2 / errore), 2)


def _quadro():
    import numpy as np
    from PIL import Image

    larga, alta = ENTRATA
    y, x = np.mgrid[0:alta, 0:larga].astype(np.float32)
    rosso = 128 + 100 * np.sin(x / 9.0)
    verde = 128 + 100 * np.cos(y / 7.0)
    blu = 128 + 60 * np.sin((x + y) / 13.0)
    tela = np.stack([rosso, verde, blu], axis=-1)
    tela[60:130, 80:180] = (230, 190, 160)
    return Image.fromarray(np.clip(tela, 0, 255).astype(np.uint8))


def main() -> int:
    parti = argparse.ArgumentParser()
    parti.add_argument("--casa", required=True)
    parti.add_argument("--uscita", required=True)
    scelte = parti.parse_args()
    import numpy as np
    from PIL import Image

    from officina.miglioria import kandinsky, kandinsky_pesi

    detto: dict = {"ok": False}
    casa = Path(scelte.casa)
    try:
        inizio = time.monotonic()
        kandinsky_pesi.scarica(casa, al_passo=lambda testo: print(testo, flush=True))
        detto["scaricato_in_s"] = round(time.monotonic() - inizio, 1)
        detto["in_casa"] = kandinsky_pesi.e_in_casa(casa)

        motore = object.__new__(kandinsky.Kandinsky)
        motore.casa = kandinsky_pesi.dove(casa)
        motore._tubo = None
        quantization = motore._importa()
        import diffusers

        detto["diffusers"] = diffusers.__version__
        detto["fuori_posto"] = kandinsky.fuori_posto(motore.casa / kandinsky_pesi.CODICE)
        pesi = motore.casa / kandinsky_pesi.PESI
        import torch

        scheda = torch.cuda.is_available()
        inizio = time.monotonic()
        motore._tubo = quantization.load_quantized_pipeline(
            str(pesi), pesi / kandinsky_pesi.TRASFORMATORE, "cuda" if scheda else "cpu")
        detto["caricato_in_s"] = round(time.monotonic() - inizio, 1)
        base = (detto["in_casa"] and not detto["fuori_posto"]
                and detto["diffusers"] == kandinsky_pesi.VERSIONE_DIFFUSERS)
        detto["fattore"] = kandinsky.fattore(*ENTRATA, *VOLUTA)
        piccola = _quadro()
        if not scheda:
            detto["solo_scheda"] = bool(
                motore._tubo.transformer.config.baked_visual_modulation)
            try:
                motore.foto(piccola, *VOLUTA)
                detto["rifiuta_il_processore"] = False
            except ValueError as rifiuto:
                detto["rifiuta_il_processore"] = SOLO_SCHEDA in str(rifiuto)
            detto["ok"] = (base and detto["fattore"] == 4 and detto["solo_scheda"]
                           and detto["rifiuta_il_processore"])
            return 0 if detto["ok"] else 1
        inizio = time.monotonic()
        grande = motore.foto(piccola, *VOLUTA)
        detto["migliorata_in_s"] = round(time.monotonic() - inizio, 1)
        detto["misura"] = list(grande.size)
        semplice = piccola.resize(VOLUTA, Image.Resampling.LANCZOS)
        fatta = np.asarray(grande.convert("RGB"))
        detto["psnr_contro_lanczos"] = _psnr(fatta, np.asarray(semplice))
        detto["media"] = round(float(fatta.mean()), 2)
        detto["ok"] = (base and detto["misura"] == list(VOLUTA) and detto["fattore"] == 4
                       and detto["psnr_contro_lanczos"] >= MINIMO_DB)
    except Exception as errore:
        detto["errore"] = f"{type(errore).__name__}: {errore}"
        raise
    finally:
        Path(scelte.uscita).write_text(json.dumps(detto, indent=1), encoding="utf-8")
        print(json.dumps(detto, indent=1), flush=True)
    return 0 if detto["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
