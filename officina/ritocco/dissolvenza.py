from __future__ import annotations

import bisect
import contextlib
import hashlib
import io
import math
import os
import re
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import numpy

from officina.ritocco import descrizioni, taglio
from officina.sicuro.dall_archivio import InMemoria

DURATA = 1.0
MARGINE = 0.25
GUARDIA = 2
PRIMA = 2
SOGLIA_IMMAGINI = 30.0
SOGLIA_SUONO = 10.0
QUALITA = "8"
LENTEZZA = "slower"
SUONO_PER_CANALE = 192_000

TROPPO_CORTO = ("Il pezzo è troppo corto per la dissolvenza: servono almeno "
                "{secondi} secondi. Usa lo stacco netto qui.")
NON_SI_DISSOLVE = ("Questo video non lo so dissolvere senza rischi ({motivo}): "
                   "usa lo stacco netto.")
VERIFICA_FALLITA = ("Ho rifatto la dissolvenza ma il controllo non torna ({motivo}): "
                    "non salvo niente.")

CODIFICATORI = {"hevc": "libx265", "h264": "libx264"}
SCATOLE = {"hevc": b"hvcC", "h264": b"avcC"}
VISIONE = (b"dvcC", b"dvvC", b"dvwC")
PARAMETRI = {"hevc": (32, 33, 34, 35), "h264": (7, 8, 9)}
RPU = 62

LIVELLI_HEVC = {
    30: (128, 128), 60: (1500, 1500), 63: (3000, 3000), 90: (6000, 6000),
    93: (10000, 10000), 120: (12000, 30000), 123: (20000, 50000),
    150: (25000, 100000), 153: (40000, 160000), 156: (60000, 240000),
    180: (60000, 240000), 183: (120000, 480000), 186: (240000, 800000),
}
LIVELLI_AVC = {
    9: 128, 10: 64, 11: 192, 12: 384, 13: 768, 20: 2000, 21: 4000, 22: 4000,
    30: 10000, 31: 14000, 32: 20000, 40: 20000, 41: 50000, 42: 50000,
    50: 135000, 51: 240000, 52: 240000, 60: 240000, 61: 480000, 62: 800000,
}
ALTO_AVC = 1.25


class Ferma(taglio.TaglioFermato):
    pass


def _av():
    return taglio._av()


def nal_annexb(dati: bytes) -> list[bytes]:
    inizi = [m.end() for m in re.finditer(b"\x00\x00\x01", dati)]
    fuori = []
    for numero, inizio in enumerate(inizi):
        fine = inizi[numero + 1] - 3 if numero + 1 < len(inizi) else len(dati)
        pezzo = dati[inizio:fine]
        while numero + 1 < len(inizi) and pezzo.endswith(b"\x00"):
            pezzo = pezzo[:-1]
        if pezzo:
            fuori.append(pezzo)
    return fuori


def nal_lunghezze(dati: bytes, lunghezza: int) -> list[bytes]:
    fuori, dove = [], 0
    while dove + lunghezza <= len(dati):
        quanto = int.from_bytes(dati[dove:dove + lunghezza], "big")
        dove += lunghezza
        if quanto == 0 or dove + quanto > len(dati):
            raise Ferma(NON_SI_DISSOLVE.format(motivo="immagini illeggibili"))
        fuori.append(dati[dove:dove + quanto])
        dove += quanto
    if dove != len(dati):
        raise Ferma(NON_SI_DISSOLVE.format(motivo="immagini illeggibili"))
    return fuori


def in_lunghezze(nals: list[bytes], lunghezza: int) -> bytes:
    return b"".join(len(n).to_bytes(lunghezza, "big") + n for n in nals)


def tipo_nal(nal: bytes, codec: str) -> int:
    return (nal[0] >> 1) & 0x3F if codec == "hevc" else nal[0] & 0x1F


def lunghezza_di(configurazione: bytes, codec: str) -> int:
    if codec == "hevc":
        return (configurazione[21] & 3) + 1
    return (configurazione[4] & 3) + 1


@dataclass
class Suono:
    indice: int
    base: Fraction
    zero: int
    ritmo: int
    canali: int
    disposizione: str
    codec: str
    configurazione: bytes
    pacchetti: list[tuple[int, int]]
    scarto: float = 0.0

    def secondi(self, pts: int) -> float:
        return float(pts * self.base) - self.scarto


@dataclass
class Fonte:
    percorso: Path
    indice: int
    base: Fraction
    zero: int
    codec: str
    pacchetti: list[tuple[int, int, bool]]
    chiavi: list[int]
    quadri: list[int]
    durata: float
    voce: bytes
    configurazione: bytes
    visione: bool
    suoni: dict[int, Suono] = field(default_factory=dict)
    davanti: dict[int, frozenset[int]] = field(default_factory=dict)

    def secondi(self, pts: int) -> float:
        return float((pts - self.zero) * self.base)

    def pts(self, secondi: float) -> int:
        return int(round(Fraction(secondi).limit_denominator(1_000_000) / self.base)) + self.zero


def _configurazione_della_voce(voce: bytes, codec: str) -> bytes:
    trovata = descrizioni.figlio_della_voce(voce, SCATOLE[codec])
    if trovata is None:
        raise Ferma(NON_SI_DISSOLVE.format(motivo="manca la descrizione delle immagini"))
    return trovata


def analizza(percorso: Path, tracce_suono: list[int] | None = None) -> Fonte:
    av = _av()
    formato = taglio.formato_di(percorso)
    if formato not in ("mov", "mp4"):
        raise Ferma(NON_SI_DISSOLVE.format(motivo="formato del file"))
    with taglio.apri(percorso) as dentro:
        immagini = taglio._immagini(dentro)
        codec = immagini.codec_context.name
        if codec not in CODIFICATORI:
            raise Ferma(NON_SI_DISSOLVE.format(motivo=f"immagini {codec}"))
        suoni: dict[int, Suono] = {}
        for traccia in dentro.streams.audio:
            if tracce_suono is not None and traccia.index not in tracce_suono:
                continue
            if traccia.codec_context.name != "aac":
                raise Ferma(NON_SI_DISSOLVE.format(
                    motivo=f"suono {traccia.codec_context.name}"))
            contesto = traccia.codec_context
            suoni[traccia.index] = Suono(
                traccia.index, traccia.time_base, taglio._inizio(traccia), contesto.sample_rate,
                contesto.channels, contesto.layout.name, "aac", bytes(contesto.extradata or b""),
                [], float(taglio._inizio(immagini) * immagini.time_base))
        pacchetti, base, zero = [], immagini.time_base, taglio._inizio(immagini)
        ultimo = 0.0
        for pacchetto in dentro.demux([immagini] + [dentro.streams[i] for i in suoni]):
            if pacchetto.size == 0:
                continue
            if pacchetto.stream.index == immagini.index:
                if pacchetto.pts is None or pacchetto.dts is None:
                    raise Ferma(NON_SI_DISSOLVE.format(motivo="tempi delle immagini"))
                pacchetti.append((pacchetto.pts, pacchetto.dts, bool(pacchetto.is_keyframe)))
                ultimo = max(ultimo, float((pacchetto.pts - zero + (pacchetto.duration or 0))
                                           * base))
            else:
                if pacchetto.pts is None:
                    continue
                suoni[pacchetto.stream.index].pacchetti.append(
                    (pacchetto.pts, pacchetto.duration or 0))
        durata = taglio._durata(dentro, immagini, ultimo)
        indice = immagini.index
    voce = descrizioni.voci_della_traccia(percorso, indice)
    if len(voce) != 1:
        raise Ferma(NON_SI_DISSOLVE.format(motivo="più descrizioni delle immagini"))
    configurazione = _configurazione_della_voce(voce[0], codec)
    visione = any(descrizioni.figlio_della_voce(voce[0], t) is not None for t in VISIONE)
    chiavi = sorted({p for p, _, k in pacchetti if k})
    quadri = sorted({p for p, _, _ in pacchetti})
    return Fonte(percorso, indice, base, zero, codec, pacchetti, chiavi, quadri,
                 round(durata, 6), voce[0], configurazione, visione, suoni,
                 _davanti_alle_chiavi(pacchetti))


def _davanti_alle_chiavi(pacchetti: list[tuple[int, int, bool]]) -> dict[int, frozenset[int]]:
    davanti: dict[int, set[int]] = {}
    chiave = None
    for pts, _, e_chiave in pacchetti:
        if e_chiave:
            chiave = pts
            davanti.setdefault(chiave, set())
        elif chiave is not None and pts < chiave:
            davanti[chiave].add(pts)
    return {k: frozenset(v) for k, v in davanti.items()}


def prima_della_fine(fonte: Fonte, fine: int) -> frozenset[int]:
    chiave = next((k for k in fonte.chiavi if k >= fine), None)
    if chiave is None:
        return frozenset()
    return frozenset(p for p in fonte.davanti.get(chiave, ()) if p < fine)


@dataclass
class Pezzo:
    fonte: int
    da: float
    a: float
    inizio: float = 0.0
    entra: float = 0.0
    esce: float = 0.0
    copia: tuple[int, int] | None = None
    spostamento_suono: dict[int, int] = field(default_factory=dict)
    suono_da: dict[int, float] = field(default_factory=dict)
    suono_a: dict[int, float] = field(default_factory=dict)

    @property
    def lungo(self) -> float:
        return self.a - self.da


@dataclass
class Quadro:
    uscita: float
    parti: list[tuple[int, int, int, float]]


@dataclass
class Corsa:
    quadri: list[Quadro]
    dopo: tuple[int, int] | None = None
    pacchetti: list = field(default_factory=list)
    impronte: list[str] = field(default_factory=list)
    psnr: float = 0.0


@dataclass
class CorsaSuono:
    traccia: int
    da: int
    a: int
    pezzo: int
    incrocio: tuple[int, int]
    prima: tuple[int, int]
    dopo: tuple[int, int]
    pacchetti: list = field(default_factory=list)
    attese: numpy.ndarray | None = None


@dataclass
class Piano:
    fonti: list[Fonte]
    pezzi: list[Pezzo]
    giunte: list[float]
    corse: list[Corsa]
    suoni: list[CorsaSuono]
    ritmi: dict[int, int]
    abbinate: list[dict[int, int]] = field(default_factory=list)


def _tetto(pezzo: Pezzo, entra: bool, esce: bool) -> float:
    lati = int(entra) + int(esce)
    return (pezzo.lungo - MARGINE) / lati if lati else math.inf


def _durate(pezzi: list[Pezzo], scelte: list[bool], durata: float) -> list[float]:
    fuori = []
    for numero, scelta in enumerate(scelte):
        if not scelta:
            fuori.append(0.0)
            continue
        prima, dopo = pezzi[numero], pezzi[numero + 1]
        tetto = min(durata,
                    _tetto(prima, numero > 0 and scelte[numero - 1], True),
                    _tetto(dopo, True, numero + 1 < len(scelte) and scelte[numero + 1]))
        fuori.append(round(tetto, 6))
    return fuori


def pianifica(fonti: list[Fonte], pezzi_per_fonte: list[list[tuple[float, float]]],
              scelte: list[bool], durata: float = DURATA,
              abbinate: list[dict[int, int]] | None = None) -> Piano:
    pezzi = [Pezzo(numero, float(da), float(a))
             for numero, pezzi_ in enumerate(pezzi_per_fonte) for da, a in pezzi_]
    if len(scelte) != len(pezzi) - 1:
        raise Ferma(NON_SI_DISSOLVE.format(motivo="unioni"))
    giunte = _durate(pezzi, scelte, durata)
    for numero, lunga in enumerate(giunte):
        passo = max(_passo(fonti[pezzi[numero].fonte]), _passo(fonti[pezzi[numero + 1].fonte]))
        if scelte[numero] and lunga < 2 * passo:
            raise Ferma(TROPPO_CORTO.format(
                secondi=f"{MARGINE + 2 * passo:.2f}".replace(".", ",")))
    inizio = 0.0
    for numero, pezzo in enumerate(pezzi):
        pezzo.entra = giunte[numero - 1] if numero else 0.0
        pezzo.esce = giunte[numero] if numero < len(giunte) else 0.0
        if not pezzo.esce:
            pezzo.a = _fine_con_la_chiave(fonti[pezzo.fonte], pezzo.a)
        pezzo.inizio = inizio
        inizio += pezzo.lungo - pezzo.esce
    abbinate = abbinate or [{i: i for i in f.suoni} for f in fonti]
    corse = _corse(fonti, pezzi)
    ritmi = {indice: suono.ritmo for indice, suono in fonti[0].suoni.items()}
    suoni = _corse_suono(fonti, pezzi, abbinate)
    return Piano(fonti, pezzi, giunte, corse, suoni, ritmi, abbinate)


def posti(piano: Piano) -> list[tuple[float, float, float]]:
    return [(pezzo.inizio, pezzo.da, pezzo.a) for pezzo in piano.pezzi]


def dove_cadono(percorso: Path, pezzi, scelte: list[bool]) -> list[tuple[float, float, float]]:
    return posti(pianifica([analizza(percorso)], [list(pezzi)], list(scelte)))


def _fine_con_la_chiave(fonte: Fonte, fine: float) -> float:
    chiave = next((k for k in fonte.chiavi if abs(fonte.secondi(k) - fine) <= taglio.SCARTO),
                  None)
    if chiave is None or not fonte.davanti.get(chiave):
        return fine
    dopo = next((q for q in fonte.quadri if q > chiave), None)
    return fine if dopo is None else fonte.secondi(dopo)


def _fine_pulita(fonte: Fonte, fine: int) -> int | None:
    if fine in fonte.chiavi or not fonte.quadri or fine > fonte.quadri[-1]:
        return fine
    chiave = max((k for k in fonte.chiavi if k < fine), default=None)
    if chiave is None:
        return None
    dopo = next((q for q in fonte.quadri if q > chiave), None)
    if fonte.davanti.get(chiave) and dopo == fine:
        return fine
    return chiave


def _passo(fonte: Fonte) -> float:
    if len(fonte.quadri) < 2:
        return float(fonte.base)
    salti = numpy.diff(numpy.array(fonte.quadri, dtype=numpy.int64))
    return float(numpy.median(salti) * fonte.base)


def _corse(fonti: list[Fonte], pezzi: list[Pezzo]) -> list[Corsa]:
    voci: list[tuple[str, object]] = []
    for numero, pezzo in enumerate(pezzi):
        fonte = fonti[pezzo.fonte]
        quadri = [p for p in fonte.quadri
                  if pezzo.da - taglio.SCARTO <= fonte.secondi(p) < pezzo.a - taglio.SCARTO]
        chiavi = [k for k in fonte.chiavi
                  if pezzo.da - taglio.SCARTO <= fonte.secondi(k) < pezzo.a - taglio.SCARTO]
        dentro = pezzo.da + pezzo.entra
        fuori = pezzo.a - pezzo.esce
        primo = next((k for k in chiavi if fonte.secondi(k) >= dentro - taglio.SCARTO), None)
        if pezzo.esce:
            ultimo = next((k for k in reversed(chiavi)
                           if fonte.secondi(k) <= fuori + taglio.SCARTO), None)
        else:
            ultimo = _fine_pulita(fonte, fonte.pts(pezzo.a))
        if primo is not None and ultimo is not None and primo < ultimo:
            pezzo.copia = (primo, ultimo)
        rifare = prima_della_fine(fonte, pezzo.copia[1]) if pezzo.copia else frozenset()
        for pts in quadri:
            secondi = fonte.secondi(pts)
            if secondi < dentro - taglio.SCARTO:
                continue
            if pezzo.copia and pezzo.copia[0] <= pts < pezzo.copia[1] and pts not in rifare:
                if not voci or voci[-1] != ("copia", numero):
                    voci.append(("copia", numero))
                continue
            uscita = pezzo.inizio + (secondi - pezzo.da)
            if secondi >= fuori - taglio.SCARTO and pezzo.esce:
                dopo = pezzi[numero + 1]
                altra = fonti[dopo.fonte]
                finestra = [p for p in quadri if fonte.secondi(p) >= fuori - taglio.SCARTO]
                posto = finestra.index(pts)
                peso = (posto + 1) / (len(finestra) + 1)
                quando = altra.pts(dopo.da + (secondi - fuori))
                vicino = max((q for q in altra.quadri if q <= quando), default=altra.quadri[0])
                voci.append(("quadro", Quadro(uscita, [(pezzo.fonte, numero, pts, 1 - peso),
                                                       (dopo.fonte, numero + 1, vicino, peso)])))
            else:
                voci.append(("quadro", Quadro(uscita, [(pezzo.fonte, numero, pts, 1.0)])))
    corse: list[Corsa] = []
    aperta: list[Quadro] = []
    for genere, cosa in voci:
        if genere == "quadro":
            aperta.append(cosa)
            continue
        if aperta:
            pezzo = pezzi[cosa]
            corse.append(Corsa(aperta, (pezzo.fonte, pezzo.copia[0])))
            aperta = []
    if aperta:
        corse.append(Corsa(aperta, None))
    return corse


def _confini(suono: Suono) -> list[float]:
    return [suono.secondi(p) for p, _ in suono.pacchetti]


def _fine_del_suono(suono: Suono, pezzo: Pezzo, mia: int, ritmo: int) -> int | None:
    dentro = [c for c in _confini(suono)
              if pezzo.suono_da[mia] - taglio.SCARTO <= c < pezzo.suono_a[mia] - taglio.SCARTO]
    if not dentro:
        return None
    return int(round(dentro[-1] * ritmo)) + pezzo.spostamento_suono[mia] + 1024


def _attacco(confini: list[float], pezzo: Pezzo, fine: int | None, base: int,
             ritmo: int) -> tuple[float, int] | None:
    if fine is None:
        return None
    mezzo = 512 / ritmo
    for c in confini:
        if c + mezzo < pezzo.da - taglio.SCARTO or c >= pezzo.a - taglio.SCARTO:
            continue
        posto = int(round(c * ritmo)) + base
        if posto < fine - 512:
            continue
        scarto = fine - posto
        return (c, scarto) if abs(scarto) <= 512 else None
    return None


def _corse_suono(fonti: list[Fonte], pezzi: list[Pezzo],
                 abbinate: list[dict[int, int]]) -> list[CorsaSuono]:
    corse: list[CorsaSuono] = []
    for mia in fonti[0].suoni:
        ritmo = fonti[0].suoni[mia].ritmo
        spostamento = 0
        for numero, pezzo in enumerate(pezzi):
            fonte = fonti[pezzo.fonte]
            sua = abbinate[pezzo.fonte].get(mia)
            if sua is None or sua not in fonte.suoni:
                raise Ferma(NON_SI_DISSOLVE.format(motivo="tracce del suono"))
            suono = fonte.suoni[sua]
            if suono.ritmo != ritmo:
                raise Ferma(NON_SI_DISSOLVE.format(motivo="ritmo del suono"))
            confini = _confini(suono)
            base = int(round((pezzo.inizio - pezzo.da) * ritmo))
            if not pezzo.entra:
                spostamento = 0
                fine = None
                if numero:
                    prima = pezzi[numero - 1]
                    fine = _fine_del_suono(fonti[prima.fonte].suoni[abbinate[prima.fonte][mia]],
                                           prima, mia, ritmo)
                if fine is not None:
                    attacco = _attacco(confini, pezzo, fine, base, ritmo)
                    if attacco is not None:
                        pezzo.suono_da[mia], spostamento = attacco
            pezzo.spostamento_suono[mia] = base + spostamento
            pezzo.suono_da.setdefault(mia, pezzo.da)
            pezzo.suono_a[mia] = pezzo.a
            if not pezzo.esce:
                continue
            guardia = GUARDIA * 1024 / ritmo
            limite = pezzo.a - pezzo.esce - guardia
            inizi = [c for c in confini
                     if pezzo.suono_da[mia] - taglio.SCARTO <= c <= limite + taglio.SCARTO]
            if len(inizi) < 2:
                raise Ferma(TROPPO_CORTO.format(secondi=f"{2 * MARGINE:.2f}".replace(".", ",")))
            x = inizi[-1]
            pezzo.suono_a[mia] = x
            dopo = pezzi[numero + 1]
            altra = fonti[dopo.fonte]
            sua_dopo = abbinate[dopo.fonte].get(mia)
            suono_dopo = altra.suoni[sua_dopo]
            confini_dopo = _confini(suono_dopo)
            soglia = dopo.da + pezzo.esce + guardia
            y = next((c for c in confini_dopo if c >= soglia - taglio.SCARTO), None)
            if y is None or y >= dopo.a - taglio.SCARTO:
                raise Ferma(TROPPO_CORTO.format(secondi=f"{2 * MARGINE:.2f}".replace(".", ",")))
            r0 = int(round(x * ritmo)) + pezzo.spostamento_suono[mia]
            ideale_dopo = int(round((dopo.inizio - dopo.da) * ritmo))
            r1_ideale = int(round(y * ritmo)) + ideale_dopo
            quanti = max(1, int(round((r1_ideale - r0) / 1024)))
            r1 = r0 + quanti * 1024
            spostamento = r1 - r1_ideale
            dopo.suono_da[mia] = y
            c0 = int(round(dopo.inizio * ritmo))
            c1 = c0 + int(round(pezzo.esce * ritmo))
            corse.append(CorsaSuono(
                mia, r0, r1, numero, (c0, c1),
                (pezzo.fonte, pezzo.spostamento_suono[mia]),
                (dopo.fonte, ideale_dopo + spostamento)))
    return corse


def _piani(quadro) -> list[numpy.ndarray]:
    profondo = quadro.format.name.endswith(("10le", "12le", "16le"))
    tipo = numpy.uint16 if profondo else numpy.uint8
    fuori = []
    for piano in quadro.planes:
        righe = numpy.frombuffer(piano, dtype=tipo).reshape(
            piano.height, piano.line_size // tipo().itemsize)
        fuori.append(righe[:, :piano.width].copy())
    return fuori


def _da_piani(piani: list[numpy.ndarray], modello):
    av = _av()
    quadro = av.VideoFrame(modello.width, modello.height, modello.format.name)
    for piano, valori in zip(quadro.planes, piani, strict=True):
        larga = piano.line_size // valori.dtype.itemsize
        pieno = numpy.zeros((piano.height, larga), dtype=valori.dtype)
        pieno[:, :valori.shape[1]] = valori
        piano.update(pieno.tobytes())
    quadro.colorspace = modello.colorspace
    quadro.color_range = modello.color_range
    return quadro


def _impronta(quadro) -> str:
    calcolo = hashlib.sha256()
    for piani in _piani(quadro):
        calcolo.update(piani.tobytes())
    return calcolo.hexdigest()


class Lettore:
    def __init__(self, fonte: Fonte, da_pts: int):
        av = _av()
        self.fonte = fonte
        self._pila = contextlib.ExitStack()
        self.contenitore = self._pila.enter_context(taglio.apri(fonte.percorso))
        self.traccia = self.contenitore.streams[fonte.indice]
        self.traccia.thread_type = "AUTO"
        chiave = max((k for k in fonte.chiavi if k <= da_pts), default=fonte.chiavi[0])
        self.chiave = chiave
        self.rpu: dict[int, bytes] = {}
        self.lunghezza = lunghezza_di(fonte.configurazione, fonte.codec)
        self._quadri = self._scorri()
        self._ora = None
        self._prossimo = next(self._quadri, None)

    def _al_gruppo(self):
        for tentativo in range(2):
            if tentativo == 0:
                self.contenitore.seek(self.chiave, stream=self.traccia, backward=True,
                                      any_frame=False)
            else:
                self.contenitore.seek(self.traccia.start_time or 0, stream=self.traccia,
                                      backward=True, any_frame=False)
            pacchetti = self.contenitore.demux(self.traccia)
            for pacchetto in pacchetti:
                if not pacchetto.size or pacchetto.pts is None:
                    continue
                if pacchetto.is_keyframe and pacchetto.pts <= self.chiave:
                    return pacchetto, pacchetti
                if pacchetto.is_keyframe and pacchetto.pts > self.chiave:
                    break
        raise Ferma(NON_SI_DISSOLVE.format(motivo="non trovo l'inizio del gruppo"))

    def _scorri(self):
        primo, pacchetti = self._al_gruppo()
        for pacchetto in _con_primo(primo, pacchetti):
            if self.fonte.visione and pacchetto.size and pacchetto.pts is not None:
                for nal in nal_lunghezze(bytes(pacchetto), self.lunghezza):
                    if tipo_nal(nal, "hevc") == RPU:
                        self.rpu[pacchetto.pts] = nal
            for quadro in pacchetto.decode():
                if quadro.pts is not None and quadro.pts >= self.chiave:
                    yield quadro

    def al(self, pts: int):
        while self._prossimo is not None and self._prossimo.pts <= pts:
            self._ora = self._prossimo
            self._prossimo = next(self._quadri, None)
        if self._ora is None:
            raise Ferma(NON_SI_DISSOLVE.format(motivo="immagine mancante"))
        return self._ora

    def chiudi(self) -> None:
        self._pila.close()


def _con_primo(primo, resto):
    yield primo
    yield from resto


def _disegna(piano: Piano, corsa: Corsa):
    lettori: dict[int, Lettore] = {}
    try:
        for quadro in corsa.quadri:
            pronti = []
            for fonte_n, pezzo_n, pts, peso in quadro.parti:
                lettore = lettori.get(pezzo_n)
                if lettore is None:
                    lettore = lettori[pezzo_n] = Lettore(piano.fonti[fonte_n], pts)
                pronti.append((lettore.al(pts), peso, lettore, pts))
            modello = pronti[0][0]
            if len(pronti) == 1:
                piani = _piani(modello)
            else:
                somme = None
                for immagine, peso, _, _ in pronti:
                    if (immagine.width, immagine.height, immagine.format.name) != \
                            (modello.width, modello.height, modello.format.name):
                        raise Ferma(NON_SI_DISSOLVE.format(motivo="misure diverse"))
                    valori = [p.astype(numpy.float64) * peso for p in _piani(immagine)]
                    somme = valori if somme is None else [a + b for a, b in
                                                          zip(somme, valori, strict=True)]
                tipo = numpy.uint16 if modello.format.name.endswith("le") else numpy.uint8
                massimo = numpy.iinfo(tipo).max
                piani = [numpy.clip(numpy.rint(s), 0, massimo).astype(tipo) for s in somme]
            principale = max(pronti, key=lambda x: x[1])
            rpu = principale[2].rpu.get(principale[0].pts)
            yield quadro, _da_piani(piani, modello), rpu
    finally:
        for lettore in lettori.values():
            lettore.chiudi()


def _livello(configurazione: bytes, codec: str) -> tuple[dict, str]:
    if codec == "hevc":
        alto = bool(configurazione[1] & 0x20)
        livello = configurazione[12]
        limiti = LIVELLI_HEVC.get(livello)
        if limiti is None:
            raise Ferma(NON_SI_DISSOLVE.format(motivo=f"livello {livello}"))
        tetto = limiti[1] if alto else limiti[0]
        return {"level-idc": f"{livello / 30:.1f}", "high-tier": "1" if alto else "0",
                "vbv-maxrate": str(tetto), "vbv-bufsize": str(tetto)}, ""
    profilo, livello = configurazione[1], configurazione[3]
    tetto = LIVELLI_AVC.get(livello)
    if tetto is None:
        raise Ferma(NON_SI_DISSOLVE.format(motivo=f"livello {livello}"))
    if profilo >= 100:
        tetto = int(tetto * ALTO_AVC)
    return {"level": f"{livello / 10:.1f}", "vbv-maxrate": str(tetto),
            "vbv-bufsize": str(tetto)}, {66: "baseline", 77: "main"}.get(profilo, "high")


def _gruppo(fonte: Fonte) -> int:
    if len(fonte.chiavi) < 2:
        return 250
    salti = numpy.diff(numpy.array([bisect.bisect_left(fonte.quadri, k) for k in fonte.chiavi]))
    return max(1, int(numpy.median(salti)))


def _codificatore(fonte: Fonte, modello, base: Fraction, ritmo):
    av = _av()
    contesto = av.CodecContext.create(CODIFICATORI[fonte.codec], "w")
    contesto.width, contesto.height = modello.width, modello.height
    contesto.pix_fmt = modello.format.name
    contesto.time_base = base
    if ritmo:
        contesto.framerate = ritmo
    with taglio.apri(fonte.percorso) as sorgente:
        letto = sorgente.streams[fonte.indice].codec_context
        contesto.color_primaries = letto.color_primaries
        contesto.color_trc = letto.color_trc
        contesto.colorspace = letto.colorspace
        contesto.color_range = letto.color_range
        rapporto = letto.sample_aspect_ratio
    if rapporto:
        contesto.sample_aspect_ratio = rapporto
    contesto.flags |= av.codec.context.Flags.global_header
    livello, profilo = _livello(fonte.configurazione, fonte.codec)
    gruppo = str(_gruppo(fonte))
    if fonte.codec == "hevc":
        parametri = {"crf": QUALITA, "bframes": "0", "keyint": gruppo, "min-keyint": gruppo,
                     "open-gop": "0", "scenecut": "0", "info": "0", "repeat-headers": "0",
                     "aud": "0", "hrd": "0", "log-level": "error", **livello}
        contesto.options = {"preset": LENTEZZA,
                            "x265-params": ":".join(f"{k}={v}" for k, v in parametri.items())}
    else:
        parametri = {"crf": QUALITA, "bframes": "0", "keyint": gruppo, "min-keyint": gruppo,
                     "scenecut": "0", "aud": "0", **livello}
        contesto.options = {"preset": LENTEZZA, "profile": profilo,
                            "x264-params": ":".join(f"{k}={v}" for k, v in parametri.items())}
    return contesto


def nal_della_configurazione(configurazione: bytes, codec: str) -> list[bytes]:
    fuori = []
    if codec == "hevc":
        quante, dove = configurazione[22], 23
        for _ in range(quante):
            numero = int.from_bytes(configurazione[dove + 1:dove + 3], "big")
            dove += 3
            for _ in range(numero):
                lunga = int.from_bytes(configurazione[dove:dove + 2], "big")
                fuori.append(configurazione[dove + 2:dove + 2 + lunga])
                dove += 2 + lunga
        return fuori
    dove = 6
    for gruppo in range(2):
        quante = configurazione[dove - 1] & (0x1F if gruppo == 0 else 0xFF)
        for _ in range(quante):
            lunga = int.from_bytes(configurazione[dove:dove + 2], "big")
            fuori.append(configurazione[dove + 2:dove + 2 + lunga])
            dove += 2 + lunga
        dove += 1
    return fuori


def _scatola_nuova(fonte: Fonte, contesto, primo) -> bytes:
    av = _av()
    extradata = bytes(contesto.extradata or b"")
    prova = io.BytesIO()
    with taglio.apri(fonte.percorso) as dentro, av.open(prova, "w", format="mp4") as fuori:
        traccia = fuori.add_stream_from_template(dentro.streams[fonte.indice])
        traccia.codec_context.extradata = extradata
        if fonte.codec == "hevc":
            traccia.codec_tag = "hvc1"
        pacchetto = av.Packet(bytes(primo))
        pacchetto.pts = pacchetto.dts = 0
        pacchetto.time_base = Fraction(1, 25)
        pacchetto.stream = traccia
        fuori.mux(pacchetto)
    voce = descrizioni.voci_della_traccia(InMemoria(prova.getvalue()), 0)[0]
    configurazione = _configurazione_della_voce(voce, fonte.codec)
    attese = [n for n in nal_annexb(extradata)
              if tipo_nal(n, fonte.codec) in PARAMETRI[fonte.codec][:-1]]
    if nal_della_configurazione(configurazione, fonte.codec) != attese:
        raise Ferma(VERIFICA_FALLITA.format(motivo="descrizione del pezzo rifatto"))
    return configurazione


def _codifica(piano: Piano, corsa: Corsa) -> tuple[bytes, object]:
    fonte = piano.fonti[0]
    base = fonte.base
    with taglio.apri(fonte.percorso) as dentro:
        ritmo = dentro.streams[fonte.indice].average_rate
    contesto = None
    usciti = []
    rpu: dict[int, bytes | None] = {}
    for quadro, immagine, nalrpu in _disegna(piano, corsa):
        if contesto is None:
            contesto = _codificatore(fonte, immagine, base, ritmo)
            contesto.open()
        pts = int(round(Fraction(quadro.uscita).limit_denominator(1_000_000) / base))
        immagine.pts = pts
        immagine.time_base = base
        rpu[pts] = nalrpu
        usciti += list(contesto.encode(immagine))
    usciti += list(contesto.encode(None))
    if len(usciti) != len(corsa.quadri) or not usciti[0].is_keyframe:
        raise Ferma(VERIFICA_FALLITA.format(motivo="immagini rifatte"))
    configurazione = _scatola_nuova(fonte, contesto, usciti[0])
    lunghezza = lunghezza_di(configurazione, fonte.codec)
    togliere = PARAMETRI[fonte.codec]
    pronti = []
    for pacchetto in usciti:
        nals = [n for n in nal_annexb(bytes(pacchetto)) if tipo_nal(n, fonte.codec) not in togliere]
        aggiunta = rpu.get(pacchetto.pts)
        if fonte.visione:
            if aggiunta is None:
                raise Ferma(NON_SI_DISSOLVE.format(motivo="Dolby Vision senza dati"))
            nals.append(aggiunta)
        pronti.append((pacchetto.pts, bool(pacchetto.is_keyframe), in_lunghezze(nals, lunghezza),
                       bytes(pacchetto)))
    corsa.pacchetti = pronti
    return configurazione, contesto


def _psnr(attesi: list[numpy.ndarray], avuti: list[numpy.ndarray], massimo: int) -> float:
    errore, quanti = 0.0, 0
    for a, b in zip(attesi, avuti, strict=True):
        differenza = a.astype(numpy.float64) - b.astype(numpy.float64)
        errore += float((differenza * differenza).sum())
        quanti += differenza.size
    if errore == 0:
        return math.inf
    return 10 * math.log10(massimo * massimo / (errore / quanti))


def _controlla_corsa(piano: Piano, corsa: Corsa, contesto) -> None:
    av = _av()
    lettore = av.CodecContext.create(piano.fonti[0].codec, "r")
    lettore.extradata = bytes(contesto.extradata)
    decodificati = []
    for pts, _, _, grezzo in corsa.pacchetti:
        pacchetto = av.Packet(grezzo)
        pacchetto.pts = pacchetto.dts = pts
        decodificati += list(lettore.decode(pacchetto))
    decodificati += list(lettore.decode(None))
    if len(decodificati) != len(corsa.quadri):
        raise Ferma(VERIFICA_FALLITA.format(motivo="immagini mancanti"))
    peggiore = math.inf
    impronte = []
    for (quadro, atteso, _), avuto in zip(_disegna(piano, corsa), decodificati, strict=True):
        massimo = 1023 if atteso.format.name.endswith("10le") else (
            4095 if atteso.format.name.endswith("12le") else 255)
        peggiore = min(peggiore, _psnr(_piani(atteso), _piani(avuto), massimo))
        impronte.append(_impronta(avuto))
    if peggiore < SOGLIA_IMMAGINI:
        raise Ferma(VERIFICA_FALLITA.format(motivo=f"immagini a {peggiore:.0f} dB"))
    corsa.impronte = impronte
    corsa.psnr = peggiore


def suono_decodificato(percorso: Path, indice: int, scarto: float, canali: int, da: int,
                       a: int, ritmo: int) -> numpy.ndarray:
    av = _av()
    lungo = a - da
    fuori = numpy.zeros((canali, lungo), dtype=numpy.float32)
    with taglio.apri(percorso) as dentro:
        traccia = dentro.streams[indice]
        for quadro in dentro.decode(traccia):
            if quadro.pts is None:
                continue
            posto = int(round((float(quadro.pts * traccia.time_base) - scarto) * ritmo))
            if posto >= a:
                break
            valori = quadro.to_ndarray()
            if quadro.format.is_packed:
                valori = valori.reshape(-1, canali).T
            valori = valori.astype(numpy.float32)
            if quadro.format.name.startswith("s16"):
                valori = valori / 32768.0
            elif quadro.format.name.startswith("s32"):
                valori = valori / 2147483648.0
            fine = posto + valori.shape[1]
            sotto, sopra = max(posto, da), min(fine, a)
            if sopra > sotto:
                fuori[:, sotto - da:sopra - da] = valori[:, sotto - posto:sopra - posto]
    return fuori


def _suono_decodificato(fonte: Fonte, indice: int, da: int, a: int, ritmo: int) -> numpy.ndarray:
    suono = fonte.suoni[indice]
    return suono_decodificato(fonte.percorso, indice, suono.scarto, suono.canali, da, a, ritmo)


def _segnale_suono(piano: Piano, corsa: CorsaSuono, da: int, a: int) -> numpy.ndarray:
    pezzo = piano.pezzi[corsa.pezzo]
    dopo = piano.pezzi[corsa.pezzo + 1]
    fonte_a, spost_a = corsa.prima
    fonte_b, spost_b = corsa.dopo
    sua_a = _sua(piano, fonte_a, corsa.traccia)
    sua_b = _sua(piano, fonte_b, corsa.traccia)
    prima = _suono_decodificato(piano.fonti[fonte_a], sua_a, da - spost_a, a - spost_a,
                                piano.ritmi[corsa.traccia])
    seconda = _suono_decodificato(piano.fonti[fonte_b], sua_b, da - spost_b, a - spost_b,
                                  piano.ritmi[corsa.traccia])
    if prima.shape[0] != seconda.shape[0]:
        raise Ferma(NON_SI_DISSOLVE.format(motivo="canali del suono"))
    posti = numpy.arange(da, a)
    c0, c1 = corsa.incrocio
    x = numpy.clip((posti - c0) / max(1, c1 - c0), 0.0, 1.0)
    guadagno_a = numpy.where(posti < c0, 1.0, numpy.where(posti >= c1, 0.0,
                                                          numpy.cos(x * math.pi / 2)))
    guadagno_b = numpy.where(posti < c0, 0.0, numpy.where(posti >= c1, 1.0,
                                                          numpy.sin(x * math.pi / 2)))
    fine_a = int(round(pezzo.a * piano.ritmi[corsa.traccia])) + spost_a
    inizio_b = int(round(dopo.da * piano.ritmi[corsa.traccia])) + spost_b
    guadagno_a = numpy.where(posti >= fine_a, 0.0, guadagno_a)
    guadagno_b = numpy.where(posti < inizio_b, 0.0, guadagno_b)
    return (prima * guadagno_a + seconda * guadagno_b).astype(numpy.float32)


def _sua(piano: Piano, fonte_n: int, mia: int) -> int:
    return piano.abbinate[fonte_n][mia]


def _codifica_suono(piano: Piano, corsa: CorsaSuono) -> None:
    av = _av()
    ritmo = piano.ritmi[corsa.traccia]
    fonte = piano.fonti[0]
    suono = fonte.suoni[corsa.traccia]
    da = corsa.da - PRIMA * 1024
    a = corsa.a + PRIMA * 1024
    segnale = _segnale_suono(piano, corsa, da, a)
    contesto = av.CodecContext.create("aac", "w")
    contesto.sample_rate = ritmo
    contesto.layout = suono.disposizione
    contesto.format = "fltp"
    contesto.bit_rate = SUONO_PER_CANALE * suono.canali
    contesto.time_base = Fraction(1, ritmo)
    contesto.options = {"aac_pns": "0", "aac_is": "0"}
    contesto.open()
    if not _stessa_configurazione(bytes(contesto.extradata or b""), suono.configurazione):
        raise Ferma(NON_SI_DISSOLVE.format(motivo="suono fatto in un altro modo"))
    usciti = []
    for inizio in range(0, segnale.shape[1], 1024):
        pezzo = numpy.ascontiguousarray(segnale[:, inizio:inizio + 1024])
        quadro = av.AudioFrame.from_ndarray(pezzo, format="fltp", layout=suono.disposizione)
        quadro.sample_rate = ritmo
        quadro.pts = da + inizio
        quadro.time_base = Fraction(1, ritmo)
        usciti += list(contesto.encode(quadro))
    usciti += list(contesto.encode(None))
    tenuti = [(p.pts, bytes(p)) for p in usciti if p.pts is not None and corsa.da <= p.pts < corsa.a]
    attesi = list(range(corsa.da, corsa.a, 1024))
    if [p for p, _ in tenuti] != attesi:
        raise Ferma(VERIFICA_FALLITA.format(motivo="suono fuori passo"))
    corsa.pacchetti = tenuti
    corsa.attese = _segnale_suono(piano, corsa, corsa.da, corsa.a)


def _nucleo(dati: bytes) -> tuple[int, int, int] | None:
    if len(dati) < 2:
        return None
    bit = int.from_bytes(dati[:2], "big")
    oggetto, frequenza, canali = bit >> 11, (bit >> 7) & 0xF, (bit >> 3) & 0xF
    if oggetto in (0, 31) or frequenza == 0xF:
        return None
    return oggetto, frequenza, canali


def _stessa_configurazione(nostra: bytes, loro: bytes) -> bool:
    a = _nucleo(nostra)
    return a is not None and a == _nucleo(loro)


@dataclass
class Esito:
    lasciate: list[str]
    giunte: list[dict]
    posti: list[tuple[float, float, float]] = field(default_factory=list)


def scrivi(fonti_pezzi: list[tuple[Path, list[tuple[float, float]]]],
           tracce: list[dict[int, int]] | None, uscita: Path, scelte: list[bool],
           durata: float = DURATA) -> Esito:
    av = _av()
    fonti = [analizza(p) for p, _ in fonti_pezzi]
    for altra in fonti[1:]:
        if altra.codec != fonti[0].codec or altra.visione != fonti[0].visione:
            raise Ferma(NON_SI_DISSOLVE.format(motivo="video fatti in modo diverso"))
    abbinate_tutte = tracce or [{i: i for i in range(100)} for _ in fonti]
    abbinate = [{mia: sua for mia, sua in a.items() if mia in fonti[0].suoni}
                for a in abbinate_tutte]
    piano = pianifica(fonti, [list(pezzi) for _, pezzi in fonti_pezzi], scelte, durata,
                      abbinate)
    configurazione = None
    for corsa in piano.corse:
        nuova, contesto = _codifica(piano, corsa)
        if configurazione is not None and nuova != configurazione:
            raise Ferma(VERIFICA_FALLITA.format(motivo="descrizioni diverse"))
        configurazione = nuova
        _controlla_corsa(piano, corsa, contesto)
    for corsa in piano.suoni:
        _codifica_suono(piano, corsa)
    formato = taglio.formato_di(fonti_pezzi[0][0])
    try:
        lasciate, campioni, numero_traccia, indici = _metti_insieme(
            piano, fonti_pezzi, abbinate_tutte, formato, uscita, True)
    except Ferma:
        raise
    except taglio.TaglioFermato:
        raise
    except Exception:                                   # noqa: BLE001
        lasciate, campioni, numero_traccia, indici = _metti_insieme(
            piano, fonti_pezzi, abbinate_tutte, formato, uscita, False)
    parziale = uscita.with_name(uscita.name + taglio.PARZIALE)
    try:
        if campioni:
            voce = descrizioni.voci_della_traccia(parziale, numero_traccia)[0]
            nuova = descrizioni.voce_con(voce, SCATOLE[fonti[0].codec], configurazione)
            descrizioni.aggiungi_voce(parziale, numero_traccia, nuova, set(campioni))
        _verifica(piano, parziale, campioni, indici)
        os.replace(parziale, uscita)
    except BaseException:
        if parziale.exists():
            parziale.unlink()
        raise
    giunte = []
    for numero, lunga in enumerate(piano.giunte):
        if not lunga:
            giunte.append({"dissolvenza": False})
            continue
        corsa = next(c for c in piano.corse if any(
            q.parti[0][1] == numero and len(q.parti) == 2 for q in c.quadri))
        rifatti = len(corsa.quadri) * _passo(fonti[0])
        giunte.append({"dissolvenza": True, "secondi": round(lunga, 3),
                       "ricompressi": round(rifatti, 2), "psnr": round(corsa.psnr, 1)})
    return Esito(lasciate, giunte, posti(piano))


def _metti_insieme(piano: Piano, fonti_pezzi, abbinate_tutte, formato: str, uscita: Path,
                   tutte: bool):
    av = _av()
    parziale = uscita.with_name(uscita.name + taglio.PARZIALE)
    lasciate: list[str] = []
    opzioni = taglio.opzioni_del_contenitore(formato, [p for p, _ in fonti_pezzi])
    campioni: list[int] = []
    try:
        with av.open(str(parziale), "w", format=formato, options=opzioni) as fuori:
            uscite: dict[int, object] = {}
            with taglio.apri(fonti_pezzi[0][0]) as primo:
                taglio._prepara(primo, fuori, uscite, lasciate,
                                [abbinate_tutte[0]] if abbinate_tutte else None, tutte)
            immagini_n = piano.fonti[0].indice
            if immagini_n not in uscite:
                raise taglio.TaglioFermato(taglio.NON_SI_TAGLIA)
            immagini_uscita = uscite[immagini_n]
            numero_traccia = list(uscite).index(immagini_n)
            base_v = piano.fonti[0].base
            durata_v = max(1, int(round(Fraction(_passo(piano.fonti[0])).limit_denominator(
                1_000_000) / base_v)))
            stato = _Stato(immagini_uscita.index)
            corse = list(piano.corse)
            corse_suono = {mia: [c for c in piano.suoni if c.traccia == mia]
                           for mia in piano.fonti[0].suoni}
            pezzo_n = 0
            for fonte_n, (percorso, pezzi_) in enumerate(fonti_pezzi):
                miei = list(range(pezzo_n, pezzo_n + len(pezzi_)))
                pezzo_n += len(pezzi_)
                fonte = piano.fonti[fonte_n]
                mappa = {sua: mia for mia, sua in abbinate_tutte[fonte_n].items()
                         if mia in uscite}
                with taglio.apri(percorso) as dentro:
                    tracce = [t for t in dentro.streams if t.index in mappa]
                    gop_pezzo = None
                    chiave_pts = None
                    for pacchetto in dentro.demux(tracce):
                        if pacchetto.dts is None and pacchetto.pts is None:
                            continue
                        traccia = pacchetto.stream
                        mia = mappa[traccia.index]
                        nuova = uscite[mia]
                        tempo = pacchetto.pts if pacchetto.pts is not None else pacchetto.dts
                        secondi = float(tempo * traccia.time_base) - float(fonte.zero * fonte.base)
                        if traccia.index == fonte.indice:
                            if pacchetto.is_keyframe:
                                gop_pezzo = next((n for n in miei if piano.pezzi[n].copia and
                                                  piano.pezzi[n].copia[0] <= tempo
                                                  < piano.pezzi[n].copia[1]), None)
                                chiave_pts = tempo
                            elif chiave_pts is None:
                                continue
                            elif tempo < chiave_pts and not _davanti_copiato(
                                    piano, fonte, gop_pezzo, tempo):
                                continue
                            if gop_pezzo is None:
                                continue
                            if not pacchetto.is_keyframe and \
                                    tempo >= piano.pezzi[gop_pezzo].copia[1]:
                                continue
                            pezzo = piano.pezzi[gop_pezzo]
                            spostamento = pezzo.inizio - pezzo.da
                            uscita_pts = _a_base(pacchetto.pts, traccia, spostamento, base_v)
                            while corse and corse[0].quadri[0].uscita <= \
                                    float(uscita_pts * base_v) + taglio.SCARTO:
                                _scrivi_corsa(corse.pop(0), fuori, immagini_uscita, base_v,
                                              stato, campioni, _ritardo(fonte, tempo, traccia,
                                                                         base_v), durata_v)
                            _metti(pacchetto, traccia, spostamento, base_v, nuova, fuori, stato)
                            continue
                        if mia in piano.fonti[0].suoni:
                            pezzo = next((piano.pezzi[n] for n in miei
                                          if _suono_dentro(piano.pezzi[n], mia, secondi)),
                                         None)
                            if pezzo is None:
                                continue
                            ritmo = piano.ritmi[mia]
                            posto = int(round(secondi * ritmo)) + pezzo.spostamento_suono[mia]
                            while corse_suono[mia] and corse_suono[mia][0].da <= posto:
                                _scrivi_corsa_suono(corse_suono[mia].pop(0), fuori, nuova,
                                                    ritmo, stato)
                            _metti_suono(pacchetto, posto, ritmo, nuova, fuori, stato)
                            continue
                        pezzo = next((piano.pezzi[n] for n in miei if _altro_dentro(
                            piano.pezzi[n], secondi)), None)
                        if pezzo is None:
                            continue
                        _metti(pacchetto, traccia, pezzo.inizio - pezzo.da, traccia.time_base,
                               nuova, fuori, stato)
            for corsa in corse:
                _scrivi_corsa(corsa, fuori, immagini_uscita, base_v, stato, campioni, 0,
                              durata_v)
            for mia, rimaste in corse_suono.items():
                for corsa in rimaste:
                    _scrivi_corsa_suono(corsa, fuori, uscite[mia], piano.ritmi[mia], stato)
    except BaseException:
        if parziale.exists():
            parziale.unlink()
        raise
    taglio.rimetti_le_descrizioni(parziale, fonti_pezzi[0][0], formato, uscite)
    indici = {mia: uscite[mia].index for mia in piano.fonti[0].suoni if mia in uscite}
    return lasciate, campioni, numero_traccia, indici


def _davanti_copiato(piano: Piano, fonte: Fonte, numero: int | None, pts: int) -> bool:
    if numero is None:
        return False
    copia = piano.pezzi[numero].copia
    return copia[0] <= pts < copia[1] and pts not in prima_della_fine(fonte, copia[1])


def _suono_dentro(pezzo: Pezzo, mia: int, secondi: float) -> bool:
    if secondi >= pezzo.suono_a[mia] - taglio.SCARTO:
        return False
    if secondi >= pezzo.suono_da[mia] - taglio.SCARTO:
        return True
    return secondi < 0 and pezzo.inizio <= taglio.SCARTO and pezzo.da <= taglio.SCARTO


def _altro_dentro(pezzo: Pezzo, secondi: float) -> bool:
    da = pezzo.da + pezzo.entra / 2
    a = pezzo.a - pezzo.esce / 2
    return da - taglio.SCARTO <= secondi < a - taglio.SCARTO


def _a_base(valore: int | None, traccia, spostamento: float, base: Fraction) -> int | None:
    if valore is None:
        return None
    secondi = Fraction(valore - taglio._inizio(traccia)) * traccia.time_base \
        + Fraction(spostamento).limit_denominator(1_000_000)
    return int(round(secondi / base))


def _ritardo(fonte: Fonte, tempo: int, traccia, base: Fraction) -> int:
    for pts, dts, _ in fonte.pacchetti:
        if pts == tempo:
            return int(round(Fraction(pts - dts) * traccia.time_base / base))
    return 0


class _Stato:
    def __init__(self, immagini: int):
        self.immagini = immagini
        self.ultimi: dict[int, int] = {}
        self.contati: dict[int, int] = {}


def _conta(stato: _Stato, indice: int) -> int:
    numero = stato.contati.get(indice, 0)
    stato.contati[indice] = numero + 1
    return numero


def _metti(pacchetto, traccia, spostamento: float, base: Fraction, nuova, fuori,
           stato: _Stato) -> None:
    pts = _a_base(pacchetto.pts, traccia, spostamento, base)
    dts = _a_base(pacchetto.dts, traccia, spostamento, base)
    if dts is not None:
        prima = stato.ultimi.get(nuova.index)
        if prima is not None and dts <= prima:
            dts = prima + 1
            if pts is not None and pts < dts:
                pts = dts
        stato.ultimi[nuova.index] = dts
    pacchetto.time_base = base
    pacchetto.pts, pacchetto.dts = pts, dts
    pacchetto.stream = nuova
    _conta(stato, nuova.index)
    fuori.mux(pacchetto)


def _metti_suono(pacchetto, posto: int, ritmo: int, nuova, fuori, stato: _Stato) -> None:
    prima = stato.ultimi.get(nuova.index)
    if prima is not None and posto <= prima:
        posto = prima + 1
    stato.ultimi[nuova.index] = posto
    pacchetto.time_base = Fraction(1, ritmo)
    pacchetto.pts = pacchetto.dts = posto
    pacchetto.stream = nuova
    _conta(stato, nuova.index)
    fuori.mux(pacchetto)


def _scrivi_corsa(corsa: Corsa, fuori, nuova, base: Fraction, stato: _Stato,
                  campioni: list[int], ritardo: int, durata: int) -> None:
    av = _av()
    for pts, chiave, dati, _ in corsa.pacchetti:
        pacchetto = av.Packet(dati)
        prima = stato.ultimi.get(nuova.index)
        dts = pts - ritardo
        if prima is not None and dts <= prima:
            dts = prima + 1
        if dts > pts:
            raise Ferma(VERIFICA_FALLITA.format(motivo="tempi delle immagini"))
        stato.ultimi[nuova.index] = dts
        pacchetto.time_base = base
        pacchetto.pts, pacchetto.dts = pts, dts
        pacchetto.duration = durata
        pacchetto.is_keyframe = chiave
        pacchetto.stream = nuova
        campioni.append(_conta(stato, nuova.index))
        fuori.mux(pacchetto)


def _scrivi_corsa_suono(corsa: CorsaSuono, fuori, nuova, ritmo: int, stato: _Stato) -> None:
    av = _av()
    for pts, dati in corsa.pacchetti:
        pacchetto = av.Packet(dati)
        prima = stato.ultimi.get(nuova.index)
        if prima is not None and pts <= prima:
            raise Ferma(VERIFICA_FALLITA.format(motivo="tempi del suono"))
        stato.ultimi[nuova.index] = pts
        pacchetto.time_base = Fraction(1, ritmo)
        pacchetto.pts = pacchetto.dts = pts
        pacchetto.duration = 1024
        pacchetto.stream = nuova
        _conta(stato, nuova.index)
        fuori.mux(pacchetto)


def _attese_copiate(piano: Piano, base: Fraction) -> dict[int, str]:
    attese: dict[int, str] = {}
    for corsa in piano.corse:
        primo = corsa.quadri[0].parti[0]
        pezzo = piano.pezzi[primo[1]]
        fonte = piano.fonti[pezzo.fonte]
        prima = max((k for k in fonte.chiavi if k < primo[2]), default=None)
        if prima is not None and pezzo.copia and pezzo.copia[0] <= prima < pezzo.copia[1]:
            _impronte_del_gruppo(piano, primo[1], prima, base, attese)
        if corsa.dopo is not None:
            numero = next(n for n, p in enumerate(piano.pezzi)
                          if p.fonte == corsa.dopo[0] and p.copia
                          and p.copia[0] == corsa.dopo[1] and n >= primo[1])
            _impronte_del_gruppo(piano, numero, corsa.dopo[1], base, attese)
    return attese


def _impronte_del_gruppo(piano: Piano, numero: int, chiave: int, base: Fraction,
                         attese: dict[int, str]) -> None:
    pezzo = piano.pezzi[numero]
    fonte = piano.fonti[pezzo.fonte]
    seguente = next((k for k in fonte.chiavi if k > chiave), None)
    fine = min(seguente if seguente is not None else math.inf, pezzo.copia[1])
    rifare = prima_della_fine(fonte, pezzo.copia[1])
    lettore = Lettore(fonte, chiave)
    try:
        for pts in fonte.quadri:
            if chiave <= pts < fine and pts not in rifare:
                uscita = fonte.secondi(pts) + pezzo.inizio - pezzo.da
                attese[int(round(Fraction(uscita).limit_denominator(1_000_000) / base))] = \
                    _impronta(lettore.al(pts))
    finally:
        lettore.chiudi()


@contextlib.contextmanager
def _errori_del_lettore():
    import av.logging

    prima = av.logging.get_level()
    if prima is None or prima < av.logging.ERROR:
        av.logging.set_level(av.logging.ERROR)
    try:
        with av.logging.Capture(local=True) as voci:
            yield voci
    finally:
        av.logging.set_level(prima)


def _verifica(piano: Piano, percorso: Path, campioni: list[int], indici: dict[int, int]) -> None:
    av = _av()
    base = piano.fonti[0].base
    rifatte: dict[int, str] = {}
    for corsa in piano.corse:
        for (pts, _, _, _), impronta in zip(corsa.pacchetti, corsa.impronte, strict=True):
            rifatte[pts] = impronta
    copiate = _attese_copiate(piano, base)
    voluti = set(campioni)
    with _errori_del_lettore() as voci, taglio.apri(percorso) as dentro:
        traccia = taglio._immagini(dentro)
        scala = traccia.time_base
        zero = taglio._inizio(traccia)
        numero = -1
        trovate_rifatte, trovate_copiate = 0, 0
        for pacchetto in dentro.demux(traccia):
            if pacchetto.size:
                numero += 1
            for quadro in pacchetto.decode():
                if quadro.pts is None:
                    continue
                pts = int(round(Fraction(quadro.pts - zero) * scala / base))
                if pts in rifatte:
                    if _impronta(quadro) != rifatte[pts]:
                        raise Ferma(VERIFICA_FALLITA.format(motivo="immagini rifatte cambiate"))
                    trovate_rifatte += 1
                elif pts in copiate:
                    if _impronta(quadro) != copiate[pts]:
                        raise Ferma(VERIFICA_FALLITA.format(motivo="immagini copiate cambiate"))
                    trovate_copiate += 1
        if any(not testo.lstrip().startswith("RPU") for _, _, testo in voci):
            raise Ferma(VERIFICA_FALLITA.format(motivo="immagini che non si leggono bene"))
        if trovate_rifatte != len(rifatte) or trovate_copiate != len(copiate) \
                or len(voluti) != len(rifatte):
            raise Ferma(VERIFICA_FALLITA.format(
                motivo=f"immagini mancanti: rifatte {trovate_rifatte} su {len(rifatte)}, "
                       f"copiate {trovate_copiate} su {len(copiate)}, "
                       f"campioni {len(voluti)}"))
    for corsa in piano.suoni:
        _verifica_suono(piano, percorso, corsa, indici[corsa.traccia])


def _verifica_suono(piano: Piano, percorso: Path, corsa: CorsaSuono, indice: int) -> None:
    av = _av()
    ritmo = piano.ritmi[corsa.traccia]
    with taglio.apri(percorso) as dentro:
        immagini = taglio._immagini(dentro)
        scarto = float(taglio._inizio(immagini) * immagini.time_base)
        canali = dentro.streams[indice].codec_context.channels
    rifatto = suono_decodificato(percorso, indice, scarto, canali, corsa.da, corsa.a, ritmo)
    attesa = corsa.attese
    rumore = float(((rifatto - attesa) ** 2).mean())
    segnale = float((attesa ** 2).mean())
    if segnale > 1e-8:
        rapporto = 10 * math.log10(segnale / max(rumore, 1e-20))
        if rapporto < SOGLIA_SUONO:
            raise Ferma(VERIFICA_FALLITA.format(motivo=f"suono a {rapporto:.0f} dB"))
    elif rumore > 1e-6:
        raise Ferma(VERIFICA_FALLITA.format(motivo="suono dove c'era silenzio"))
    fonte_b, spostamento = corsa.dopo
    fonte = piano.fonti[fonte_b]
    suono = fonte.suoni[_sua(piano, fonte_b, corsa.traccia)]
    attesi = []
    with taglio.apri(fonte.percorso) as dentro:
        for pacchetto in dentro.demux(dentro.streams[suono.indice]):
            if not pacchetto.size or pacchetto.pts is None:
                continue
            posto = int(round(suono.secondi(pacchetto.pts) * ritmo)) + spostamento
            if posto >= corsa.a:
                attesi.append((posto, bytes(pacchetto)))
                if len(attesi) == 4:
                    break
    avuti = []
    with taglio.apri(percorso) as dentro:
        traccia = dentro.streams[indice]
        for pacchetto in dentro.demux(traccia):
            if not pacchetto.size or pacchetto.pts is None:
                continue
            posto = int(round((float(pacchetto.pts * traccia.time_base) - scarto) * ritmo))
            if posto >= corsa.a:
                avuti.append((posto, bytes(pacchetto)))
                if len(avuti) == len(attesi):
                    break
    if not attesi or avuti != attesi:
        raise Ferma(VERIFICA_FALLITA.format(motivo="suono copiato cambiato"))
