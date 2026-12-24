from __future__ import annotations

import math
import tempfile
from pathlib import Path

from PIL import Image

from officina.ritocco import a_blocchi, pesi_gara
from officina.ritocco.togli_wan import MancaWan

DISEGNO = ("unsloth/Qwen-Image-2.1-GGUF", "qwen-image-2.1-Q8_0.gguf")
QWEN = "Qwen/Qwen-Image-2.1"
VELOCE = ("PrunaAI/P-Q-Image-2.1", "p_q_image_2.1_6_steps_v0.2.safetensors")
TOGLIE = ("PrunaAI/P-Q-Image-2.1-Remove-Object",
          "p_q_image_2.1_remove_object_6_steps_v0.1.safetensors")
FORZA = 0.7
PASSI = (1.0, 0.925, 0.85, 0.625, 0.375, 0.125)
FRASE = ("Remove the outlined object. The area to edit is outlined in red. "
         "Remove the red outline as well.")
SEME = 0
PASSO = 32
ROSSO = (255, 0, 0)
STACCO = 2
LATO_GRANDE = 900
AREA_MINIMA = 512 * 512


def _bordi(lato: int) -> tuple[int, int]:
    manca = -lato % PASSO
    return manca // 2, manca - manca // 2


def misura(larga: int, alta: int) -> tuple[int, int]:
    scala = max(1.0, math.sqrt(AREA_MINIMA / (larga * alta)))
    return math.ceil(larga * scala), math.ceil(alta * scala)


def allargata(immagine: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
    import numpy

    larga, alta = immagine.size
    (sinistra, destra), (sopra, sotto) = _bordi(larga), _bordi(alta)
    pixel = numpy.asarray(immagine)
    lati = ((sopra, sotto), (sinistra, destra)) + ((0, 0),) * (pixel.ndim - 2)
    return (Image.fromarray(numpy.pad(pixel, lati, mode="symmetric")),
            (sinistra, sopra, sinistra + larga, sopra + alta))


def col_contorno(immagine: Image.Image, maschera: Image.Image) -> Image.Image:
    import cv2
    import numpy

    pixel = numpy.array(immagine.convert("RGB"))
    fuori = (numpy.asarray(maschera.convert("L")) <= 127).astype(numpy.uint8)
    if not fuori.all():
        lontano = cv2.distanceTransform(fuori, cv2.DIST_L2, 5)
        largo = 3 if min(immagine.size) <= LATO_GRANDE else 4
        pixel[(lontano > STACCO) & (lontano <= STACCO + largo)] = ROSSO
    return Image.fromarray(pixel)


def in_chiaro(rete, tipo) -> None:
    import gguf
    import torch
    from diffusers.quantizers.gguf.utils import dequantize_gguf_tensor

    for nome, voce in list(rete.named_parameters()):
        if getattr(voce, "quant_type", None) == gguf.GGMLQuantizationType.BF16:
            dove, _, quale = nome.rpartition(".")
            setattr(rete.get_submodule(dove), quale, torch.nn.Parameter(
                dequantize_gguf_tensor(voce).to(tipo), requires_grad=False))


def apri_il_disegno(percorso: Path, misure: dict, tipo):
    from accelerate import init_empty_weights
    from diffusers import GGUFQuantizationConfig, QwenImage21Transformer2DModel

    with tempfile.TemporaryDirectory() as cartella:
        with init_empty_weights():
            QwenImage21Transformer2DModel.from_config(misure).save_config(cartella)
        rete = QwenImage21Transformer2DModel.from_single_file(
            str(percorso), config=cartella, subfolder="", torch_dtype=tipo,
            quantization_config=GGUFQuantizationConfig(compute_dtype=tipo),
            local_files_only=True)
    in_chiaro(rete, tipo)
    return rete


def monta(disegno, vae, lettore, processore, tempi: dict, veloce: dict, toglie: dict, dove: str):
    import torch
    from diffusers import FlowMatchEulerDiscreteScheduler, QwenImage21Pipeline

    class Catena(QwenImage21Pipeline):

        @property
        def _execution_device(self):
            return torch.device(dove)

    a_blocchi.aggiungi(disegno, [(veloce, "transformer.", 1.0),
                                 (toglie, "diffusion_model.", FORZA)])
    a_blocchi.uno_alla_volta(disegno, ("transformer_blocks",), dove)
    lettore.lm_head = torch.nn.Identity()
    a_blocchi.uno_alla_volta(lettore, ("model.language_model.layers",), dove)
    catena = Catena(
        scheduler=FlowMatchEulerDiscreteScheduler.from_config(
            tempi, use_dynamic_shifting=True, shift=1.0, shift_terminal=None),
        vae=vae.to(dove), text_encoder=lettore.eval(), processor=processore,
        transformer=disegno.eval())
    catena.set_progress_bar_config(disable=True)
    return catena


def togli_l_oggetto(catena, immagine: Image.Image, maschera: Image.Image, dadi,
                    al_passo) -> Image.Image:
    foto, dentro = allargata(immagine.convert("RGB"))
    buco, _ = allargata(maschera.convert("L"))

    def fine_passo(_catena, _numero, _tempo, voci):
        al_passo()
        return voci

    fatta = catena(prompt=FRASE, image=[col_contorno(foto, buco)], sigmas=list(PASSI),
                   true_cfg_scale=1.0, width=foto.width, height=foto.height,
                   output_resolution=math.sqrt(foto.width * foto.height), generator=dadi,
                   callback_on_step_end=fine_passo).images[0]
    return fatta.convert("RGB").crop(dentro)


class Qwen:

    nome = "qwen"
    versione = f"{len(PASSI)}passi-1"
    lato = 1024

    def __init__(self, cartella_modelli: str | None = None, **_opzioni) -> None:
        if not cartella_modelli or not pesi_gara.e_in_casa(Path(cartella_modelli), self.nome):
            raise MancaWan("Questo modello per togliere non è ancora stato scaricato.")
        self.cartella = Path(cartella_modelli)
        self.fermati = lambda: False
        self._catena = None

    def _carica(self) -> None:
        import torch
        from diffusers import (
            AutoencoderKLQwenImage21,
            FlowMatchEulerDiscreteScheduler,
            QwenImage21Transformer2DModel,
        )
        from safetensors.torch import load_file
        from transformers import Qwen3VLForConditionalGeneration, Qwen3VLProcessor

        if self._catena is not None:
            return
        if not torch.cuda.is_available():
            raise MancaWan("Per togliere cose dalle foto serve la scheda video.")
        tipo = torch.bfloat16
        casa = pesi_gara.dove(self.cartella, QWEN)
        disegno, veloce, toglie = (pesi_gara.dove(self.cartella, repo) / file
                                   for repo, file in (DISEGNO, VELOCE, TOGLIE))
        self._catena = monta(
            apri_il_disegno(disegno, QwenImage21Transformer2DModel.load_config(
                str(casa / "transformer"), local_files_only=True), tipo),
            AutoencoderKLQwenImage21.from_pretrained(str(casa / "vae"), torch_dtype=tipo,
                                                     local_files_only=True),
            Qwen3VLForConditionalGeneration.from_pretrained(
                str(casa / "text_encoder"), dtype=tipo, local_files_only=True),
            Qwen3VLProcessor.from_pretrained(str(casa / "processor"), local_files_only=True),
            FlowMatchEulerDiscreteScheduler.load_config(str(casa / "scheduler"),
                                                        local_files_only=True),
            load_file(str(veloce)), load_file(str(toglie)), "cuda")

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
            self._se_fermato()
            fatta = togli_l_oggetto(
                self._catena, immagine.convert("RGB").resize(misure, Image.Resampling.LANCZOS),
                maschera.convert("L").resize(misure, Image.Resampling.NEAREST),
                torch.Generator("cuda").manual_seed(SEME), self._se_fermato)
        return fatta.resize(immagine.size, Image.Resampling.LANCZOS)

    def spegni(self) -> None:
        import gc
        import sys

        self._catena = None
        gc.collect()
        torch = sys.modules.get("torch")
        if torch is not None and torch.cuda.is_available():
            torch.cuda.empty_cache()
