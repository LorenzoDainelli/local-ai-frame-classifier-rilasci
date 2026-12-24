from __future__ import annotations

import hashlib
import importlib
import io
import json
import shutil
import sys
import zipfile

import pytest

from officina.miglioria import kandinsky, kandinsky_pesi, scaricamento


def _sha(dati: bytes) -> str:
    return hashlib.sha256(dati).hexdigest()


def _ruota(voci: dict[str, bytes]) -> bytes:
    scritto = io.BytesIO()
    with zipfile.ZipFile(scritto, "w") as ruota:
        for nome, dati in voci.items():
            ruota.writestr(nome, dati)
    return scritto.getvalue()


RUOTA_BUONA = {"diffusers/__init__.py": b"x = 1\n",
               "diffusers/models/uno.py": b"y = 2\n",
               "diffusers-0.42.1.dist-info/METADATA": b"meta"}


def test_i_numeri_veri_sono_fissati():
    assert len(kandinsky_pesi.COMMIT) == 40 and len(kandinsky_pesi.REVISIONE) == 40
    assert all(len(s) == 64 for s in kandinsky_pesi.SORGENTI.values())
    assert all(len(s) == 64 and b > 0 for s, b in kandinsky_pesi.PESI_HF.values())
    assert kandinsky_pesi.TRASFORMATORE in kandinsky_pesi.PESI_HF
    assert kandinsky_pesi.byte_circa() > 4 * 2 ** 30
    assert kandinsky_pesi.LICENZA == "MIT"


@pytest.fixture
def finto(tmp_path, monkeypatch):
    codice = {file: b"codice di " + file.encode() for file in kandinsky_pesi.SORGENTI}
    pesi = {nome: b"peso " + nome.encode() for nome in kandinsky_pesi.PESI_HF}
    ruota = _ruota(RUOTA_BUONA)
    monkeypatch.setattr(kandinsky_pesi, "SORGENTI", {f: _sha(d) for f, d in codice.items()})
    monkeypatch.setattr(kandinsky_pesi, "PESI_HF",
                        {n: (_sha(d), len(d)) for n, d in pesi.items()})
    monkeypatch.setattr(kandinsky_pesi, "IMPRONTA_RUOTA", _sha(ruota))
    monkeypatch.setattr(kandinsky_pesi.shutil, "disk_usage",
                        lambda _p: shutil._ntuple_diskusage(1, 1, 2 ** 50))
    rete = {"accesa": False}

    def accendi():
        prima = dict(rete)
        rete["accesa"] = True
        return prima

    monkeypatch.setattr(kandinsky_pesi.torcia, "con_la_rete_accesa", accendi)
    monkeypatch.setattr(kandinsky_pesi.torcia, "rimetti_la_rete_com_era",
                        lambda prima: rete.update(prima))
    stato = {"chiesti": [], "ruota": ruota, "rete": rete, "modelli": tmp_path / "modelli"}

    def prendi_testo(indirizzo):
        if indirizzo == kandinsky_pesi.RUOTA:
            return stato["ruota"]
        base = f"{scaricamento.GREZZO}/{kandinsky_pesi.DEPOSITO}/{kandinsky_pesi.COMMIT}/"
        assert indirizzo.startswith(base)
        return codice[indirizzo[len(base):]]

    def prendi_hf(repo, nome, revisione, cartella, chiave):
        assert repo == kandinsky_pesi.REPO and revisione == kandinsky_pesi.REVISIONE
        stato["chiesti"].append(nome)
        posto = cartella / nome
        posto.parent.mkdir(parents=True, exist_ok=True)
        posto.write_bytes(pesi[nome])
        return posto

    stato["opzioni"] = {"prendi_hf": prendi_hf, "prendi_testo": prendi_testo}
    return stato


def test_scarica_controlla_e_mette_al_posto(finto):
    arrivo = kandinsky_pesi.scarica(finto["modelli"], **finto["opzioni"])
    assert kandinsky_pesi.e_in_casa(finto["modelli"])
    assert (arrivo / "codice" / "kandinsky_image_sr" / "pipeline.py").is_file()
    assert (arrivo / "codice" / "LICENSE").is_file()
    assert (arrivo / "codice" / "diffusers" / "models" / "uno.py").read_bytes() == b"y = 2\n"
    assert not (arrivo / "codice" / "diffusers-0.42.1.dist-info").exists()
    for nome in kandinsky_pesi.PESI_HF:
        assert (arrivo / "pesi" / nome).is_file()
    assert not (arrivo / "pesi" / kandinsky_pesi.GREZZI).exists()
    scritto = json.loads((arrivo / "pronto.json").read_text(encoding="utf-8"))
    assert scritto["commit"] == kandinsky_pesi.COMMIT
    assert scritto["revisione"] == kandinsky_pesi.REVISIONE
    assert not finto["rete"]["accesa"]
    assert not arrivo.with_name("kandinsky.nuova").exists()


def test_lo_scaricato_a_meta_resta_e_si_vede_quanto_manca(finto):
    vero = finto["opzioni"]["prendi_hf"]
    giri = {"n": 0}
    trovati = []

    def a_meta(repo, nome, revisione, cartella, chiave):
        if nome != kandinsky_pesi.TRASFORMATORE:
            return vero(repo, nome, revisione, cartella, chiave)
        giri["n"] += 1
        meta = cartella / ".cache" / "pezzo.incomplete"
        if giri["n"] == 1:
            meta.parent.mkdir(parents=True, exist_ok=True)
            meta.write_bytes(b"peso a meta")
            raise OSError("rete caduta")
        trovati.append(meta.read_bytes())
        meta.unlink()
        return vero(repo, nome, revisione, cartella, chiave)

    opzioni = dict(finto["opzioni"], prendi_hf=a_meta)
    with pytest.raises(scaricamento.ScaricamentoFallito):
        kandinsky_pesi.scarica(finto["modelli"], **opzioni)
    passi = []
    kandinsky_pesi.scarica(finto["modelli"], a_che_punto=lambda f, t: passi.append((f, t)),
                           **opzioni)
    totale = sum(byte for _i, byte in kandinsky_pesi.PESI_HF.values())
    assert trovati == [b"peso a meta"]
    assert passi and all(t == totale for _f, t in passi)
    assert kandinsky_pesi.e_in_casa(finto["modelli"])
    assert not (kandinsky_pesi.dove(finto["modelli"]) / "pesi" / kandinsky_pesi.GREZZI).exists()


def test_gia_in_casa_non_riscarica(finto):
    kandinsky_pesi.scarica(finto["modelli"], **finto["opzioni"])
    finto["chiesti"].clear()
    kandinsky_pesi.scarica(finto["modelli"], **finto["opzioni"])
    assert finto["chiesti"] == []


def test_un_codice_cambiato_non_entra(finto):
    finto["opzioni"]["prendi_testo"] = lambda indirizzo: b"altro"
    with pytest.raises(scaricamento.ScaricamentoFallito):
        kandinsky_pesi.scarica(finto["modelli"], **finto["opzioni"])
    assert not kandinsky_pesi.dove(finto["modelli"]).exists()
    assert not finto["rete"]["accesa"]


def test_una_libreria_cambiata_non_entra(finto):
    finto["ruota"] = _ruota({"diffusers/__init__.py": b"altro"})
    with pytest.raises(scaricamento.ScaricamentoFallito):
        kandinsky_pesi.scarica(finto["modelli"], **finto["opzioni"])
    assert not kandinsky_pesi.e_in_casa(finto["modelli"])


def test_un_peso_diverso_non_entra(finto):
    vero = finto["opzioni"]["prendi_hf"]

    def guasto(repo, nome, revisione, cartella, chiave):
        posto = vero(repo, nome, revisione, cartella, chiave)
        if nome == kandinsky_pesi.TRASFORMATORE:
            posto.write_bytes(b"cambiato")
        return posto

    with pytest.raises(scaricamento.ScaricamentoFallito):
        kandinsky_pesi.scarica(finto["modelli"], **dict(finto["opzioni"], prendi_hf=guasto))
    assert not kandinsky_pesi.e_in_casa(finto["modelli"])
    assert not finto["rete"]["accesa"]


def test_un_file_toccato_dopo_non_vale_piu(finto):
    arrivo = kandinsky_pesi.scarica(finto["modelli"], **finto["opzioni"])
    (arrivo / "codice" / "kandinsky_image_sr" / "tiling.py").write_bytes(b"cambiato")
    assert not kandinsky_pesi.e_in_casa(finto["modelli"])
    assert kandinsky_pesi.motivo_del_codice_diverso(arrivo) is not None


def test_la_ruota_con_percorsi_strani_non_si_apre(tmp_path):
    with pytest.raises(scaricamento.ScaricamentoFallito):
        kandinsky_pesi.apri_la_ruota(_ruota({"diffusers/../fuori.py": b"x"}), tmp_path)
    assert not (tmp_path / "fuori.py").exists()
    kandinsky_pesi.apri_la_ruota(_ruota({"altro/x.py": b"x", "diffusers/a.py": b"a"}), tmp_path)
    assert not (tmp_path / "altro").exists() and (tmp_path / "diffusers" / "a.py").is_file()


def test_il_fattore_e_il_piu_piccolo_che_arriva_alla_misura():
    assert kandinsky.fattore(1000, 800, 1000, 800) == 1
    assert kandinsky.fattore(1000, 800, 1001, 800) == 2
    assert kandinsky.fattore(1000, 800, 2000, 1600) == 2
    assert kandinsky.fattore(1000, 800, 3000, 2400) == 4
    assert kandinsky.fattore(1000, 800, 9000, 7200) == 4


def test_senza_pesi_non_parte(tmp_path):
    with pytest.raises(kandinsky.MancaKandinsky):
        kandinsky.Kandinsky(str(tmp_path))
    with pytest.raises(kandinsky.MancaKandinsky):
        kandinsky.Kandinsky(None)


def _pacchetto_finto(radice, contenuto="x = 1\n"):
    for nome in ("diffusers", "kandinsky_image_sr"):
        (radice / nome).mkdir(parents=True, exist_ok=True)
        (radice / nome / "__init__.py").write_text(contenuto, encoding="utf-8")
    (radice / "kandinsky_image_sr" / "quantization.py").write_text(
        "import diffusers\nDA = diffusers.__file__\n", encoding="utf-8")


def test_usa_solo_la_libreria_sua_e_la_lascia_dopo(tmp_path, monkeypatch):
    casa = tmp_path / "kandinsky"
    _pacchetto_finto(casa / "codice")
    altrove = tmp_path / "altrove"
    _pacchetto_finto(altrove)
    monkeypatch.syspath_prepend(str(altrove))
    monkeypatch.setattr(kandinsky_pesi, "motivo_del_codice_diverso", lambda _c: None)
    motore = object.__new__(kandinsky.Kandinsky)
    motore.casa = casa
    motore._tubo = None
    importlib.import_module("diffusers")
    assert str(altrove) in sys.modules["diffusers"].__file__
    try:
        quantization = motore._importa()
        assert str(casa / "codice") in quantization.DA
        assert str(casa / "codice") not in sys.path
        assert kandinsky.fuori_posto(casa / "codice") == []
    finally:
        kandinsky.via_le_vecchie()


def test_una_libreria_di_un_altro_posto_si_riconosce(tmp_path):
    casa = tmp_path / "kandinsky" / "codice"
    _pacchetto_finto(casa)
    altrove = tmp_path / "altrove"
    _pacchetto_finto(altrove)
    sys.path.insert(0, str(altrove))
    try:
        kandinsky.via_le_vecchie()
        importlib.import_module("diffusers")
        assert kandinsky.fuori_posto(casa) == ["diffusers"]
    finally:
        sys.path.remove(str(altrove))
        kandinsky.via_le_vecchie()


def test_una_libreria_nuova_non_riscarica_i_pesi(finto, monkeypatch):
    kandinsky_pesi.scarica(finto["modelli"], **finto["opzioni"])
    finto["chiesti"].clear()
    finto["ruota"] = _ruota({**RUOTA_BUONA, "diffusers/__init__.py": b"x = 2\n"})
    monkeypatch.setattr(kandinsky_pesi, "IMPRONTA_RUOTA", _sha(finto["ruota"]))
    assert not kandinsky_pesi.e_in_casa(finto["modelli"])
    assert kandinsky_pesi.pesi_in_casa(finto["modelli"])
    arrivo = kandinsky_pesi.scarica(finto["modelli"], **finto["opzioni"])
    assert finto["chiesti"] == []
    assert kandinsky_pesi.e_in_casa(finto["modelli"])
    assert (arrivo / "codice" / "diffusers" / "__init__.py").read_bytes() == b"x = 2\n"
