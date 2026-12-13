from __future__ import annotations

import sys
import time
from pathlib import Path

from PIL import Image

from officina.errori import ErroreOfficina
from officina.miglioria import cuciture, kandinsky_pesi, scaricamento

NOME = "kandinsky"
FATTORI = (1, 2, 4)
PEZZO = 1024
SOVRAPPOSTO = 0.25
GIRO = 3
LIBRERIE = ("diffusers", kandinsky_pesi.PACCHETTO)


class MancaKandinsky(ErroreOfficina):
    codice = "motore_mancante"
    senza_nomi = True


class SoloFoto(ErroreOfficina):
    codice = "solo_foto"
    senza_nomi = True


def fattore(larghezza: int, altezza: int, verso_l: int, verso_a: int) -> int:
    for volte in FATTORI:
        if larghezza * volte >= verso_l and altezza * volte >= verso_a:
            return volte
    return FATTORI[-1]


def _codice_cuda(errore: BaseException) -> int | None:
    codice = getattr(errore, "error_code", None)
    return codice if type(codice) is int else None


def finita_la_scheda(errore: BaseException) -> bool:
    testo = str(errore).lower()
    return (type(errore).__name__ == "OutOfMemoryError" or _codice_cuda(errore) == 2
            or ("cuda" in testo and "out of memory" in testo)
            or "cublas_status_alloc_failed" in testo)


def da_ripiegare(errore: BaseException) -> bool:
    return isinstance(errore, MancaKandinsky) or finita_la_scheda(errore)


def _di_queste(nome: str) -> bool:
    return any(nome == libreria or nome.startswith(libreria + ".") for libreria in LIBRERIE)


def via_le_vecchie() -> None:
    for nome in [nome for nome in sys.modules if _di_queste(nome)]:
        del sys.modules[nome]


def fuori_posto(codice: Path) -> list[str]:
    radice = codice.resolve()
    fuori = []
    for nome, modulo in list(sys.modules.items()):
        if not _di_queste(nome):
            continue
        file = getattr(modulo, "__file__", None)
        if file and radice not in Path(file).resolve().parents:
            fuori.append(nome)
    return fuori


class Kandinsky:

    nome = NOME
    versione = f"imagesr2-q8-{kandinsky_pesi.COMMIT[:7]}-giro{GIRO}"
    resta_acceso = True
    sovrapposto = SOVRAPPOSTO

    def __init__(self, cartella_modelli: str | None = None, **_opzioni) -> None:
        if not cartella_modelli or not kandinsky_pesi.e_in_casa(Path(cartella_modelli)):
            raise MancaKandinsky("Kandinsky non è ancora stato scaricato.")
        self.casa = kandinsky_pesi.dove(Path(cartella_modelli))
        self._tubo = None
        self.caricato_in = 0.0
        self.cuciture: dict | None = None

    def _importa(self):
        motivo = kandinsky_pesi.motivo_del_codice_diverso(self.casa)
        if motivo is not None:
            raise MancaKandinsky(scaricamento.spiega_il_codice_diverso(motivo, "Kandinsky"))
        codice = self.casa / kandinsky_pesi.CODICE
        via_le_vecchie()
        sys.path.insert(0, str(codice))
        try:
            with scaricamento.senza_scrivere_bytecode():
                from kandinsky_image_sr import quantization
        finally:
            try:
                sys.path.remove(str(codice))
            except ValueError:
                pass
        if fuori_posto(codice):
            via_le_vecchie()
            raise MancaKandinsky(
                "Nel computer c'è un'altra libreria che prende il posto di quella di "
                "Kandinsky: per sicurezza non lo uso.")
        return quantization

    def _carica(self):
        if self._tubo is not None:
            return self._tubo
        import torch

        if not torch.cuda.is_available():
            raise MancaKandinsky("Kandinsky ha bisogno della scheda video.")
        partito = time.monotonic()
        quantization = self._importa()
        pesi = self.casa / kandinsky_pesi.PESI
        self._tubo = quantization.load_quantized_pipeline(
            str(pesi), pesi / kandinsky_pesi.TRASFORMATORE, "cuda")
        self.caricato_in = round(time.monotonic() - partito, 1)
        return self._tubo

    def foto(self, immagine: Image.Image, larghezza: int, altezza: int) -> Image.Image:
        import numpy as np
        import torch

        tubo = self._carica()
        sorgente = immagine.convert("RGB")
        volte = fattore(sorgente.width, sorgente.height, larghezza, altezza)
        with torch.inference_mode():
            uscita = tubo(sorgente, upscale_factor=volte, tile_size=PEZZO, overlap=self.sovrapposto,
                          output_type="np").images[0]
        quadro = (np.clip(uscita, 0.0, 1.0) * 255.0).round().astype(np.uint8)
        grande = Image.fromarray(quadro)
        if grande.size != (larghezza, altezza):
            grande = grande.resize((larghezza, altezza), Image.Resampling.LANCZOS)
        self.cuciture = cuciture.misura(sorgente, grande, volte, PEZZO, self.sovrapposto)
        return grande

    def video(self, quadri, larghezza: int, altezza: int):
        raise SoloFoto("Kandinsky migliora solo le foto.")

    def spegni(self) -> None:
        self._tubo = None
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass


__all__ = ["Kandinsky", "MancaKandinsky", "fattore", "fuori_posto", "via_le_vecchie"]
