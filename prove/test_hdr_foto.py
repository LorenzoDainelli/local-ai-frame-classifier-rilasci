from __future__ import annotations

import io
import math
import struct

import numpy as np
import pytest
from PIL import Image

from officina.immagini import hdr_foto, lettura
from officina.miglioria import heif_scatole as hs
from prove.test_mappa_iso import METADATI, _con_iso, _heic


def _segmenti(jpeg: bytes) -> list[tuple[int, bytes]]:
    trovati, dove = [], 2
    while dove + 4 <= len(jpeg) and jpeg[dove] == 0xFF and jpeg[dove + 1] != 0xDA:
        marca = jpeg[dove + 1]
        lungo = struct.unpack(">H", jpeg[dove + 2:dove + 4])[0]
        trovati.append((marca, jpeg[dove + 4:dove + 2 + lungo]))
        dove += 2 + lungo
    return trovati


def _iso_di(jpeg: bytes) -> bytes | None:
    for marca, corpo in _segmenti(jpeg):
        if marca == 0xE2 and corpo.startswith(hdr_foto.ISO):
            return corpo[len(hdr_foto.ISO):]
    return None


def _due(dati: bytes) -> tuple[Image.Image, Image.Image, bytes]:
    mpo = Image.open(io.BytesIO(dati))
    assert mpo.format == "MPO" and mpo.n_frames == 2
    base = mpo.copy()
    mpo.seek(1)
    mappa = mpo.copy()
    return base, mappa, dati


def _seconda(dati: bytes) -> bytes:
    fine = dati.index(b"\xff\xd9\xff\xd8")
    return dati[fine + 2:]


def _scrivi(tmp_path, dati: bytes, nome: str = "a.heic"):
    percorso = tmp_path / nome
    percorso.write_bytes(dati)
    return percorso


def _guadagno_iso(misura, seme):
    return _heic(misura, seme, grigia=True)


def test_la_mappa_iso_dell_iphone_arriva_uguale_nella_foto_per_la_finestra(tmp_path):
    mappa = _guadagno_iso((100, 75), 2)
    percorso = _scrivi(tmp_path, _con_iso(_heic((400, 300), 1), mappa))
    base = lettura.copia_di_lavoro(percorso)
    dati = hdr_foto.in_hdr(percorso, base)
    assert dati is not None
    prima, seconda, _ = _due(dati)
    assert prima.size == (400, 300)
    assert _iso_di(dati) == METADATI[1:5]
    assert _iso_di(_seconda(dati)) == METADATI[1:]
    attesa = np.asarray(Image.open(io.BytesIO(mappa)).convert("L"), dtype=np.float32)
    avuta = np.asarray(seconda.convert("L"), dtype=np.float32)
    assert avuta.shape == attesa.shape
    assert np.abs(avuta - attesa).mean() < 3
    assert np.abs(np.asarray(prima, dtype=np.float32)
                  - np.asarray(base, dtype=np.float32)).mean() < 3


def test_la_mappa_gira_come_la_foto(tmp_path):
    mappa = _guadagno_iso((100, 75), 2)
    girata = hs._scatola(b"irot", b"\1")
    percorso = _scrivi(tmp_path, _con_iso(_heic((400, 300), 1), mappa, girata=girata))
    base = lettura.copia_di_lavoro(percorso)
    assert base.size == (300, 400)
    dati = hdr_foto.in_hdr(percorso, base)
    assert dati is not None
    _, seconda, _ = _due(dati)
    attesa = np.rot90(np.asarray(Image.open(io.BytesIO(mappa)).convert("L"), dtype=np.float32))
    avuta = np.asarray(seconda.convert("L"), dtype=np.float32)
    assert avuta.shape == attesa.shape
    assert np.abs(avuta - attesa).mean() < 3


def test_il_profilo_dei_colori_resta(tmp_path):
    from PIL import ImageCms

    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    uscita = io.BytesIO()
    Image.new("RGB", (400, 300), (200, 40, 40)).save(uscita, "HEIF", icc_profile=icc)
    percorso = _scrivi(tmp_path, _con_iso(uscita.getvalue(), _guadagno_iso((100, 75), 2)))
    base = lettura.copia_di_lavoro(percorso)
    dati = hdr_foto.in_hdr(percorso, base)
    assert Image.open(io.BytesIO(dati)).info.get("icc_profile") == icc


def test_le_misure_del_mpf_portano_alla_seconda_immagine(tmp_path):
    percorso = _scrivi(tmp_path, _con_iso(_heic((400, 300), 1), _guadagno_iso((100, 75), 2)))
    dati = hdr_foto.in_hdr(percorso, lettura.copia_di_lavoro(percorso))
    mpf = next(c for m, c in _segmenti(dati) if m == 0xE2 and c.startswith(b"MPF\0"))
    tiff = dati.index(mpf) + 4
    voci = mpf[4 + 8 + 2 + 3 * 12 + 4:]
    _, misura1, scarto1, _, _ = struct.unpack(">IIIHH", voci[:16])
    _, misura2, scarto2, _, _ = struct.unpack(">IIIHH", voci[16:32])
    assert scarto1 == 0 and misura1 + misura2 == len(dati)
    assert dati[tiff + scarto2:tiff + scarto2 + 2] == b"\xff\xd8"
    assert tiff + scarto2 == misura1


def test_senza_mappa_niente_hdr(tmp_path):
    percorso = _scrivi(tmp_path, _heic((400, 300), 1))
    assert hdr_foto.in_hdr(percorso, lettura.copia_di_lavoro(percorso)) is None
    jpeg = tmp_path / "b.jpg"
    Image.new("RGB", (40, 30)).save(jpeg)
    assert hdr_foto.in_hdr(jpeg, lettura.copia_di_lavoro(jpeg)) is None


def test_i_conti_di_apple_come_li_scrive_apple():
    assert hdr_foto.stop_apple(0.5, 0.0) == pytest.approx(1.8)
    assert hdr_foto.stop_apple(0.5, 0.005) == pytest.approx(-20.0 * 0.005 + 1.8)
    assert hdr_foto.stop_apple(0.5, 1.0) == pytest.approx(-0.101 + 1.601)
    assert hdr_foto.stop_apple(1.0, 0.0) == pytest.approx(3.0)
    assert hdr_foto.stop_apple(1.0, 0.005) == pytest.approx(-70.0 * 0.005 + 3.0)
    assert hdr_foto.stop_apple(1.0, 1.0) == pytest.approx(-0.303 + 2.303)
    assert hdr_foto.stop_apple(1.0, 100.0) == 0.0
    assert hdr_foto.rec709_in_luce(np.array([0.0]))[0] == 0.0
    assert hdr_foto.rec709_in_luce(np.array([0.081 * 0.999]))[0] == pytest.approx(0.081 * 0.999 / 4.5)
    assert hdr_foto.rec709_in_luce(np.array([1.0]))[0] == pytest.approx(1.0)


def _nota(valori: dict[int, tuple[int, int]]) -> bytes:
    testa = b"Apple iOS\0" + b"\0\1" + b"MM"
    voci = sorted(valori.items())
    corpo = struct.pack(">H", len(voci))
    dati_dopo = 16 + 12 * len(voci) + 4
    extra = b""
    for etichetta, (sopra, sotto) in voci:
        corpo += struct.pack(">HHII", etichetta, 10, 1, dati_dopo + len(extra))
        extra += struct.pack(">ii", sopra, sotto)
    return testa + corpo + struct.pack(">I", 0) + extra


def test_la_nota_di_apple_si_legge():
    letti = hdr_foto.nota_apple(_nota({33: (101, 100), 48: (5, 1000)}))
    assert letti == {33: pytest.approx(1.01), 48: pytest.approx(0.005)}
    assert hdr_foto.nota_apple(b"Canon") == {}


def _con_apple(base: bytes, mappa: bytes) -> bytes:
    a, m = hs.leggi(base), hs.leggi(mappa)
    numero = max(a.voci) + 1
    voci = dict(a.voci)
    voce = m.voci[m.primaria]
    voci[numero] = hs.Voce(numero, voce.tipo, voce.resto, 0, 1)
    contenuti = {n: (a.dove[n].metodo, hs.contenuto(a, n)) for n in a.dove}
    contenuti[numero] = (0, hs.contenuto(m, m.primaria))
    proprieta = list(a.proprieta)
    legami = {n: list(u) for n, u in a.legami.items()}
    uniti = []
    for essenziale, indice in m.legami[m.primaria]:
        proprieta.append(m.proprieta[indice - 1])
        uniti.append((essenziale, len(proprieta)))
    proprieta.append(hs._piena(b"auxC", 0, 0, hdr_foto.MAPPA_APPLE.encode() + b"\0"))
    uniti.append((False, len(proprieta)))
    legami[numero] = uniti
    rimandi = list(a.rimandi) + [(hs.AUSILIARIA, numero, [a.primaria])]
    return hs.scrivi(a, voci, contenuti, rimandi, proprieta, legami)


def _heic_con_nota(misura, nota: bytes) -> bytes:
    immagine = Image.fromarray(np.random.default_rng(1).integers(0, 255, (misura[1], misura[0], 3),
                                                                   dtype=np.uint8))
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x927C] = nota
    uscita = io.BytesIO()
    immagine.save(uscita, "HEIF", quality=90, exif=exif.tobytes())
    return uscita.getvalue()


def test_la_mappa_di_apple_diventa_iso_coi_conti_di_apple(tmp_path):
    livello = 200
    mappa = io.BytesIO()
    Image.new("L", (100, 75), livello).save(mappa, "HEIF", quality=100)
    nota = _nota({33: (1, 1), 48: (0, 1)})
    percorso = _scrivi(tmp_path, _con_apple(_heic_con_nota((400, 300), nota), mappa.getvalue()))
    base = lettura.copia_di_lavoro(percorso)
    dati = hdr_foto.in_hdr(percorso, base)
    assert dati is not None
    _, seconda, _ = _due(dati)
    assert seconda.size == base.size
    stops = 3.0
    luce = hdr_foto.rec709_in_luce(np.array([livello / 255.0]))[0]
    atteso = math.log2(1 + (2 ** stops - 1) * luce) / stops * 255
    centro = np.asarray(seconda.convert("L"), dtype=np.float32)[100:200, 100:300]
    assert abs(centro.mean() - atteso) < 3
    iso = _iso_di(_seconda(dati))
    minimo, versione, bandiere = struct.unpack(">HHB", iso[:5])
    assert bandiere == hdr_foto.BASE_E_COLORI
    _, _, alto, sotto = struct.unpack(">IIII", iso[5:21])
    assert alto / sotto == pytest.approx(stops)
    valori = struct.unpack(">iIiIIIiIiI", iso[21:61])
    assert valori[0] == 0 and valori[2] / valori[3] == pytest.approx(stops)
    assert valori[4] == valori[5] and valori[6] == 0 and valori[8] == 0


def test_la_ricostruzione_hdr_della_finestra_e_quella_di_apple():
    stops = 2.3
    livelli = np.arange(256, dtype=np.float32)
    luce = hdr_foto.rec709_in_luce(livelli / 255.0)
    apple = 1 + (2 ** stops - 1) * luce
    codificata = hdr_foto._apple_in_iso(livelli.astype(np.uint8).reshape(16, 16), stops, (16, 16))
    passo = np.asarray(codificata, dtype=np.float32).ravel() / 255.0
    iso = 2 ** (passo * stops)
    assert np.max(np.abs(np.log2(iso) - np.log2(apple))) <= stops / 255 / 2 + 1e-6


def test_la_prova_della_luce_ha_la_mappa_solo_a_destra():
    piatta, luce = hdr_foto.prova_della_luce()
    assert _iso_di(piatta) is None
    assert _iso_di(luce) == hdr_foto._metadati_iso_apple(hdr_foto.STOP_DELLA_PROVA)[:4]
    base, mappa, _ = _due(luce)
    assert base.convert("RGB").getpixel((10, 10)) == (255, 255, 255)
    assert mappa.convert("L").getpixel((10, 10)) >= 254
    iso = _iso_di(_seconda(luce))
    _, _, alto, sotto = struct.unpack(">IIII", iso[5:21])
    assert alto / sotto == pytest.approx(hdr_foto.STOP_DELLA_PROVA)


def test_la_prova_della_luce_si_apre_dalle_impostazioni():
    from fastapi.testclient import TestClient
    from fastapi import FastAPI

    from officina.web.strade import impostazioni

    app = FastAPI()
    app.include_router(impostazioni.strada)
    cliente = TestClient(app)
    assert cliente.get("/prova-della-luce/luce").content == hdr_foto.prova_della_luce()[1]
    assert cliente.get("/prova-della-luce/altro").status_code == 404
