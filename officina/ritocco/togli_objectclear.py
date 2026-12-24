from __future__ import annotations

import functools
from pathlib import Path

from PIL import Image

from officina.ritocco import pesi_gara
from officina.ritocco.togli_effecterase import (
    LARGHEZZA,
    MEDIA,
    VISTA,
    parola_dell_oggetto,
)
from officina.ritocco.togli_wan import MancaWan

REPO = "jixin0101/ObjectClear"
FRASE = "remove the instance of object"
PAROLA_OGGETTO = 5
PASSI = 20
GUIDA = 2.5
SEME = 42
LATO_CORTO = 512
MULTIPLO = 16


def misura(larga: int, alta: int) -> tuple[int, int]:
    if min(larga, alta) >= LATO_CORTO:
        if larga < alta:
            larga, alta = LATO_CORTO, int(alta * LATO_CORTO / larga)
        else:
            larga, alta = int(larga * LATO_CORTO / alta), LATO_CORTO
    return tuple((lato + MULTIPLO - 1) // MULTIPLO * MULTIPLO for lato in (larga, alta))


@functools.lru_cache(maxsize=1)
def _catena():
    from diffusers import StableDiffusionXLInpaintPipeline

    class Catena(StableDiffusionXLInpaintPipeline):

        def prepare_latents(self, *dati, **opzioni):
            self._intera = opzioni["image"]
            avuti = super().prepare_latents(*dati, **{**opzioni, "return_image_latents": True})
            self._rumore, self._pulita = avuti[1], avuti[2]
            return avuti if opzioni.get("return_image_latents") else avuti[:2]

        def prepare_mask_latents(self, mask, _coperta, *dati, **opzioni):
            pronta, latenti = super().prepare_mask_latents(mask, self._intera, *dati, **opzioni)
            self._buco = pronta[:1]
            return pronta, latenti

        def tieni_il_resto(self, latenti):
            import torch

            dopo = torch.tensor([self.scheduler.timesteps[1]])
            fuori = self.scheduler.add_noise(self._pulita, self._rumore, dopo)
            return (1 - self._buco) * fuori + self._buco * latenti

    return Catena


def guarda(occhio, immagine, maschera):
    import torch
    from torch.nn.functional import interpolate

    solo = immagine * (maschera > 0.5)
    vista = interpolate(solo, (VISTA, VISTA), mode="bilinear", antialias=True)
    media = torch.tensor(MEDIA).view(1, 3, 1, 1).to(vista)
    larghezza = torch.tensor(LARGHEZZA).view(1, 3, 1, 1).to(vista)
    return occhio(pixel_values=((vista - media) / larghezza).to(occhio.dtype)).image_embeds


def togli_l_oggetto(catena, occhio, unione: dict, frasi: tuple, immagine: Image.Image,
                    maschera: Image.Image, passi: int, seme, al_passo) -> Image.Image:
    si, no, si_corta, no_corta = frasi
    larga, alta = immagine.size
    pixel = catena.image_processor.preprocess(immagine, height=alta, width=larga).to(si.device)
    buco = catena.mask_processor.preprocess(maschera, height=alta, width=larga).to(si.device)
    visto = guarda(occhio, pixel.float(), buco)
    si = si.clone()
    si[:, PAROLA_OGGETTO] = parola_dell_oggetto(unione, visto.to(si.dtype), "")

    def dopo(_catena, numero, _tempo, dati):
        al_passo()
        return {"latents": catena.tieni_il_resto(dati["latents"])} if numero == 0 else {}

    return catena(
        prompt_embeds=si, negative_prompt_embeds=no, pooled_prompt_embeds=si_corta,
        negative_pooled_prompt_embeds=no_corta, image=immagine, mask_image=maschera,
        width=larga, height=alta, strength=1.0, num_inference_steps=passi, guidance_scale=GUIDA,
        generator=seme, callback_on_step_end=dopo).images[0]


def apri_la_catena(radice: Path, tipo):
    catena = _catena().from_pretrained(str(radice), torch_dtype=tipo, variant="fp16",
                                       add_watermarker=False, local_files_only=True)
    catena.set_progress_bar_config(disable=True)
    return catena


class ObjectClear:

    nome = "objectclear"
    versione = f"{PASSI}passi-1"
    lato = 1024

    def __init__(self, cartella_modelli: str | None = None, **_opzioni) -> None:
        if not cartella_modelli or not pesi_gara.e_in_casa(Path(cartella_modelli), self.nome):
            raise MancaWan("Questo modello per togliere non è ancora stato scaricato.")
        self.radice = pesi_gara.dove(Path(cartella_modelli), REPO)
        self.fermati = lambda: False
        self._pronto = None

    def _carica(self) -> None:
        import torch
        from safetensors.torch import load_file
        from transformers import CLIPVisionModelWithProjection

        if self._pronto is not None:
            return
        if not torch.cuda.is_available():
            raise MancaWan("Per togliere cose dalle foto serve la scheda video.")
        catena = apri_la_catena(self.radice, torch.float16)
        for lettore in (catena.text_encoder, catena.text_encoder_2):
            lettore.to("cuda")
        frasi = catena.encode_prompt(FRASE, device="cuda")
        catena.register_modules(text_encoder=None, text_encoder_2=None)
        occhio = CLIPVisionModelWithProjection.from_pretrained(
            str(self.radice / "image_prompt_encoder"), variant="fp16", dtype=torch.float32,
            local_files_only=True).to("cuda").eval()
        unione = load_file(str(self.radice / "postfuse_module" / "model.fp16.safetensors"))
        self._pronto = catena.to("cuda"), occhio, unione, frasi

    def _se_fermato(self) -> None:
        from officina.ritocco.pellicola import Fermato

        if self.fermati():
            raise Fermato()

    def togli(self, immagine: Image.Image, maschera: Image.Image) -> Image.Image:
        if not maschera.getbbox():
            return immagine.convert("RGB")
        import torch

        misure = misura(*immagine.size)
        with torch.inference_mode():
            self._carica()
            catena, occhio, unione, frasi = self._pronto
            fatta = togli_l_oggetto(
                catena, occhio, unione, frasi,
                immagine.convert("RGB").resize(misure, Image.Resampling.BICUBIC),
                maschera.convert("L").resize(misure, Image.Resampling.NEAREST), PASSI,
                torch.Generator("cuda").manual_seed(SEME), self._se_fermato)
        return fatta.resize(immagine.size, Image.Resampling.LANCZOS)

    def spegni(self) -> None:
        import gc
        import sys

        self._pronto = None
        gc.collect()
        torch = sys.modules.get("torch")
        if torch is not None and torch.cuda.is_available():
            torch.cuda.empty_cache()
