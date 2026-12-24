from __future__ import annotations

import json
from pathlib import Path

from officina.ritocco import pesi_gara, togli_wan

LORA = "HigherHu/SVOR"
TAPPE = ("remove_model_stage1.safetensors", "remove_model_stage2.safetensors")
PASSI = 20
SPOSTAMENTO = 5.0
GUIDA = 6.0
SEME = 43


def configurazione(dati: dict) -> dict:
    return {
        "patch_size": (1, 2, 2),
        "num_attention_heads": dati["num_heads"],
        "attention_head_dim": dati["dim"] // dati["num_heads"],
        "in_channels": dati["in_dim"],
        "out_channels": dati["out_dim"],
        "text_dim": 4096,
        "freq_dim": dati["freq_dim"],
        "ffn_dim": dati["ffn_dim"],
        "num_layers": dati["num_layers"],
        "eps": dati["eps"],
        "vace_layers": list(dati["vace_layers"]),
        "vace_in_channels": dati["vace_in_dim"],
    }


def apri_il_trasformatore(dati: dict, pesi: dict, tipo):
    from accelerate import init_empty_weights
    from diffusers import WanVACETransformer3DModel
    from diffusers.loaders.single_file_utils import convert_wan_transformer_to_diffusers

    with init_empty_weights():
        modello = WanVACETransformer3DModel(**configurazione(dati))
    togli_wan.metti_i_pesi(modello, convert_wan_transformer_to_diffusers(pesi), tipo)
    return modello


def maschera_in_latenti(maschera):
    import torch

    uno, _, quanti, alta, larga = maschera.shape
    otto = maschera[:, 0].view(uno, quanti, alta // 8, 8, larga // 8, 8)
    otto = otto.permute(0, 3, 5, 1, 2, 4).reshape(uno, 64, quanti, alta // 8, larga // 8)
    if quanti == 1:
        return otto
    gruppi = otto[:, :, 1:].reshape(uno, 64, (quanti - 1) // 4, 4, alta // 8, larga // 8)
    return torch.cat([otto[:, :, :1], gruppi.amax(dim=3)], dim=2)


def contesto(vae, video, maschera):
    import torch

    colori = torch.where(maschera >= 0.5, togli_wan.GRIGIO, video) / 127.5 - 1.0
    fuori = togli_wan.in_latenti(vae, colori * (1 - maschera))
    dentro = togli_wan.in_latenti(vae, colori * maschera)
    return torch.cat([fuori, dentro, maschera_in_latenti(maschera)], dim=1)


def togli_il_rumore(modello, latenti, guardare, si, no, tempi, al_passo):
    for tempo in tempi.timesteps:
        al_passo()
        adesso = {"hidden_states": latenti.to(si.dtype), "timestep": tempo.expand(1),
                  "control_hidden_states": guardare, "return_dict": False}
        con = modello(encoder_hidden_states=si, **adesso)[0].float()
        senza = modello(encoder_hidden_states=no, **adesso)[0].float()
        latenti = tempi.step(senza + GUIDA * (con - senza), tempo, latenti,
                             return_dict=False)[0]
    return latenti


class Svor(togli_wan.MotoreWan):

    nome = "svor"
    versione = f"vace1.3-{PASSI}passi-1"

    def _apri(self, tipo):
        from safetensors.torch import load_file

        base = pesi_gara.dove(self.cartella, togli_wan.VACE)
        dati = json.loads(Path(base / "config.json").read_text(encoding="utf-8"))
        pesi = load_file(str(base / "diffusion_pytorch_model.safetensors"))
        for tappa in TAPPE:
            togli_wan.somma_lora(pesi, load_file(
                str(pesi_gara.dove(self.cartella, LORA) / tappa)))
        return (apri_il_trasformatore(dati, pesi, tipo),
                togli_wan.apri_il_vae(self.cartella, tipo))

    def _calcola(self, video, maschera, dove, tipo):
        import torch

        modello, vae = self._pronto
        vae.to(dove)
        guardare = contesto(vae, video.to(dove), maschera.to(dove)).to(tipo)
        vae.to("cpu")
        torch.cuda.empty_cache()
        modello.to(dove)
        forma = (1, vae.config.z_dim, *guardare.shape[2:])
        latenti = torch.randn(forma, generator=torch.Generator(dove).manual_seed(SEME),
                              device=dove, dtype=tipo).float()
        latenti = togli_il_rumore(
            modello, latenti, guardare, togli_wan.frase("svor_si", dove, tipo),
            togli_wan.frase("svor_no", dove, tipo),
            togli_wan.dai_tempi(SPOSTAMENTO, PASSI, dove), self._se_fermato)
        modello.to("cpu")
        torch.cuda.empty_cache()
        vae.to(dove)
        uscita = togli_wan.da_latenti(vae, latenti).cpu()
        vae.to("cpu")
        torch.cuda.empty_cache()
        return uscita
