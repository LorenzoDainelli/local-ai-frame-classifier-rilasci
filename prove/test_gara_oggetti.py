from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "strumenti"))

import gara_oggetti as gara


def _risposte() -> dict:
    categorie = [{"id": i + 1, "name": nome, "synonyms": [nome, "altro " + nome],
                  "frequency": "f"} for i, nome in enumerate(gara.OGGETTI)]
    telefono = categorie[0]["id"]
    cane = next(c["id"] for c in categorie if c["name"] == "dog")
    foto = [
        {"id": 1, "coco_url": "http://images.cocodataset.org/val2017/1.jpg", "width": 100,
         "height": 80, "neg_category_ids": [cane], "not_exhaustive_category_ids": []},
        {"id": 2, "coco_url": "http://images.cocodataset.org/val2017/2.jpg", "width": 100,
         "height": 80, "neg_category_ids": [telefono], "not_exhaustive_category_ids": []},
        {"id": 3, "coco_url": "http://images.cocodataset.org/train2017/3.jpg", "width": 100,
         "height": 80, "neg_category_ids": [], "not_exhaustive_category_ids": []},
    ]
    note = [
        {"image_id": 1, "category_id": telefono, "area": 400.0, "bbox": [10, 10, 20, 20],
         "segmentation": [[10, 10, 30, 10, 30, 30, 10, 30]]},
        {"image_id": 2, "category_id": cane, "area": 1600.0, "bbox": [40, 20, 40, 40],
         "segmentation": [[40, 20, 80, 20, 80, 60, 40, 60]]},
        {"image_id": 3, "category_id": cane, "area": 1600.0, "bbox": [0, 0, 40, 40],
         "segmentation": [[0, 0, 40, 0, 40, 40, 0, 40]]},
    ]
    return {"categories": categorie, "images": foto, "annotations": note}


@pytest.fixture
def cartella(tmp_path, monkeypatch):
    from PIL import Image

    flusso = io.BytesIO()
    with zipfile.ZipFile(flusso, "w") as dentro:
        dentro.writestr("lvis_v1_val.json", json.dumps(_risposte()))
    dati = flusso.getvalue()
    (tmp_path / "lvis_v1_val.json.zip").write_bytes(dati)
    import hashlib

    monkeypatch.setattr(gara, "RISPOSTE", ("non-si-scarica", hashlib.sha256(dati).hexdigest(),
                                           len(dati)))
    (tmp_path / "foto").mkdir()
    for nome in ("1.jpg", "2.jpg"):
        Image.new("RGB", (100, 80), (120, 110, 100)).save(tmp_path / "foto" / nome)
    return tmp_path


def test_le_parole_sono_inglese_semplice_senza_parentesi():
    assert gara.parole_di({"name": "car_(automobile)", "synonyms": ["car_(automobile)",
                                                                     "auto_(automobile)"]}) \
        == ["car", "auto"]
    assert gara.parole_di({"name": "cellular_telephone",
                           "synonyms": ["cellular_telephone", "cellphone", "mobile_phone",
                                        "smart_phone"]}) == ["cell phone", "cellular telephone",
                                                             "cellphone"]


def test_risposte_con_impronta_diversa_si_fermano(cartella, monkeypatch):
    monkeypatch.setattr(gara, "RISPOSTE", ("non-si-scarica", "0" * 64, 1))
    with pytest.raises(SystemExit, match="impronta"):
        gara.scarica(cartella)


def test_il_piano_prende_solo_foto_controllate_di_val2017(cartella):
    disegno = gara.piano(gara.leggi_le_risposte(cartella))
    assert disegno["foto"] and set(disegno["foto"]) == {1, 2}
    assert disegno["quante"]["cellular_telephone"] == {"con": 1, "senza": 1}
    assert disegno["quante"]["dog"] == {"con": 1, "senza": 1}


def test_un_oggetto_che_lvis_non_ha_ferma_la_gara(cartella, monkeypatch):
    monkeypatch.setattr(gara, "OGGETTI", gara.OGGETTI + ("drago_volante",))
    with pytest.raises(SystemExit, match="drago_volante"):
        gara.piano(gara.leggi_le_risposte(cartella))


@pytest.mark.parametrize("condizione", gara.CONDIZIONI)
def test_ogni_condizione_rovina_senza_rompere_la_foto(condizione):
    from PIL import Image

    foto = Image.new("RGB", (120, 90), (200, 180, 160))
    rovinata = gara.rovina(foto, condizione, 7, [(10, 10, 40, 40)])
    assert rovinata.mode == "RGB"
    if condizione == "piccolo":
        assert max(rovinata.size) == 256 or max(rovinata.size) <= 256
    else:
        assert rovinata.size == foto.size


def test_la_sagoma_vera_e_la_sovrapposizione():
    import numpy

    vera = gara.maschera_vera([[0, 0, 10, 0, 10, 10, 0, 10]], 20, 20, 1.0, 1.0)
    assert 100 <= vera.sum() <= 121
    assert gara.sovrapposizione([(0.9, vera.copy())], vera, 0.5) == 1.0
    assert gara.sovrapposizione([(0.3, vera.copy())], vera, 0.5) == 0.0
    meta = numpy.zeros_like(vera)
    meta[:, :5] = vera[:, :5]
    assert 0.3 < gara.sovrapposizione([(0.9, meta)], vera, 0.5) < 0.7
    assert gara.visibile(vera, [(0, 0, 4, 20)], 1.0, 1.0) < 0.7


def test_i_pezzi_si_dividono_le_foto_senza_doppioni():
    elenco = list(range(53))
    pezzi = [gara.pezzo_di(elenco, p, 4) for p in range(1, 5)]
    assert sorted(n for pezzo in pezzi for n in pezzo) == elenco


class _Finto:

    def cerca(self, immagine, parole):
        import numpy

        tutta = numpy.ones((immagine.height, immagine.width), dtype=bool)
        return {p: ([(0.8, tutta)] if p.startswith("cell") else [(0.2, tutta)])
                for p in parole}


def test_la_corsa_e_il_resoconto(cartella, tmp_path):
    esito = gara.corri(cartella, 1, 1, _Finto())
    condizioni = {r["condizione"] for r in esito["righe"]}
    assert condizioni == set(gara.CONDIZIONI)
    telefono = [r for r in esito["righe"] if r["oggetto"] == "cellular_telephone"]
    assert {r["c_e"] for r in telefono} == {True, False}
    con = next(r for r in telefono if r["c_e"] and r["condizione"] == "originale")
    assert con["sicurezza"]["parola"] == 0.8 and con["piccolo"] is False
    assert "sagoma" in con
    file = tmp_path / "pezzo-1.json"
    file.write_text(json.dumps(esito))
    tutto = gara.unisci([file])
    presenza = tutto["varianti"]["parola"]["soglie"]["0.5"]["presenza"]
    assert presenza["facili"]["con"] == 2 and presenza["facili"]["senza"] == 2
    assert presenza["facili"]["trovati_pct"] == 50.0
    assert presenza["facili"]["falsi_pct"] == 50.0
    testo = gara.resoconto(tutto)
    assert "Gara degli oggetti" in testo and "una parola sola" in testo


def test_un_oggetto_si_trova_anche_per_sinonimo(cartella, tmp_path, monkeypatch):
    import hashlib

    dati = _risposte()
    orologio = next(c for c in dati["categories"] if c["name"] == "wristwatch")
    orologio["name"], orologio["synonyms"] = "watch", ["watch", "wristwatch"]
    flusso = io.BytesIO()
    with zipfile.ZipFile(flusso, "w") as dentro:
        dentro.writestr("lvis_v1_val.json", json.dumps(dati))
    (cartella / "lvis_v1_val.json.zip").write_bytes(flusso.getvalue())
    monkeypatch.setattr(gara, "RISPOSTE", ("non-si-scarica",
                                           hashlib.sha256(flusso.getvalue()).hexdigest(),
                                           len(flusso.getvalue())))
    disegno = gara.piano(gara.leggi_le_risposte(cartella))
    assert any(v["nome"] == "watch" for v in disegno["oggetti"].values())
