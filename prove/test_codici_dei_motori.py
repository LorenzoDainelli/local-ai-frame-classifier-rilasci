import sys

import pytest

from officina.miglioria import lucidflux, scaricamento


@pytest.fixture
def due_codici(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(scaricamento, "_CODICI_MESSI", [], raising=False)
    for nome in [n for n in sys.modules if n == "src" or n.startswith("src.")]:
        monkeypatch.delitem(sys.modules, nome)
    primo = tmp_path / "primo"
    (primo / scaricamento.CODICE / "src" / "flux").mkdir(parents=True)
    (primo / scaricamento.CODICE / "src" / "flux" / "__init__.py").write_text("CHI = 'primo'\n")
    secondo = tmp_path / "secondo"
    (secondo / scaricamento.CODICE / "src" / "core").mkdir(parents=True)
    (secondo / scaricamento.CODICE / "src" / "__init__.py").write_text("")
    (secondo / scaricamento.CODICE / "src" / "core" / "__init__.py").write_text("CHI = 'secondo'\n")
    yield primo, secondo
    for nome in [n for n in sys.modules if n == "src" or n.startswith("src.")]:
        sys.modules.pop(nome, None)


def test_un_motore_dopo_l_altro_trova_il_suo_codice(due_codici):
    import importlib

    primo, secondo = due_codici
    scaricamento.metti_il_codice_in_fondo(primo)
    assert importlib.import_module("src.flux").CHI == "primo"
    scaricamento.metti_il_codice_in_fondo(secondo)
    assert importlib.import_module("src.core").CHI == "secondo"
    assert str(primo / scaricamento.CODICE) not in sys.path
    scaricamento.metti_il_codice_in_fondo(primo)
    assert importlib.import_module("src.flux").CHI == "primo"
    assert str(secondo / scaricamento.CODICE) not in sys.path


def test_una_cartella_src_estranea_non_blocca_il_motore_dopo(due_codici, tmp_path):
    import importlib

    primo, secondo = due_codici
    estranea = tmp_path / "libreria"
    (estranea / "src").mkdir(parents=True)
    sys.path.append(str(estranea))
    for _ in range(2):
        scaricamento.metti_il_codice_in_fondo(primo)
        assert importlib.import_module("src.flux").CHI == "primo"
        scaricamento.metti_il_codice_in_fondo(secondo)
        assert importlib.import_module("src.core").CHI == "secondo"


def test_swinir_riceve_una_misura_che_sa_dividere():
    torch = pytest.importorskip("torch")
    viste = []

    class Finta:
        window_size = 8
        unshuffle_scale = 8

        def __call__(self, x):
            viste.append(tuple(x.shape[-2:]))
            return x * 0.5

    unita = torch.rand(1, 3, 2160, 3840)
    pulita = lucidflux.per_swinir(Finta(), unita)
    assert viste == [(2176, 3840)]
    assert tuple(pulita.shape[-2:]) == (2160, 3840)
    assert torch.allclose(pulita, unita * 0.5)
    piccola = torch.rand(1, 3, 16, 16)
    assert tuple(lucidflux.per_swinir(Finta(), piccola).shape[-2:]) == (16, 16)
    assert viste[-1] == (64, 64)


def test_swinir_a_strisce_da_lo_stesso_risultato_di_tutto_insieme(monkeypatch):
    torch = pytest.importorskip("torch")
    import torch.nn.functional as F
    from torch import nn

    class Coda(nn.Module):
        def __init__(self):
            super().__init__()
            torch.manual_seed(0)
            self.window_size, self.unshuffle_scale, self.upscale = 8, 8, 8
            self.upsampler, self.img_range = "nearest+conv", 1.0
            self.mean = torch.tensor((0.4488, 0.4371, 0.4040)).view(1, 3, 1, 1)
            self.conv_first = nn.Sequential(nn.PixelUnshuffle(8), nn.Conv2d(192, 12, 3, 1, 1))
            self.corpo = nn.Conv2d(12, 12, 3, 1, 1)
            self.conv_after_body = nn.Conv2d(12, 12, 3, 1, 1)
            self.conv_before_upsample = nn.Sequential(nn.Conv2d(12, 8, 3, 1, 1),
                                                      nn.LeakyReLU(inplace=True))
            self.conv_up1, self.conv_up2, self.conv_up3, self.conv_hr = (
                nn.Conv2d(8, 8, 3, 1, 1) for _ in range(4))
            self.conv_last = nn.Conv2d(8, 3, 3, 1, 1)
            self.lrelu = nn.LeakyReLU(negative_slope=0.2, inplace=True)

        def forward_features(self, x):
            return self.corpo(x)

        def forward(self, x):
            alto, largo = x.shape[2:]
            self.mean = self.mean.type_as(x)
            x = (x - self.mean) * self.img_range
            x = self.conv_first(x)
            x = self.conv_after_body(self.forward_features(x)) + x
            x = self.conv_before_upsample(x)
            x = self.lrelu(self.conv_up1(F.interpolate(x, scale_factor=2, mode="nearest")))
            x = self.lrelu(self.conv_up2(F.interpolate(x, scale_factor=2, mode="nearest")))
            x = self.lrelu(self.conv_up3(F.interpolate(x, scale_factor=2, mode="nearest")))
            x = self.conv_last(self.lrelu(self.conv_hr(x)))
            x = x / self.img_range + self.mean
            return x[:, :, :alto * self.upscale, :largo * self.upscale]

    rete = Coda().eval()
    unita = torch.rand(1, 3, 200, 136, dtype=torch.float64)
    rete = rete.double()
    with torch.no_grad():
        intera = rete(F.pad(unita, (0, 56, 0, 56), mode="reflect"))[..., :200, :136]
        monkeypatch.setattr(lucidflux, "BYTE_PER_STRISCIA", 1)
        assert lucidflux.righe_per_striscia(24) == 1
        a_strisce = lucidflux.per_swinir(rete, unita)
        allungata = F.pad(unita, (0, 56, 0, 56), mode="reflect")
        grezza = lucidflux._swinir_a_strisce(rete, allungata)
        assert torch.allclose(grezza, rete(allungata), rtol=0, atol=1e-12)
        assert grezza.std() > 0.01
    assert tuple(a_strisce.shape[-2:]) == (200, 136)
    assert torch.allclose(a_strisce, intera.float().clamp(0.0, 1.0), rtol=0, atol=1e-6)


def test_i_blocchi_sul_disco_restano_legati_al_file_e_sono_uguali(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("safetensors")
    import numpy as np
    from safetensors import safe_open
    from safetensors.torch import save_file

    file = tmp_path / "pesi.safetensors"
    torch.manual_seed(1)
    pesi = {"single_blocks.0.linear.weight": torch.randn(7, 5).to(torch.bfloat16),
            "single_blocks.0.scale": torch.randn(3).to(torch.bfloat16),
            "single_blocks.1.norm": torch.tensor(1.5, dtype=torch.bfloat16)}
    save_file(pesi, str(file))
    letti = lucidflux.tensori_dal_file(file, list(pesi))
    with safe_open(str(file), framework="pt") as aperto:
        for nome in pesi:
            assert letti[nome].dtype == torch.bfloat16
            assert torch.equal(letti[nome], aperto.get_tensor(nome))
    prima = letti["single_blocks.1.norm"].item()
    with open(file, "r+b") as aperto:
        aperto.seek(-2, 2)
        aperto.write(np.array([-2.5], dtype=np.float32).view(np.int16)[1:].tobytes())
    assert prima == 1.5
    assert letti["single_blocks.1.norm"].item() == -2.5
    with pytest.raises(ValueError):
        save_file({"x": torch.zeros(2)}, str(tmp_path / "f32.safetensors"))
        lucidflux.tensori_dal_file(tmp_path / "f32.safetensors", ["x"])
