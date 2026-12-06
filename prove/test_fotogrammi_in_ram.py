from __future__ import annotations

import time

import pytest

from officina.immagini import colori_video, consegna
from officina.immagini import fotogrammi as estrattore
from officina.web import fotogrammi_in_ram
from officina.web.fotogrammi_in_ram import Magazzino

QUANTI = 60
MISURA = 200


@pytest.fixture(scope="module")
def video_vero(tmp_path_factory):
    av = pytest.importorskip("av")
    import numpy as np

    dove = tmp_path_factory.mktemp("video") / "vero.mp4"
    with av.open(str(dove), "w") as contenitore:
        traccia = contenitore.add_stream("mpeg4", rate=25, options={"g": "12"})
        traccia.width, traccia.height, traccia.pix_fmt = 320, 240, "yuv420p"
        for indice in range(QUANTI):
            dati = np.zeros((240, 320, 3), np.uint8)
            dati[:, :, 0] = (indice * 4) % 256
            dati[:, : (indice * 5) % 320 + 1, 1] = 255
            dati[(indice * 3) % 240:, :, 2] = 200
            quadro = av.VideoFrame.from_ndarray(dati, format="rgb24")
            for pacchetto in traccia.encode(quadro):
                contenitore.mux(pacchetto)
        for pacchetto in traccia.encode():
            contenitore.mux(pacchetto)
    return dove


@pytest.fixture(scope="module")
def istanti(video_vero):
    return [istante for istante, _ in estrattore.in_fila(video_vero, MISURA)]


class Orologio:

    def __init__(self) -> None:
        self.ora = 1000.0

    def __call__(self) -> float:
        return self.ora


def _aspetta(magazzino: Magazzino, entro: float = 60.0) -> dict:
    fine = time.monotonic() + entro
    while time.monotonic() < fine:
        stato = magazzino.stato()
        if stato["finito"] or stato["interrotto"]:
            return stato
        time.sleep(0.02)
    raise AssertionError("il magazzino non ha finito di leggere il video")


def _su_richiesta(percorso, numero, istante):
    immagine = estrattore.uno(percorso, numero, istante, MISURA, colori_video.FINESTRA)
    return consegna.da_immagine(immagine)


def test_i_fotogrammi_in_ram_sono_identici_a_quelli_chiesti_uno_per_uno(video_vero, istanti):
    magazzino = Magazzino(ram_libera=lambda: 8 * 1024 ** 3)
    magazzino.riempi(video_vero, "impronta", MISURA)
    stato = _aspetta(magazzino)
    assert stato["finito"] and stato["quanti"] == QUANTI
    for numero in (0, 1, 11, 12, 13, 30, QUANTI - 1):
        istante = round(istanti[numero])
        assert magazzino.prendi("impronta", MISURA, numero, istante) == _su_richiesta(
            video_vero, numero, istante)
    assert magazzino.prendi("impronta", MISURA, 7, 0) == _su_richiesta(video_vero, 7, None)
    oltre = int(istanti[-1]) + 5000
    assert magazzino.prendi("impronta", MISURA, 0, oltre) == _su_richiesta(video_vero, 0, oltre)
    magazzino.svuota()


def test_chi_chiede_un_altro_video_o_un_altra_misura_non_trova_niente(video_vero):
    magazzino = Magazzino(ram_libera=lambda: 8 * 1024 ** 3)
    magazzino.riempi(video_vero, "impronta", MISURA)
    _aspetta(magazzino)
    assert magazzino.prendi("altra", MISURA, 3, 0) is None
    assert magazzino.prendi("impronta", MISURA + 1, 3, 0) is None
    assert magazzino.prendi("impronta", MISURA, -1, 0) is None
    assert magazzino.prendi("impronta", MISURA, QUANTI, 0) is None
    magazzino.svuota()


def test_oltre_la_ram_concessa_si_ferma_e_il_resto_si_chiede_come_prima(video_vero, istanti):
    primo = _su_richiesta(video_vero, 0, None)
    concessa = 4 * len(primo[0]) * fotogrammi_in_ram.PARTE_DELLA_RAM_LIBERA
    magazzino = Magazzino(ram_libera=lambda: concessa)
    magazzino.riempi(video_vero, "impronta", MISURA)
    stato = _aspetta(magazzino)
    assert stato["interrotto"] and not stato["finito"]
    assert 0 < stato["quanti"] < QUANTI
    assert stato["peso"] <= concessa // fotogrammi_in_ram.PARTE_DELLA_RAM_LIBERA
    assert magazzino.prendi("impronta", MISURA, 0, round(istanti[-1])) is None
    magazzino.svuota()


def test_dopo_dieci_minuti_fermo_si_svuota(video_vero):
    orologio = Orologio()
    magazzino = Magazzino(orologio=orologio, ram_libera=lambda: 8 * 1024 ** 3)
    magazzino.riempi(video_vero, "impronta", MISURA)
    _aspetta(magazzino)
    orologio.ora += fotogrammi_in_ram.SCADENZA - 1
    assert magazzino.prendi("impronta", MISURA, 2, 0) is not None
    orologio.ora += fotogrammi_in_ram.SCADENZA + 1
    assert magazzino.prendi("impronta", MISURA, 2, 0) is None
    assert magazzino.stato()["quanti"] == 0


def test_il_filo_svuota_da_solo_anche_se_nessuno_chiede_piu(video_vero):
    orologio = Orologio()
    magazzino = Magazzino(orologio=orologio, ram_libera=lambda: 8 * 1024 ** 3,
                          ogni_quanto=0.01)
    magazzino.riempi(video_vero, "impronta", MISURA)
    _aspetta(magazzino)
    orologio.ora += fotogrammi_in_ram.SCADENZA + 1
    magazzino.filo.join(10)
    assert not magazzino.filo.is_alive()
    assert magazzino.stato()["quanti"] == 0


def test_un_altro_video_prende_il_posto_del_primo(video_vero):
    magazzino = Magazzino(ram_libera=lambda: 8 * 1024 ** 3)
    magazzino.riempi(video_vero, "primo", MISURA)
    primo = magazzino.filo
    magazzino.riempi(video_vero, "secondo", MISURA)
    primo.join(30)
    assert not primo.is_alive()
    _aspetta(magazzino)
    assert magazzino.prendi("primo", MISURA, 1, 0) is None
    assert magazzino.prendi("secondo", MISURA, 1, 0) is not None
    magazzino.svuota()


def test_lo_stesso_video_non_si_rilegge(video_vero):
    magazzino = Magazzino(ram_libera=lambda: 8 * 1024 ** 3)
    magazzino.riempi(video_vero, "impronta", MISURA)
    filo = magazzino.filo
    magazzino.riempi(video_vero, "impronta", MISURA)
    assert magazzino.filo is filo
    magazzino.svuota()


def test_il_magazzino_non_scrive_niente_sul_disco(video_vero, tmp_path, monkeypatch):
    import builtins
    import os

    scritti = []
    apri = builtins.open

    def guarda(file, mode="r", *argomenti, **chiavi):
        if any(segno in mode for segno in "wax+"):
            scritti.append(str(file))
        return apri(file, mode, *argomenti, **chiavi)

    monkeypatch.setattr(builtins, "open", guarda)
    monkeypatch.chdir(tmp_path)
    prima = sorted(os.listdir(video_vero.parent))
    magazzino = Magazzino(ram_libera=lambda: 8 * 1024 ** 3)
    magazzino.riempi(video_vero, "impronta", MISURA)
    _aspetta(magazzino)
    magazzino.svuota()
    assert scritti == []
    assert sorted(os.listdir(video_vero.parent)) == prima
    assert list(tmp_path.iterdir()) == []


def test_la_pagina_del_fotogramma_legge_prima_dalla_ram(video_vero, istanti, monkeypatch):
    from officina.web.strade import scatto

    magazzino = Magazzino(ram_libera=lambda: 8 * 1024 ** 3)
    monkeypatch.setattr(fotogrammi_in_ram, "magazzino", magazzino)
    misura = consegna.lato_per_guardare(fotogrammi_in_ram.LATO_DELLA_PAGINA)
    magazzino.riempi(video_vero, "impronta", misura)
    _aspetta(magazzino)
    atteso = magazzino.prendi("impronta", misura, 20, round(istanti[20]))

    def mai(*_argomenti, **_chiavi):
        raise AssertionError("ha riletto il video dal disco")

    monkeypatch.setattr(estrattore, "uno", mai)
    trovato = scatto._fotogramma_in_cache(video_vero, "impronta", 20,
                                          round(istanti[20]),
                                          fotogrammi_in_ram.LATO_DELLA_PAGINA)
    assert trovato == atteso
    magazzino.svuota()


def test_quanta_ram_e_quanti_codificano():
    mega = consegna.MEGA
    assert fotogrammi_in_ram.peso_concesso(None) == fotogrammi_in_ram.PESO_SENZA_MISURA
    assert fotogrammi_in_ram.peso_concesso(32 * 1024 * mega) == fotogrammi_in_ram.PESO_MASSIMO
    assert fotogrammi_in_ram.peso_concesso(2048 * mega) == 512 * mega
    assert fotogrammi_in_ram.quanti_codificano(16) == 4
    assert fotogrammi_in_ram.quanti_codificano(2) == 1
    assert fotogrammi_in_ram.quanti_codificano(None) == 1
