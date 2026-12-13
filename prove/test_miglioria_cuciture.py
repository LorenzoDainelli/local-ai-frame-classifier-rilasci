from __future__ import annotations

import contextlib
import sys
import types

import numpy as np
from PIL import Image, ImageFilter

from officina.miglioria import cuciture, kandinsky


def _trama(largo: int, alto: int, seme: int = 3) -> Image.Image:
    caso = np.random.default_rng(seme)
    rumore = caso.integers(0, 256, size=(alto // 4, largo // 4), dtype=np.uint8)
    return Image.fromarray(rumore).resize((largo, alto), Image.Resampling.NEAREST).convert("RGB")


def _coppia(largo=1280, alto=1280):
    nitida = _trama(largo * 2, alto * 2)
    piccola = nitida.resize((largo, alto), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(2))
    morbida = piccola.resize((largo * 2, alto * 2), Image.Resampling.BICUBIC)
    return piccola, nitida, morbida


def test_le_posizioni_sono_quelle_di_kandinsky():
    assert cuciture.posizioni(1242, 512, 384) == [0, 384, 730]
    assert cuciture.posizioni(2208, 512, 384) == [0, 384, 768, 1152, 1536, 1696]
    assert cuciture.posizioni(400, 512, 384) == [0]


def test_un_pezzo_migliorato_e_il_vicino_no_si_vede_ai_confini():
    piccola, nitida, morbida = _coppia()
    dopo = np.asarray(nitida).copy()
    confine = (384 + 512) // 2 * 2 + 64
    dopo[:, confine:] = np.asarray(morbida)[:, confine:]
    misura = cuciture.misura(piccola, Image.fromarray(dopo), 2, 1024, 0.25)
    assert misura["pezzi"] == 9
    assert misura["salto_confini"] > 3 * misura["salto_dentro"]
    assert misura["linea_verticale"] == 1
    assert abs(misura["linea_dove_pct"] - 100.0 * confine / dopo.shape[1]) < 5
    assert misura["linea_meglio_dopo"] == 0
    assert misura["linea_da_pct"] < 10 and misura["linea_a_pct"] > 90
    assert misura["linea_salto"] > 1.5
    assert misura["pezzo_meno_colonna"] >= 2 and misura["pezzo_piu"] > 1.5 * misura["pezzo_meno"]


def test_mezza_montagna_lontana_dai_confini_si_trova():
    piccola, nitida, morbida = _coppia()
    dopo = np.asarray(nitida).copy()
    riga = 1100
    dopo[riga:, :1300] = np.asarray(morbida)[riga:, :1300]
    misura = cuciture.misura(piccola, Image.fromarray(dopo), 2, 1024, 0.25)
    assert misura["linea_salto"] > 1.5
    if misura["linea_verticale"]:
        assert abs(misura["linea_dove_pct"] - 100.0 * 1300 / dopo.shape[1]) < 5
        assert misura["linea_da_pct"] > 35
    else:
        assert abs(misura["linea_dove_pct"] - 100.0 * riga / dopo.shape[0]) < 5
        assert misura["linea_a_pct"] < 65


def test_migliorata_tutta_uguale_non_ha_salti():
    piccola, nitida, _morbida = _coppia()
    misura = cuciture.misura(piccola, nitida, 2, 1024, 0.25)
    assert misura["salto_confini"] < 1.3 and misura["salto_dentro"] < 1.3
    assert misura["dettaglio_aggiunto"] > 1.5
    assert misura["ferme_pct"] < 5
    assert misura["linea_salto"] < 1.3


def test_rimasta_sfocata_si_conta():
    piccola, _nitida, morbida = _coppia()
    misura = cuciture.misura(piccola, morbida, 2, 1024, 0.25)
    assert misura["ferme_pct"] > 90


def test_kandinsky_usa_i_pezzi_dichiarati_e_tiene_la_misura(monkeypatch):
    piccola, nitida, _morbida = _coppia()
    chiamate = {}

    def tubo(immagine, **opzioni):
        chiamate.update(opzioni)
        return types.SimpleNamespace(images=[np.asarray(nitida, dtype=np.float32) / 255.0])

    finta = types.SimpleNamespace(inference_mode=contextlib.nullcontext)
    monkeypatch.setitem(sys.modules, "torch", finta)
    motore = object.__new__(kandinsky.Kandinsky)
    motore._tubo = tubo
    motore.cuciture = None
    grande = motore.foto(piccola, nitida.width, nitida.height)
    assert grande.size == nitida.size
    assert (chiamate["tile_size"], chiamate["overlap"]) == (kandinsky.PEZZO, kandinsky.SOVRAPPOSTO)
    assert chiamate["upscale_factor"] == 2
    assert motore.cuciture["pezzi"] == 9
