from __future__ import annotations

import shutil
from types import SimpleNamespace

import numpy
import pytest
from fastapi.testclient import TestClient

from officina.immagini import compatibile, copie_galleria
from officina.importazione.motore import Motore
from officina.programma import riposo
from officina.sicuro import cache_cifrata
from officina.web import blocco
from prove.test_miniature_cifrate import casa, cifrate, costo_leggero
from prove.test_video_specchiati import MATRICI, _atteso, _filmato, _quadro, _uguali

__all__ = ["casa", "cifrate", "costo_leggero"]

av = pytest.importorskip("av")

if not compatibile.si_puo_fare():
    pytest.skip("manca il codificatore H.264", allow_module_level=True)


def _lungo(dove, secondi: int, lato=(1280, 720), rate: int = 10):
    dove.parent.mkdir(parents=True, exist_ok=True)
    caso = numpy.random.default_rng(3)
    with av.open(str(dove), "w") as fuori:
        traccia = fuori.add_stream("libx264", rate=rate, options={"preset": "ultrafast"})
        traccia.width, traccia.height, traccia.pix_fmt = *lato, "yuv420p"
        suono = fuori.add_stream("aac", rate=44100)
        for _ in range(secondi * rate):
            tela = caso.integers(0, 255, (lato[1], lato[0], 3), dtype=numpy.uint8)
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
    copie_galleria._basta.clear()
    copie_galleria._adesso["poco_spazio"] = False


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


def test_spente_non_si_crea_niente(pieno):
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 0
    assert copie_galleria.come_va(pieno.archivio)["pronte"] == 0


def test_la_copia_e_piccola_muta_e_di_quindici_secondi(pieno):
    originale = pieno.cartella / "2019" / "lungo.mp4"
    prima = originale.read_bytes()
    copie_galleria.accendi(pieno.archivio)
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 2
    copia = copie_galleria.pronta(pieno.archivio, pieno.righe["lungo"]["impronta"])
    with av.open(str(copia)) as dentro:
        assert not dentro.streams.audio
        video = dentro.streams.video[0]
        assert (video.width, video.height) == (960, 540)
        assert sum(1 for _ in dentro.decode(video)) == 150
    assert copia.stat().st_size <= copie_galleria._al_massimo(18_000) * 1.1
    assert originale.read_bytes() == prima
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 0
    assert copie_galleria.come_va(pieno.archivio)["servono"] == 0


def test_la_copia_di_un_video_specchiato_e_dritta(pieno, tmp_path):
    copie_galleria.accendi(pieno.archivio)
    copie_galleria.un_giro(pieno.archivio, _mai)
    copia = copie_galleria.pronta(pieno.archivio, pieno.righe["specchiato"]["impronta"])
    with av.open(str(copia)) as dentro:
        immagine = next(dentro.decode(video=0)).to_image()
    assert _uguali(immagine, _atteso(_quadro(), MATRICI["specchio"]))


def test_al_passaggio_arriva_la_copia_e_aprendolo_l_originale(pieno):
    numero = pieno.righe["lungo"]["id"]
    originale = (pieno.cartella / "2019" / "lungo.mp4").read_bytes()
    assert pieno.cliente.get(f"/originale/{numero}?sfiora=1").content == originale
    copie_galleria.accendi(pieno.archivio)
    copie_galleria.un_giro(pieno.archivio, _mai)
    copia = copie_galleria.pronta(pieno.archivio, pieno.righe["lungo"]["impronta"])
    assert pieno.cliente.get(f"/originale/{numero}?sfiora=1").content == copia.read_bytes()
    assert pieno.cliente.get(f"/originale/{numero}").content == originale


def test_anche_la_live_usa_la_copia_solo_al_passaggio(pieno):
    riga = pieno.righe["lungo"]
    pieno.archivio.connessione.execute(
        "UPDATE file_media SET ruolo = 'movimento' WHERE id = ?", (riga["id"],))
    pieno.archivio.connessione.commit()
    copie_galleria.accendi(pieno.archivio)
    copie_galleria.un_giro(pieno.archivio, _mai)
    copia = copie_galleria.pronta(pieno.archivio, riga["impronta"]).read_bytes()
    assert pieno.cliente.get(f"/live/{riga['scatto_id']}?sfiora=1").content == copia
    assert pieno.cliente.get(f"/live/{riga['scatto_id']}").content != copia


def test_quando_torni_si_ferma_a_meta_e_poi_riprende(pieno, monkeypatch):
    monkeypatch.setattr(copie_galleria, "OGNI_QUANTO_SI_GUARDA", 0.0)
    copie_galleria.accendi(pieno.archivio)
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
    copie_galleria.accendi(pieno.archivio)
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 1
    conti = copie_galleria.come_va(pieno.archivio)
    assert (conti["pronte"], conti["saltate"]) == (1, 1)
    assert _parziali(pieno.archivio) == []


def test_con_poco_spazio_non_parte(pieno, monkeypatch):
    monkeypatch.setattr(copie_galleria, "_liberi", lambda archivio: 9_000_000_000)
    copie_galleria.accendi(pieno.archivio)
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 0
    stato = pieno.cliente.get("/api/copie-galleria").json()
    assert "resta poco spazio" in stato["testo"]


def test_si_accende_solo_se_ci_sta_e_si_ferma(pieno, monkeypatch):
    stato = pieno.cliente.get("/api/copie-galleria").json()
    assert not stato["accese"] and stato["si_puo"]
    assert stato["testo"].startswith("Per 2 fra video e foto live servono al massimo")
    monkeypatch.setattr(copie_galleria, "_liberi", lambda archivio: 1_000_000)
    assert not pieno.cliente.post("/api/copie-galleria").json()["accese"]
    monkeypatch.setattr(copie_galleria, "_liberi", lambda archivio: 500_000_000_000)
    assert pieno.cliente.post("/api/copie-galleria").json()["accese"]
    assert not pieno.cliente.post("/api/copie-galleria/ferma").json()["accese"]
    assert copie_galleria.un_giro(pieno.archivio, _mai) == 0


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


def test_si_lavora_solo_se_nessuno_usa_ne_il_computer_ne_il_programma(monkeypatch):
    monkeypatch.setattr(blocco, "guardia", blocco.Guardia())
    monkeypatch.setattr(riposo, "computer_fermo_da", lambda: 5.0)
    assert not riposo.nessuno_lo_usa(60)
    monkeypatch.setattr(riposo, "computer_fermo_da", lambda: 90.0)
    assert riposo.nessuno_lo_usa(60)
    blocco.guardia.usato_adesso("portatile")
    assert not riposo.nessuno_lo_usa(60)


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
