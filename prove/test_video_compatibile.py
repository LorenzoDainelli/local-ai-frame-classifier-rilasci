from __future__ import annotations

from pathlib import Path

import pytest

from officina.immagini import compatibile

av = pytest.importorskip("av")

if not compatibile.si_puo_fare():
    pytest.skip("manca il codificatore H.264", allow_module_level=True)

from PIL import Image  # noqa: E402


def _video(dove: Path, codec: str, larghezza: int = 320, altezza: int = 240,
           quanti: int = 24) -> Path:
    import numpy

    with av.open(str(dove), "w") as fuori:
        flusso = fuori.add_stream(codec, rate=12)
        flusso.width = larghezza
        flusso.height = altezza
        flusso.pix_fmt = "yuv420p"
        for quale in range(quanti):
            tela = Image.new("RGB", (larghezza, altezza), (10, 10, 20))
            lato = 40
            x = (quale * 9) % max(1, larghezza - lato)
            for passo in range(lato):
                for altro in range(lato):
                    tela.putpixel((x + passo, 40 + altro),
                                  (220, 60 + quale * 5, 40))
            fotogramma = av.VideoFrame.from_ndarray(
                numpy.asarray(tela), format="rgb24")
            for fatto in flusso.encode(fotogramma):
                fuori.mux(fatto)
        for fatto in flusso.encode():
            fuori.mux(fatto)
    return dove


def test_serve_solo_a_chi_il_browser_non_apre():
    assert compatibile.serve("hvc1")
    assert compatibile.serve("hev1")
    assert not compatibile.serve("avc1")
    assert not compatibile.serve("av01")


def test_un_codec_che_non_si_e_letto_non_fa_ricodificare_niente():
    assert not compatibile.serve(None)
    assert not compatibile.serve("")


def test_la_copia_si_apre_e_il_browser_la_sa_leggere(archivio, tmp_path):
    originale = _video(tmp_path / "suo.mp4", "libx265")
    assert compatibile.serve(
        __import__("officina.importazione.quicktime", fromlist=["x"])
        .codec_video(originale))

    copia = compatibile.fai(archivio, "impronta-finta-1", originale)

    assert copia is not None and copia.exists()
    from officina.importazione import quicktime
    assert not compatibile.serve(quicktime.codec_video(copia))


def test_l_originale_non_viene_toccato(archivio, tmp_path):
    originale = _video(tmp_path / "suo.mp4", "libx265")
    prima = originale.read_bytes()

    compatibile.fai(archivio, "impronta-finta-2", originale)

    assert originale.read_bytes() == prima


def test_la_copia_sta_nella_cache_e_non_accanto_all_originale(archivio, tmp_path):
    originale = _video(tmp_path / "suo.mp4", "libx265")

    copia = compatibile.fai(archivio, "impronta-finta-3", originale)

    assert copia.parent.parent == archivio.dove.miniature
    assert list(tmp_path.glob("*.mp4")) == [originale]


def test_la_seconda_volta_non_la_rifa(archivio, tmp_path):
    originale = _video(tmp_path / "suo.mp4", "libx265")
    prima = compatibile.fai(archivio, "impronta-finta-4", originale)
    quando = prima.stat().st_mtime_ns

    dopo = compatibile.fai(archivio, "impronta-finta-4", originale)

    assert dopo == prima
    assert dopo.stat().st_mtime_ns == quando


def test_gia_fatta_dice_di_no_prima_e_di_si_dopo(archivio, tmp_path):
    assert compatibile.gia_fatta(archivio, "impronta-finta-5") is None
    compatibile.fai(archivio, "impronta-finta-5",
                    _video(tmp_path / "suo.mp4", "libx265"))
    assert compatibile.gia_fatta(archivio, "impronta-finta-5") is not None


def test_un_lato_dispari_non_ferma_la_ricodifica(archivio, tmp_path):
    assert compatibile._misure(1079, 607) == (1078, 606)
    assert compatibile._misure(3840, 2160) == (1920, 1080)
    assert compatibile._misure(1, 1) == (2, 2)


def test_un_video_lungo_racconta_a_che_punto_e(archivio, tmp_path):
    originale = _video(tmp_path / "suo.mp4", "libx265", quanti=36)
    visti = []

    compatibile.fai(archivio, "impronta-finta-6", originale, al_passo=visti.append)

    assert visti, "non ha raccontato niente"
    assert visti == sorted(visti), "gli istanti devono salire"
    assert visti[-1] > 0


def test_un_file_che_non_e_un_video_non_e_un_guasto(archivio, tmp_path):
    finto = tmp_path / "non-un-video.mp4"
    finto.write_bytes(b"non sono un video, e nemmeno per sbaglio")

    assert compatibile.fai(archivio, "impronta-finta-7", finto) is None
    avanzi = [q for q in archivio.dove.miniature.rglob("*") if q.is_file()]
    assert avanzi == [], "ha lasciato in giro un file a metà"


def test_la_copia_arriva_da_originale_e_l_originale_resta_dov_e(
        archivio, tmp_path, monkeypatch):
    from officina.immagini import compatibile as modulo

    originale = _video(tmp_path / "suo.mp4", "libx265")
    prima = originale.read_bytes()

    assert modulo.gia_fatta(archivio, "impronta-finta-8") is None
    copia = modulo.fai(archivio, "impronta-finta-8", originale)

    assert modulo.gia_fatta(archivio, "impronta-finta-8") == copia
    assert copia.read_bytes() != prima, "la copia non è l'originale"
    assert originale.read_bytes() == prima, "l'originale è stato toccato"


def test_il_tasto_e_il_riquadro_si_escludono(archivio):
    from jinja2 import Environment, FileSystemLoader
    import officina

    dove = Path(officina.__file__).parent / "web" / "templates"
    sorgente = (dove / "scatto.html").read_text(encoding="utf-8")

    assert "{% set si_vede = si_riproduce or copia_pronta %}" in sorgente, (
        "il riproduttore deve comparire anche quando c'è solo la copia")
    riquadro = sorgente.split("{% if filmato and not si_vede", 1)[1].split("{% endmacro %}", 1)[0]
    assert "copia-video" in riquadro
    prima = sorgente.split("{% if filmato and not si_vede", 1)[0]
    assert "/scatto/copia-video/" not in prima
    Environment(loader=FileSystemLoader(str(dove))).get_template("scatto.html")


def _video_a_velocita_variabile(dove: Path) -> tuple[Path, list[float]]:
    from fractions import Fraction

    import numpy

    tempi, adesso = [], 0.5
    for quale in range(40):
        tempi.append(adesso)
        adesso += (1 / 30 if quale % 3 else 1 / 60) if quale < 20 else 1 / 24
    base = Fraction(1, 90000)
    with av.open(str(dove), "w") as fuori:
        flusso = fuori.add_stream("libx265", rate=30)
        flusso.width, flusso.height, flusso.pix_fmt = 320, 240, "yuv420p"
        flusso.time_base = base
        flusso.codec_context.time_base = base
        flusso.options = {"x265-params": "lossless=1:log-level=error"}
        for quale, quando in enumerate(tempi):
            tela = numpy.zeros((240, 320, 3), numpy.uint8)
            tela[:, :] = (quale * 6, 255 - quale * 6, (quale * 37) % 256)
            fotogramma = av.VideoFrame.from_ndarray(tela, format="rgb24")
            fotogramma.pts = round(quando * 90000)
            fotogramma.time_base = base
            for fatto in flusso.encode(fotogramma):
                fuori.mux(fatto)
        for fatto in flusso.encode():
            fuori.mux(fatto)
    return dove, tempi


def _quali_e_quando(percorso: Path) -> list[tuple[float, int]]:
    visti = []
    with av.open(str(percorso)) as dentro:
        traccia = dentro.streams.video[0]
        for quadro in dentro.decode(traccia):
            rosso = int(quadro.to_ndarray(format="rgb24")[120, 160][0])
            visti.append((round(float(quadro.pts * traccia.time_base), 4), round(rosso / 6)))
    return visti


def test_un_video_a_velocita_variabile_si_copia_con_gli_stessi_istanti(archivio, tmp_path):
    originale, tempi = _video_a_velocita_variabile(tmp_path / "rallentatore.mp4")

    copia = compatibile.fai(archivio, "impronta-variabile", originale)

    assert copia is not None, "la copia di un video a velocità variabile non si è fatta"
    attesi = [(round(quando, 4), quale) for quale, quando in enumerate(tempi)]
    assert _quali_e_quando(originale) == attesi
    assert _quali_e_quando(copia) == attesi, (
        "ogni fotogramma della copia deve stare allo stesso istante dell'originale")


def test_ogni_istante_della_copia_porta_allo_stesso_fotogramma_dell_originale(
        archivio, tmp_path):
    from officina.immagini import fotogrammi

    originale, tempi = _video_a_velocita_variabile(tmp_path / "rallentatore.mp4")
    copia = compatibile.fai(archivio, "impronta-variabile-2", originale)

    for quale, quando in enumerate(tempi):
        ms = round(quando * 1000)
        dall_originale = fotogrammi.uno(originale, 0, ms)
        dalla_copia = fotogrammi.uno(copia, 0, ms)
        assert round(dall_originale.getpixel((160, 120))[0] / 6) == quale
        assert round(dalla_copia.getpixel((160, 120))[0] / 6) == quale


def test_un_file_che_il_browser_non_apre_si_rende_guardabile_al_suo_posto(tmp_path):
    percorso, tempi = _video_a_velocita_variabile(tmp_path / "unione.mp4")

    assert compatibile.rendi_guardabile(percorso) is True

    with av.open(str(percorso)) as dentro:
        assert dentro.streams.video[0].codec_context.name == "h264"
    assert _quali_e_quando(percorso) == [(round(quando, 4), quale)
                                         for quale, quando in enumerate(tempi)]
    assert not list(tmp_path.glob("*.parziale.mp4"))


def test_un_file_che_il_browser_apre_resta_com_e(tmp_path):
    percorso = _video(tmp_path / "gia_buono.mp4", "libx264")
    prima = percorso.read_bytes()

    assert compatibile.rendi_guardabile(percorso) is True

    assert percorso.read_bytes() == prima
