from __future__ import annotations

import types

from PIL import Image

from officina import modelli_in_casa
from officina.corpi import imparate
from officina.miglioria import kandinsky_pesi
from officina.web import da_sistemare, lavori, prova_sul_video, riquadri

RIGHE = [{"file_id": 1, "fotogramma": 9, "istante_ms": 90}, {"file_id": 2, "fotogramma": -1},
         {"file_id": 1, "fotogramma": 3, "istante_ms": 30},
         {"file_id": 1, "fotogramma": 9, "istante_ms": 90},
         {"file_id": 3, "fotogramma": 5, "istante_ms": 50},
         {"file_id": 1, "fotogramma": 6, "istante_ms": 60}]


def _colore(riga) -> tuple:
    return (riga["file_id"], riga["fotogramma"] + 1, 0)


def _finti(monkeypatch, salta=()):
    aperti, singoli = [], []

    def passaggio(_archivio, file_id, righe):
        aperti.append(file_id)
        for f in sorted(righe):
            if f not in salta:
                yield f, Image.new("RGB", (32, 32), _colore(righe[f]))

    def uno(_archivio, riga):
        singoli.append((riga["file_id"], riga["fotogramma"]))
        return Image.new("RGB", (32, 32), _colore(riga))

    monkeypatch.setattr(prova_sul_video, "_in_un_passaggio", passaggio)
    monkeypatch.setattr(prova_sul_video, "_leggi_dall_archivio", uno)
    return aperti, singoli


def test_ogni_video_si_apre_una_volta_e_nessuna_sagoma_si_perde(archivio, monkeypatch):
    aperti, singoli = _finti(monkeypatch, salta=(6,))
    prova = prova_sul_video.ProvaSulVideo(archivio, turno=lavori.TurnoDellaScheda(),
                                          al_clic=object())
    visti = {n: im.getpixel((0, 0)) for n, im in prova._da_studiare(RIGHE)}
    assert visti == {n: _colore(riga) for n, riga in enumerate(RIGHE)}
    assert aperti == [1]
    assert sorted(singoli) == [(1, 6), (2, -1), (3, 5)]


def test_l_allenamento_riceve_le_sagome_nell_ordine_di_prima(archivio, monkeypatch):
    prova = prova_sul_video.ProvaSulVideo(archivio, turno=lavori.TurnoDellaScheda(),
                                          al_clic=object())
    righe = [{"id": n, "file_id": 1, "fotogramma": n} for n in range(8)]
    ricevuti = []
    monkeypatch.setattr(prova_sul_video, "parte_del_nodo", lambda *_: 1)
    monkeypatch.setattr(imparate, "sagome_della_parte", lambda *_: righe)
    monkeypatch.setattr(imparate, "esempio_da", lambda _d, _c, _i, sagoma: sagoma["id"])
    monkeypatch.setattr(imparate, "allena", lambda esempi: ricevuti.extend(esempi))
    monkeypatch.setattr(prova, "_impronte",
                        lambda *_: ((n, None) for n in (5, 1, 7, 0, 2, 6, 3, 4)))
    carta = types.SimpleNamespace(nome="finta", versione="1")
    prova._parte_senza(None, carta, 1, 1, set(range(8)))
    assert ricevuti == list(range(8))


def test_le_durate_si_leggono_nei_dettagli(archivio):
    prova = prova_sul_video.ProvaSulVideo(archivio, turno=lavori.TurnoDellaScheda(),
                                          al_clic=types.SimpleNamespace())
    assert prova._righe_delle_durate() == []
    prova._durate = {"studio le sagome": (12.0, 0), "modo avanti": (30.0, 100)}
    assert prova._righe_delle_durate()[1:] == [
        "  studio le sagome: 12.0 s", "  modo avanti: 30.0 s · fotogrammi 100 · 300 ms l'uno"]


def test_se_a_kandinsky_manca_solo_la_libreria_non_chiede_quattro_giga(tmp_path, monkeypatch):
    monkeypatch.setattr(kandinsky_pesi, "PESI_HF", {"a.gguf": ("x", 3)})
    monkeypatch.setattr(modelli_in_casa, "cartella", lambda: tmp_path)
    manca = [{"quale": "kandinsky", "titolo": "Kandinsky", "solo_librerie": False}]
    assert riquadri._modelli(manca, "")["domanda"] == "Manca un modello. Lo scarico?"
    peso = kandinsky_pesi.dove(tmp_path) / kandinsky_pesi.PESI / "a.gguf"
    peso.parent.mkdir(parents=True)
    peso.write_bytes(b"abc")
    assert modelli_in_casa.peso_che_manca("kandinsky") == kandinsky_pesi.BYTE_DELLA_LIBRERIA
    assert "6" in da_sistemare.peso_che_manca(manca)
    detto = riquadri._modelli(manca, "")
    assert detto["domanda"] == "Un modello va aggiornato. Lo faccio?"
    assert "il modello c'è già" in detto["dice"]
