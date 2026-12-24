from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image

from officina.ritocco import pesi_gara, togli_wan

BASE = "alibaba-pai/Wan2.1-Fun-1.3B-InP"
AGGIUNTA = "FudanCVL/EffectErase"
OCCHIO = "models_clip_open-clip-xlm-roberta-large-vit-huge-14.pth"
PASSI = 50
SPOSTAMENTO = 5.0
SEME = 2025
DALL_IMMAGINE = 257
PAROLA_OGGETTO = 4
VISTA = 224
MEDIA = (0.48145466, 0.4578275, 0.40821073)
LARGHEZZA = (0.26862954, 0.26130258, 0.27577711)


def configurazione(dati: dict) -> dict:
    return {
        "patch_size": (1, 2, 2),
        "num_attention_heads": dati["num_heads"],
        "attention_head_dim": dati["dim"] // dati["num_heads"],
        "in_channels": 48,
        "out_channels": dati["out_dim"],
        "text_dim": 4096,
        "freq_dim": dati["freq_dim"],
        "ffn_dim": dati["ffn_dim"],
        "num_layers": dati["num_layers"],
        "eps": dati["eps"],
        "added_kv_proj_dim": dati["dim"],
    }


class DueStrade:

    def __call__(self, attn, hidden_states, encoder_hidden_states=None, attention_mask=None,
                 rotary_emb=None):
        from torch.nn.functional import scaled_dot_product_attention

        def teste(pieno):
            return pieno.unflatten(2, (attn.heads, -1)).transpose(1, 2)

        domande = teste(attn.norm_q(attn.to_q(hidden_states)))
        prime = encoder_hidden_states[:, :DALL_IMMAGINE]
        altre = encoder_hidden_states[:, DALL_IMMAGINE:]
        uscita = scaled_dot_product_attention(
            domande, teste(attn.norm_k(attn.to_k(altre))), teste(attn.to_v(altre)))
        uscita = uscita + scaled_dot_product_attention(
            domande, teste(attn.norm_added_k(attn.add_k_proj(prime))),
            teste(attn.add_v_proj(prime)))
        return attn.to_out[0](uscita.transpose(1, 2).flatten(2).type_as(hidden_states))


def apri_il_trasformatore(dati: dict, pesi: dict, aggiunta: dict, tipo):
    from accelerate import init_empty_weights
    from diffusers import WanTransformer3DModel
    from diffusers.loaders.single_file_utils import convert_wan_transformer_to_diffusers

    togli_wan.somma_peft(pesi, aggiunta, "pipe.dit.")
    pesi = {nome: peso for nome, peso in pesi.items() if not nome.startswith("img_emb.")}
    for parte in ("weight", "bias"):
        pesi[f"patch_embedding.{parte}"] = aggiunta[f"remove_condition_adapter.proj.{parte}"]
    with init_empty_weights():
        modello = WanTransformer3DModel(**configurazione(dati))
    togli_wan.metti_i_pesi(modello, convert_wan_transformer_to_diffusers(pesi), tipo)
    for blocco in modello.blocks:
        blocco.attn2.set_processor(DueStrade())
    return modello


def parola_dell_oggetto(aggiunta: dict, visto, davanti: str = "task_fg_tokenizer."):
    from torch.nn.functional import gelu, layer_norm, linear

    pesi = {nome.removeprefix(davanti): peso.to(visto)
            for nome, peso in aggiunta.items() if nome.startswith(davanti)}

    def norma(nome, dentro):
        return layer_norm(dentro, dentro.shape[-1:], pesi[f"{nome}.weight"], pesi[f"{nome}.bias"])

    def strati(nome, dentro):
        dentro = norma(f"{nome}.layernorm", dentro)
        for uno in ("fc1", "fc2"):
            dentro = linear(dentro, pesi[f"{nome}.{uno}.weight"], pesi[f"{nome}.{uno}.bias"])
            dentro = gelu(dentro) if uno == "fc1" else dentro
        return dentro

    prima = strati("mlp1", visto)
    return norma("layer_norm", strati("mlp2", prima) + prima)


def pesi_dell_occhio(pesi: dict) -> dict:
    nuovi = {
        "embeddings.class_embedding": pesi["visual.cls_embedding"].flatten(),
        "embeddings.position_embedding.weight": pesi["visual.pos_embedding"][0],
        "embeddings.patch_embedding.weight": pesi["visual.patch_embedding.weight"],
    }
    for parte in ("weight", "bias"):
        nuovi[f"pre_layrnorm.{parte}"] = pesi[f"visual.pre_norm.{parte}"]
        nuovi[f"post_layernorm.{parte}"] = pesi[f"visual.post_norm.{parte}"]
    cambi = {"norm1": "layer_norm1", "norm2": "layer_norm2", "attn.proj": "self_attn.out_proj",
             "mlp.0": "mlp.fc1", "mlp.2": "mlp.fc2"}
    for nome, peso in pesi.items():
        if not nome.startswith("visual.transformer."):
            continue
        numero, strato = nome.removeprefix("visual.transformer.").split(".", 1)
        pezzo, parte = strato.rsplit(".", 1)
        davanti = f"encoder.layers.{numero}"
        if pezzo == "attn.to_qkv":
            for quale, terzo in zip("qkv", peso.chunk(3), strict=True):
                nuovi[f"{davanti}.self_attn.{quale}_proj.{parte}"] = terzo.clone()
        else:
            nuovi[f"{davanti}.{cambi[pezzo]}.{parte}"] = peso
    return nuovi


def apri_l_occhio(pesi: dict, tipo, **misure):
    from transformers import CLIPVisionConfig, CLIPVisionModel

    occhio = CLIPVisionModel(CLIPVisionConfig(**{
        "hidden_size": 1280, "intermediate_size": 5120, "num_hidden_layers": 32,
        "num_attention_heads": 16, "patch_size": 14, "image_size": VISTA,
        "hidden_act": "gelu", "layer_norm_eps": 1e-5, **misure}))
    nuovi = pesi_dell_occhio(pesi)
    davanti = "vision_model." if any(nome.startswith("vision_model.")
                                     for nome in occhio.state_dict()) else ""
    voluti = occhio.state_dict()
    pronti = {davanti + nome: peso.to(tipo) for nome, peso in nuovi.items()}
    if set(voluti) - set(pronti) - {davanti + "embeddings.position_ids"}:
        raise togli_wan.MancaWan("I pesi del modello non combaciano fra loro: riscaricali.")
    occhio.load_state_dict(pronti, strict=False, assign=True)
    return occhio.eval().requires_grad_(False)


def l_oggetto_da_solo(quadro: Image.Image, buco: Image.Image):
    import numpy
    import torch

    dentro = numpy.asarray(buco.convert("L")) > 127
    righe, colonne = numpy.flatnonzero(dentro.any(axis=1)), numpy.flatnonzero(dentro.any(axis=0))
    x0, x1, y0, y1 = colonne[0], colonne[-1] + 1, righe[0], righe[-1] + 1
    lato = int(max(x1 - x0, y1 - y0))
    sinistra = math.floor((x0 + x1) / 2 - lato / 2)
    sopra = math.floor((y0 + y1) / 2 - lato / 2)
    pixel = numpy.asarray(quadro.convert("RGB")) * dentro[..., None]
    solo = Image.fromarray(pixel.astype(numpy.uint8), "RGB").crop(
        (sinistra, sopra, sinistra + lato, sopra + lato))
    quadrato = torch.from_numpy(numpy.array(solo)).permute(2, 0, 1)[None].float()
    return torch.nn.functional.interpolate(
        quadrato, size=(VISTA, VISTA), mode="bilinear", align_corners=False) / 255.0


def guarda_l_oggetto(occhio, vista):
    import torch

    media = torch.tensor(MEDIA).view(1, 3, 1, 1).to(vista)
    larghezza = torch.tensor(LARGHEZZA).view(1, 3, 1, 1).to(vista)
    pronta = ((vista - media) / larghezza).to(occhio.dtype)
    return occhio(pixel_values=pronta).last_hidden_state[:, 0]


def togli_il_rumore(modello, latenti, guardare, testo, oggetto, tempi, al_passo):
    import torch

    def metti_l_oggetto(_modulo, _dentro, uscita):
        uscita = uscita.clone()
        uscita[:, PAROLA_OGGETTO] = oggetto.to(uscita)
        return uscita

    aggancio = modello.condition_embedder.text_embedder.register_forward_hook(metti_l_oggetto)
    try:
        for tempo in tempi.timesteps:
            al_passo()
            dentro = torch.cat([latenti.to(testo.dtype), guardare], dim=1)
            rumore = modello(hidden_states=dentro, encoder_hidden_states=testo,
                             timestep=tempo.expand(1).to(testo.dtype).float(),
                             return_dict=False)[0]
            latenti = tempi.step(rumore.float(), tempo, latenti, return_dict=False)[0]
    finally:
        aggancio.remove()
    return latenti


class EffectErase(togli_wan.MotoreWan):

    nome = "effecterase"
    versione = f"fun1.3-{PASSI}passi-1"

    def _apri(self, tipo):
        import torch
        from safetensors.torch import load_file

        base = pesi_gara.dove(self.cartella, BASE)
        dati = json.loads(Path(base / "config.json").read_text(encoding="utf-8"))
        aggiunta = torch.load(pesi_gara.dove(self.cartella, AGGIUNTA) / "EffectErase.ckpt",
                              map_location="cpu", weights_only=True)
        modello = apri_il_trasformatore(
            dati, load_file(str(base / "diffusion_pytorch_model.safetensors")), aggiunta, tipo)
        oggetto = {nome: peso.clone() for nome, peso in aggiunta.items()
                   if nome.startswith("task_fg_tokenizer.")}
        del aggiunta
        occhio = apri_l_occhio(torch.load(base / OCCHIO, map_location="cpu", mmap=True,
                                          weights_only=True), tipo)
        return modello, togli_wan.apri_il_vae(self.cartella, tipo), occhio, oggetto

    def _guarda(self, quadri: list, buchi: list) -> None:
        primo = next(numero for numero, buco in enumerate(buchi) if buco.getbbox())
        self._vista = l_oggetto_da_solo(quadri[primo], buchi[primo])

    def _calcola(self, video, maschera, dove, tipo):
        import torch

        modello, vae, occhio, pesi_oggetto = self._pronto
        occhio.to(dove)
        visto = guarda_l_oggetto(occhio, self._vista.to(dove))
        occhio.to("cpu")
        oggetto = parola_dell_oggetto(pesi_oggetto, visto.float())
        vae.to(dove)
        colori = togli_wan.in_latenti(vae, video.to(dove) / 127.5 - 1.0)
        buco = (maschera.to(dove) * 2.0 - 1.0).expand(-1, 3, -1, -1, -1)
        guardare = torch.cat([colori, togli_wan.in_latenti(vae, buco)], dim=1).to(tipo)
        vae.to("cpu")
        torch.cuda.empty_cache()
        modello.to(dove)
        latenti = torch.randn(colori.shape, generator=torch.Generator("cpu").manual_seed(SEME),
                              dtype=torch.float32).to(dove)
        latenti = togli_il_rumore(
            modello, latenti, guardare, togli_wan.frase("effecterase_si", dove, tipo), oggetto,
            togli_wan.dai_tempi(SPOSTAMENTO, PASSI, dove, fino_a_zero=True), self._se_fermato)
        modello.to("cpu")
        torch.cuda.empty_cache()
        vae.to(dove)
        uscita = togli_wan.da_latenti(vae, latenti).cpu()
        vae.to("cpu")
        torch.cuda.empty_cache()
        return uscita
