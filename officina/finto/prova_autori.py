from __future__ import annotations

from pathlib import Path

TESTA = """Archivio di prova: autori e licenze

Le foto vengono da Open Images, i video da Wikimedia Commons. Ogni voce dice titolo, autore,
licenza e la pagina dell'originale. Per l'archivio di prova le foto sono state raddrizzate,
ridimensionate e salvate come scatti di iPhone con date, luoghi e telefoni inventati; i video
sono stati convertiti, e da alcuni è stato preso un pezzo per farne una Live Photo.
Le annotazioni (riquadri, etichette e sagome) sono di Open Images, licenza CC BY 4.0, e qui sono
state girate e rimpicciolite: https://storage.googleapis.com/openimages/web/index.html
"""


def testo(elenco: dict) -> str:
    righe = [TESTA, f"FOTO ({len(elenco['foto'])})", ""]
    righe += [_riga(f["titolo"], f["autore"], f["licenza"], f["url_licenza"], f["pagina"])
              for f in elenco["foto"]]
    righe += ["", f"VIDEO ({len(elenco['video'])})", ""]
    righe += [_riga(v["titolo_file"], v["autore"], v["licenza"], v["url_licenza"], v["pagina"])
              for v in elenco["video"]]
    return "\n".join(righe) + "\n"


def _riga(titolo, autore, licenza, url_licenza, pagina) -> str:
    return (f"- {' '.join(str(titolo or 'senza titolo').split())} · "
            f"{' '.join(str(autore or 'autore non indicato').split())} · "
            f"{licenza or ''} {url_licenza or ''} · {pagina}")


def scrivi(prova: Path, elenco: dict) -> Path:
    foglio = Path(prova) / "autori.txt"
    nuovo = testo(elenco)
    if not foglio.exists() or foglio.read_text(encoding="utf-8") != nuovo:
        foglio.write_text(nuovo, encoding="utf-8")
    return foglio
