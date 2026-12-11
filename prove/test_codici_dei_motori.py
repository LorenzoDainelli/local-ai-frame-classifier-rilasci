import sys

import pytest

from officina.miglioria import scaricamento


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


def test_un_codice_con_cartelle_senza_init_lascia_il_posto_al_motore_dopo(due_codici):
    import importlib

    primo, secondo = due_codici
    profonda = primo / scaricamento.CODICE / "src" / "pezzi" / "dentro"
    profonda.mkdir(parents=True)
    (profonda / "modulo.py").write_text("CHI = 'profondo'\n")
    for _ in range(2):
        scaricamento.metti_il_codice_in_fondo(primo)
        assert importlib.import_module("src.pezzi.dentro.modulo").CHI == "profondo"
        assert importlib.import_module("src.flux").CHI == "primo"
        scaricamento.metti_il_codice_in_fondo(secondo)
        assert importlib.import_module("src.core").CHI == "secondo"
        assert not [n for n in sys.modules if n.startswith("src.pezzi")]
