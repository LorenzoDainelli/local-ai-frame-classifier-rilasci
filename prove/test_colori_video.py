from __future__ import annotations

from pathlib import Path

import pytest

from officina.immagini import colori_video, compatibile

av = pytest.importorskip("av")
np = pytest.importorskip("numpy")

if not compatibile.si_puo_fare() or "libx265" not in av.codecs_available:
    pytest.skip("mancano i codificatori", allow_module_level=True)


def _yuv_2020(rgb: tuple[float, float, float]) -> tuple[int, int, int]:
    r, g, b = rgb
    y = 0.2627 * r + 0.6780 * g + 0.0593 * b
    return (round(64 + 876 * y), round(512 + 896 * (b - y) / 1.8814),
            round(512 + 896 * (r - y) / 1.4746))


def _video_hdr(dove: Path, segnale: tuple[float, float, float], trasferimento: int,
               larghezza: int = 192, altezza: int = 108, quanti: int = 3) -> Path:
    nome = {colori_video.HLG: "arib-std-b67", colori_video.PQ: "smpte2084"}[trasferimento]
    with av.open(str(dove), "w") as fuori:
        traccia = fuori.add_stream("libx265", rate=30)
        traccia.width, traccia.height, traccia.pix_fmt = larghezza, altezza, "yuv420p10le"
        traccia.options = {"x265-params": f"log-level=error:bframes=0:frame-threads=1"
                                          f":colorprim=bt2020:transfer={nome}"
                                          ":colormatrix=bt2020nc"}
        traccia.codec_context.color_primaries = colori_video.BT2020
        traccia.codec_context.color_trc = trasferimento
        traccia.codec_context.colorspace = colori_video.BT2020
        valori = _yuv_2020(segnale)
        for numero in range(quanti):
            fotogramma = av.VideoFrame(larghezza, altezza, "yuv420p10le")
            for piano, valore in zip(fotogramma.planes, valori):
                piano.update(np.full(piano.buffer_size // 2, valore, np.uint16).tobytes())
            fotogramma.pts = numero
            for fatto in traccia.encode(fotogramma):
                fuori.mux(fatto)
        for fatto in traccia.encode():
            fuori.mux(fatto)
    return dove


def _al_centro(percorso: Path) -> tuple[tuple[int, int, int], np.ndarray]:
    with av.open(str(percorso)) as dentro:
        contesto = dentro.streams.video[0].codec_context
        segni = (contesto.color_primaries, contesto.color_trc, contesto.colorspace)
        fotogramma = next(dentro.decode(video=0))
        quadro = fotogramma.reformat(format="rgb24", src_colorspace="itu709",
                                     src_color_range="MPEG").to_ndarray()
    return segni, quadro[quadro.shape[0] // 2, quadro.shape[1] // 2].astype(int)


COME_LA_FINESTRA = {
    "bianco": ((0.75, 0.75, 0.75), colori_video.HLG, (186, 186, 186)),
    "grigio": ((0.5, 0.5, 0.5), colori_video.HLG, (98, 98, 98)),
    "rosso": ((0.6, 0.2, 0.2), colori_video.HLG, (139, 0, 33)),
    "scuro": ((0.25, 0.25, 0.25), colori_video.HLG, (40, 40, 40)),
    "pq": ((0.58, 0.58, 0.58), colori_video.PQ, (184, 184, 184)),
}


def _piani_al_centro(percorso: Path):
    with av.open(str(percorso)) as dentro:
        contesto = dentro.streams.video[0].codec_context
        segni = (contesto.codec.name, contesto.color_primaries, contesto.color_trc,
                 contesto.colorspace, contesto.color_range)
        fotogramma = next(dentro.decode(video=0))
        piani = [np.frombuffer(p, np.uint16).reshape(p.height, p.line_size // 2)[:, :p.width]
                 for p in fotogramma.planes]
    return segni, fotogramma.format.name, [int(p[p.shape[0] // 2, p.shape[1] // 2]) for p in piani]


@pytest.mark.skipif(compatibile.VIDEO_HDR not in av.codecs_available, reason="manca l'AV1")
@pytest.mark.parametrize("nome", sorted(COME_LA_FINESTRA))
def test_la_copia_di_un_video_hdr_tiene_la_luce(tmp_path, nome):
    segnale, trasferimento, _ = COME_LA_FINESTRA[nome]
    originale = _video_hdr(tmp_path / f"{nome}.mov", segnale, trasferimento)
    copia = tmp_path / "copia.mp4"
    compatibile._ricodifica(originale, copia)
    segni, formato, centro = _piani_al_centro(copia)
    assert segni == ("libdav1d", colori_video.BT2020, trasferimento, colori_video.BT2020, 1)
    assert formato == "yuv420p10le"
    assert np.abs(np.array(centro) - np.array(_yuv_2020(segnale))).max() <= 3


@pytest.mark.parametrize("gradi", [90, 180, 270])
def test_la_copia_hdr_gira_senza_toccare_i_valori(gradi):
    righe = np.arange(64 * 48, dtype=np.uint16).reshape(48, 64) % 1024
    fotogramma = av.VideoFrame(64, 48, "yuv420p10le")
    attesi = []
    for piano, quanto in zip(fotogramma.planes, (1, 2, 2)):
        valori = np.ascontiguousarray(righe[::quanto, ::quanto][:piano.height, :piano.width])
        spazio = np.zeros((piano.height, piano.line_size // 2), np.uint16)
        spazio[:, :piano.width] = valori
        piano.update(spazio.tobytes())
        attesi.append(np.rot90(valori, gradi // 90))
    fotogramma.pts = 7
    girato = compatibile._con_la_luce(fotogramma, gradi, 64, 48)
    assert girato.pts == 7
    for piano, atteso in zip(girato.planes, attesi):
        avuto = np.frombuffer(piano, np.uint16).reshape(piano.height,
                                                        piano.line_size // 2)[:, :piano.width]
        assert np.array_equal(avuto, atteso)


@pytest.mark.parametrize("nome", sorted(COME_LA_FINESTRA))
def test_senza_av1_la_copia_si_vede_come_l_originale_nella_finestra(tmp_path, monkeypatch, nome):
    monkeypatch.setattr(compatibile, "VIDEO_HDR", "nessuno")
    segnale, trasferimento, atteso = COME_LA_FINESTRA[nome]
    originale = _video_hdr(tmp_path / f"{nome}.mov", segnale, trasferimento)
    copia = tmp_path / "copia.mp4"
    compatibile._ricodifica(originale, copia)
    segni, centro = _al_centro(copia)
    assert segni == (colori_video.BT709, colori_video.BT709, colori_video.BT709)
    assert np.abs(centro - np.array(atteso)).max() <= (16 if nome == "rosso" else 7)


@pytest.mark.parametrize("nome", sorted(COME_LA_FINESTRA))
def test_la_miniatura_del_fisso_si_vede_come_il_video_nella_finestra(tmp_path, nome):
    from officina.immagini import fotogrammi

    segnale, trasferimento, atteso = COME_LA_FINESTRA[nome]
    originale = _video_hdr(tmp_path / f"{nome}.mov", segnale, trasferimento)
    copertina = fotogrammi.copertina(originale, lato=96, resa=colori_video.FINESTRA)
    centro = np.array(copertina.convert("RGB").getpixel((copertina.width // 2,
                                                         copertina.height // 2)))
    assert np.abs(centro - np.array(atteso)).max() <= 6


def test_la_piega_della_finestra_sale_sempre_e_arriva_al_bianco():
    relativa = np.linspace(0.0, 6.0, 2000)
    piegata = colori_video.piega_come_la_finestra(relativa)
    assert np.all(np.diff(piegata) >= 0)
    assert piegata[0] == 0.0
    assert abs(colori_video.piega_come_la_finestra(np.array([1000 / 203]))[0] - 0.99) <= 0.01
    assert colori_video.piega_come_la_finestra(np.array([6.0]))[0] == 1.0


def test_si_riconosce_cosa_e_hdr():
    assert colori_video.Colori(9, colori_video.HLG, 9, 1).hdr
    assert colori_video.Colori(9, colori_video.PQ, 9, 1).hdr
    assert not colori_video.Colori(1, 1, 1, 1).hdr
    assert not colori_video.Colori(2, 2, 2, 0).hdr


def test_i_video_normali_tengono_i_loro_colori(tmp_path):
    originale = tmp_path / "sdr.mp4"
    with av.open(str(originale), "w") as fuori:
        traccia = fuori.add_stream("libx265", rate=30)
        traccia.width, traccia.height, traccia.pix_fmt = 192, 108, "yuv420p"
        traccia.options = {"x265-params": "log-level=error:bframes=0:frame-threads=1"}
        for numero in range(3):
            colore_709 = (200, 40, 40)
            quadro = np.zeros((108, 192, 3), np.uint8)
            quadro[...] = colore_709
            fotogramma = colori_video.rgb_in_yuv(av, quadro, numero, None)
            for fatto in traccia.encode(fotogramma):
                fuori.mux(fatto)
        for fatto in traccia.encode():
            fuori.mux(fatto)
    copia = tmp_path / "copia.mp4"
    compatibile._ricodifica(originale, copia)
    _, centro = _al_centro(copia)
    assert abs(centro[0] - 200) <= 8 and abs(centro[1] - 40) <= 8 and abs(centro[2] - 40) <= 8


def test_la_copertina_di_un_video_hdr_non_e_spenta(tmp_path):
    from officina.immagini import fotogrammi

    originale = _video_hdr(tmp_path / "bianco.mov", (0.75, 0.75, 0.75), colori_video.HLG)
    copertina = fotogrammi.copertina(originale, lato=96)
    assert copertina is not None and max(copertina.size) == 96
    centro = copertina.convert("RGB").getpixel((copertina.width // 2, copertina.height // 2))
    assert min(centro) >= 225


def test_i_fotogrammi_per_l_ia_di_un_video_hdr_hanno_i_colori_giusti(tmp_path):
    from officina.immagini import fotogrammi

    originale = _video_hdr(tmp_path / "rosso.mov", (0.6, 0.2, 0.2), colori_video.HLG,
                           quanti=6)
    presi = fotogrammi.prendi(originale, quanti=2, lato=64)
    assert presi
    r, g, b = presi.fotogrammi[0].immagine.convert("RGB").getpixel((32, 18))
    assert r >= 140 and r - max(g, b) >= 100


def test_le_copertine_vecchie_dei_video_si_rifanno(archivio, tmp_path):
    from officina.importazione import miniature

    originale = _video_hdr(tmp_path / "bianco.mov", (0.75, 0.75, 0.75), colori_video.HLG)
    coda, _ = miniature.formato_in_cache()
    vecchio = archivio.nome_miniatura("impronta-hdr:chiara", 640, coda)
    nome = miniature.fai(archivio, "impronta-hdr", originale, "video")
    assert nome is not None and nome != vecchio


@pytest.mark.parametrize("versione", [94, 95])
def test_la_migrazione_toglie_le_copertine_dei_video(versione):
    import sqlite3

    from officina.archivio import migrazioni

    connessione = sqlite3.connect(":memory:")
    connessione.execute("CREATE TABLE file_media (id INTEGER, genere TEXT, miniatura TEXT)")
    connessione.executemany("INSERT INTO file_media VALUES (?, ?, ?)",
                            [(1, "video", "a"), (2, "immagine", "b")])
    getattr(migrazioni, f"_versione_{versione}")(connessione)
    assert dict(connessione.execute("SELECT id, miniatura FROM file_media")) == {1: None, 2: "b"}


def test_la_miniatura_del_video_sul_telefono_si_rifa_coi_colori_veri():
    from officina.telefono import costruzione
    foto = costruzione.impronta_della_miniatura("abc", False)
    video = costruzione.impronta_della_miniatura("abc", True)
    assert foto == "mini:abc"
    assert video != foto
    assert costruzione._per_il_riuso("miniatura", video) != costruzione._per_il_riuso("miniatura", foto)


def test_la_miniatura_del_video_sul_telefono_cambia_quando_cambia_quella_del_fisso(monkeypatch):
    from officina.importazione import miniature
    from officina.telefono import costruzione
    prima = costruzione.impronta_della_miniatura("abc", True)
    assert prima != "mini:abc:colori"
    monkeypatch.setattr(miniature, "RICETTA_DEI_VIDEO", "un'altra")
    dopo = costruzione.impronta_della_miniatura("abc", True)
    assert dopo != prima
    assert costruzione._per_il_riuso("miniatura", dopo) != costruzione._per_il_riuso("miniatura", prima)


def test_la_miniatura_del_video_fatta_dal_pacchetto_ha_la_stessa_ricetta_del_fisso(tmp_path):
    import io
    from types import SimpleNamespace

    from PIL import Image

    from officina.immagini import fotogrammi
    from officina.telefono import costruzione

    originale = _video_hdr(tmp_path / "rosso.mov", (0.6, 0.2, 0.2), colori_video.HLG)
    compito = costruzione.Compito(posto="m", genere="miniatura", sorgente=originale, e_video=True)
    dati = costruzione.Travaso._miniatura(SimpleNamespace(archivio=None), compito)
    avuta = Image.open(io.BytesIO(dati)).convert("RGB")
    dal_fisso = fotogrammi.copertina(originale, costruzione.LATO_MINIATURA, scansa_il_buio=True,
                                     resa=colori_video.FINESTRA).convert("RGB").resize(avuta.size)
    centro = (avuta.width // 2, avuta.height // 2)
    assert np.abs(np.array(avuta.getpixel(centro)) - np.array(dal_fisso.getpixel(centro))).max() <= 4
    assert np.abs(np.array(avuta.getpixel(centro))
                  - np.array(COME_LA_FINESTRA["rosso"][2])).max() <= 16


def test_le_miniature_dei_video_fatte_male_dal_pacchetto_si_rifanno():
    from officina.telefono import costruzione

    assert costruzione.impronta_della_miniatura("abc", True) != "mini:abc:chiara:colori:finestra"
