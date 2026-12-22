from __future__ import annotations

import argparse
import io
import zipfile
from pathlib import Path

from PIL import Image

from officina.descrittori import vettori
from officina.finto import prova_scatti, pubblici
from officina.ritocco import maschere

LATO = 512


def una(png: bytes, rotazione: int) -> bytes | None:
    numpy = vettori.numpy_o_spiega()
    with Image.open(io.BytesIO(png)) as aperta:
        intera = prova_scatti.raddrizza(aperta.convert("L"), rotazione)
    if max(intera.size) > LATO:
        intera.thumbnail((LATO, LATO), Image.Resampling.BOX)
    accesa = numpy.asarray(intera) >= 128
    if not accesa.any():
        return None
    righe, colonne = numpy.where(accesa.any(axis=1))[0], numpy.where(accesa.any(axis=0))[0]
    alto, basso, sinistra, destra = righe[0], righe[-1] + 1, colonne[0], colonne[-1] + 1
    return maschere.comprimi(accesa[alto:basso, sinistra:destra], (int(sinistra), int(alto)),
                             intera.width, intera.height)


def principale() -> int:
    parti = argparse.ArgumentParser()
    parti.add_argument("zip", type=Path)
    parti.add_argument("arrivo", type=Path)
    scelte = parti.parse_args()
    aperti: dict[str, zipfile.ZipFile] = {}
    quante = 0
    with zipfile.ZipFile(scelte.arrivo, "w", zipfile.ZIP_STORED) as fuori:
        for foto in sorted(pubblici.leggi()["foto"], key=lambda f: f["id"]):
            for sagoma in sorted(foto["sagome"], key=lambda s: s["file"]):
                nome = Path(sagoma["archivio"]).name
                if nome not in aperti:
                    aperti[nome] = zipfile.ZipFile(scelte.zip / nome)
                fatta = una(aperti[nome].read(sagoma["file"]), foto["rotazione"] or 0)
                if fatta is None:
                    print("vuota", sagoma["file"])
                    continue
                fuori.writestr(zipfile.ZipInfo(f"{foto['id']}/{sagoma['id_riquadro']}", (2026, 1, 1, 0, 0, 0)),
                               fatta)
                quante += 1
    print(quante, scelte.arrivo.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(principale())
