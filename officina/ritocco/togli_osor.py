from __future__ import annotations

import tempfile
from pathlib import Path

from PIL import Image

from officina.ritocco import a_blocchi, pesi_gara
from officina.ritocco.togli_wan import MancaWan

FRASI = Path(__file__).with_name("frasi_flux.safetensors")
FLUX = ("YarvixPA/FLUX.1-Fill-dev-GGUF", "flux1-fill-dev-Q8_0.gguf")
AGGIUNTA = ("QinmingZhou/OSOR", "osor-fluxfill/weights/fluxfill_phase2.pth")
VAE = ("kandinskylab/Kandinsky-ImageSR-2.0-GGUF", "vae")
DAVANTI = "transformer.base_model.model."
USCITA = "proj_out"
BLOCCHI = ("transformer_blocks", "single_transformer_blocks")
TEMPO = 0.4
GUIDA = 30.0
SEME = 42
PASSO = 16
SCALA = 8
CANALI = 64


def misura(larga: int, alta: int) -> tuple[int, int]:
    return tuple(max(PASSO, lato // PASSO * PASSO) for lato in (larga, alta))


def aggiungi(rete, pesi: dict, tipo) -> None:
    import torch

    a_blocchi.aggiungi(rete, [(pesi, DAVANTI, 1.0)])
    peso, base = (pesi[f"{DAVANTI}{USCITA}.{quale}"] for quale in ("weight", "bias"))
    fine = torch.nn.Linear(peso.shape[1], peso.shape[0], dtype=tipo, device="meta")
    fine.load_state_dict({"weight": peso.to(tipo), "bias": base.to(tipo)}, assign=True)
    setattr(rete, USCITA, fine)
    rete.eval().requires_grad_(False)


def apri_la_rete(percorso: Path, tipo, **misure):
    from accelerate import init_empty_weights
    from diffusers import FluxTransformer2DModel, GGUFQuantizationConfig

    with tempfile.TemporaryDirectory() as cartella:
        with init_empty_weights():
            vuota = FluxTransformer2DModel(
                in_channels=384, out_channels=CANALI, guidance_embeds=True, **misure)
        vuota.save_config(cartella)
        return FluxTransformer2DModel.from_single_file(
            str(percorso), config=cartella, subfolder="", torch_dtype=tipo,
            quantization_config=GGUFQuantizationConfig(compute_dtype=tipo),
            local_files_only=True)


def in_fila(griglia):
    quante, canali, alta, larga = griglia.shape
    a_due = griglia.view(quante, canali, alta // 2, 2, larga // 2, 2).permute(0, 2, 4, 1, 3, 5)
    return a_due.reshape(quante, alta // 2 * (larga // 2), canali * 4)


def in_griglia(fila, alta: int, larga: int):
    quante, _, canali = fila.shape
    a_due = fila.view(quante, alta // 2, larga // 2, canali // 4, 2, 2).permute(0, 3, 1, 4, 2, 5)
    return a_due.reshape(quante, canali // 4, alta, larga)


def togli_l_oggetto(rete, vae, frasi, immagine: Image.Image, maschera: Image.Image,
                    dadi) -> Image.Image:
    import numpy
    import torch

    dove, tipo = vae.device, vae.dtype
    larga, alta = immagine.width // SCALA, immagine.height // SCALA
    pixel = torch.from_numpy(numpy.array(immagine)).to(dove).permute(2, 0, 1)[None].float() / 255
    prima = vae.encode((pixel * 2 - 1).to(tipo)).latent_dist.sample(dadi)
    prima = (prima - vae.config.shift_factor) * vae.config.scaling_factor
    buco = torch.from_numpy(numpy.array(maschera)).to(dove).to(tipo) / 255
    buco = buco.view(1, alta, SCALA, larga, SCALA).permute(0, 2, 4, 1, 3)
    buco = in_fila(buco.reshape(1, SCALA * SCALA, alta, larga))
    fila = in_fila(prima)
    rumore = torch.randn(fila.shape, generator=dadi, device=dove, dtype=tipo)
    sporca = (1 - TEMPO) * fila + TEMPO * rumore
    posti = torch.zeros(alta // 2, larga // 2, 3, device=dove, dtype=tipo)
    posti[..., 1] += torch.arange(alta // 2, device=dove)[:, None]
    posti[..., 2] += torch.arange(larga // 2, device=dove)[None]
    lunga, corta = (voce.to(dove, tipo) for voce in frasi)
    uscita = rete(
        hidden_states=torch.cat([sporca, fila, buco], dim=2),
        timestep=torch.full((1,), TEMPO, device=dove, dtype=tipo),
        guidance=torch.full((1,), GUIDA, device=dove, dtype=torch.float32),
        encoder_hidden_states=lunga[None], pooled_projections=corta[None],
        txt_ids=torch.zeros(lunga.shape[0], 3, device=dove, dtype=tipo),
        img_ids=posti.reshape(-1, 3), return_dict=False)[0]
    rifatta = in_griglia(sporca - TEMPO * uscita[..., :CANALI], alta, larga)
    quanto = torch.sigmoid(in_griglia(uscita[..., CANALI:], alta, larga))
    rifatta, prima = (voce / vae.config.scaling_factor + vae.config.shift_factor
                      for voce in (rifatta, prima))
    insieme = rifatta * quanto + prima * (1 - quanto)
    fatta = vae.decode(insieme.to(tipo)).sample[0].float()
    otto = (((fatta + 1) / 2).clamp(0, 1) * 255).to(torch.uint8)
    return Image.fromarray(otto.permute(1, 2, 0).cpu().numpy())


class Osor:

    nome = "osor"
    versione = "1"
    lato = 1024

    def __init__(self, cartella_modelli: str | None = None, **_opzioni) -> None:
        if not cartella_modelli or not pesi_gara.e_in_casa(Path(cartella_modelli), self.nome):
            raise MancaWan("Questo modello per togliere non è ancora stato scaricato.")
        self.cartella = Path(cartella_modelli)
        self.fermati = lambda: False
        self._pronto = None

    def _dove(self, quale: tuple[str, str]) -> Path:
        return pesi_gara.dove(self.cartella, quale[0]) / quale[1]

    def _carica(self) -> None:
        import torch
        from diffusers import AutoencoderKL
        from safetensors.torch import load_file

        if self._pronto is not None:
            return
        if not torch.cuda.is_available():
            raise MancaWan("Per togliere cose dalle foto serve la scheda video.")
        tipo = torch.bfloat16
        rete = apri_la_rete(self._dove(FLUX), tipo)
        aggiungi(rete, torch.load(self._dove(AGGIUNTA), map_location="cpu", weights_only=True),
                 tipo)
        a_blocchi.uno_alla_volta(rete, BLOCCHI, "cuda")
        vae = AutoencoderKL.from_pretrained(str(self._dove(VAE)), torch_dtype=tipo,
                                            local_files_only=True).to("cuda").eval()
        frasi = load_file(str(FRASI))
        self._pronto = rete, vae, (frasi["osor"], frasi["osor_corta"])

    def togli(self, immagine: Image.Image, maschera: Image.Image) -> Image.Image:
        from officina.ritocco.pellicola import Fermato

        if not maschera.getbbox():
            return immagine.convert("RGB")
        import torch

        misure = misura(*immagine.size)
        with torch.inference_mode():
            self._carica()
            if self.fermati():
                raise Fermato()
            fatta = togli_l_oggetto(
                *self._pronto, immagine.convert("RGB").resize(misure, Image.Resampling.BICUBIC),
                maschera.convert("L").resize(misure, Image.Resampling.NEAREST),
                torch.Generator("cuda").manual_seed(SEME))
        return fatta.resize(immagine.size, Image.Resampling.BICUBIC)

    def spegni(self) -> None:
        import gc
        import sys

        self._pronto = None
        gc.collect()
        torch = sys.modules.get("torch")
        if torch is not None and torch.cuda.is_available():
            torch.cuda.empty_cache()
