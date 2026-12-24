from __future__ import annotations

import shutil
import sys
import threading
import time
from types import SimpleNamespace

import numpy
import pytest
from fastapi.testclient import TestClient

from officina.immagini import compatibile, copie_galleria
from officina.importazione.motore import Motore
from officina.programma import riposo
from officina.sicuro import cache_cifrata, dall_archivio
from officina.web import blocco
from prove.test_miniature_cifrate import casa, cifrate, costo_leggero
from prove.test_video_specchiati import MATRICI, _atteso, _filmato, _quadro, _uguali

__all__ = ["casa", "cifrate", "costo_leggero"]

av = pytest.importorskip("av")

if not compatibile.si_puo_fare():
    pytest.skip("manca il codificatore H.264", allow_module_level=True)


def _lungo(dove, secondi: int, lato=(1280, 720), rate: int = 10, grana: int = 80):
    dove.parent.mkdir(parents=True, exist_ok=True)
    caso = numpy.random.default_rng(3)
    with av.open(str(dove), "w") as fuori:
        traccia = fuori.add_stream("libx264", rate=rate, options={"preset": "ultrafast"})
        traccia.width, traccia.height, traccia.pix_fmt = *lato, "yuv420p"
        suono = fuori.add_stream("aac", rate=44100)
        for _ in range(secondi * rate):
            tela = caso.integers(0, 255, (lato[1] // grana, lato[0] // grana, 3),
                                 dtype=numpy.uint8).repeat(grana, 0).repeat(grana, 1)
            for pezzo in traccia.encode(av.VideoFrame.from_ndarray(tela, format="rgb24")):
                fuori.mux(pezzo)
        onda = av.AudioFrame.from_ndarray(numpy.zeros((1, 1024), numpy.float32),
                                          format="fltp", layout="mono")
        onda.sample_rate = 44100
        for pezzo in suono.encode(onda):
            fuori.mux(pezzo)
        for flusso in (traccia, suono):
            for pezzo in flusso.encode():
                fuori.mux(pezzo)
    return dove


@pytest.fixture(autouse=True)
def pulito(monkeypatch):
    monkeypatch.setattr(copie_galleria, "_liberi", lambda archivio: 500_000_000_000)
    copie_galleria._saltati.clear()
    copie_galleria._tolti.clear()


@pytest.fixture
def pieno(archivio, tmp_path, monkeypatch):
    from officina.archivio import accesso
    from officina.web.server import app

    cartella = tmp_path / "foto"
    _lungo(cartella / "2019" / "lungo.mp4", 18)
    _filmato(cartella / "2019" / "specchiato.mov", MATRICI["specchio"])
    motore = Motore(archivio)
    motore.prepara([cartella])
    motore.esegui()
    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    with archivio.lettura() as connessione:
        righe = {riga["nome"]: riga for riga in connessione.execute(
            "SELECT f.id, f.impronta, f.scatto_id, "
            "CASE WHEN f.durata_ms > 10000 THEN 'lungo' ELSE 'specchiato' END AS nome "
            "FROM file_media f")}
    return SimpleNamespace(archivio=archivio, righe=righe, cartella=cartella,
                           cliente=TestClient(app, client=("127.0.0.1", 51000)))


def _mai():
    return False


def _parziali(archivio):
    return list(archivio.dove.miniature.rglob("*.parziale.mp4"))


def test_la_copia_e_piccola_muta_e_di_quindici_secondi(pieno):
    originale = pieno.cartella / "2019" / "lungo.mp4"
    prima = originale.read_bytes()
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 2
    copia = copie_galleria.pronta(pieno.archivio, pieno.righe["lungo"]["impronta"])
    with av.open(str(copia)) as dentro:
        assert not dentro.streams.audio
        video = dentro.streams.video[0]
        assert (video.width, video.height) == (960, 540)
        assert sum(1 for _ in dentro.decode(video)) == 150
    assert originale.read_bytes() == prima
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 0


def test_anche_il_video_piu_difficile_resta_leggero(tmp_path):
    copia = tmp_path / "copia.mp4"
    compatibile.ricodifica_un_pezzo(_lungo(tmp_path / "grana.mp4", 5, grana=1), copia, None,
                                    copie_galleria.LATO, 4, copie_galleria.BIT_AL_SECONDO)
    assert copia.stat().st_size <= (4 + 1) * copie_galleria.BIT_AL_SECONDO / 8 * 1.1


def test_la_copia_di_un_video_specchiato_e_dritta(pieno, tmp_path):
    copie_galleria.un_giro(pieno.archivio, _mai)
    copia = copie_galleria.pronta(pieno.archivio, pieno.righe["specchiato"]["impronta"])
    with av.open(str(copia)) as dentro:
        immagine = next(dentro.decode(video=0)).to_image()
    assert _uguali(immagine, _atteso(_quadro(), MATRICI["specchio"]))


def test_al_passaggio_arriva_la_copia_e_aprendolo_l_originale(pieno):
    numero = pieno.righe["lungo"]["id"]
    originale = (pieno.cartella / "2019" / "lungo.mp4").read_bytes()
    assert pieno.cliente.get(f"/originale/{numero}?sfiora=1").content == originale
    copie_galleria.un_giro(pieno.archivio, _mai)
    copia = copie_galleria.pronta(pieno.archivio, pieno.righe["lungo"]["impronta"])
    assert pieno.cliente.get(f"/originale/{numero}?sfiora=1").content == copia.read_bytes()
    assert pieno.cliente.get(f"/originale/{numero}").content == originale


def test_anche_la_live_usa_la_copia_solo_al_passaggio(pieno):
    riga = pieno.righe["lungo"]
    pieno.archivio.connessione.execute(
        "UPDATE file_media SET ruolo = 'movimento' WHERE id = ?", (riga["id"],))
    pieno.archivio.connessione.commit()
    copie_galleria.un_giro(pieno.archivio, _mai)
    copia = copie_galleria.pronta(pieno.archivio, riga["impronta"]).read_bytes()
    assert pieno.cliente.get(f"/live/{riga['scatto_id']}?sfiora=1").content == copia
    assert pieno.cliente.get(f"/live/{riga['scatto_id']}").content != copia


def test_quando_torni_si_ferma_a_meta_e_poi_riprende(pieno, monkeypatch):
    monkeypatch.setattr(copie_galleria, "OGNI_QUANTO_SI_GUARDA", 0.0)
    volte = []

    def torni():
        volte.append(1)
        return len(volte) > 1

    assert copie_galleria.un_giro(pieno.archivio, torni) == 0
    assert _parziali(pieno.archivio) == []
    assert copie_galleria.come_va(pieno.archivio)["saltate"] == 0
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 2


def test_un_file_rovinato_si_salta_e_gli_altri_vanno_avanti(pieno):
    rovinato = pieno.cartella / "2019" / "lungo.mp4"
    rovinato.write_bytes(b"niente" * 100)
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 1
    conti = copie_galleria.come_va(pieno.archivio)
    assert (conti["pronte"], conti["saltate"]) == (1, 1)
    assert _parziali(pieno.archivio) == []


def test_con_poco_spazio_non_parte(pieno, monkeypatch):
    monkeypatch.setattr(copie_galleria, "_liberi", lambda archivio: 9_000_000_000)
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 0
    assert copie_galleria.come_va(pieno.archivio)["pronte"] == 0


def _da_parte(pieno, nome, acceso):
    risposta = pieno.cliente.post("/api/stella", data={
        "scatto_id": pieno.righe[nome]["scatto_id"], "acceso": int(acceso)})
    assert risposta.status_code == 200


def test_messo_da_parte_perde_la_copia_e_tolto_da_li_la_ritrova(pieno):
    originale = pieno.cartella / "2019" / "lungo.mp4"
    prima = originale.read_bytes()
    impronte = {nome: riga["impronta"] for nome, riga in pieno.righe.items()}
    copie_galleria.un_giro(pieno.archivio, _mai)
    for _ in range(2):
        _da_parte(pieno, "lungo", True)
        assert copie_galleria.un_giro(pieno.archivio, _mai) == 0
        assert not copie_galleria.c_e(pieno.archivio, impronte["lungo"])
        assert copie_galleria.c_e(pieno.archivio, impronte["specchiato"])
        _da_parte(pieno, "lungo", False)
        assert copie_galleria.un_giro(pieno.archivio, _mai) == 1
        assert copie_galleria.c_e(pieno.archivio, impronte["lungo"])
    assert originale.read_bytes() == prima


def test_la_copia_resta_se_la_usa_un_altro_scatto(pieno):
    copie_galleria.un_giro(pieno.archivio, _mai)
    usata = pieno.righe["lungo"]["impronta"]
    base = {"id": 900, "impronta": usata, "mostrata": usata}
    righe = [{**base, "da_parte": 1}, {**base, "id": 901, "da_parte": 0}]
    assert copie_galleria._togli_quelle_da_parte(pieno.archivio, righe, _mai) == 0
    assert copie_galleria.c_e(pieno.archivio, usata)


def test_fra_una_copia_e_l_altra_lascia_passare_chi_lavora(pieno):
    volte = []
    copie_galleria.un_giro(pieno.archivio, _mai, lambda: volte.append(1))
    assert len(volte) == 2
    copie_galleria.un_giro(pieno.archivio, _mai, lambda: volte.append(1))
    assert len(volte) == 2


def test_un_video_che_non_si_apre_adesso_non_ferma_gli_altri(pieno, monkeypatch):
    vera = copie_galleria._una
    provati = []

    def una(archivio, impronta, percorso, al_passo):
        provati.append(impronta)
        if len(provati) == 1:
            raise dall_archivio.da_rifare(dall_archivio.CHIUSO_ADESSO)
        vera(archivio, impronta, percorso, al_passo)

    copie_galleria._rimandati.clear()
    monkeypatch.setattr(copie_galleria, "_una", una)
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 1
    assert not copie_galleria.c_e_da_fare(pieno.archivio)
    chi = next(iter(copie_galleria._rimandati))
    copie_galleria._rimandati[chi] -= copie_galleria.SI_RIPROVA_DOPO + 1
    assert copie_galleria.c_e_da_fare(pieno.archivio)
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 1
    copie_galleria._rimandati.clear()


def test_mentre_gira_la_prova_sul_video_aspettano(monkeypatch):
    from officina.programma import avvio
    from officina.web import prova_sul_video
    from officina.web.strade import generale

    monkeypatch.setattr(generale, "si_spostano_i_file", lambda: False)
    programma = object.__new__(avvio.Programma)
    programma._sta_chiudendo = programma._spento = False
    assert not programma._copie_piccole_ferme()
    monkeypatch.setattr(prova_sul_video, "sta_girando", lambda: True)
    assert programma._copie_piccole_ferme()


def test_con_l_archivio_cifrato_la_copia_non_resta_in_chiaro(cifrate, tmp_path):
    archivio = cifrate.archivio
    originale = _lungo(tmp_path / "suo.mp4", 1)
    copie_galleria._una(archivio, "impronta-di-prova", originale, None)
    dove = copie_galleria._dove(archivio, "impronta-di-prova")
    assert not dove.exists()
    assert b"ftyp" not in cache_cifrata.cifrato(dove).read_bytes()[:4096]
    assert _parziali(archivio) == []
    copia = copie_galleria.pronta(archivio, "impronta-di-prova")
    with copia.apri() as dentro:
        assert b"ftyp" in dentro.read(64)


def test_il_programma_le_crea_da_solo_anche_mentre_lo_usi(pieno, monkeypatch):
    from officina.programma import avvio
    from officina.web.strade import generale

    assert generale.si_spostano_i_file() is False
    guardia = blocco.Guardia()
    monkeypatch.setattr(blocco, "guardia", guardia)
    monkeypatch.setattr(avvio, "OGNI_QUANTO_LE_COPIE_PICCOLE", 0.05)
    programma = object.__new__(avvio.Programma)
    programma._sta_chiudendo = programma._spento = False
    programma._copie_piccole = None
    programma._parti_le_copie_piccole()
    fine = time.monotonic() + 40
    while time.monotonic() < fine and copie_galleria.come_va(pieno.archivio)["pronte"] < 2:
        guardia.usato_adesso("fisso")
        time.sleep(1)
    programma._sta_chiudendo = True
    programma._copie_piccole.join(10)
    assert copie_galleria.come_va(pieno.archivio)["pronte"] == 2
    assert not programma._copie_piccole.is_alive()


def test_il_filo_delle_copie_passa_dopo_gli_altri():
    esiti = []
    filo = threading.Thread(target=lambda: esiti.append(riposo.questo_filo_per_ultimo()))
    filo.start()
    filo.join()
    assert esiti == [sys.platform in ("win32", "linux")]


def test_lo_spazio_libero_si_legge_dal_disco_dell_archivio(archivio, monkeypatch):
    monkeypatch.undo()
    archivio.dove.miniature.mkdir(parents=True, exist_ok=True)
    vero = shutil.disk_usage(archivio.dove.miniature).free
    assert abs(copie_galleria._liberi(archivio) - vero) < 1_000_000_000


@pytest.mark.skipif("libsvtav1" not in av.codecs_available, reason="manca AV1")
def test_un_video_hdr_resta_hdr_anche_nella_copia_piccola(tmp_path):
    originale, copia = tmp_path / "luce.mp4", tmp_path / "copia.mp4"
    with av.open(str(originale), "w") as fuori:
        traccia = fuori.add_stream("libx265", rate=10)
        traccia.width, traccia.height, traccia.pix_fmt = 1280, 720, "yuv420p10le"
        contesto = traccia.codec_context
        contesto.color_primaries, contesto.color_trc, contesto.colorspace = 9, 18, 9
        contesto.color_range = 1
        for numero in range(12):
            tela = numpy.full((720, 1280, 3), 40 + numero * 10, dtype=numpy.uint8)
            quadro = av.VideoFrame.from_ndarray(tela, format="rgb24")
            for pezzo in traccia.encode(quadro.reformat(format="yuv420p10le")):
                fuori.mux(pezzo)
        for pezzo in traccia.encode():
            fuori.mux(pezzo)
    compatibile.ricodifica_un_pezzo(originale, copia, None, copie_galleria.LATO, 1,
                                    copie_galleria.BIT_AL_SECONDO)
    with av.open(str(copia)) as dentro:
        video = dentro.streams.video[0]
        assert (video.width, video.height) == (960, 540)
        assert video.codec_context.color_trc == 18
        assert sum(1 for _ in dentro.decode(video)) == 10
