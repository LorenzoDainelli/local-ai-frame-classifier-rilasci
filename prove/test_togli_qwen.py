from __future__ import annotations

import pytest
from PIL import Image

from officina.ritocco import a_blocchi, togli_qwen, togli_wan, togliere


def test_senza_i_file_dice_che_non_e_scaricato(tmp_path):
    with pytest.raises(togli_wan.MancaWan):
        togliere.apri("qwen", cartella_modelli=str(tmp_path))


def test_senza_niente_da_togliere_la_foto_resta_uguale():
    motore = object.__new__(togli_qwen.Qwen)
    foto = Image.new("RGB", (90, 60), (10, 20, 30))
    assert motore.togli(foto, Image.new("L", foto.size, 0)).tobytes() == foto.tobytes()


def test_i_ritagli_piccoli_si_ingrandiscono_e_i_grandi_no():
    assert togli_qwen.misura(1024, 768) == (1024, 768)
    larga, alta = togli_qwen.misura(64, 32)
    assert larga * alta >= togli_qwen.AREA_MINIMA and abs(larga / alta - 2) < 0.02


@pytest.mark.parametrize("misure", [(240, 176), (256, 192), (33, 95)])
def test_si_allarga_a_specchio_e_si_ritrova_la_foto(misure):
    foto = Image.effect_noise(misure, 60).convert("RGB")
    larga, dentro = togli_qwen.allargata(foto)
    assert larga.width % 32 == larga.height % 32 == 0
    assert larga.crop(dentro).tobytes() == foto.tobytes()
    maschera, stesso = togli_qwen.allargata(foto.convert("L"))
    assert maschera.size == larga.size and stesso == dentro


def test_il_contorno_sta_fuori_dalla_sagoma():
    numpy = pytest.importorskip("numpy")
    foto = Image.new("RGB", (120, 100), (10, 20, 30))
    maschera = Image.new("L", foto.size, 0)
    maschera.paste(255, (40, 30, 80, 60))
    fatta = numpy.array(togli_qwen.col_contorno(foto, maschera))
    riga = [tuple(int(voce) for voce in fatta[45, x]) == togli_qwen.ROSSO for x in range(30, 45)]
    assert [x + 30 for x, rosso in enumerate(riga) if rosso] == [35, 36, 37]
    assert (fatta[30:60, 40:80] == (10, 20, 30)).all()


def test_due_aggiunte_sullo_stesso_strato_si_sommano():
    torch = pytest.importorskip("torch")
    rete = torch.nn.ModuleDict({"uno": torch.nn.Linear(5, 7)})
    dentro = torch.randn(2, 5)
    attesa = rete["uno"](dentro)
    insiemi = []
    for davanti, forza, rango in (("a.", 1.0, 3), ("b.", 0.7, 2)):
        giu, su = torch.randn(rango, 5), torch.randn(7, rango)
        insiemi.append(({f"{davanti}uno.lora_A.weight": giu,
                         f"{davanti}uno.lora_B.weight": su}, davanti, forza))
        attesa = attesa + forza * dentro @ giu.T @ su.T
    a_blocchi.aggiungi(rete, insiemi)
    assert torch.allclose(rete["uno"](dentro), attesa, atol=1e-5)


def test_dopo_ogni_blocco_i_pesi_tornano_al_loro_posto():
    torch = pytest.importorskip("torch")

    class Rete(torch.nn.Module):

        def __init__(self):
            super().__init__()
            self.fuori = torch.nn.Linear(4, 4)
            self.dentro = torch.nn.ModuleDict({
                "blocchi": torch.nn.ModuleList([torch.nn.Linear(4, 4) for _ in range(2)])})

    rete = Rete()
    blocchi = rete.dentro["blocchi"]
    fermo = blocchi[0].weight.data_ptr()
    visti = []
    a_blocchi.uno_alla_volta(rete, ("dentro.blocchi",), "cpu")
    blocchi[0].register_forward_pre_hook(lambda questo, _: visti.append(questo.weight.data_ptr()))
    prima = torch.nn.functional.linear(torch.ones(1, 4), blocchi[0].weight, blocchi[0].bias)
    assert torch.equal(blocchi[0](torch.ones(1, 4)), prima)
    assert visti[0] != fermo and blocchi[0].weight.data_ptr() == fermo
    with pytest.raises(RuntimeError):
        blocchi[0](torch.ones(1, 9))
    assert blocchi[0].weight.data_ptr() == fermo
