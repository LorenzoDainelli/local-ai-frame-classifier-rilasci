from __future__ import annotations

import contextlib
import functools
from pathlib import Path

from officina import registro
from officina.archivio.accesso import Archivio
from officina.immagini import colori_video, fotogrammi
from officina.importazione import quicktime
from officina.sicuro.dall_archivio import apri_av, per_av, scrivi_av

LATO_MASSIMO = 1920

VIDEO = "libx264"
VIDEO_HDR = "libsvtav1"
SUONO = "aac"

QUANTO_STRINGERE = "23"
QUANTO_STRINGERE_HDR = "26"
VELOCITA_HDR = "8"
DI_PASSAGGIO = "di_passaggio"


def serve(codec: str | None) -> bool:
    return bool(codec) and not quicktime.il_browser_lo_apre(codec)


def di_passaggio(dove) -> Path:
    return Path(dove.miniature) / DI_PASSAGGIO


def _dove(archivio: Archivio, impronta: str, passaggio: bool) -> Path:
    nome = archivio.nome_copia_video(impronta)
    if passaggio:
        return di_passaggio(archivio.dove) / nome
    return archivio.percorso_copia_video(nome)


def _cifrata(archivio: Archivio) -> bool:
    from officina.sicuro import cache_cifrata

    return cache_cifrata.copie_cifrate(archivio.dove)


def gia_fatta(archivio: Archivio, impronta: str, passaggio: bool = False) -> Path | None:
    from officina.sicuro import cache_cifrata

    if _cifrata(archivio):
        return cache_cifrata.copia_da_guardare(archivio.dove,
                                               _dove(archivio, impronta, False))
    percorso = _dove(archivio, impronta, passaggio)
    return percorso if percorso.exists() else None


def pronta(archivio: Archivio, impronta: str, passaggio: bool = False) -> bool:
    from officina.sicuro import cache_cifrata

    if _cifrata(archivio):
        return cache_cifrata.copia_c_e(archivio.dove, _dove(archivio, impronta, False))
    return _dove(archivio, impronta, passaggio).exists()


def butta_quelle_di_passaggio(dove) -> int:
    cartella = di_passaggio(dove)
    buttate = 0
    try:
        sotto = [voce for voce in cartella.iterdir()
                 if voce.is_dir() and not voce.is_symlink()]
    except OSError:
        return 0
    for cassetto in sotto:
        try:
            copie = [voce for voce in cassetto.iterdir()
                     if voce.name.endswith((".mp4", ".mp4.sicuro")) and voce.is_file() and not voce.is_symlink()]
        except OSError:
            continue
        for copia in copie:
            try:
                copia.unlink()
            except OSError:
                continue
            buttate += 1
        with contextlib.suppress(OSError):
            cassetto.rmdir()
    with contextlib.suppress(OSError):
        cartella.rmdir()
    return buttate


@functools.lru_cache(maxsize=1)
def si_puo_fare() -> bool:
    try:
        import av
    except ImportError:
        return False
    return VIDEO in av.codecs_available


def rendi_guardabile(percorso: Path) -> bool:
    if not serve(quicktime.codec_video(percorso)):
        return True
    if not si_puo_fare():
        return False
    av = fotogrammi.decodificatore()
    temporaneo = percorso.with_name(f"{percorso.stem}.parziale.mp4")
    try:
        _ricodifica(percorso, temporaneo)
        temporaneo.replace(percorso)
    except (OSError, ValueError, av.FFmpegError) as errore:
        temporaneo.unlink(missing_ok=True)
        registro.avviso("copia_video_non_riuscita",
                        **registro.dove_si_e_rotto(errore))
        return False
    return True


def fai(archivio: Archivio, impronta: str, originale: Path,
        al_passo=None, passaggio: bool = False) -> Path | None:
    if _cifrata(archivio):
        return _fai_cifrata(archivio, impronta, originale, al_passo)
    dove = _dove(archivio, impronta, passaggio)
    if dove.exists():
        return dove
    if not si_puo_fare():
        return None

    dove.parent.mkdir(parents=True, exist_ok=True)
    temporaneo = dove.with_suffix(".parziale.mp4")
    try:
        _ricodifica(originale, temporaneo, al_passo)
        temporaneo.replace(dove)
    except Exception as errore:
        temporaneo.unlink(missing_ok=True)
        registro.avviso("copia_video_non_riuscita",
                        **registro.dove_si_e_rotto(errore))
        return None
    return dove


def _fai_cifrata(archivio: Archivio, impronta: str, originale: Path,
                 al_passo=None) -> Path | None:
    from officina.sicuro import cache_cifrata

    dove = _dove(archivio, impronta, False)
    gia = cache_cifrata.copia_da_guardare(archivio.dove, dove)
    if gia is not None:
        return gia
    if not si_puo_fare():
        return None
    if not cache_cifrata.copie_aperte(archivio.dove):
        return None
    temporaneo = cache_cifrata.copia_da_fare(archivio.dove, dove)
    temporaneo.parent.mkdir(parents=True, exist_ok=True)
    try:
        _ricodifica(originale, temporaneo, al_passo)
        return cache_cifrata.copia_salva(archivio.dove, dove, temporaneo)
    except Exception as errore:
        temporaneo.unlink(missing_ok=True)
        registro.avviso("copia_video_non_riuscita",
                        **registro.dove_si_e_rotto(errore))
        return None


def ricodifica_un_pezzo(originale: Path, verso: Path, al_passo, lato: int, secondi: float,
                        bit_al_secondo: int) -> None:
    _ricodifica(originale, verso, al_passo, lato, secondi, bit_al_secondo, un_filo=True)


def _ricodifica(originale: Path, verso: Path, al_passo=None, lato: int = LATO_MASSIMO,
                secondi: float | None = None, bit_al_secondo: int | None = None,
                un_filo: bool = False) -> None:
    av = fotogrammi.decodificatore()
    with (per_av(originale) as sorgente, apri_av(av, sorgente) as dentro,
          scrivi_av(av, verso) as fuori):
        entrata = dentro.streams.video[0]
        entrata.thread_type = "AUTO"
        if un_filo:
            entrata.codec_context.thread_count = 1

        larghezza, altezza = _misure(entrata.codec_context.width,
                                     entrata.codec_context.height, lato)
        colori = colori_video.della_traccia(entrata)
        luce = colori.hdr and VIDEO_HDR in av.codecs_available
        uscita = fuori.add_stream(VIDEO_HDR if luce else VIDEO, rate=entrata.average_rate)
        uscita.width = larghezza
        uscita.height = altezza
        if entrata.time_base is not None:
            uscita.time_base = entrata.time_base
            uscita.codec_context.time_base = entrata.time_base
        if luce:
            uscita.pix_fmt = "yuv420p10le"
            uscita.options = {"crf": QUANTO_STRINGERE_HDR, "preset": VELOCITA_HDR}
        else:
            uscita.pix_fmt = "yuv420p"
            uscita.options = {"crf": QUANTO_STRINGERE, "preset": "veryfast"}

        if bit_al_secondo:
            uscita.options = {**uscita.options, "maxrate": str(bit_al_secondo),
                              "bufsize": str(bit_al_secondo)}

        if un_filo:
            uscita.codec_context.thread_count = 1
            if luce:
                uscita.options = {**uscita.options, "svtav1-params": "lp=1"}

        con_suono = secondi is None and dentro.streams.audio
        entrata_suono = dentro.streams.audio[0] if con_suono else None
        uscita_suono = fuori.add_stream(SUONO) if entrata_suono else None

        gradi = None
        ultimo_tempo = None
        primo = None
        basta = False
        quali = [entrata] + ([entrata_suono] if entrata_suono else [])
        for pacchetto in dentro.demux(quali):
            if basta:
                break
            if pacchetto.stream is entrata:
                for fotogramma in pacchetto.decode():
                    if secondi is not None and fotogramma.time is not None:
                        primo = fotogramma.time if primo is None else primo
                        if fotogramma.time - primo >= secondi:
                            basta = True
                            break
                    if gradi is None:
                        gradi = fotogrammi.verso(fotogramma)
                        if gradi % 180:
                            uscita.width, uscita.height = altezza, larghezza
                        if luce:
                            colori_video.segna(uscita, colori)
                            uscita.codec_context.color_range = colori.intervallo or 1
                        else:
                            da_rifare = bool(gradi) or colori.hdr
                            colori_video.segna(uscita, None if da_rifare else colori)
                    if al_passo is not None and fotogramma.time is not None:
                        al_passo(int(fotogramma.time * 1000))
                    if luce:
                        fotogramma = _con_la_luce(fotogramma, gradi, larghezza, altezza)
                    elif gradi or colori.hdr:
                        fotogramma = _girato(fotogramma, gradi, larghezza, altezza, colori)
                    if fotogramma.pts is not None:
                        if ultimo_tempo is not None and fotogramma.pts <= ultimo_tempo:
                            fotogramma.pts = ultimo_tempo + 1
                        ultimo_tempo = fotogramma.pts
                    for fatto in uscita.encode(fotogramma):
                        fuori.mux(fatto)
            elif uscita_suono is not None:
                for pezzo in pacchetto.decode():
                    for fatto in uscita_suono.encode(pezzo):
                        fuori.mux(fatto)

        for fatto in uscita.encode():
            fuori.mux(fatto)
        if uscita_suono is not None:
            for fatto in uscita_suono.encode():
                fuori.mux(fatto)


def _con_la_luce(fotogramma, gradi: int, larghezza: int, altezza: int):
    import numpy as np

    av = fotogrammi.decodificatore()
    pronto = fotogramma.reformat(width=larghezza, height=altezza, format="yuv420p10le",
                                 interpolation="LANCZOS")
    if gradi:
        piani = []
        for piano in pronto.planes:
            righe = np.frombuffer(piano, np.uint16).reshape(piano.height, piano.line_size // 2)
            piani.append(fotogrammi.gira_i_numeri(righe[:, :piano.width], gradi))
        alto, largo = piani[0].shape
        pronto = av.VideoFrame(largo, alto, "yuv420p10le")
        for piano, valori in zip(pronto.planes, piani, strict=True):
            spazio = np.zeros((piano.height, piano.line_size // 2), np.uint16)
            spazio[:, :piano.width] = valori
            piano.update(spazio.tobytes())
    pronto.pts = fotogramma.pts
    if fotogramma.time_base is not None:
        pronto.time_base = fotogramma.time_base
    return pronto


def _girato(fotogramma, gradi: int, larghezza: int, altezza: int,
            colori: colori_video.Colori):
    av = fotogrammi.decodificatore()
    quadro = colori_video.in_rgb(fotogramma, colori, larghezza, altezza, colori_video.FINESTRA)
    if gradi:
        quadro = fotogrammi.gira_i_numeri(quadro, gradi)
    return colori_video.rgb_in_yuv(av, quadro, fotogramma.pts, fotogramma.time_base)


def _misure(larghezza: int, altezza: int,
            lato_massimo: int = LATO_MASSIMO) -> tuple[int, int]:
    lato = max(larghezza, altezza)
    if lato > lato_massimo:
        quanto = lato_massimo / lato
        larghezza = int(larghezza * quanto)
        altezza = int(altezza * quanto)
    return max(2, larghezza - larghezza % 2), max(2, altezza - altezza % 2)
