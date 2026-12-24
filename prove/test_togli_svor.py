from __future__ import annotations

import pytest
from PIL import Image

from officina.ritocco import togli_svor, togli_wan, togliere
from officina.ritocco.pellicola import Fermato

DATI = {"num_heads": 2, "dim": 48, "in_dim": 16, "out_dim": 16, "freq_dim": 256, "ffn_dim": 64,
        "num_layers": 4, "eps": 1e-6, "vace_layers": [0, 2], "vace_in_dim": 96}


def test_senza_i_file_dice_che_non_e_scaricato(tmp_path):
    with pytest.raises(togli_wan.MancaWan):
        togliere.apri("svor", cartella_modelli=str(tmp_path))


def test_la_misura_tiene_la_forma_e_non_supera_l_area():
    for larga, alta in ((832, 480), (480, 832), (300, 300), (1600, 200), (64, 48)):
        nuova_larga, nuova_alta = togli_wan.misura(larga, alta)
        assert nuova_larga % 16 == nuova_alta % 16 == 0
        assert nuova_larga * nuova_alta <= togli_wan.AREA
        assert nuova_larga / nuova_alta == pytest.approx(larga / alta, rel=0.08)
    assert togli_wan.misura(832, 480) == (832, 480)


def test_i_fotogrammi_sono_sempre_quattro_per_volta_piu_uno():
    assert [togli_wan.quanti_servono(n) for n in (1, 2, 80, 81, 82)] == [1, 81, 81, 81, 85]
    assert togli_wan.allungati([1, 2], 4) == [1, 2, 2, 2]


@pytest.fixture
def piccolo(monkeypatch):
    torch = pytest.importorskip("torch")
    diffusers = pytest.importorskip("diffusers")
    torch.manual_seed(1)
    modello = diffusers.WanVACETransformer3DModel(**togli_svor.configurazione(DATI))
    vae = diffusers.AutoencoderKLWan(base_dim=8)
    pesi = dict(modello.state_dict())
    togli_wan.metti_i_pesi(modello, pesi, torch.bfloat16)
    vae.to(torch.bfloat16).eval()
    motore = object.__new__(togli_svor.Svor)
    motore.fermati = lambda: False
    motore._pronto = (modello, vae)
    monkeypatch.setattr(togli_svor, "PASSI", 2)
    return motore


def _scena(quanti):
    quadri = [Image.new("RGB", (48, 32), (90, 120, 40 + n)) for n in range(quanti)]
    buco = Image.new("L", (48, 32), 0)
    buco.paste(255, (16, 8, 32, 24))
    return (togli_wan.in_tensore(quadri), togli_wan.in_maschera([buco] * quanti))


@pytest.mark.parametrize("quanti", [1, 5])
def test_il_giro_intero_rende_gli_stessi_fotogrammi(piccolo, quanti):
    import torch

    with torch.inference_mode():
        uscita = piccolo._calcola(*_scena(quanti), "cpu", torch.bfloat16)
        ancora = piccolo._calcola(*_scena(quanti), "cpu", torch.bfloat16)
    assert uscita.shape == (1, 3, quanti, 32, 48)
    assert torch.isfinite(uscita).all() and torch.equal(uscita, ancora)
    fatti = togli_wan.in_quadri(uscita)
    assert len(fatti) == quanti and fatti[0].size == (48, 32)


def test_si_ferma_fra_un_passo_e_l_altro(piccolo):
    import torch

    piccolo.fermati = lambda: True
    with torch.inference_mode(), pytest.raises(Fermato):
        piccolo._calcola(*_scena(1), "cpu", torch.bfloat16)


def test_quello_da_togliere_non_arriva_al_modello(piccolo):
    import torch

    video, maschera = _scena(5)
    altro = torch.where(maschera > 0, 255.0 - video, video)
    vae = piccolo._pronto[1].float()
    with torch.inference_mode():
        assert torch.equal(togli_svor.contesto(vae, video, maschera),
                           togli_svor.contesto(vae, altro, maschera))


def test_i_pesi_aggiunti_si_sommano_al_posto_giusto():
    torch = pytest.importorskip("torch")
    pesi = {"blocks.0.self_attn.q.weight": torch.zeros(4, 4),
            "head.head.weight": torch.zeros(4, 4)}
    lora = {"lora_unet__blocks_0_self_attn_q.lora_down.weight": torch.ones(2, 4),
            "lora_unet__blocks_0_self_attn_q.lora_up.weight": torch.ones(4, 2),
            "lora_unet__blocks_0_self_attn_q.alpha": torch.tensor(1.0)}
    togli_wan.somma_lora(pesi, lora)
    assert torch.equal(pesi["blocks.0.self_attn.q.weight"], torch.ones(4, 4))
    assert not pesi["head.head.weight"].any()
    with pytest.raises(togli_wan.MancaWan):
        togli_wan.somma_lora({"altro.weight": torch.zeros(4, 4)}, lora)


def test_le_frasi_pronte_hanno_la_forma_giusta():
    torch = pytest.importorskip("torch")
    for nome, parole in (("svor_si", 10), ("svor_no", 126)):
        una = togli_wan.frase(nome, "cpu", torch.float32)
        assert una.shape == (1, 512, 4096)
        assert una[0, :parole].any(dim=1).all() and not una[0, parole:].any()
