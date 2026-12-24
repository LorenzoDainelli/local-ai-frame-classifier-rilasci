from __future__ import annotations

import pytest
from PIL import Image

from officina.ritocco import togli_effecterase, togli_wan, togliere

DATI = {"num_heads": 2, "dim": 48, "out_dim": 16, "freq_dim": 256, "ffn_dim": 64,
        "num_layers": 2, "eps": 1e-6}


def test_senza_i_file_dice_che_non_e_scaricato(tmp_path):
    with pytest.raises(togli_wan.MancaWan):
        togliere.apri("effecterase", cartella_modelli=str(tmp_path))


def test_i_tempi_sono_quelli_degli_autori():
    pytest.importorskip("torch")
    pytest.importorskip("diffusers")
    tempi = togli_wan.dai_tempi(5.0, 4, "cpu", fino_a_zero=True)
    assert tempi.timesteps.tolist() == pytest.approx([1000.0, 937.5, 833.3333, 625.0])
    assert float(tempi.sigmas[-1]) == 0.0


def test_le_parole_hanno_due_strade_e_l_oggetto_conta(monkeypatch):
    torch = pytest.importorskip("torch")
    diffusers = pytest.importorskip("diffusers")
    torch.manual_seed(2)
    modello = diffusers.WanTransformer3DModel(**togli_effecterase.configurazione(DATI)).eval()
    for blocco in modello.blocks:
        blocco.attn2.set_processor(togli_effecterase.DueStrade())
    testo = togli_wan.frase("effecterase_si", "cpu", torch.float32)
    latenti, guardare = torch.randn(1, 16, 2, 4, 6), torch.randn(1, 32, 2, 4, 6)

    def giro(oggetto):
        return togli_effecterase.togli_il_rumore(
            modello, latenti, guardare, testo, oggetto,
            togli_wan.dai_tempi(5.0, 2, "cpu", fino_a_zero=True), lambda: None)

    with torch.inference_mode():
        uno = giro(torch.zeros(1, 48))
        due = giro(torch.ones(1, 48) * 3)
    assert uno.shape == latenti.shape and torch.isfinite(uno).all()
    assert not torch.equal(uno, due)
    assert not modello.condition_embedder.text_embedder._forward_hooks


def test_l_oggetto_si_ritaglia_da_solo_su_nero():
    pytest.importorskip("torch")
    quadro = Image.new("RGB", (80, 60), (200, 100, 50))
    buco = Image.new("L", (80, 60), 0)
    buco.paste(255, (60, 10, 80, 50))
    vista = togli_effecterase.l_oggetto_da_solo(quadro, buco)
    assert vista.shape == (1, 3, 224, 224)
    assert vista[0, 0].max() == pytest.approx(200 / 255)
    assert (vista[0, :, :, 0] == 0).all() and (vista[0, :, :, -1] == 0).all()


def test_senza_niente_da_togliere_rende_gli_stessi_quadri():
    motore = object.__new__(togli_effecterase.EffectErase)
    quadri = [Image.new("RGB", (32, 32), (n, 0, 0)) for n in range(3)]
    vuoti = [Image.new("L", (32, 32), 0)] * 3
    assert [q.tobytes() for q in motore.video(quadri, vuoti)] == [q.tobytes() for q in quadri]


def test_i_pesi_aggiunti_che_non_combaciano_si_rifiutano():
    torch = pytest.importorskip("torch")
    lora = {"pipe.dit.a.lora_A.default.weight": torch.ones(2, 4),
            "pipe.dit.a.lora_B.default.weight": torch.ones(4, 2)}
    pesi = {"a.weight": torch.zeros(4, 4)}
    togli_wan.somma_peft(pesi, lora, "pipe.dit.")
    assert torch.equal(pesi["a.weight"], torch.full((4, 4), 2.0))
    with pytest.raises(togli_wan.MancaWan):
        togli_wan.somma_peft({}, lora, "pipe.dit.")
