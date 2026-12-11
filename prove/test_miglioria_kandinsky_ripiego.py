from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from officina.miglioria import catena, kandinsky, motori
from prove.test_miglioria import _jpeg

QUI = "prove.test_miglioria_kandinsky_ripiego"


class OutOfMemoryError(RuntimeError):
    pass


class FintoKandinsky:
    nome = motori.KANDINSKY
    versione = "prova-k"
    guasto: BaseException | None = None
    guasto_all_apertura: BaseException | None = None
    spenti = 0

    def __init__(self, **_opzioni) -> None:
        if type(self).guasto_all_apertura is not None:
            raise type(self).guasto_all_apertura

    def foto(self, immagine, larghezza: int, altezza: int):
        if type(self).guasto is not None:
            raise type(self).guasto
        grande = immagine.resize((larghezza, altezza), Image.Resampling.BICUBIC)
        return grande.point(lambda valore: (valore * 5 + 1) % 256)

    def spegni(self) -> None:
        type(self).spenti += 1


class FintoSeed:
    nome = motori.SEEDVR2
    versione = "prova-s"
    fatte = 0

    def __init__(self, **_opzioni) -> None:
        pass

    def foto(self, immagine, larghezza: int, altezza: int):
        type(self).fatte += 1
        grande = immagine.resize((larghezza, altezza), Image.Resampling.LANCZOS)
        return grande.point(lambda valore: 255 - valore)

    def spegni(self) -> None:
        pass


@pytest.fixture
def finti(monkeypatch):
    monkeypatch.setitem(motori.FOTO, motori.KANDINSKY, f"{QUI}:FintoKandinsky")
    monkeypatch.setitem(motori.FOTO, motori.SEEDVR2, f"{QUI}:FintoSeed")
    monkeypatch.setattr(FintoKandinsky, "guasto", None)
    monkeypatch.setattr(FintoKandinsky, "guasto_all_apertura", None)
    monkeypatch.setattr(FintoKandinsky, "spenti", 0)
    monkeypatch.setattr(FintoSeed, "fatte", 0)
    return FintoKandinsky


def _lavoro(tmp_path: Path) -> dict:
    originale = tmp_path / "piccola.jpg"
    _jpeg(originale, (160, 120), "2019:05:06 07:08:09")
    return {"genere": "immagine", "originale": str(originale),
            "uscita": str(tmp_path / "fuori.jpg"),
            "motori": {"foto": motori.KANDINSKY, "volti": None}, "misura": "4k"}


def _nomi(esito: dict) -> list[str]:
    return [usato["nome"] for usato in esito["motori"]]


def test_con_kandinsky_la_foto_la_fa_lui_e_seedvr2_non_si_tocca(tmp_path, finti):
    esito = catena.foto(_lavoro(tmp_path))
    assert _nomi(esito) == [motori.KANDINSKY]
    assert FintoSeed.fatte == 0
    assert finti.spenti == 1


@pytest.mark.parametrize("guasto", [
    kandinsky.MancaKandinsky("Kandinsky ha bisogno della scheda video."),
    OutOfMemoryError("CUDA out of memory. Tried to allocate 2.00 GiB"),
    RuntimeError("CUDA error: out of memory"),
])
def test_se_kandinsky_non_c_e_o_non_entra_nella_scheda_la_fa_seedvr2(tmp_path, finti,
                                                                       guasto):
    finti.guasto = guasto
    esito = catena.foto(_lavoro(tmp_path))
    assert _nomi(esito) == [motori.SEEDVR2]
    assert FintoSeed.fatte == 1
    assert finti.spenti == 1
    with Image.open(tmp_path / "fuori.jpg") as fatta:
        assert fatta.size == (esito["larghezza"], esito["altezza"])


def test_se_kandinsky_non_si_apre_la_fa_seedvr2(tmp_path, finti):
    finti.guasto_all_apertura = kandinsky.MancaKandinsky("Kandinsky non è ancora stato "
                                                         "scaricato.")
    esito = catena.foto(_lavoro(tmp_path))
    assert _nomi(esito) == [motori.SEEDVR2]


@pytest.mark.parametrize("guasto", [
    MemoryError(),
    RuntimeError("DefaultCPUAllocator: not enough memory"),
    ValueError("un difetto vero"),
])
def test_gli_altri_guasti_non_si_nascondono_dietro_seedvr2(tmp_path, finti, guasto):
    finti.guasto = guasto
    with pytest.raises(type(guasto)):
        catena.foto(_lavoro(tmp_path))
    assert FintoSeed.fatte == 0
    assert not (tmp_path / "fuori.jpg").exists()


def test_un_guasto_di_seedvr2_non_cambia_strada(tmp_path, monkeypatch, finti):
    lavoro = _lavoro(tmp_path)
    lavoro["motori"]["foto"] = motori.SEEDVR2
    monkeypatch.setattr(FintoSeed, "foto", lambda *argomenti: (_ for _ in ()).throw(
        OutOfMemoryError("CUDA out of memory")))
    with pytest.raises(OutOfMemoryError):
        catena.foto(lavoro)
