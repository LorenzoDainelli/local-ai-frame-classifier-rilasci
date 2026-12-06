from __future__ import annotations

from pathlib import Path

import pytest

from officina import cartelle


@pytest.fixture(autouse=True)
def senza_attese(monkeypatch):
    monkeypatch.setattr(cartelle, "ATTESA", 0)


def _due_cartelle(tmp_path):
    arrivo = tmp_path / "torch"
    arrivo.mkdir()
    (arrivo / "vecchio.txt").write_text("vecchio", encoding="utf-8")
    nuova = tmp_path / "torch.nuova"
    nuova.mkdir()
    (nuova / "nuovo.txt").write_text("nuovo", encoding="utf-8")
    return nuova, arrivo


def test_la_nuova_prende_il_posto_della_vecchia(tmp_path):
    nuova, arrivo = _due_cartelle(tmp_path)
    cartelle.metti_al_posto(nuova, arrivo)
    assert (arrivo / "nuovo.txt").exists() and not (arrivo / "vecchio.txt").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["torch"]


def test_se_l_antivirus_tiene_la_cartella_per_un_attimo_si_riprova(tmp_path, monkeypatch):
    nuova, arrivo = _due_cartelle(tmp_path)
    vero = Path.rename
    rifiuti = {"quanti": 2}

    def rinomina(self, verso):
        if self == nuova and rifiuti["quanti"]:
            rifiuti["quanti"] -= 1
            raise PermissionError(13, "file in uso da un altro processo")
        return vero(self, verso)

    monkeypatch.setattr(Path, "rename", rinomina)
    cartelle.metti_al_posto(nuova, arrivo)
    assert rifiuti["quanti"] == 0
    assert (arrivo / "nuovo.txt").exists()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["torch"]


def test_se_resta_bloccata_la_vecchia_torna_intera(tmp_path, monkeypatch):
    nuova, arrivo = _due_cartelle(tmp_path)
    vero = Path.rename

    def rinomina(self, verso):
        if self == nuova:
            raise PermissionError(13, "file in uso da un altro processo")
        return vero(self, verso)

    monkeypatch.setattr(Path, "rename", rinomina)
    with pytest.raises(PermissionError):
        cartelle.metti_al_posto(nuova, arrivo)
    assert (arrivo / "vecchio.txt").read_text(encoding="utf-8") == "vecchio"
    assert not arrivo.with_name("torch.vecchia").exists()


def test_senza_una_vecchia_la_nuova_entra_e_basta(tmp_path):
    nuova = tmp_path / "torch.nuova"
    nuova.mkdir()
    cartelle.metti_al_posto(nuova, tmp_path / "torch")
    assert (tmp_path / "torch").is_dir() and not nuova.exists()


def test_sostituire_un_file_tenuto_aperto_riprova_finche_si_libera(tmp_path, monkeypatch):
    import os

    nuovo = tmp_path / "voto.json.nuovo"
    nuovo.write_text("2", encoding="utf-8")
    arrivo = tmp_path / "voto.json"
    arrivo.write_text("1", encoding="utf-8")
    vero = os.replace
    volte = []

    def tenuto(da, verso):
        volte.append(1)
        if len(volte) < 3:
            raise PermissionError(13, "tenuto aperto")
        vero(da, verso)

    monkeypatch.setattr(os, "replace", tenuto)
    cartelle.sostituisci(nuovo, arrivo)
    assert arrivo.read_text(encoding="utf-8") == "2" and len(volte) == 3


def test_sostituire_si_arrende_dopo_i_tentativi_e_non_tocca_il_vecchio(tmp_path, monkeypatch):
    import os

    nuovo = tmp_path / "voto.json.nuovo"
    nuovo.write_text("2", encoding="utf-8")
    arrivo = tmp_path / "voto.json"
    arrivo.write_text("1", encoding="utf-8")

    def sempre(da, verso):
        raise PermissionError(13, "tenuto aperto")

    monkeypatch.setattr(os, "replace", sempre)
    with pytest.raises(PermissionError):
        cartelle.sostituisci(nuovo, arrivo)
    assert arrivo.read_text(encoding="utf-8") == "1"


def test_leggere_un_file_tenuto_aperto_riprova(tmp_path, monkeypatch):
    posto = tmp_path / "voto.json"
    posto.write_text("ciao", encoding="utf-8")
    vero = Path.read_text
    volte = []

    def tenuto(self, *a, **k):
        volte.append(1)
        if len(volte) < 2:
            raise PermissionError(13, "tenuto aperto")
        return vero(self, *a, **k)

    monkeypatch.setattr(Path, "read_text", tenuto)
    assert cartelle.leggi_testo(posto) == "ciao" and len(volte) == 2
