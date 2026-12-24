from __future__ import annotations

import io
import struct
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from officina.archivio import migrazioni
from officina.immagini import compatibile, fotogrammi
from officina.importazione import quicktime
from officina.miglioria import video
from officina.ritocco import coda, elenco
from officina.web import coda_ritocco
from prove import test_ritocco_video as nel_video
from prove.test_ritocco_lavoro import _file_di

apri = nel_video.apri
importato = nel_video.importato
sam3 = nel_video.sam3
turno_pulito = nel_video.turno_pulito

UNO = 65536
MATRICI = {
    "dritto": (1, 0, 0, 1),
    "90": (0, 1, -1, 0),
    "180": (-1, 0, 0, -1),
    "270": (0, -1, 1, 0),
    "specchio": (-1, 0, 0, 1),
    "sottosopra": (1, 0, 0, -1),
    "specchio e 90": (0, 1, 1, 0),
    "specchio e 270": (0, -1, -1, 0),
}
LARGO, ALTO = 128, 96


def _quadro() -> np.ndarray:
    quadro = np.full((ALTO, LARGO, 3), 90, np.uint8)
    quadro[:ALTO // 2, :LARGO // 2] = (220, 30, 30)
    quadro[:ALTO // 2, LARGO // 2:] = (30, 200, 30)
    quadro[ALTO // 2:, :LARGO // 2] = (30, 30, 220)
    return quadro


def _atteso(quadro: np.ndarray, matrice) -> np.ndarray:
    a, b, c, d = matrice
    alto, largo = quadro.shape[:2]
    righe, colonne = np.mgrid[:alto, :largo]
    x, y = a * colonne + c * righe, b * colonne + d * righe
    x, y = x - x.min(), y - y.min()
    fuori = np.zeros((y.max() + 1, x.max() + 1, 3), np.uint8)
    fuori[y, x] = quadro
    return fuori


def _filmato(dove, matrice, codec="libx264"):
    with av.open(str(dove), "w", format="mov") as fuori:
        traccia = fuori.add_stream(codec, rate=30)
        traccia.width, traccia.height = LARGO, ALTO
        traccia.pix_fmt = "yuvj420p" if codec == "mjpeg" else "yuv420p"
        for _ in range(4):
            for pezzo in traccia.encode(av.VideoFrame.from_ndarray(_quadro(), format="rgb24")):
                fuori.mux(pezzo)
        for pezzo in traccia.encode():
            fuori.mux(pezzo)
    return _gira(dove, matrice)


def _gira(dove, matrice):
    dati = bytearray(dove.read_bytes())
    testa = dati.index(b"tkhd") + 4
    inizio = testa + (52 if dati[testa] else 40)
    a, b, c, d = (n * UNO for n in matrice)
    dati[inizio:inizio + 36] = struct.pack(">9i", a, b, 0, c, d, 0, 0, 0, 1 << 30)
    dove.write_bytes(dati)
    return dove


def _uguali(immagine, atteso) -> bool:
    numeri = np.asarray(immagine.convert("RGB") if isinstance(immagine, Image.Image) else immagine)
    return (numeri.shape == atteso.shape
            and np.abs(numeri.astype(int) - atteso.astype(int)).mean() < 12)


@pytest.mark.parametrize("codec", ["libx264", "mjpeg"])
@pytest.mark.parametrize("nome", MATRICI)
def test_ogni_lettura_mostra_il_video_nel_verso_giusto(tmp_path, nome, codec):
    percorso = _filmato(tmp_path / "giro.mov", MATRICI[nome], codec)
    atteso = _atteso(_quadro(), MATRICI[nome])
    assert _uguali(fotogrammi.uno(percorso, 0, 0, None), atteso)
    assert _uguali(fotogrammi.copertina(percorso, None), atteso)
    assert all(_uguali(immagine, atteso)
               for _, immagine in fotogrammi.tanti(percorso, [(0, 0), (2, 66)], None))
    piano = video.guarda(percorso)
    assert (piano.altezza, piano.larghezza) == atteso.shape[:2]
    assert all(_uguali(quadro, atteso) for quadro in video.dritti(percorso))


@pytest.mark.parametrize("nome", MATRICI)
def test_la_copia_per_il_browser_ha_lo_stesso_verso(tmp_path, nome):
    percorso = _filmato(tmp_path / "giro.mov", MATRICI[nome])
    copia = tmp_path / "copia.mp4"
    compatibile._ricodifica(percorso, copia)
    assert _uguali(fotogrammi.uno(copia, 0, 0, None), _atteso(_quadro(), MATRICI[nome]))


def test_solo_i_video_specchiati_cambiano_chiave(tmp_path):
    for nome, matrice in MATRICI.items():
        percorso = _filmato(tmp_path / "giro.mov", matrice)
        a, b, c, d = matrice
        atteso = "abc" if a * d - b * c > 0 else "abc" + quicktime.A_SPECCHIO
        assert quicktime.col_verso(percorso, "abc") == atteso, nome


def test_un_file_che_non_e_un_video_non_cambia_chiave(tmp_path):
    dove = tmp_path / "rotto.mov"
    dove.write_bytes(b"niente")
    assert quicktime.col_verso(dove, "abc") == "abc"


@pytest.fixture
def cartella(tmp_path):
    dove = tmp_path / "foto"
    nel_video._video(dove / "2018" / "giro.mp4")
    _gira(dove / "2018" / "giro.mp4", MATRICI["specchio"])
    return dove


def test_un_video_specchiato_si_ritocca_fino_in_fondo(apri, importato):
    cliente = apri()
    file_id = _file_di(importato, "giro.mp4")
    nel_video._pronto(cliente, file_id)
    seguito_id = nel_video._scegli(cliente, file_id)["seguito"]["id"]
    assert nel_video._seguito_tutto(cliente, seguito_id)
    with importato.lettura() as connessione:
        segno = connessione.execute("SELECT impronta FROM seguiti WHERE id = ?",
                                    (seguito_id,)).fetchone()[0]
    assert segno.endswith(quicktime.A_SPECCHIO)
    salvato = cliente.post(f"/api/ritocco-video/{file_id}/salva", json={
        "parti": [{"seguito": seguito_id, "cosa": elenco.OGGETTO}]})
    assert salvato.status_code == 200, salvato.text
    cliente.post(f"/api/ritocco-video/{file_id}/chiudi", json={})
    assert coda_ritocco.il_ritoccatore(importato).lavoro.aspetta_che_finisca(60)
    with importato.lettura() as connessione:
        lavoro = coda.per_id(connessione, salvato.json()["lavoro"])
    assert lavoro["stato"] == coda.DA_RIVEDERE, lavoro["guasto"]


def test_una_scelta_fatta_col_verso_sbagliato_non_si_usa(apri, importato, monkeypatch):
    cliente = apri()
    file_id = _file_di(importato, "giro.mp4")
    nel_video._pronto(cliente, file_id)
    seguito_id = nel_video._scegli(cliente, file_id)["seguito"]["id"]
    assert nel_video._seguito_tutto(cliente, seguito_id)
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE seguiti SET impronta = replace(impronta, ?, '') WHERE id = ?",
                            (quicktime.A_SPECCHIO, seguito_id))
    seguitore = coda_ritocco.il_ritoccatore(importato).seguitore
    with pytest.raises(coda.RitoccoFermato, match=coda.SEGUITO_VECCHIO[:20]):
        seguitore._dove(seguito_id)
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE seguiti SET impronta = impronta || ? WHERE id = ?",
                            (quicktime.A_SPECCHIO, seguito_id))
    parte_davvero = coda_ritocco.avvia
    monkeypatch.setattr(coda_ritocco, "avvia", lambda archivio: False)
    salvato = cliente.post(f"/api/ritocco-video/{file_id}/salva", json={
        "parti": [{"seguito": seguito_id, "cosa": elenco.OGGETTO}]}).json()
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE seguiti SET impronta = replace(impronta, ?, '') WHERE id = ?",
                            (quicktime.A_SPECCHIO, seguito_id))
    cliente.post(f"/api/ritocco-video/{file_id}/chiudi", json={})
    assert parte_davvero(importato)
    assert coda_ritocco.il_ritoccatore(importato).lavoro.aspetta_che_finisca(60)
    with importato.lettura() as connessione:
        assert coda.per_id(connessione, salvato["lavoro"])["stato"] != coda.DA_RIVEDERE


def test_le_anteprime_vecchie_dei_video_specchiati_si_rifanno_dritte(archivio, tmp_path):
    from officina.importazione import miniature, raddrizza
    from officina.importazione.motore import Motore

    foto = tmp_path / "foto"
    foto.mkdir()
    _filmato(foto / "specchiato.mov", MATRICI["specchio"])
    _filmato(foto / "girato.mov", MATRICI["90"])
    motore = Motore(archivio)
    motore.prepara([foto])
    motore.esegui()
    with archivio.scrittura() as connessione:
        connessione.execute("UPDATE file_media SET miniatura = 'zz/vecchia' || id || '.jpg'")
        migrazioni._versione_119(connessione)
    raddrizza.i_video_specchiati(archivio)
    with archivio.lettura() as connessione:
        righe = {Path(r["percorso"]).name: r for r in connessione.execute(
            "SELECT f.*, p.percorso FROM file_media f JOIN percorsi p ON p.file_id = f.id")}
    assert righe["specchiato.mov"]["miniatura"] is None
    assert righe["girato.mov"]["miniatura"].startswith("zz/vecchia")
    assert archivio.stato(raddrizza.SPECCHIATI_FINO_A) is None
    nome = miniature.per_file(archivio, righe["specchiato.mov"])
    segno = righe["specchiato.mov"]["impronta"]
    coda, _ = miniature.formato_in_cache()
    assert nome != archivio.nome_miniatura(f"{segno}:{miniature.RICETTA_DEI_VIDEO}", 640, coda)
    with Image.open(io.BytesIO(archivio.leggi_miniatura(nome))) as immagine:
        assert _uguali(immagine, _atteso(_quadro(), MATRICI["specchio"]))


def test_la_copia_fatta_prima_della_correzione_non_si_usa_piu(apri, importato):
    from officina.immagini import compatibile as copie

    cliente = apri()
    file_id = _file_di(importato, "giro.mp4")
    with importato.lettura() as connessione:
        impronta = connessione.execute("SELECT impronta FROM file_media WHERE id = ?",
                                       (file_id,)).fetchone()[0]
    vecchia = copie._dove(importato, impronta, False)
    vecchia.parent.mkdir(parents=True, exist_ok=True)
    vecchia.write_bytes(b"storta")
    assert cliente.get(f"/originale/{file_id}").content != b"storta"
    nuova = copie._dove(importato, impronta + quicktime.A_SPECCHIO, False)
    nuova.parent.mkdir(parents=True, exist_ok=True)
    nuova.write_bytes(b"dritta")
    assert cliente.get(f"/originale/{file_id}").content == b"dritta"
