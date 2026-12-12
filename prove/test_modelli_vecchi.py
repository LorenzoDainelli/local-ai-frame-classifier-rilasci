from __future__ import annotations

import os

import pytest

from officina import modelli_vecchi
from officina.miglioria import scaricamento, seedvr2


def _scrivi(posto, quanti):
    posto.parent.mkdir(parents=True, exist_ok=True)
    posto.write_bytes(b"x" * quanti)


@pytest.fixture
def case(tmp_path):
    modelli = tmp_path / "modelli"
    miniature = tmp_path / "miniature"
    pesi = scaricamento.dove(modelli) / scaricamento.PESI
    _scrivi(scaricamento.dove(modelli, "lucidflux") / "pesi" / "flux.safetensors", 100)
    _scrivi(scaricamento.dove(modelli, "faceme") / "base" / "mix.safetensors", 30)
    _scrivi(pesi / modelli_vecchi.DIT_3B, 40)
    _scrivi(pesi / (modelli_vecchi.DIT_3B + ".controllato"), 2)
    _scrivi(pesi / seedvr2.DIT, 70)
    _scrivi(pesi / (seedvr2.DIT + ".controllato"), 2)
    _scrivi(miniature / "mezzi" / "a.bin", 5)
    _scrivi(miniature / "ab" / "miniatura.avif", 9)
    _scrivi(modelli / "gara-motori" / "foto.png", 11)
    _scrivi(modelli / "gara-120" / "dati" / "clip.mp4", 13)
    _scrivi(modelli / "prova-veloce" / "esito.json", 7)
    _scrivi(modelli / "corpi" / "sam3.pt", 17)
    _scrivi(scaricamento.dove(modelli, "ldfvfi") / "pesi.pt", 19)
    _scrivi(scaricamento.dove(modelli, "gimmvfi") / "pesi.pt", 3)
    _scrivi(scaricamento.dove(modelli, "sam31") / "sam31.pt", 23)
    _scrivi(scaricamento.dove(modelli, "kandinsky") / "k.safetensors", 29)
    return modelli, miniature


def test_elenca_solo_quello_che_ce(case):
    modelli, miniature = case
    trovati = {t.chiave: t.byte for t in modelli_vecchi.trovati(modelli, miniature)}
    assert trovati == {"lucidflux": 100, "faceme": 30, "seedvr2_3b": 42, "mezzi": 5,
                       "gara_120": 13, "gara_motori": 11, "prova_veloce": 7,
                       "ldfvfi": 19, "gimmvfi": 3}


def test_libera_toglie_solo_i_vecchi(case):
    modelli, miniature = case
    liberati, rimasti = modelli_vecchi.libera(modelli, miniature)
    assert (liberati, rimasti) == (230, [])
    assert modelli_vecchi.trovati(modelli, miniature) == []
    pesi = scaricamento.dove(modelli) / scaricamento.PESI
    assert (pesi / seedvr2.DIT).stat().st_size == 70
    assert (pesi / (seedvr2.DIT + ".controllato")).is_file()
    assert (miniature / "ab" / "miniatura.avif").is_file()
    assert (modelli / "corpi" / "sam3.pt").is_file()
    assert (scaricamento.dove(modelli, "sam31") / "sam31.pt").is_file()
    assert (scaricamento.dove(modelli, "kandinsky") / "k.safetensors").is_file()
    assert not (modelli / "gara-motori").exists()
    assert not (modelli / "gara-120").exists()
    assert not (modelli / "prova-veloce").exists()



@pytest.mark.skipif(os.name == "nt", reason="i collegamenti su Windows chiedono permessi")
def test_non_segue_i_collegamenti(tmp_path):
    modelli = tmp_path / "modelli"
    miniature = tmp_path / "miniature"
    fuori = tmp_path / "foto_mie"
    _scrivi(fuori / "scatto.jpg", 50)
    miniature.mkdir(parents=True)
    (miniature / "mezzi").symlink_to(fuori, target_is_directory=True)
    casa = scaricamento.dove(modelli, "codeformer")
    casa.parent.mkdir(parents=True)
    casa.symlink_to(fuori, target_is_directory=True)
    assert modelli_vecchi.trovati(modelli, miniature) == []
    assert modelli_vecchi.libera(modelli, miniature) == (0, [])
    assert (fuori / "scatto.jpg").stat().st_size == 50


def test_dentro_un_collegamento_non_si_tocca(tmp_path):
    if os.name == "nt":
        pytest.skip("i collegamenti su Windows chiedono permessi")
    modelli = tmp_path / "modelli"
    fuori = tmp_path / "altrove"
    _scrivi(fuori / "faceme" / "mix.safetensors", 8)
    modelli.mkdir()
    (modelli / "miglioria").symlink_to(fuori, target_is_directory=True)
    assert modelli_vecchi.trovati(modelli, tmp_path / "miniature") == []
    modelli_vecchi.libera(modelli, tmp_path / "miniature")
    assert (fuori / "faceme" / "mix.safetensors").is_file()


def test_cartella_dati_raggiunta_da_un_collegamento_si_vede(tmp_path):
    vera = tmp_path / "vera"
    _scrivi(scaricamento.dove(vera / "modelli", "lucidflux") / "pesi" / "flux.safetensors", 100)
    (vera / "miniature").mkdir()
    strada = tmp_path / "strada"
    strada.symlink_to(vera, target_is_directory=True)
    trovati = {t.chiave: t.byte for t in modelli_vecchi.trovati(strada / "modelli",
                                                                 strada / "miniature")}
    assert trovati == {"lucidflux": 100}
    liberati, rimasti = modelli_vecchi.libera(strada / "modelli", strada / "miniature")
    assert (liberati, rimasti) == (100, [])
    assert not scaricamento.dove(vera / "modelli", "lucidflux").exists()


def test_gli_scaricamenti_a_meta_si_tolgono_solo_dai_modelli_pronti(tmp_path, monkeypatch):
    modelli = tmp_path / "modelli"
    miniature = tmp_path / "miniature"
    pronto = scaricamento.dove(modelli) / scaricamento.PESI
    _scrivi(pronto / seedvr2.DIT, 70)
    _scrivi(pronto / ".cache" / "huggingface" / "download" / "x.incomplete", 37)
    in_arrivo = scaricamento.dove(modelli, "kandinsky") / scaricamento.PESI
    _scrivi(in_arrivo / ".cache" / "huggingface" / "download" / "y.incomplete", 41)
    nuova = scaricamento.dove(modelli, "seedvr2.nuova") / scaricamento.PESI
    _scrivi(nuova / ".cache" / "huggingface" / "download" / "z.incomplete", 43)
    monkeypatch.setattr(scaricamento, "e_in_casa",
                        lambda cartella, nome="seedvr2": nome == "seedvr2")
    trovati = {t.chiave: t.byte for t in modelli_vecchi.trovati(modelli, miniature)}
    assert trovati == {"a_meta": 37}
    assert modelli_vecchi.libera(modelli, miniature) == (37, [])
    assert (pronto / seedvr2.DIT).stat().st_size == 70
    assert not (pronto / ".cache").exists()
    assert (in_arrivo / ".cache" / "huggingface" / "download" / "y.incomplete").is_file()
    assert (nuova / ".cache" / "huggingface" / "download" / "z.incomplete").is_file()
