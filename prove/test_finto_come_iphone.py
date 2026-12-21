from __future__ import annotations

from datetime import datetime
from fractions import Fraction
from pathlib import Path

import av
import numpy
import pytest
from PIL import Image, UnidentifiedImageError

from officina.finto import come_iphone
from officina.importazione import abbinamento, metadati, quicktime

LARGHEZZA, ALTEZZA, FPS, SECONDI = 160, 120, 10, 5
QUANDO = datetime.fromisoformat("2024-05-01T12:34:56")
SCATTO = come_iphone.Scatto(QUANDO, 120, (43.7696, 11.2558))


def _scrivi_sorgente(percorso: Path, con_audio: bool) -> None:
    with av.open(str(percorso), mode="w", format="webm") as uscita:
        video = uscita.add_stream("libvpx-vp9", rate=FPS)
        video.width, video.height, video.pix_fmt = LARGHEZZA, ALTEZZA, "yuv420p"
        audio = None
        if con_audio:
            audio = uscita.add_stream("libopus", rate=48000, layout="stereo")
        for indice in range(FPS * SECONDI):
            quadro = numpy.zeros((ALTEZZA, LARGHEZZA, 3), dtype=numpy.uint8)
            quadro[:, :, 0] = (indice * 5) % 256
            quadro[:, :, 1] = numpy.linspace(0, 255, LARGHEZZA, dtype=numpy.uint8)[None, :]
            quadro[:, :, 2] = numpy.linspace(255, 0, ALTEZZA, dtype=numpy.uint8)[:, None]
            frame = av.VideoFrame.from_ndarray(quadro, format="rgb24").reformat(format="yuv420p")
            frame.pts = indice
            frame.time_base = Fraction(1, FPS)
            for pacchetto in video.encode(frame):
                uscita.mux(pacchetto)
        for pacchetto in video.encode(None):
            uscita.mux(pacchetto)
        if audio is not None:
            onda = (numpy.sin(numpy.arange(48000 * SECONDI) * 2 * numpy.pi * 440 / 48000)
                    * 12000).astype(numpy.int16)
            stereo = numpy.stack([onda, onda])
            for inizio in range(0, stereo.shape[1] - 960, 960):
                blocco = numpy.ascontiguousarray(stereo[:, inizio:inizio + 960])
                frame = av.AudioFrame.from_ndarray(blocco, format="s16p", layout="stereo")
                frame.sample_rate = 48000
                frame.pts = inizio
                frame.time_base = Fraction(1, 48000)
                for pacchetto in audio.encode(frame):
                    uscita.mux(pacchetto)
            for pacchetto in audio.encode(None):
                uscita.mux(pacchetto)


@pytest.fixture(scope="module")
def sorgente(tmp_path_factory) -> Path:
    percorso = tmp_path_factory.mktemp("sorgente") / "originale.webm"
    _scrivi_sorgente(percorso, con_audio=True)
    return percorso


@pytest.fixture(scope="module")
def convertito(sorgente, tmp_path_factory) -> Path:
    destinazione = tmp_path_factory.mktemp("uscita") / "IMG_0001.MOV"
    come_iphone.converti_video(sorgente, destinazione, SCATTO, "ID-DI-PROVA")
    return destinazione


def test_il_video_diventa_hevc_a_8_bit_con_il_tag_dell_iphone(convertito):
    with av.open(str(convertito)) as aperto:
        video = aperto.streams.video[0]
        assert video.codec_context.name == "hevc"
        assert video.codec_context.pix_fmt == "yuv420p"
        assert video.codec_context.codec_tag == "hvc1"
        assert (video.width, video.height) == (LARGHEZZA, ALTEZZA)
        assert aperto.format.name.startswith("mov")


def test_i_fotogrammi_e_la_durata_restano_quelli_dell_originale(convertito):
    with av.open(str(convertito)) as aperto:
        quanti = sum(1 for _ in aperto.decode(aperto.streams.video[0]))
    assert quanti == FPS * SECONDI
    assert quicktime.leggi(convertito).durata_ms == pytest.approx(SECONDI * 1000, abs=100)


def test_l_audio_diventa_aac(convertito):
    with av.open(str(convertito)) as aperto:
        assert aperto.streams.audio[0].codec_context.name == "aac"


def test_il_programma_legge_i_dati_che_mette_l_iphone(convertito):
    dati = quicktime.leggi(convertito)
    assert dati.data_locale == "2024-05-01T12:34:56"
    assert dati.fuso_minuti == 120
    assert dati.istante_utc == "2024-05-01T10:34:56Z"
    assert dati.origine_data == "quicktime"
    assert dati.data_apple == "2024-05-01T12:34:56+0200"
    assert dati.modello == "iPhone 15 Pro"
    assert dati.marca == "Apple"
    assert dati.identificatore_ios == "ID-DI-PROVA"
    assert (dati.latitudine, dati.longitudine) == (43.7696, 11.2558)
    letto = metadati.da_video(convertito)
    assert letto.larghezza == LARGHEZZA and letto.altezza == ALTEZZA
    assert letto.modello == "iPhone 15 Pro"


def test_senza_posizione_non_scrive_il_luogo(sorgente, tmp_path):
    uscita = tmp_path / "senza_luogo.MOV"
    come_iphone.converti_video(sorgente, uscita,
                               come_iphone.Scatto(QUANDO, -300, None), None,
                               durata_s=1.0)
    dati = quicktime.leggi(uscita)
    assert dati.latitudine is None and dati.longitudine is None
    assert dati.identificatore_ios is None
    assert dati.fuso_minuti == -300
    assert dati.data_apple == "2024-05-01T12:34:56-0500"


def test_senza_audio_converte_lo_stesso(tmp_path):
    muto = tmp_path / "muto.webm"
    _scrivi_sorgente(muto, con_audio=False)
    uscita = tmp_path / "muto.MOV"
    come_iphone.converti_video(muto, uscita, SCATTO, None, durata_s=2.0)
    with av.open(str(uscita)) as aperto:
        assert not aperto.streams.audio
        assert sum(1 for _ in aperto.decode(aperto.streams.video[0])) == 2 * FPS


def test_un_pezzo_dura_quanto_chiesto(sorgente, tmp_path):
    uscita = tmp_path / "pezzo.MOV"
    come_iphone.converti_video(sorgente, uscita, SCATTO, None, inizio_s=1.0, durata_s=2.0)
    assert quicktime.leggi(uscita).durata_ms == pytest.approx(2000, abs=100)


def test_formato_della_data_e_del_luogo():
    scatto = come_iphone.Scatto(datetime.fromisoformat("2020-01-02T03:04:05"), -210)
    assert come_iphone.data_apple(scatto) == "2020-01-02T03:04:05-0330"
    assert come_iphone.luogo_iso6709((-33.8688, 151.2093)) == "-33.8688+151.2093+000.000/"
    assert come_iphone.luogo_iso6709((5.1234, -9.19)) == "+05.1234-009.1900+000.000/"
    assert scatto.istante_utc.strftime("%H:%M") == "06:34"


def _candidati(percorso_foto: Path, percorso_video: Path):
    dati_foto = metadati.leggi(percorso_foto)
    dati_video = metadati.da_video(percorso_video)
    foto = abbinamento.Candidato(1, percorso_foto.name, dati_foto.istante_utc,
                                 dati_foto.data_locale, dati_foto.identificatore_ios,
                                 None, "cartella")
    video = abbinamento.Candidato(2, percorso_video.name, dati_video.istante_utc,
                                  dati_video.data_locale, dati_video.identificatore_ios,
                                  dati_video.durata_ms, "cartella")
    return foto, video


def test_una_coppia_live_viene_riconosciuta_dal_programma(sorgente, tmp_path):
    percorso_foto, percorso_video, identificatore = come_iphone.live_photo(
        sorgente, 2.5, tmp_path, "IMG_4321", SCATTO)
    assert percorso_foto.name == "IMG_4321.HEIC" and percorso_video.name == "IMG_4321.MOV"
    foto, video = _candidati(percorso_foto, percorso_video)
    assert foto.identificatore_ios == video.identificatore_ios == identificatore
    assert video.durata_ms == pytest.approx(3000, abs=100)
    esito = abbinamento.cerca_gemella(video, [foto])
    assert esito.e_live
    assert esito.indizi.quanti == 3
    with Image.open(percorso_foto) as immagine:
        assert immagine.size == (LARGHEZZA, ALTEZZA)
    foto_letta = metadati.leggi(percorso_foto)
    assert foto_letta.modello == "iPhone 15 Pro"
    assert (round(foto_letta.latitudine, 3), round(foto_letta.longitudine, 3)) == (43.77, 11.256)


def test_un_instante_vicino_all_inizio_o_alla_fine_da_comunque_tre_secondi(sorgente, tmp_path):
    for istante, nome in ((0.3, "IMG_0001"), (4.8, "IMG_0002")):
        _, percorso_video, _ = come_iphone.live_photo(
            sorgente, istante, tmp_path, nome, SCATTO, durata_origine_s=SECONDI)
        assert quicktime.leggi(percorso_video).durata_ms == pytest.approx(3000, abs=150)


def test_le_coppie_hanno_identificatori_diversi(sorgente, tmp_path):
    uno = come_iphone.live_photo(sorgente, 1.5, tmp_path, "IMG_0010", SCATTO)[2]
    due = come_iphone.live_photo(sorgente, 1.5, tmp_path, "IMG_0011", SCATTO)[2]
    assert uno != due and len(uno) == 36


def _foto_vera(percorso: Path, misura=(800, 600)) -> Path:
    caso = numpy.random.default_rng(3)
    trama = (caso.random((misura[1] // 8, misura[0] // 8, 3)) * 255).astype(numpy.uint8)
    Image.fromarray(trama).resize(misura, Image.BICUBIC).save(percorso, "JPEG", quality=95)
    return percorso


def test_il_doppione_identico_ha_gli_stessi_byte(tmp_path):
    origine = _foto_vera(tmp_path / "a.jpg")
    copia = come_iphone.doppione_identico(origine, tmp_path / "Copie" / "a.jpg")
    assert copia.read_bytes() == origine.read_bytes()


def test_il_doppione_ricompresso_cambia_i_byte_ma_non_la_foto(tmp_path):
    origine = _foto_vera(tmp_path / "a.jpg")
    copia = come_iphone.doppione_ricompresso(origine, tmp_path / "b.jpg", 60)
    assert copia.read_bytes() != origine.read_bytes()
    assert copia.stat().st_size < origine.stat().st_size
    with Image.open(origine) as uno, Image.open(copia) as due:
        assert uno.size == due.size
        differenza = numpy.abs(numpy.asarray(uno.convert("L"), dtype=float)
                               - numpy.asarray(due.convert("L"), dtype=float)).mean()
    assert differenza < 12


def test_il_doppione_rimpicciolito_ha_il_lato_chiesto(tmp_path):
    origine = _foto_vera(tmp_path / "a.jpg", (800, 600))
    copia = come_iphone.doppione_rimpicciolito(origine, tmp_path / "b.jpg", 400)
    with Image.open(copia) as immagine:
        assert immagine.size == (400, 300)


def test_il_doppione_rimpicciolito_non_ingrandisce(tmp_path):
    origine = _foto_vera(tmp_path / "a.jpg", (300, 200))
    copia = come_iphone.doppione_rimpicciolito(origine, tmp_path / "b.jpg", 640)
    with Image.open(copia) as immagine:
        assert immagine.size == (300, 200)


def test_la_foto_a_misura_porta_il_lato_lungo_dove_si_chiede(tmp_path):
    origine = _foto_vera(tmp_path / "a.jpg", (800, 600))
    piccola = come_iphone.foto_a_misura(origine, tmp_path / "p.jpg", 320)
    grande = come_iphone.foto_a_misura(origine, tmp_path / "g.jpg", 1600)
    uguale = come_iphone.foto_a_misura(origine, tmp_path / "u.jpg", 800)
    with Image.open(piccola) as a, Image.open(grande) as b, Image.open(uguale) as c:
        assert a.size == (320, 240) and b.size == (1600, 1200) and c.size == (800, 600)


def test_il_file_troncato_si_ferma_a_meta(tmp_path):
    origine = _foto_vera(tmp_path / "a.jpg")
    rotto = come_iphone.file_troncato(origine, tmp_path / "t.jpg", 0.4)
    assert rotto.stat().st_size == int(origine.stat().st_size * 0.4)
    with pytest.raises(OSError), Image.open(rotto) as immagine:
        immagine.load()


def test_l_intestazione_rovinata_non_si_apre_ma_il_resto_e_uguale(tmp_path):
    origine = _foto_vera(tmp_path / "a.jpg")
    rotto = come_iphone.intestazione_rovinata(origine, tmp_path / "r.jpg", 16)
    dati_buoni, dati_rotti = origine.read_bytes(), rotto.read_bytes()
    assert len(dati_rotti) == len(dati_buoni)
    assert dati_rotti[16:] == dati_buoni[16:] and dati_rotti[:16] != dati_buoni[:16]
    with pytest.raises(UnidentifiedImageError):
        Image.open(rotto)
