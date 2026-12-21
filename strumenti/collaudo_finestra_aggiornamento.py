from __future__ import annotations

import argparse
import base64
import io
import json
import subprocess
import sys
import time
from pathlib import Path

LARGO = 520
ALTO = 340
QUOTA_DEL_FONDO = 0.7
PUNTI_DI_ACCENTO = 20
OGNI = 0.25
FOTO_OGNI = 1.5
FOTO_MASSIME = 30
ATTESA = 600
VERSIONE = "2.0.0-beta.999"


def colore(testo: str) -> tuple[int, int, int]:
    return int(testo[0:2], 16), int(testo[2:4], 16), int(testo[4:6], 16)


def conta(immagine, fondo: tuple[int, int, int], accento: tuple[int, int, int]) -> tuple[int, int]:
    colori = immagine.convert("RGB").getcolors(maxcolors=1 << 24) or []
    quanti = {valore: numero for numero, valore in colori}
    return quanti.get(fondo, 0), quanti.get(accento, 0)


def ritaglio(immagine, fondo: tuple[int, int, int]) -> str:
    from PIL import ImageChops

    rgb = immagine.convert("RGB")
    tinta = rgb.copy()
    tinta.paste(fondo, (0, 0, rgb.width, rgb.height))
    uguali = ImageChops.difference(rgb, tinta).convert("L").point(lambda v: 255 if v == 0 else 0)
    riquadro = uguali.getbbox()
    if riquadro is None:
        return ""
    sinistra, alto, destra, basso = riquadro
    pezzo = rgb.crop((max(0, sinistra - 12), max(0, alto - 12),
                      min(rgb.width, destra + 12), min(rgb.height, basso + 12)))
    uscita = io.BytesIO()
    pezzo.save(uscita, format="PNG", optimize=True)
    return base64.b64encode(uscita.getvalue()).decode("ascii")


def guarda(installatore: Path, colori: str, nome: str, uscita: Path) -> dict:
    from PIL import ImageGrab

    tavolozza = colori.split(",")
    fondo, accento = colore(tavolozza[0]), colore(tavolozza[5])
    uscita.mkdir(parents=True, exist_ok=True)
    giro = subprocess.Popen([str(installatore), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                             "/RIAPRI=0", f"/COLORI={colori}", f"/VERSIONE={VERSIONE}",
                             f"/LOG={uscita / (nome + '.log')}"])
    inizio = time.monotonic()
    misure: list[dict] = []
    ultima_foto = -FOTO_OGNI
    foto = 0
    migliore_immagine = None
    migliore_fondo = -1
    while giro.poll() is None and time.monotonic() - inizio < ATTESA:
        immagine = ImageGrab.grab()
        adesso = time.monotonic() - inizio
        di_fondo, di_accento = conta(immagine, fondo, accento)
        misure.append({"secondi": round(adesso, 2), "fondo": di_fondo, "accento": di_accento})
        vestita = di_fondo >= QUOTA_DEL_FONDO * LARGO * ALTO
        if vestita and di_fondo >= migliore_fondo and adesso > 2 * FOTO_OGNI:
            migliore_immagine, migliore_fondo = immagine, di_fondo
        if vestita and adesso - ultima_foto >= FOTO_OGNI and foto < FOTO_MASSIME:
            immagine.save(uscita / f"{nome}-{foto:02d}.png")
            ultima_foto = adesso
            foto += 1
        time.sleep(OGNI)
    if giro.poll() is None:
        giro.kill()
    registro = uscita / (nome + ".log")
    if registro.is_file():
        print(f"----- registro dell'installatore, {nome}")
        print("\n".join(registro.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]))
    if migliore_immagine is not None:
        print(f"----- foto {nome} inizio")
        print(ritaglio(migliore_immagine, fondo))
        print(f"----- foto {nome} fine")
    migliore = max(misure, key=lambda m: m["fondo"], default={"fondo": 0, "accento": 0})
    return {
        "nome": nome,
        "codice": giro.returncode,
        "secondi": round(time.monotonic() - inizio, 1),
        "misure": len(misure),
        "foto": foto,
        "migliore": migliore,
        "vestita": migliore["fondo"] >= QUOTA_DEL_FONDO * LARGO * ALTO
        and migliore["accento"] >= PUNTI_DI_ACCENTO,
    }


def main(argomenti: list[str] | None = None) -> int:
    lettore = argparse.ArgumentParser()
    lettore.add_argument("installatore", type=Path)
    lettore.add_argument("uscita", type=Path)
    lettore.add_argument("--tavolozza", action="append", required=True,
                         help="nome=colori, con i sette colori separati da virgole")
    detti = lettore.parse_args(argomenti)
    esiti = []
    for voce in detti.tavolozza:
        nome, colori = voce.split("=", 1)
        esiti.append(guarda(detti.installatore, colori, nome, detti.uscita))
    (detti.uscita / "esito.json").write_text(json.dumps(esiti, indent=2), encoding="utf-8")
    for esito in esiti:
        print(f"{esito['nome']}: codice {esito['codice']}, {esito['secondi']} s, "
              f"{esito['foto']} foto, fondo {esito['migliore']['fondo']}, "
              f"accento {esito['migliore']['accento']}, vestita {esito['vestita']}")
    return 0 if all(e["codice"] == 0 and e["vestita"] for e in esiti) else 1


if __name__ == "__main__":
    sys.exit(main())
