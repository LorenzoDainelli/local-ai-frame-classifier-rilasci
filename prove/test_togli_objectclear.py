from __future__ import annotations

import pytest
from PIL import Image

from officina.ritocco import togli_objectclear, togli_wan, togliere


def test_senza_i_file_dice_che_non_e_scaricato(tmp_path):
    with pytest.raises(togli_wan.MancaWan):
        togliere.apri("objectclear", cartella_modelli=str(tmp_path))


def test_senza_niente_da_togliere_la_foto_resta_uguale():
    motore = object.__new__(togli_objectclear.ObjectClear)
    foto = Image.new("RGB", (90, 60), (10, 20, 30))
    assert motore.togli(foto, Image.new("L", foto.size, 0)).tobytes() == foto.tobytes()


@pytest.mark.parametrize(("prima", "dopo"), [
    ((1024, 768), (688, 512)), ((768, 1024), (512, 688)), ((512, 512), (512, 512)),
    ((300, 250), (304, 256))])
def test_il_lato_corto_e_quello_su_cui_ha_imparato(prima, dopo):
    assert togli_objectclear.misura(*prima) == dopo


def _in_piccolo():
    diffusers = pytest.importorskip("diffusers")
    rete = diffusers.UNet2DConditionModel(
        block_out_channels=(32, 64), layers_per_block=1, sample_size=32, in_channels=9,
        out_channels=4, down_block_types=("DownBlock2D", "CrossAttnDownBlock2D"),
        up_block_types=("CrossAttnUpBlock2D", "UpBlock2D"), attention_head_dim=(2, 4),
        use_linear_projection=True, addition_embed_type="text_time", addition_time_embed_dim=8,
        transformer_layers_per_block=(1, 2), projection_class_embeddings_input_dim=80,
        cross_attention_dim=64)
    vae = diffusers.AutoencoderKL(
        block_out_channels=[32, 64, 64, 64], down_block_types=["DownEncoderBlock2D"] * 4,
        up_block_types=["UpDecoderBlock2D"] * 4, latent_channels=4)
    return togli_objectclear._catena()(
        vae=vae, text_encoder=None, text_encoder_2=None, tokenizer=None, tokenizer_2=None,
        unet=rete, scheduler=diffusers.EulerDiscreteScheduler(steps_offset=1),
        add_watermarker=False)


def test_si_apre_dai_file_e_guarda_l_oggetto(tmp_path):
    torch = pytest.importorskip("torch")
    torch.manual_seed(5)
    _in_piccolo().save_pretrained(str(tmp_path), variant="fp16")
    catena = togli_objectclear.apri_la_catena(tmp_path, torch.float32)
    pesi = {}
    for nome, dentro in (("mlp1", 24), ("mlp2", 64)):
        pesi[f"{nome}.layernorm.weight"] = torch.ones(dentro)
        pesi[f"{nome}.layernorm.bias"] = torch.zeros(dentro)
        for strato, da in (("fc1", dentro), ("fc2", 64)):
            pesi[f"{nome}.{strato}.weight"] = torch.randn(64, da)
            pesi[f"{nome}.{strato}.bias"] = torch.zeros(64)
    pesi["layer_norm.weight"], pesi["layer_norm.bias"] = torch.ones(64), torch.zeros(64)
    foto = Image.effect_noise((128, 96), 60).convert("RGB")
    buco = Image.new("L", foto.size, 0)
    buco.paste(255, (30, 20, 80, 70))
    frasi = (torch.randn(1, 77, 64), torch.zeros(1, 77, 64), torch.randn(1, 32),
             torch.zeros(1, 32))
    volte = []

    class Occhio:
        dtype = torch.float32

        def __init__(self, valore):
            self.valore = valore

        def __call__(self, pixel_values):
            assert pixel_values.shape == (1, 3, 224, 224)
            generatore = torch.Generator().manual_seed(self.valore)
            return type("Uscita", (), {"image_embeds": torch.randn(1, 24, generator=generatore)})

    def giro(valore):
        with torch.inference_mode():
            return togli_objectclear.togli_l_oggetto(
                catena, Occhio(valore), pesi, frasi, foto, buco, 3,
                torch.Generator().manual_seed(1), lambda: volte.append(1))

    uno, uguale, altro = giro(1), giro(1), giro(2)
    assert uno.size == foto.size and len(volte) == 9
    assert uno.tobytes() == uguale.tobytes()
    assert uno.tobytes() != altro.tobytes()
