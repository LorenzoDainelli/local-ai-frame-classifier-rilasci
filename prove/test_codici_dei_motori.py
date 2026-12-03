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
