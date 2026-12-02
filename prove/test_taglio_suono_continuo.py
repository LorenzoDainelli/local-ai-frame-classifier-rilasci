from __future__ import annotations

import hashlib
from fractions import Fraction

import numpy
import pytest

from officina.ritocco import taglio

av = pytest.importorskip("av")

AL_SECONDO = 30
RITMO = 48000
SECONDI = 8
PEZZI = [(1.0, 3.0), (5.0, 6.0), (7.0, 8.0)]


def _filmato(percorso, codifica: str = "mpeg4") -> None:
    caso = numpy.random.default_rng(7)
    with av.open(str(percorso), "w", format="mov") as fuori:
        video = fuori.add_stream(codifica, rate=AL_SECONDO)
        video.width, video.height, video.pix_fmt = 64, 48, "yuv420p"
        video.options = {"g": "15", "bf": "0"}
        suono = fuori.add_stream("aac", rate=RITMO)
        suono.layout = "mono"
        for quale in range(SECONDI * AL_SECONDO):
            tela = numpy.full((48, 64, 3), (quale % 250, 40, 90), dtype=numpy.uint8)
            for pacchetto in video.encode(av.VideoFrame.from_ndarray(tela, format="rgb24")):
                fuori.mux(pacchetto)
        rumore = (caso.standard_normal((1, SECONDI * RITMO)) * 0.2).astype(numpy.float32)
        for inizio in range(0, rumore.shape[1], 1024):
            quadro = av.AudioFrame.from_ndarray(rumore[:, inizio:inizio + 1024], format="flt",
                                                layout="mono")
            quadro.sample_rate, quadro.pts = RITMO, inizio
            for pacchetto in suono.encode(quadro):
                fuori.mux(pacchetto)
        for traccia in (video, suono):
            for pacchetto in traccia.encode():
                fuori.mux(pacchetto)


def _suoni(percorso) -> list[tuple[Fraction, Fraction, str]]:
    with av.open(str(percorso)) as dentro:
        traccia = dentro.streams.audio[0]
        zero = traccia.start_time or 0
        return [(Fraction(p.pts - zero) * traccia.time_base,
                 Fraction(p.duration) * traccia.time_base, hashlib.sha256(bytes(p)).hexdigest())
                for p in dentro.demux(traccia) if p.size]


def test_il_suono_dei_pezzi_e_continuo_e_resta_col_video(tmp_path):
    sorgente, uscita = tmp_path / "giro.mov", tmp_path / "taglio.mov"
    _filmato(sorgente)
    originali = {impronta: inizio for inizio, _, impronta in _suoni(sorgente)}
    pezzi = taglio.taglia(sorgente, PEZZI, uscita).pezzi
    assert len(pezzi) == len(PEZZI)
    tagliati = _suoni(uscita)
    passo = Fraction(1024, RITMO)
    assert 0 <= tagliati[0][0] < passo
    for (inizio, durata, _), (dopo, _, _) in zip(tagliati, tagliati[1:]):
        assert durata == passo and dopo == inizio + passo
    inizi = [0.0]
    for da, a in pezzi[:-1]:
        inizi.append(inizi[-1] + a - da)
    for inizio, durata, impronta in tagliati:
        sorgente_qui = originali[impronta]
        numero = max(n for n, (da, _) in enumerate(pezzi)
                     if sorgente_qui + durata / 2 >= Fraction(da) - Fraction(1, 1000))
        naturale = sorgente_qui - Fraction(pezzi[numero][0]) + Fraction(inizi[numero])
        assert abs(inizio - naturale) <= passo / 2
    totale = sum(a - da for da, a in pezzi)
    fine = tagliati[-1][0] + tagliati[-1][1]
    assert abs(float(fine) - totale) <= 1024 / RITMO


def test_nell_unione_lo_stacco_netto_non_lascia_buchi_nel_suono(tmp_path):
    from officina.ritocco import dissolvenza

    sorgente, uscita = tmp_path / "giro.mov", tmp_path / "unione.mov"
    _filmato(sorgente, "libx264")
    pezzi = taglio.taglia(sorgente, PEZZI, tmp_path / "prima.mov").pezzi
    dissolvenza.scrivi([(sorgente, [p]) for p in pezzi], None, uscita, [False, True])
    tagliati = _suoni(uscita)
    passo = Fraction(1024, RITMO)
    assert 0 <= tagliati[0][0] < passo
    for (inizio, durata, _), (dopo, _, _) in zip(tagliati, tagliati[1:]):
        assert durata == passo and dopo == inizio + passo


def test_la_descrizione_di_apple_col_terminatore_si_legge_e_resta_uguale():
    from officina.ritocco import descrizioni

    testa = bytes(descrizioni.INIZIO_FIGLI_VIDEO)
    figli = descrizioni.Scatola(b"avcC", corpo=b"vecchio").in_byte() + \
        descrizioni.Scatola(b"colr", corpo=b"nclx").in_byte()
    voce = testa + figli + descrizioni.TERMINATORE
    assert descrizioni.figlio_della_voce(voce, b"colr") == b"nclx"
    nuova = descrizioni.voce_con(voce, b"avcC", b"nuovo")
    assert nuova.endswith(descrizioni.TERMINATORE)
    assert descrizioni.figlio_della_voce(nuova, b"avcC") == b"nuovo"
    assert int.from_bytes(nuova[:4], "big") == len(nuova)
    with pytest.raises(descrizioni.DescrizioneSbagliata):
        descrizioni.figlio_della_voce(testa + figli + b"\0\0\0\1", b"colr")
