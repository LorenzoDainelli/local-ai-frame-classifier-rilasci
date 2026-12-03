from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "officina" / "web"
TAVOLOZZA = WEB / "statici" / "css" / "fondamenta.css"
DISEGNI = {"fotina_scene.js", "_icone.html"}
ESADECIMALE = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3,8}\b(?!;)")
CHIARO = re.compile(r"rgba?\(\s*255\s*,\s*255\s*,\s*255|rgb\(\s*255\s+255\s+255")
RIPIEGO = re.compile(r"var\(--[\w-]+,\s*(#|rgb)")
NERO_PER_MASCHERE = re.compile(r"#000\b(?=[ ,])")


def _fogli():
    for cartella, estensioni in ((WEB / "templates", (".html",)),
                                 (WEB / "statici" / "css", (".css",)),
                                 (WEB / "statici" / "js", (".js",))):
        for foglio in sorted(cartella.rglob("*")):
            if (foglio.suffix in estensioni and foglio != TAVOLOZZA and foglio.name not in DISEGNI
                    and "terzi" not in foglio.parts):
                yield foglio


def test_i_colori_vengono_tutti_dalla_tavolozza_comune():
    fuori = []
    for foglio in _fogli():
        for numero, riga in enumerate(foglio.read_text(encoding="utf-8").splitlines(), 1):
            pulita = NERO_PER_MASCHERE.sub("", riga)
            if "fillStyle = \"#000\"" in riga:
                continue
            for trovato in (*ESADECIMALE.findall(pulita), *CHIARO.findall(riga), *RIPIEGO.findall(riga)):
                fuori.append(f"{foglio.relative_to(WEB)}:{numero}: {trovato}")
    assert not fuori, "\n".join(fuori)


def test_la_tavolozza_ha_i_colori_per_le_foto():
    testo = TAVOLOZZA.read_text(encoding="utf-8")
    for nome in ("--palco", "--su-foto", "--velo-foto", "--sagoma", "--bene", "--attenzione"):
        assert re.search(rf"{nome}:\s", testo), nome
