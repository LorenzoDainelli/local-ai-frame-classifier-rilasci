from __future__ import annotations

import pytest
from PIL import Image

from officina.ritocco import a_blocchi, togli_osor, togli_wan, togliere


def test_senza_i_file_dice_che_non_e_scaricato(tmp_path):
    with pytest.raises(togli_wan.MancaWan):
        togliere.apri("osor", cartella_modelli=str(tmp_path))


def test_senza_niente_da_togliere_la_foto_resta_uguale():
    motore = object.__new__(togli_osor.Osor)
    foto = Image.new("RGB", (90, 60), (10, 20, 30))
    assert motore.togli(foto, Image.new("L", foto.size, 0)).tobytes() == foto.tobytes()


def test_i_lati_sono_multipli_di_sedici():
    assert togli_osor.misura(1024, 767) == (1024, 752)
    assert togli_osor.misura(9, 40) == (16, 32)


def test_la_frase_fissa_e_intera():
    pytest.importorskip("torch")
    from safetensors.torch import load_file

    frasi = load_file(str(togli_osor.FRASI))
    assert {nome: tuple(voce.shape) for nome, voce in frasi.items()} == {
        "osor": (512, 4096), "osor_corta": (768,)}
    assert all(voce.isfinite().all() for voce in frasi.values())


def _in_piccolo(torch, diffusers):
    torch.manual_seed(5)
    rete = diffusers.FluxTransformer2DModel(
        in_channels=384, out_channels=64, guidance_embeds=True, num_layers=1,
        num_single_layers=1, attention_head_dim=16, num_attention_heads=2,
        joint_attention_dim=32, pooled_projection_dim=24, axes_dims_rope=(4, 6, 6))
    vae = diffusers.AutoencoderKL(
        block_out_channels=[32, 32, 64, 64], down_block_types=["DownEncoderBlock2D"] * 4,
        up_block_types=["UpDecoderBlock2D"] * 4, latent_channels=16, scaling_factor=0.3611,
        shift_factor=0.1159).eval()
    return rete, vae


def _pesi(torch, base):
    dentro = togli_osor.DAVANTI
    strato = "transformer_blocks.0.attn.to_q"
    fine = torch.zeros(68)
    fine[64:] = base
    return {f"{dentro}{strato}.lora_A.default.weight": torch.randn(4, 32),
            f"{dentro}{strato}.lora_B.default.weight": torch.randn(32, 4),
            f"{dentro}proj_out.weight": torch.randn(68, 32) * 0.01,
            f"{dentro}proj_out.bias": fine}


def test_l_aggiunta_cambia_solo_il_suo_strato():
    torch = pytest.importorskip("torch")
    rete, _ = _in_piccolo(torch, pytest.importorskip("diffusers"))
    strato = rete.transformer_blocks[0].attn.to_q
    dentro = torch.randn(1, 3, 32)
    prima = strato(dentro)
    pesi = _pesi(torch, 0.0)
    su, giu = (next(voce for nome, voce in pesi.items() if quale in nome)
               for quale in ("lora_B", "lora_A"))
    togli_osor.aggiungi(rete, pesi, torch.float32)
    assert torch.allclose(strato(dentro), prima + dentro @ giu.T @ su.T, atol=1e-5)
    assert rete.proj_out.out_features == 68


def test_dove_la_rete_dice_di_non_toccare_torna_la_foto():
    torch = pytest.importorskip("torch")
    diffusers = pytest.importorskip("diffusers")
    foto = Image.effect_noise((128, 96), 60).convert("RGB")
    buco = Image.new("L", foto.size, 0)
    buco.paste(255, (30, 20, 80, 70))
    frasi = (torch.randn(6, 32), torch.randn(24))
    uscite = {}
    for quanto in (-60.0, 60.0):
        rete, vae = _in_piccolo(torch, diffusers)
        togli_osor.aggiungi(rete, _pesi(torch, quanto), torch.float32)
        a_blocchi.uno_alla_volta(rete, togli_osor.BLOCCHI, "cpu")
        with torch.inference_mode():
            uscite[quanto] = togli_osor.togli_l_oggetto(
                rete, vae, frasi, foto, buco, torch.Generator().manual_seed(1))
            if quanto < 0:
                import numpy

                pixel = torch.from_numpy(numpy.array(foto)).permute(2, 0, 1)[None].float() / 255
                sola = vae.decode(vae.encode(pixel * 2 - 1).latent_dist.sample(
                    torch.Generator().manual_seed(1))).sample[0]
                attesa = (((sola + 1) / 2).clamp(0, 1) * 255).permute(1, 2, 0).numpy()
                scarto = numpy.abs(numpy.array(uscite[quanto]).astype(float) - attesa)
                assert scarto.max() < 2
    assert uscite[-60.0].size == foto.size
    assert uscite[-60.0].tobytes() != uscite[60.0].tobytes()
