from __future__ import annotations

import hashlib
import math
import struct
from fractions import Fraction
from pathlib import Path

import numpy
import pytest

from officina.ritocco import descrizioni, dissolvenza, taglio

RITMO = 30
GRUPPO = 30
LARGA, ALTA = 160, 96
SUONO = 48000
NOTE = (440.0, 1250.0, 2900.0)


def _video(dove: Path, secondi: float, tinta: int, nota: float | None = 440.0,
           codifica: str = "libx265", formato: str = "mov", aperto: bool = False) -> Path:
    av = pytest.importorskip("av")
    quanti = int(round(secondi * RITMO))
    profondo = codifica == "libx265"
    with av.open(str(dove), "w", format=formato) as fuori:
        immagini = fuori.add_stream(codifica, rate=RITMO)
        immagini.width, immagini.height = LARGA, ALTA
        immagini.pix_fmt = "yuv420p10le" if profondo else "yuv420p"
        if profondo:
            immagini.codec_context.color_primaries = 9
            immagini.codec_context.color_trc = 18
            immagini.codec_context.colorspace = 9
            immagini.options = {"x265-params": f"ctu=32:bframes=3:keyint={GRUPPO}:"
                                f"min-keyint={GRUPPO}:open-gop={int(aperto)}:scenecut=0:info=0:"
                                "log-level=error"}
            immagini.codec_tag = "hvc1"
        else:
            immagini.options = {"g": str(GRUPPO), "keyint_min": str(GRUPPO),
                                "sc_threshold": "0", "bf": "2"}
        suono = None
        if nota is not None:
            suono = fuori.add_stream("aac", rate=SUONO)
            suono.layout = "stereo"
        for numero in range(quanti):
            tela = numpy.zeros((ALTA, LARGA, 3), dtype=numpy.uint16)
            tela[..., 0] = (tinta * 257 + numero * 300) % 65535
            tela[..., 1] = tinta * 200
            tela[:, (numero * 3) % LARGA, 2] = 60000
            tela[(numero * 2) % ALTA, :, 1] = 50000
            quadro = av.VideoFrame.from_ndarray(tela, format="rgb48le")
            quadro.pts = numero
            for pacchetto in immagini.encode(quadro.reformat(format=immagini.pix_fmt)):
                fuori.mux(pacchetto)
        if suono is not None:
            campioni = int(SUONO * quanti / RITMO)
            tempo = numpy.arange(campioni) / SUONO
            onda = numpy.stack([numpy.sin(2 * math.pi * nota * tempo),
                                numpy.sin(2 * math.pi * nota * 1.5 * tempo)]) * 0.3
            onda = onda.astype(numpy.float32)
            for inizio in range(0, campioni, 1024):
                quadro = av.AudioFrame.from_ndarray(
                    numpy.ascontiguousarray(onda[:, inizio:inizio + 1024]), format="fltp",
                    layout="stereo")
                quadro.sample_rate = SUONO
                quadro.pts = inizio
                for pacchetto in suono.encode(quadro):
                    fuori.mux(pacchetto)
            for pacchetto in suono.encode():
                fuori.mux(pacchetto)
        for pacchetto in immagini.encode():
            fuori.mux(pacchetto)
    return dove


def _piani(quadro) -> list[numpy.ndarray]:
    return [p.astype(numpy.float64) for p in dissolvenza._piani(quadro)]


def _quadri(percorso: Path) -> dict[float, object]:
    import av

    with dissolvenza._errori_del_lettore() as errori:
        with av.open(str(percorso)) as dentro:
            traccia = dentro.streams.video[0]
            zero = traccia.start_time or 0
            quadri = {round(float((q.pts - zero) * traccia.time_base), 4): q
                      for q in dentro.decode(traccia)}
    assert [testo for _, _, testo in errori if not testo.lstrip().startswith("RPU")] == []
    return quadri


def _gruppi_sync(percorso: Path) -> list[int]:
    import av

    with av.open(str(percorso)) as dentro:
        attesi = []
        for pacchetto in dentro.demux(dentro.streams.video[0]):
            if pacchetto.size == 0:
                continue
            dati, tipo, dove = bytes(pacchetto), None, 0
            while tipo is None and dove + 4 < len(dati):
                misura = int.from_bytes(dati[dove:dove + 4], "big")
                nal = (dati[dove + 4] >> 1) & 0x3F
                tipo = nal if nal < 32 else None
                dove += 4 + misura
            attesi.append(tipo if pacchetto.is_keyframe else None)
    moov = descrizioni.leggi_moov(percorso)[0]
    stbl = descrizioni._tracce(moov)[0].stbl
    sgpd = [f.corpo for f in stbl.figli_di(b"sgpd") if f.corpo[4:8] == b"sync"]
    sbgp = [f.corpo for f in stbl.figli_di(b"sbgp") if f.corpo[4:8] == b"sync"]
    assert len(sgpd) == len(sbgp) == 1
    versione, _, lunghezza, quante = struct.unpack(">B3x4sII", sgpd[0][:16])
    assert (versione, lunghezza, len(sgpd[0])) == (1, 1, 16 + quante)
    descritti = list(sgpd[0][16:])
    corse = struct.unpack(">I", sbgp[0][8:12])[0]
    letti = []
    for numero in range(corse):
        quanti, indice = struct.unpack(">II", sbgp[0][12 + 8 * numero:20 + 8 * numero])
        letti += [descritti[indice - 1] if indice else None] * quanti
    assert letti == attesi
    return [t for t in letti if t is not None]


def _impronta(quadro) -> str:
    return hashlib.sha256(b"".join(p.tobytes() for p in dissolvenza._piani(quadro))).hexdigest()


def _psnr(a, b) -> float:
    errore = sum(float(((x - y) ** 2).sum()) for x, y in zip(_piani(a), _piani(b), strict=True))
    quanti = sum(x.size for x in _piani(a))
    return math.inf if errore == 0 else 10 * math.log10(1023 ** 2 / (errore / quanti))


def _mescola(a, b, peso: float) -> list[numpy.ndarray]:
    return [numpy.rint(x * (1 - peso) + y * peso) for x, y in
            zip(_piani(a), _piani(b), strict=True)]


def _psnr_piani(attesi: list[numpy.ndarray], quadro) -> float:
    avuti = _piani(quadro)
    errore = sum(float(((x - y) ** 2).sum()) for x, y in zip(attesi, avuti, strict=True))
    quanti = sum(x.size for x in avuti)
    return math.inf if errore == 0 else 10 * math.log10(1023 ** 2 / (errore / quanti))


def _pacchetti(percorso: Path, genere: str) -> list[tuple[int, bytes]]:
    import av

    with av.open(str(percorso)) as dentro:
        traccia = getattr(dentro.streams, genere)[0]
        return [(p.pts, bytes(p)) for p in dentro.demux(traccia) if p.size]


def test_si_rifa_solo_attorno_all_unione_e_il_resto_resta_identico(tmp_path):
    prima = _video(tmp_path / "A.MOV", 4.0, 10, NOTE[0])
    seconda = _video(tmp_path / "B.MOV", 3.0, 200, NOTE[1])
    uscita = tmp_path / "U.MOV"
    esito = dissolvenza.scrivi([(prima, [(0.0, 4.0)]), (seconda, [(0.0, 3.0)])], None, uscita,
                               [True])
    assert esito.giunte == [{"dissolvenza": True, "secondi": 1.0, "ricompressi": 1.0,
                             "psnr": esito.giunte[0]["psnr"]}]
    assert esito.giunte[0]["psnr"] >= 45
    assert not uscita.with_name(uscita.name + taglio.PARZIALE).exists()

    da_a, da_b, unito = _quadri(prima), _quadri(seconda), _quadri(uscita)
    assert len(unito) == 4 * RITMO + 3 * RITMO - RITMO
    for secondi, quadro in unito.items():
        if secondi < 3.0 - 1e-6:
            assert _impronta(quadro) == _impronta(da_a[secondi])
        elif secondi >= 4.0 - 1e-6:
            assert _impronta(quadro) == _impronta(da_b[round(secondi - 3.0, 4)])
        else:
            dentro = round((secondi - 3.0) * RITMO)
            peso = (dentro + 1) / (RITMO + 1)
            attesi = _mescola(da_a[secondi], da_b[round(secondi - 3.0, 4)], peso)
            assert _psnr_piani(attesi, quadro) >= 45

    voci = descrizioni.voci_della_traccia(uscita, 0)
    assert len(voci) == 2
    assert descrizioni.figlio_della_voce(voci[0], b"hvcC") != \
        descrizioni.figlio_della_voce(voci[1], b"hvcC")
    assert descrizioni.figlio_della_voce(voci[0], b"colr") == \
        descrizioni.figlio_della_voce(voci[1], b"colr")
    usate = descrizioni.descrizioni_dei_campioni(uscita, 0)
    assert usate == [1] * 90 + [2] * 30 + [1] * 60

    originali_a = [d for _, d in _pacchetti(prima, "video")][:90]
    originali_b = [d for _, d in _pacchetti(seconda, "video")][30:]
    copiati = [d for _, d in _pacchetti(uscita, "video")]
    assert copiati[:90] == originali_a
    assert copiati[120:] == originali_b


def _potenza(segnale: numpy.ndarray, nota: float) -> float:
    tempo = numpy.arange(segnale.shape[-1]) / SUONO
    onda = numpy.exp(-2j * math.pi * nota * tempo)
    return float(abs((segnale[0] * onda).mean()))


def test_il_suono_si_incrocia_e_fuori_dall_incrocio_e_quello_di_prima(tmp_path):
    prima = _video(tmp_path / "A.MOV", 4.0, 10, NOTE[0])
    seconda = _video(tmp_path / "B.MOV", 3.0, 200, NOTE[1])
    uscita = tmp_path / "U.MOV"
    dissolvenza.scrivi([(prima, [(0.0, 4.0)]), (seconda, [(0.0, 3.0)])], None, uscita, [True])

    sentito = dissolvenza.suono_decodificato(uscita, 1, 0.0, 2, 0, 6 * SUONO, SUONO)

    def finestra(secondi: float) -> numpy.ndarray:
        inizio = int(secondi * SUONO)
        return sentito[:, inizio:inizio + 2400]

    assert _potenza(finestra(2.0), NOTE[0]) > 0.1
    assert _potenza(finestra(2.0), NOTE[1]) < 0.01
    assert _potenza(finestra(3.45), NOTE[0]) > 0.05
    assert _potenza(finestra(3.45), NOTE[1]) > 0.05
    assert _potenza(finestra(4.5), NOTE[0]) < 0.01
    assert _potenza(finestra(4.5), NOTE[1]) > 0.1

    pacchetti_a = _pacchetti(prima, "audio")
    pacchetti_u = _pacchetti(uscita, "audio")
    assert [d for p, d in pacchetti_u if p < 2.9 * SUONO] == \
        [d for p, d in pacchetti_a if p < 2.9 * SUONO]
    coda_b = [d for _, d in _pacchetti(seconda, "audio")][-20:]
    assert [d for _, d in pacchetti_u][-20:] == coda_b
    pts = [p for p, _ in pacchetti_u]
    assert pts == sorted(pts) and all(b - a == 1024 for a, b in zip(pts, pts[1:], strict=False))


def test_un_pezzo_corto_in_mezzo_si_rifa_tutto_di_seguito(tmp_path):
    prima = _video(tmp_path / "A.MOV", 3.0, 10, NOTE[0])
    seconda = _video(tmp_path / "B.MOV", 2.5, 120, NOTE[1])
    terza = _video(tmp_path / "C.MOV", 3.0, 230, NOTE[2])
    uscita = tmp_path / "U.MOV"
    esito = dissolvenza.scrivi([(prima, [(0.0, 3.0)]), (seconda, [(0.0, 2.5)]),
                                (terza, [(0.0, 3.0)])], None, uscita, [True, True])
    assert [g["secondi"] for g in esito.giunte] == [1.0, 1.0]
    assert esito.giunte[0]["ricompressi"] == esito.giunte[1]["ricompressi"]
    assert esito.giunte[0]["ricompressi"] == pytest.approx(1.0 + 2.5 + 1.0 - 2 * 1.0, abs=0.05)
    unito = _quadri(uscita)
    assert len(unito) == round((3.0 + 2.5 + 3.0 - 2.0) * RITMO)
    da_c = _quadri(terza)
    fine = 3.0 + 2.5 - 2.0
    for secondi, quadro in unito.items():
        if secondi >= fine + 1.0 - 1e-6:
            assert _impronta(quadro) == _impronta(da_c[round(secondi - fine, 4)])
    assert set(descrizioni.descrizioni_dei_campioni(uscita, 0)) == {1, 2}


def test_due_pezzi_dello_stesso_video_con_la_dissolvenza(tmp_path):
    video = _video(tmp_path / "A.MOV", 6.0, 40, NOTE[0])
    uscita = tmp_path / "U.MOV"
    dissolvenza.scrivi([(video, [(0.0, 2.0), (3.0, 6.0)])], None, uscita, [True])
    originale, unito = _quadri(video), _quadri(uscita)
    assert len(unito) == 4 * RITMO
    for secondi, quadro in unito.items():
        if secondi < 1.0 - 1e-6:
            assert _impronta(quadro) == _impronta(originale[secondi])
        elif secondi >= 2.0 - 1e-6:
            assert _impronta(quadro) == _impronta(originale[round(secondi + 2.0, 4)])


def test_stacco_netto_e_dissolvenza_nello_stesso_video(tmp_path):
    video = _video(tmp_path / "A.MOV", 7.5, 40, NOTE[0])
    uscita = tmp_path / "U.MOV"
    esito = dissolvenza.scrivi([(video, [(0.0, 2.0), (3.0, 5.0), (6.0, 7.5)])], None, uscita,
                               [False, True])
    assert [g["dissolvenza"] for g in esito.giunte] == [False, True]
    assert esito.giunte[1]["secondi"] == 1.0
    originale, unito = _quadri(video), _quadri(uscita)
    assert len(unito) == round((2 + 2 + 1.5 - 1.0) * RITMO)
    for secondi, quadro in unito.items():
        if secondi < 2.0 - 1e-6:
            assert _impronta(quadro) == _impronta(originale[secondi])
        elif secondi < 3.0 - 1e-6:
            assert _impronta(quadro) == _impronta(originale[round(secondi + 1.0, 4)])


def test_h264_senza_suono_in_mp4(tmp_path):
    prima = _video(tmp_path / "a.mp4", 3.0, 30, None, "libx264", "mp4")
    seconda = _video(tmp_path / "b.mp4", 3.0, 180, None, "libx264", "mp4")
    uscita = tmp_path / "u.mp4"
    dissolvenza.scrivi([(prima, [(0.0, 3.0)]), (seconda, [(0.0, 3.0)])], None, uscita, [True])
    import av

    with av.open(str(uscita)) as dentro:
        assert not dentro.streams.audio
        assert dentro.streams.video[0].codec_context.name == "h264"
    assert len(_quadri(uscita)) == 5 * RITMO
    assert len(descrizioni.voci_della_traccia(uscita, 0)) == 2


def _con_la_visione(sorgente: Path, dove: Path) -> Path:
    import av

    with av.open(str(sorgente)) as dentro, av.open(str(dove), "w", format="mov") as fuori:
        immagini = dentro.streams.video[0]
        nuove = fuori.add_stream_from_template(immagini)
        nuove.codec_tag = "hvc1"
        for pacchetto in dentro.demux(immagini):
            if not pacchetto.size:
                continue
            rpu = bytes([62 << 1, 1]) + b"RPU" + struct.pack(">q", pacchetto.pts)
            nuovo = av.Packet(bytes(pacchetto) + struct.pack(">I", len(rpu)) + rpu)
            nuovo.pts, nuovo.dts = pacchetto.pts, pacchetto.dts
            nuovo.time_base = pacchetto.time_base
            nuovo.is_keyframe = pacchetto.is_keyframe
            nuovo.stream = nuove
            fuori.mux(nuovo)
    moov, inizio, misura, fine = descrizioni.leggi_moov(dove)
    traccia = descrizioni._tracce(moov)[0]
    stsd = traccia.stbl.figlio(b"stsd")
    testa, voci = descrizioni._voci_stsd(stsd.corpo)
    dvvc = descrizioni.Scatola(b"dvvC", corpo=bytes([1, 0, 0x10, 0x35, 0x40]) + bytes(19))
    voce = voci[0] + dvvc.in_byte()
    voce = struct.pack(">I", len(voce)) + voce[4:]
    stsd.corpo = testa + struct.pack(">I", 1) + voce
    with dove.open("r+b") as file:
        file.seek(inizio)
        nuovo = moov.in_byte()
        file.write(nuovo)
        file.truncate(inizio + len(nuovo))
    return dove


def _rpu(dati: bytes) -> int | None:
    for nal in dissolvenza.nal_lunghezze(dati, 4):
        if dissolvenza.tipo_nal(nal, "hevc") == dissolvenza.RPU:
            return struct.unpack(">q", nal[5:13])[0]
    return None


def test_i_dati_dolby_vision_seguono_le_immagini_rifatte(tmp_path):
    prima = _con_la_visione(_video(tmp_path / "a.mov", 3.0, 10, None), tmp_path / "A.MOV")
    seconda = _con_la_visione(_video(tmp_path / "b.mov", 3.0, 200, None), tmp_path / "B.MOV")
    uscita = tmp_path / "U.MOV"
    dissolvenza.scrivi([(prima, [(0.0, 3.0)]), (seconda, [(0.0, 3.0)])], None, uscita, [True])
    voci = descrizioni.voci_della_traccia(uscita, 0)
    assert len(voci) == 2
    assert descrizioni.figlio_della_voce(voci[0], b"dvvC") is not None
    assert descrizioni.figlio_della_voce(voci[1], b"dvvC") == \
        descrizioni.figlio_della_voce(voci[0], b"dvvC")
    usate = descrizioni.descrizioni_dei_campioni(uscita, 0)
    pacchetti = _pacchetti(uscita, "video")
    base = Fraction(1, 15360)
    for (pts, dati), voce in zip(pacchetti, usate, strict=True):
        rpu = _rpu(dati)
        assert rpu is not None
        if voce == 2:
            secondi = float(pts * base)
            dentro = round((secondi - 2.0) * RITMO)
            if dentro < 0 or (dentro + 1) / (RITMO + 1) < 0.5:
                assert rpu == pts
            else:
                assert rpu == int(round((secondi - 2.0) / base))


def test_un_pezzo_troppo_corto_non_si_dissolve(tmp_path):
    prima = _video(tmp_path / "A.MOV", 3.0, 10, NOTE[0])
    seconda = _video(tmp_path / "B.MOV", 0.3, 200, NOTE[1])
    uscita = tmp_path / "U.MOV"
    with pytest.raises(taglio.TaglioFermato, match="troppo corto"):
        dissolvenza.scrivi([(prima, [(0.0, 3.0)]), (seconda, [(0.0, 0.3)])], None, uscita,
                           [True])
    assert list(tmp_path.glob("U.MOV*")) == []


def test_se_il_controllo_non_torna_non_resta_niente(tmp_path, monkeypatch):
    prima = _video(tmp_path / "A.MOV", 3.0, 10, NOTE[0])
    seconda = _video(tmp_path / "B.MOV", 3.0, 200, NOTE[1])
    uscita = tmp_path / "U.MOV"
    monkeypatch.setattr(descrizioni, "aggiungi_voce", lambda *a, **k: None)
    with pytest.raises(taglio.TaglioFermato, match="controllo non torna"):
        dissolvenza.scrivi([(prima, [(0.0, 3.0)]), (seconda, [(0.0, 3.0)])], None, uscita,
                           [True])
    assert list(tmp_path.glob("U.MOV*")) == []


def test_le_descrizioni_si_dividono_dentro_i_blocchi(tmp_path):
    video = _video(tmp_path / "A.MOV", 2.0, 10, None)
    prima = descrizioni.descrizioni_dei_campioni(video, 0)
    voce = descrizioni.voci_della_traccia(video, 0)[0]
    descrizioni.aggiungi_voce(video, 0, voce, {5, 6, 7, 40})
    assert len(prima) == 60
    assert descrizioni.descrizioni_dei_campioni(video, 0) == [
        2 if i in (5, 6, 7, 40) else 1 for i in range(60)]
    assert len(_quadri(video)) == 60


def test_il_taglio_senza_perdite_tiene_le_descrizioni_originali(tmp_path):
    video = _con_la_visione(_video(tmp_path / "a.mov", 4.0, 10, None), tmp_path / "A.MOV")
    uscita = tmp_path / "T.MOV"
    taglio.taglia(video, [(1.0, 3.0)], uscita)
    assert descrizioni.voci_della_traccia(uscita, 0) == descrizioni.voci_della_traccia(video, 0)
    assert descrizioni.figlio_della_voce(descrizioni.voci_della_traccia(uscita, 0)[0],
                                         b"dvvC") is not None


def test_il_taglio_tiene_il_suono_dall_inizio(tmp_path):
    video = _video(tmp_path / "A.MOV", 3.0, 10, NOTE[0])
    uscita = tmp_path / "T.MOV"
    taglio.taglia(video, [(0.0, 2.0)], uscita)
    originali = _pacchetti(video, "audio")
    tagliati = _pacchetti(uscita, "audio")
    assert originali[0][0] < 0
    assert tagliati[:5] == originali[:5]


def _suono_intero(percorso: Path) -> numpy.ndarray:
    av = pytest.importorskip("av")
    with av.open(str(percorso)) as dentro:
        traccia = dentro.streams.audio[0]
        quadri = list(dentro.decode(traccia))
    return numpy.concatenate([q.to_ndarray()[0] for q in quadri]), int(quadri[0].pts)


def test_il_taglio_non_sposta_il_suono_di_pochi_campioni(tmp_path):
    video = _video(tmp_path / "A.MOV", 3.0, 10, NOTE[2])
    uscita = tmp_path / "T.MOV"
    taglio.taglia(video, [(1.0, 2.5)], uscita)
    fonte, inizio_fonte = _suono_intero(video)
    tagliato, inizio = _suono_intero(uscita)
    da = inizio + SUONO - inizio_fonte
    zona = slice(4096, 4096 + SUONO // 4)
    atteso = fonte[da:][zona]
    rumore = float(((tagliato[zona] - atteso) ** 2).mean())
    assert 10 * math.log10(float((atteso ** 2).mean()) / max(rumore, 1e-20)) > 40


def test_il_tempo_del_film_tiene_ogni_traccia(tmp_path):
    video = _video(tmp_path / "A.MOV", 1.0, 10, NOTE[0])
    assert taglio.tempo_del_film([video]) % SUONO == 0


def test_la_dissolvenza_da_un_punto_qualsiasi(tmp_path):
    prima = _video(tmp_path / "A.MOV", 5.0, 10, NOTE[0])
    seconda = _video(tmp_path / "B.MOV", 5.0, 200, NOTE[1])
    uscita = tmp_path / "U.MOV"
    esito = dissolvenza.scrivi([(prima, [(0.2, 4.4)]), (seconda, [(0.3, 4.0)])], None, uscita,
                               [True])
    assert esito.giunte[0]["dissolvenza"] is True


@pytest.mark.parametrize("pezzi, scelte", [
    ([("A", 0.0, 4.0), ("B", 0.0, 3.0)], [True]),
    ([("A", 0.2, 4.4), ("B", 0.3, 4.0)], [True]),
    ([("A", 0.0, 2.0), ("A", 3.0, 5.0), ("A", 6.0, 7.5)], [False, True]),
    ([("A", 0.0, 2.0), ("B", 0.5, 3.5), ("C", 0.0, 3.0)], [True, True]),
    ([("A", 0.0, 3.2), ("B", 1.0, 3.4), ("C", 0.4, 2.9)], [False, True]),
    ([("A", 0.0, 3.2), ("B", 1.0, 3.4)], [False]),
])
def test_i_gruppi_aperti_non_perdono_immagini(tmp_path, pezzi, scelte):
    fonti = {"A": _video(tmp_path / "A.MOV", 7.5, 10, NOTE[0], aperto=True),
             "B": _video(tmp_path / "B.MOV", 4.0, 200, NOTE[1], aperto=True),
             "C": _video(tmp_path / "C.MOV", 3.5, 120, NOTE[2], aperto=True)}
    assert any(dissolvenza.analizza(fonti["A"]).davanti.values())
    gruppi: list[tuple[str, list[tuple[float, float]]]] = []
    for nome, da, a in pezzi:
        if gruppi and gruppi[-1][0] == nome:
            gruppi[-1][1].append((da, a))
        else:
            gruppi.append((nome, [(da, a)]))
    uscita = tmp_path / "U.MOV"
    esito = dissolvenza.scrivi([(fonti[n], p) for n, p in gruppi], None, uscita, scelte)
    lette = {n: _quadri(f) for n, f in fonti.items()}
    unito = _quadri(uscita)
    incroci = [g["secondi"] if g["dissolvenza"] else 0.0 for g in esito.giunte]
    assert 21 in _gruppi_sync(uscita)
    analisi = {n: dissolvenza.analizza(f) for n, f in fonti.items()}
    pezzi = [(n, da, a if numero < len(incroci) and incroci[numero]
              else dissolvenza._fine_con_la_chiave(analisi[n], a))
             for numero, (n, da, a) in enumerate(pezzi)]
    inizi = [0.0]
    for numero, (_, da, a) in enumerate(pezzi[:-1]):
        inizi.append(inizi[-1] + (a - da) - incroci[numero])
    totale = inizi[-1] + pezzi[-1][2] - pezzi[-1][1]
    assert len(unito) == round(totale * RITMO)
    assert sorted(unito) == [round(n / RITMO, 4) for n in range(len(unito))]
    diversi = 0
    for secondi, quadro in unito.items():
        numero = max(n for n, inizio in enumerate(inizi) if inizio <= secondi + 0.5 / RITMO)
        nome, da, _ = pezzi[numero]
        sorgente = lette[nome][round(round((da + secondi - inizi[numero]) * RITMO) / RITMO, 4)]
        if numero > 0 and secondi < inizi[numero] + incroci[numero - 1] - 0.5 / RITMO:
            prima_nome, prima_da, _ = pezzi[numero - 1]
            vecchia = lette[prima_nome][round(round((prima_da + secondi - inizi[numero - 1])
                                                    * RITMO) / RITMO, 4)]
            dentro = round((secondi - inizi[numero]) * RITMO)
            peso = (dentro + 1) / (round(incroci[numero - 1] * RITMO) + 1)
            assert _psnr_piani(_mescola(vecchia, sorgente, peso), quadro) >= 45
            diversi += 1
            continue
        if _impronta(quadro) != _impronta(sorgente):
            assert _psnr(quadro, sorgente) >= 45
            diversi += 1
    usate = descrizioni.descrizioni_dei_campioni(uscita, 0)
    assert diversi <= usate.count(2) <= len(unito) - usate.count(1)


def test_il_taglio_tiene_le_immagini_davanti_alle_chiavi_dentro_il_pezzo(tmp_path):
    video = _video(tmp_path / "A.MOV", 7.5, 10, NOTE[0], aperto=True)
    assert any(dissolvenza.analizza(video).davanti.values())
    uscita = tmp_path / "U.MOV"
    taglio.taglia(video, [(2.0, 7.5)], uscita)
    originale, tagliato = _quadri(video), _quadri(uscita)
    assert len(tagliato) == round(5.5 * RITMO)
    for secondi, quadro in tagliato.items():
        assert _impronta(quadro) == _impronta(originale[round(secondi + 2.0, 4)])


def test_il_taglio_su_una_chiave_aperta_tiene_un_immagine_in_piu_e_il_suono(tmp_path):
    import av

    video = _video(tmp_path / "A.MOV", 7.5, 10, NOTE[0], aperto=True)
    mappa = taglio.chiavi(video)
    assert 2.0 in mappa.aperte
    uscita = tmp_path / "U.MOV"
    taglio.taglia(video, [(0.0, 2.0)], uscita)
    originale, tagliato = _quadri(video), _quadri(uscita)
    assert len(tagliato) == round(2.0 * RITMO) + 1
    for secondi, quadro in tagliato.items():
        assert _impronta(quadro) == _impronta(originale[secondi])
    with av.open(str(uscita)) as dentro:
        immagini, suono = dentro.streams.video[0], dentro.streams.audio[0]
        lungo_v = float(immagini.duration * immagini.time_base)
        lungo_s = float(suono.duration * suono.time_base)
    assert abs(lungo_v - mappa.aperte[2.0]) < 1e-3
    assert abs(lungo_s - lungo_v) <= 1024 / SUONO
    assert 21 in _gruppi_sync(uscita)
