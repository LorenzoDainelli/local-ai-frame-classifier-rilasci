from __future__ import annotations

import contextlib
import math
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Callable, Iterable, Iterator

from officina.sicuro.dall_archivio import apri_av, per_av

CONTENITORI_TENUTI = {".mov": "mov", ".mp4": "mp4", ".m4v": "mp4"}
SUFFISSO_NUOVO = ".mp4"

DEL_FORMATO = {"major_brand", "minor_version", "compatible_brands", "encoder"}

H264 = "libx264"
HEVC = "libx265"

OPZIONI = {
    H264: {"crf": "14", "preset": "slow", "tune": "grain"},
    HEVC: {"crf": "16", "preset": "medium", "tune": "grain", "x265-params": "log-level=error"},
}

OTTO = "yuv420p"
DIECI = "yuv420p10le"
NON_DETTO = 2
LIMITATA = 1
BT709 = 1
BT601 = 6
BT2020 = 9
PESI = {1: (0.2126, 0.0722), 4: (0.30, 0.11), 5: (0.299, 0.114), 6: (0.299, 0.114),
        7: (0.212, 0.087), 9: (0.2627, 0.0593), 10: (0.2627, 0.0593)}
SEDICI = 65535.0

CHIAVE_VERA = {"forced-idr": "1"}

ANTICIPO = 2


@dataclass(frozen=True)
class Colori:

    primari: int = BT709
    trasferimento: int = BT709
    matrice: int = BT709
    gamma: int = LIMITATA


def _detto(valore) -> int | None:
    try:
        numero = int(valore)
    except (TypeError, ValueError):
        return None
    return None if numero in (0, NON_DETTO) else numero


def colori_di(contesto, fotogramma, altezza: int) -> Colori:
    alta = altezza >= 720
    matrice = (_detto(getattr(fotogramma, "colorspace", None))
               or _detto(getattr(contesto, "colorspace", None)))
    if matrice not in PESI:
        matrice = BT709 if alta else BT601
    primari = _detto(getattr(contesto, "color_primaries", None)) or (
        BT2020 if matrice == BT2020 else BT709 if alta else BT601)
    trasferimento = _detto(getattr(contesto, "color_trc", None)) or (
        BT709 if alta or matrice == BT2020 else BT601)
    gamma = (_detto(getattr(fotogramma, "color_range", None))
             or _detto(getattr(contesto, "color_range", None)) or LIMITATA)
    return Colori(primari, trasferimento, matrice, gamma)


def _bit(fotogramma) -> int:
    try:
        return max(int(c.bits) for c in fotogramma.format.components)
    except (AttributeError, TypeError, ValueError):
        return 8


def _piano(piano, dtype):
    import numpy as np

    larghi = piano.line_size // np.dtype(dtype).itemsize
    return np.frombuffer(memoryview(piano), dtype).reshape(piano.height, larghi)[
        :, :piano.width]


def _scale(bit: int, gamma: int) -> tuple[float, float, float]:
    passo = float(2 ** (bit - 8))
    if gamma == LIMITATA:
        return 16.0 * passo, 219.0 * passo, 224.0 * passo
    massimo = float(2 ** bit - 1)
    return 0.0, massimo, massimo


def _cromo_intera(cromo, larghezza: int, altezza: int):
    import cv2
    import numpy as np

    alta, larga = cromo.shape
    if (larga, alta) == (larghezza, altezza):
        return cromo
    x = np.arange(larghezza, dtype=np.float32) * (larga / larghezza)
    y = (np.arange(altezza, dtype=np.float32) + 0.5) * (alta / altezza) - 0.5
    mappa_x, mappa_y = np.meshgrid(x, y)
    return cv2.remap(cromo, mappa_x, mappa_y, cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REPLICATE)


def _e_yuv(fotogramma) -> bool:
    nome = str(getattr(fotogramma.format, "name", ""))
    return nome.startswith("yuv") and len(fotogramma.planes) >= 3


def _yuv_in_rgb(fotogramma, colori: Colori, profondo: bool):
    import numpy as np

    bit = _bit(fotogramma)
    tipo = np.uint16 if bit > 8 else np.uint8
    piani = [_piano(p, tipo).astype(np.float32) for p in fotogramma.planes[:3]]
    altezza, larghezza = piani[0].shape
    basso, luce, cromo = _scale(bit, colori.gamma)
    mezzo = float(2 ** (bit - 1))
    y = (piani[0] - basso) / luce
    cb = (_cromo_intera(piani[1], larghezza, altezza) - mezzo) / cromo
    cr = (_cromo_intera(piani[2], larghezza, altezza) - mezzo) / cromo
    kr, kb = PESI.get(colori.matrice, PESI[BT709])
    rosso = y + 2.0 * (1.0 - kr) * cr
    blu = y + 2.0 * (1.0 - kb) * cb
    verde = (y - kr * rosso - kb * blu) / (1.0 - kr - kb)
    rgb = np.clip(np.stack((rosso, verde, blu), axis=-1), 0.0, 1.0)
    if profondo:
        return np.floor(rgb * SEDICI + 0.5).astype(np.uint16)
    return np.floor(rgb * 255.0 + 0.5).astype(np.uint8)


def _rgb_in_yuv(av, quadro, colori: Colori, formato: str):
    import cv2
    import numpy as np

    rgb = quadro.astype(np.float32) / (SEDICI if quadro.dtype == np.uint16 else 255.0)
    kr, kb = PESI.get(colori.matrice, PESI[BT709])
    y = kr * rgb[..., 0] + (1.0 - kr - kb) * rgb[..., 1] + kb * rgb[..., 2]
    cb = (rgb[..., 2] - y) / (2.0 * (1.0 - kb))
    cr = (rgb[..., 0] - y) / (2.0 * (1.0 - kr))
    altezza, larghezza = y.shape
    nuovo = av.VideoFrame(larghezza, altezza, formato)
    bit = _bit(nuovo)
    basso, luce, cromo = _scale(bit, colori.gamma)
    massimo = float(2 ** bit - 1)
    mezzo = float(2 ** (bit - 1))
    nucleo = np.array([[0.25, 0.5, 0.25]], np.float32)
    for indice, (valori, scala, zero) in enumerate(((y, luce, basso), (cb, cromo, mezzo),
                                                    (cr, cromo, mezzo))):
        piano = nuovo.planes[indice]
        if indice:
            valori = cv2.filter2D(valori, -1, nucleo, borderType=cv2.BORDER_REPLICATE)
            alte = valori[:piano.height * 2]
            if alte.shape[0] % 2:
                alte = np.concatenate((alte, alte[-1:]), axis=0)
            valori = (alte[0::2] + alte[1::2])[:, 0::2][:piano.height, :piano.width] * 0.5
        livelli = np.floor(np.clip(valori * scala + zero, 0.0, massimo) + 0.5)
        tipo = np.uint16 if bit > 8 else np.uint8
        tela = np.zeros((piano.height, piano.line_size // np.dtype(tipo).itemsize), tipo)
        tela[:, :piano.width] = livelli.astype(tipo)
        piano.update(tela.tobytes())
    return nuovo


def in_rgb(fotogramma, colori: Colori, profondo: bool = False):
    if _e_yuv(fotogramma):
        return _yuv_in_rgb(fotogramma, colori, profondo)
    quadro = fotogramma.to_ndarray(format="rgb24")
    if profondo:
        import numpy as np

        return quadro.astype(np.uint16) * 257
    return quadro


def da_rgb(av, quadro, larghezza: int, altezza: int, colori: Colori, formato: str):
    if quadro.shape[1::-1] != (larghezza, altezza):
        import numpy as np

        from officina.miglioria import profonda

        dtype = quadro.dtype
        quadro = profonda.ingrandisci(quadro, larghezza, altezza)
        quadro = (profonda.a_sedici(quadro) if dtype == np.uint16
                  else np.floor(quadro + 0.5).clip(0, 255).astype(np.uint8))
    nuovo = _rgb_in_yuv(av, quadro, colori, formato)
    nuovo.colorspace = colori.matrice
    nuovo.color_range = colori.gamma
    return nuovo


def segna_i_colori(traccia, colori: Colori) -> None:
    contesto = traccia.codec_context
    contesto.color_primaries = colori.primari
    contesto.color_trc = colori.trasferimento
    contesto.colorspace = colori.matrice
    contesto.color_range = colori.gamma


@dataclass
class Piano:

    codec: str
    larghezza: int
    altezza: int
    rotazione: int
    fotogrammi: int
    durata_ms: int
    con_suono: bool
    fps: Fraction | None = None
    profondo: bool = False
    colori: Colori = Colori()

    @property
    def specchiato(self) -> bool:
        return self.rotazione >= 360


def _rotazione(stream) -> int:
    for lettura in ("rotation",):
        try:
            valore = getattr(stream.codec_context, lettura, None)
        except Exception:
            valore = None
        if valore:
            return int(valore) % 360
    return 0


def guarda(percorso) -> Piano:
    from officina.immagini import fotogrammi

    av = fotogrammi.decodificatore()
    with per_av(percorso) as sorgente, apri_av(av, sorgente) as dentro:
        entrata = dentro.streams.video[0]
        rotazione = 0
        primo = None
        for fotogramma in dentro.decode(entrata):
            rotazione = _verso(fotogramma)
            larghezza, altezza = fotogramma.width, fotogramma.height
            primo = fotogramma
            break
        else:
            larghezza = entrata.codec_context.width
            altezza = entrata.codec_context.height
        colori = colori_di(entrata.codec_context, primo, min(larghezza, altezza))
        profondo = primo is not None and _bit(primo) > 8
        if rotazione % 180 == 90:
            larghezza, altezza = altezza, larghezza
        durata = 0
        if entrata.duration and entrata.time_base:
            durata = int(entrata.duration * entrata.time_base * 1000)
        elif dentro.duration:
            durata = int(dentro.duration / 1000)
        quanti = entrata.frames or 0
        if not quanti and durata and entrata.average_rate:
            quanti = int(durata / 1000 * float(entrata.average_rate))
        return Piano(codec=str(entrata.codec_context.name or ""),
                     larghezza=larghezza, altezza=altezza, rotazione=rotazione,
                     fotogrammi=quanti, durata_ms=durata,
                     con_suono=bool(dentro.streams.audio),
                     fps=_fps(entrata), profondo=profondo, colori=colori)


def _fps(entrata) -> Fraction | None:
    for valore in (entrata.average_rate, entrata.guessed_rate):
        try:
            fatto = Fraction(valore) if valore else None
        except (TypeError, ValueError, ZeroDivisionError):
            fatto = None
        if fatto:
            return fatto
    return None


def suffisso_di_arrivo(originale: Path) -> str:
    suffisso = originale.suffix
    if suffisso.casefold() in CONTENITORI_TENUTI:
        return suffisso
    return SUFFISSO_NUOVO


def codec_di_arrivo(codec_originale: str, profondo: bool = False) -> str:
    if profondo or codec_originale.casefold() in ("hevc", "h265"):
        return HEVC
    return H264


def formato_di_arrivo(profondo: bool) -> str:
    return DIECI if profondo else OTTO


def contenitore(suffisso: str) -> str:
    return CONTENITORI_TENUTI.get(suffisso.casefold(), "mp4")


def metadati_del_contenitore(originale: Path, letti: dict) -> dict[str, str]:
    from officina.importazione import quicktime

    tenuti = {chiave: str(valore) for chiave, valore in letti.items()
              if chiave not in DEL_FORMATO}
    for chiave, valore in quicktime.chiavi_apple(originale).items():
        tenuti.setdefault(chiave, valore)
    return tenuti


def _verso(fotogramma) -> int:
    from officina.immagini import fotogrammi

    return fotogrammi.verso(fotogramma)


def _dritto(quadro, rotazione: int):
    from officina.immagini import fotogrammi

    return fotogrammi.gira_i_numeri(quadro, rotazione)


def _in_anticipo(produci: Callable[[], Iterator], quanti: int = ANTICIPO) -> Iterator:
    sorgente = produci()
    fine = object()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="fotogrammi") as fila:
        attese = deque(fila.submit(next, sorgente, fine) for _ in range(quanti))
        try:
            while True:
                cosa = attese.popleft().result()
                if cosa is fine:
                    return
                attese.append(fila.submit(next, sorgente, fine))
                yield cosa
        finally:
            for attesa in attese:
                attesa.cancel()
            wait(attese)
            fila.submit(sorgente.close).result()


def dritti(originale, profondo: bool = False, colori: Colori | None = None) -> Iterator:
    from officina.immagini import fotogrammi

    av = fotogrammi.decodificatore()
    with per_av(originale) as sorgente, apri_av(av, sorgente) as dentro:
        entrata = dentro.streams.video[0]
        entrata.thread_type = "AUTO"
        scelti = [colori]

        def produci() -> Iterator:
            for pacchetto in dentro.demux(entrata):
                for fotogramma in pacchetto.decode():
                    if scelti[0] is None:
                        scelti[0] = colori_di(entrata.codec_context, fotogramma,
                                              min(fotogramma.width, fotogramma.height))
                    rotazione = _verso(fotogramma)
                    yield _dritto(in_rgb(fotogramma, scelti[0], profondo), rotazione)

        yield from _in_anticipo(produci)


def _si_scontrano(originale) -> bool:
    from officina.immagini import fotogrammi

    av = fotogrammi.decodificatore()
    with per_av(originale) as sorgente, apri_av(av, sorgente) as dentro:
        traccia = dentro.streams.video[0]
        if not traccia.average_rate or not traccia.time_base:
            return False
        a_passi = Fraction(traccia.time_base) * Fraction(traccia.average_rate)
        visti = [pacchetto.pts for pacchetto in dentro.demux(traccia)
                 if pacchetto.pts is not None and pacchetto.size]
    doppi = Counter(math.floor(tempo * a_passi + Fraction(1, 2)) for tempo in set(visti))
    return any(quanti > 1 for quanti in doppi.values())


def lavora(originale, verso: Path, larghezza: int, altezza: int,
           trasforma: Callable[[Iterable], Iterator],
           al_passo: Callable[[int, int], None] | None = None,
           profondo: bool = False) -> Piano:
    from officina.immagini import fotogrammi

    av = fotogrammi.decodificatore()
    piano = guarda(originale)
    profondo = profondo and piano.profondo
    colori = piano.colori
    arrivo = codec_di_arrivo(piano.codec, profondo)
    formato_pixel = formato_di_arrivo(profondo)
    formato = contenitore(suffisso_di_arrivo(originale))
    scontri = _si_scontrano(originale)
    verso.parent.mkdir(parents=True, exist_ok=True)

    with per_av(originale) as sorgente, apri_av(av, sorgente) as dentro, \
            av.open(str(verso), "w", format=formato,
                    options={"movflags": "use_metadata_tags"}) as fuori:
        entrata = dentro.streams.video[0]
        entrata.thread_type = "AUTO"
        fuori.metadata.update(metadati_del_contenitore(originale,
                                                       dict(dentro.metadata)))

        uscita = fuori.add_stream(arrivo, rate=entrata.average_rate or 30)
        uscita.width = larghezza
        uscita.height = altezza
        uscita.pix_fmt = formato_pixel
        segna_i_colori(uscita, colori)
        uscita.time_base = entrata.time_base or Fraction(1, 600)
        if scontri:
            uscita.codec_context.time_base = entrata.time_base
            uscita.codec_context.framerate = entrata.guessed_rate or entrata.average_rate
        uscita.options = {**OPZIONI[arrivo], **CHIAVE_VERA}
        if arrivo == HEVC and formato in ("mov", "mp4"):
            uscita.codec_tag = "hvc1"
        for chiave in ("language", "handler_name"):
            if chiave in entrata.metadata:
                uscita.metadata[chiave] = entrata.metadata[chiave]

        suoni = {}
        for sorgente in dentro.streams.audio:
            try:
                suoni[sorgente.index] = fuori.add_stream_from_template(sorgente)
            except Exception:
                continue

        tempi: deque = deque()
        fatti = [0]

        def produci() -> Iterator:
            for pacchetto in dentro.demux([entrata] + [dentro.streams[i]
                                                      for i in suoni]):
                if pacchetto.stream.index in suoni:
                    if pacchetto.dts is not None:
                        yield False, pacchetto
                    continue
                for fotogramma in pacchetto.decode():
                    tempi.append((fotogramma.pts, fotogramma.time_base,
                                  bool(fotogramma.key_frame)))
                    rotazione = _verso(fotogramma)
                    yield True, _dritto(in_rgb(fotogramma, colori, profondo), rotazione)

        def quadri() -> Iterator:
            with contextlib.closing(_in_anticipo(produci)) as anticipo:
                for e_un_quadro, cosa in anticipo:
                    if e_un_quadro:
                        yield cosa
                        continue
                    cosa.stream = suoni[cosa.stream.index]
                    fuori.mux(cosa)

        with contextlib.closing(quadri()) as letti:
            for quadro in trasforma(letti):
                pts, base, chiave = tempi.popleft() if tempi else (None, None, False)
                nuovo = da_rgb(av, quadro, larghezza, altezza, colori, formato_pixel)
                if pts is not None:
                    nuovo.pts = pts
                    nuovo.time_base = base
                if chiave:
                    nuovo.pict_type = av.video.frame.PictureType.I
                for fatto in uscita.encode(nuovo):
                    fuori.mux(fatto)
                fatti[0] += 1
                if al_passo is not None:
                    al_passo(fatti[0], piano.fotogrammi)
        for fatto in uscita.encode():
            fuori.mux(fatto)
    return piano



def scrivi_tratto(verso: Path, quadri: list, larghezza: int, altezza: int,
                  ritmo: Fraction, codec: str, opzioni: dict | None = None,
                  chiavi=frozenset(), colori: Colori | None = None) -> None:
    from officina.immagini import fotogrammi

    av = fotogrammi.decodificatore()
    ritmo = Fraction(ritmo)
    base = Fraction(1) / ritmo
    colori = colori or Colori()
    with av.open(str(verso), "w", format="mp4") as fuori:
        traccia = fuori.add_stream(codec, rate=ritmo)
        traccia.width, traccia.height, traccia.pix_fmt = larghezza, altezza, OTTO
        segna_i_colori(traccia, colori)
        traccia.time_base = base
        traccia.options = {**(OPZIONI[codec] if opzioni is None else opzioni), **CHIAVE_VERA}
        if codec == HEVC:
            traccia.codec_tag = "hvc1"
        for numero, quadro in enumerate(quadri):
            nuovo = da_rgb(av, quadro, larghezza, altezza, colori, OTTO)
            nuovo.pts = numero
            nuovo.time_base = base
            if numero in chiavi:
                nuovo.pict_type = av.video.frame.PictureType.I
            for pacchetto in traccia.encode(nuovo):
                fuori.mux(pacchetto)
        for pacchetto in traccia.encode():
            fuori.mux(pacchetto)


def _inizio(originale) -> Fraction:
    from officina.immagini import fotogrammi

    av = fotogrammi.decodificatore()
    with per_av(originale) as sorgente, apri_av(av, sorgente) as dentro:
        for fotogramma in dentro.decode(dentro.streams.video[0]):
            if fotogramma.pts is not None and fotogramma.time_base:
                return Fraction(fotogramma.pts) * Fraction(fotogramma.time_base)
            break
    return Fraction(0)


def istanti_chiave(originale) -> list[Fraction]:
    from officina.immagini import fotogrammi

    av = fotogrammi.decodificatore()
    inizio = _inizio(originale)
    trovati = set()
    with per_av(originale) as sorgente, apri_av(av, sorgente) as dentro:
        entrata = dentro.streams.video[0]
        base = Fraction(entrata.time_base)
        for pacchetto in dentro.demux(entrata):
            if pacchetto.is_keyframe and pacchetto.pts is not None:
                trovati.add(Fraction(pacchetto.pts) * base - inizio)
    return sorted(istante for istante in trovati if istante >= 0)


def quadri_chiave(istanti, ritmo: Fraction) -> frozenset[int]:
    return frozenset(int(round(Fraction(istante) * Fraction(ritmo))) for istante in istanti)


class _Suoni:

    def __init__(self, dentro, fuori) -> None:
        self.fuori = fuori
        self.tracce = {}
        for sorgente in dentro.streams.audio:
            try:
                self.tracce[sorgente.index] = fuori.add_stream_from_template(sorgente)
            except Exception:
                continue
        self._pacchetti = (dentro.demux([dentro.streams[i] for i in self.tracce])
                           if self.tracce else iter(()))
        self._pronto = None

    def fino_a(self, secondi: Fraction | None) -> None:
        while True:
            if self._pronto is None:
                pacchetto = next(self._pacchetti, None)
                if pacchetto is None:
                    return
                if pacchetto.dts is None or pacchetto.stream.index not in self.tracce:
                    continue
                self._pronto = pacchetto
            pacchetto = self._pronto
            quando = Fraction(pacchetto.dts) * Fraction(pacchetto.stream.time_base)
            if secondi is not None and quando > secondi:
                return
            self._pronto = None
            pacchetto.stream = self.tracce[pacchetto.stream.index]
            self.fuori.mux(pacchetto)


def unisci_tratti(originale, verso: Path, tratti: list[Path],
                  al_passo: Callable[[int, int], None] | None = None) -> Piano:
    from officina.immagini import fotogrammi

    av = fotogrammi.decodificatore()
    if not tratti:
        raise ValueError("nessun tratto")
    piano = guarda(originale)
    formato = contenitore(suffisso_di_arrivo(originale))
    inizio = _inizio(originale)
    verso.parent.mkdir(parents=True, exist_ok=True)
    with per_av(originale) as sorgente, apri_av(av, sorgente) as dentro, \
            apri_av(av, str(tratti[0])) as primo, \
            av.open(str(verso), "w", format=formato,
                    options={"movflags": "use_metadata_tags"}) as fuori:
        entrata = dentro.streams.video[0]
        fuori.metadata.update(metadati_del_contenitore(originale,
                                                       dict(dentro.metadata)))
        modello = primo.streams.video[0]
        uscita = fuori.add_stream_from_template(modello)
        uscita.time_base = modello.time_base
        if formato in ("mov", "mp4") and modello.codec_context.name == "hevc":
            uscita.codec_tag = "hvc1"
        for chiave in ("language", "handler_name"):
            if chiave in entrata.metadata:
                uscita.metadata[chiave] = entrata.metadata[chiave]
        suoni = _Suoni(dentro, fuori)
        spostato = Fraction(inizio)
        for numero, file in enumerate(tratti):
            with apri_av(av, str(file)) as tratto:
                traccia = tratto.streams.video[0]
                base = Fraction(traccia.time_base)
                fine = spostato
                for pacchetto in tratto.demux(traccia):
                    if pacchetto.dts is None:
                        continue
                    sposta = int(round(spostato / base))
                    pacchetto.pts = None if pacchetto.pts is None else pacchetto.pts + sposta
                    pacchetto.dts = pacchetto.dts + sposta
                    quando = Fraction(pacchetto.dts) * base
                    suoni.fino_a(quando)
                    durata = Fraction(pacchetto.duration or 0) * base
                    if pacchetto.pts is not None:
                        fine = max(fine, Fraction(pacchetto.pts) * base + durata)
                    pacchetto.stream = uscita
                    pacchetto.time_base = base
                    fuori.mux(pacchetto)
                spostato = fine
            if al_passo is not None:
                al_passo(numero + 1, len(tratti))
        suoni.fino_a(None)
    return piano
