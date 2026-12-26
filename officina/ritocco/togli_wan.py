from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

from PIL import Image

from officina.errori import ErroreOfficina
from officina.ritocco import pesi_gara
from officina.ritocco.pellicola import Fermato

FRASI = Path(__file__).with_name("frasi_wan.safetensors")
VACE = "Wan-AI/Wan2.1-VACE-1.3B"
VAE = "Wan2.1_VAE.pth"
AREA = 480 * 832
FOTOGRAMMI = 81
PASSO = 16
PAROLE = 512
GRIGIO = 128.0


class MancaWan(ErroreOfficina):
    codice = "motore_mancante"
    senza_nomi = True


def misura(larga: int, alta: int, area: int = AREA) -> tuple[int, int]:
    scala = math.sqrt(area / (larga * alta))
    return tuple(max(PASSO, math.floor(lato * scala / PASSO) * PASSO) for lato in (larga, alta))


def quanti_servono(quanti: int) -> int:
    return 1 if quanti == 1 else max(FOTOGRAMMI, math.ceil((quanti - 1) / 4) * 4 + 1)


def allungati(voci: list, quanti: int) -> list:
    return voci + [voci[-1]] * (quanti - len(voci))


def _somma(pesi: dict, posto: str | None, su, giu, forza: float) -> None:
    import torch

    if posto not in pesi:
        raise MancaWan("I pesi del modello non combaciano fra loro: riscaricali.")
    pesi[posto] = pesi[posto].to(torch.float32) + forza * (
        su.to(torch.float32) @ giu.to(torch.float32))


def somma_lora(pesi: dict, lora: dict) -> None:
    posti = {"lora_unet__" + nome.removesuffix(".weight").replace(".", "_"): nome
             for nome in pesi if nome.endswith(".weight")}
    for giu in [nome for nome in lora if nome.endswith(".lora_down.weight")]:
        strato = giu.removesuffix(".lora_down.weight")
        su = lora[strato + ".lora_up.weight"]
        forza = float(lora[strato + ".alpha"]) / su.shape[1] if strato + ".alpha" in lora else 1.0
        _somma(pesi, posti.get(strato), su, lora[giu], forza)


def somma_peft(pesi: dict, lora: dict, davanti: str) -> None:
    for giu in [nome for nome in lora if ".lora_A." in nome]:
        posto = giu.removeprefix(davanti).split(".lora_A.")[0] + ".weight"
        _somma(pesi, posto, lora[giu.replace(".lora_A.", ".lora_B.")], lora[giu], 1.0)


def metti_i_pesi(modello, pesi: dict, tipo) -> None:
    fissi = tuple(getattr(modello, "_keep_in_fp32_modules", None) or ())
    import torch

    pronti = {}
    for nome in list(pesi):
        intero = any(pezzo in nome.split(".") for pezzo in fissi)
        pronti[nome] = pesi.pop(nome).to(torch.float32 if intero else tipo)
    modello.load_state_dict(pronti, strict=True, assign=True)
    modello.eval().requires_grad_(False)


def apri_il_vae(cartella: Path, tipo):
    import torch
    from accelerate import init_empty_weights
    from diffusers import AutoencoderKLWan
    from diffusers.loaders.single_file_utils import convert_wan_vae_to_diffusers

    with init_empty_weights():
        vae = AutoencoderKLWan()
    pesi = torch.load(pesi_gara.dove(cartella, VACE) / VAE, map_location="cpu",
                      weights_only=True)
    metti_i_pesi(vae, convert_wan_vae_to_diffusers(pesi), tipo)
    return vae


def _scala(vae, come):
    import torch

    forma = (1, -1, 1, 1, 1)
    media = torch.tensor(vae.config.latents_mean, device=come.device, dtype=torch.float32)
    larghezza = torch.tensor(vae.config.latents_std, device=come.device, dtype=torch.float32)
    return media.view(forma), larghezza.view(forma)


def in_latenti(vae, video):
    latenti = vae.encode(video.to(vae.dtype)).latent_dist.mode().float()
    media, larghezza = _scala(vae, latenti)
    return (latenti - media) / larghezza


def da_latenti(vae, latenti):
    media, larghezza = _scala(vae, latenti)
    return vae.decode((latenti.float() * larghezza + media).to(vae.dtype),
                      return_dict=False)[0].float().clamp(-1, 1)


def in_tensore(quadri: list[Image.Image]):
    import numpy
    import torch

    pila = numpy.stack([numpy.asarray(quadro.convert("RGB")) for quadro in quadri])
    return torch.from_numpy(pila).permute(3, 0, 1, 2)[None].float()


def in_maschera(buchi: list[Image.Image]):
    import numpy
    import torch

    pila = numpy.stack([numpy.asarray(buco.convert("L")) > 127 for buco in buchi])
    return torch.from_numpy(pila)[None, None].float()


def in_quadri(video) -> list[Image.Image]:
    import torch

    otto = ((video[0].float() + 1) * 127.5).round().clamp(0, 255).to(torch.uint8)
    return [Image.fromarray(quadro) for quadro in otto.permute(1, 2, 3, 0).cpu().numpy()]


def frase(nome: str, dove, tipo):
    import torch
    from safetensors import safe_open

    with safe_open(str(FRASI), framework="pt") as dentro:
        corta = dentro.get_tensor(nome)
    piena = torch.zeros(1, PAROLE, corta.shape[1], dtype=corta.dtype)
    piena[0, :corta.shape[0]] = corta
    return piena.to(dove, tipo)


def dai_tempi(spostamento: float, passi: int, dove, fino_a_zero: bool = False):
    from diffusers import FlowMatchEulerDiscreteScheduler

    tempi = FlowMatchEulerDiscreteScheduler(num_train_timesteps=1000, shift=spostamento)
    if fino_a_zero:
        tempi.set_timesteps(sigmas=[1.0 - numero / passi for numero in range(passi)], device=dove)
    else:
        tempi.set_timesteps(passi, device=dove)
    return tempi


class MotoreWan:

    nome = ""
    lato = 832
    finestra = FOTOGRAMMI
    vuole_pezzi_interi = True

    def __init__(self, cartella_modelli: str | None = None, **_opzioni) -> None:
        if not cartella_modelli or not pesi_gara.e_in_casa(Path(cartella_modelli), self.nome):
            raise MancaWan("Questo modello per togliere non è ancora stato scaricato.")
        self.cartella = Path(cartella_modelli)
        self.fermati: Callable[[], bool] = lambda: False
        self._pronto = None

    def _apri(self, tipo):
        raise NotImplementedError

    def _calcola(self, video, maschera, dove, tipo):
        raise NotImplementedError

    def _guarda(self, quadri: list, buchi: list) -> None:
        return None

    def _carica(self) -> None:
        import torch

        if self._pronto is None:
            if not torch.cuda.is_available():
                raise MancaWan("Per togliere cose dai video serve la scheda video.")
            self._pronto = self._apri(torch.bfloat16)

    def _se_fermato(self) -> None:
        if self.fermati():
            raise Fermato()

    def video(self, quadri: list, buchi: list) -> list[Image.Image]:
        if not any(buco.getbbox() for buco in buchi):
            return [quadro.convert("RGB") for quadro in quadri]
        import torch

        self._carica()
        self._guarda(quadri, buchi)
        larga, alta = misura(*quadri[0].size)
        quanti = quanti_servono(len(quadri))
        piccoli = [quadro.resize((larga, alta), Image.Resampling.LANCZOS) for quadro in quadri]
        scuri = [buco.resize((larga, alta), Image.Resampling.NEAREST) for buco in buchi]
        with torch.inference_mode():
            uscita = self._calcola(in_tensore(allungati(piccoli, quanti)),
                                   in_maschera(allungati(scuri, quanti)),
                                   "cuda", torch.bfloat16)
            fatti = in_quadri(uscita[:, :, :len(quadri)])
        return [fatto.resize(quadro.size, Image.Resampling.LANCZOS)
                for fatto, quadro in zip(fatti, quadri, strict=True)]

    def togli(self, immagine: Image.Image, maschera: Image.Image) -> Image.Image:
        return self.video([immagine], [maschera])[0]

    def spegni(self) -> None:
        import gc
        import sys

        self._pronto = None
        gc.collect()
        torch = sys.modules.get("torch")
        if torch is not None and torch.cuda.is_available():
            torch.cuda.empty_cache()
