from __future__ import annotations

import bisect
import contextlib
import copy
import math
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from officina.errori import ErroreOfficina
from officina.sicuro.dall_archivio import DaScrivere, InCorso

FORMATI = {".mov": "mov", ".mp4": "mp4", ".m4v": "mp4", ".3gp": "3gp",
           ".mkv": "matroska", ".webm": "webm"}
PARZIALE = ".parziale"
PIU_CORTO = 0.05
TEMPO_MASSIMO = 2**31 - 1

NON_SI_TAGLIA = ("Questo formato di video non lo so tagliare senza perdere qualità: "
                 "il video resta com'è.")
SENZA_DECODIFICATORE = ("Per tagliare i video serve il pacchetto dei modelli, che "
                        "porta con sé il lettore dei video. Il video resta com'è.")
SENZA_PEZZI = "Scegli almeno un pezzo del video da tenere."
TUTTO = "I pezzi scelti sono tutto il video: non c'è niente da tagliare."
SENZA_IMMAGINI = "Non trovo le immagini dentro questo video: il video resta com'è."
DESCRIZIONI = ("Non riesco a ricopiare com'è fatto il video originale (colori, Dolby Vision, "
               "suono): non salvo il taglio.")


class TaglioFermato(ErroreOfficina):
    codice = "taglio_fermato"


@dataclass
class Chiavi:
    durata: float
    chiavi: list[float]
    passo: float = 0.0
    aperte: dict[float, float] = field(default_factory=dict)


@dataclass
class Fatto:
    pezzi: list[tuple[float, float]]
    lasciate: list[str] = field(default_factory=list)


def _av():
    from officina.immagini import fotogrammi

    if not fotogrammi.c_e_il_decodificatore():
        raise TaglioFermato(SENZA_DECODIFICATORE)
    return fotogrammi.decodificatore()


@contextlib.contextmanager
def apri(sorgente):
    from officina.sicuro.dall_archivio import apri_av, attento, per_av

    av = _av()
    with attento(sorgente), per_av(sorgente) as letto, apri_av(av, letto) as contenitore:
        yield contenitore


def si_puo_tagliare(riga) -> bool:
    from officina.immagini import fotogrammi

    return (f".{(riga['formato'] or '').lower()}" in FORMATI
            and fotogrammi.c_e_il_decodificatore())


def formato_di(percorso: Path) -> str:
    formato = FORMATI.get(percorso.suffix.lower())
    if formato is None:
        raise TaglioFermato(NON_SI_TAGLIA)
    return formato


def av_disposizione():
    return _av().stream.Disposition


def _inizio(traccia) -> int:
    return traccia.start_time if traccia.start_time is not None else 0


def _immagini(contenitore):
    traccia = next((t for t in contenitore.streams.video
                    if not (t.disposition & av_disposizione().attached_pic)), None)
    if traccia is None:
        raise TaglioFermato(SENZA_IMMAGINI)
    return traccia


def _durata(contenitore, traccia, ultimo: float) -> float:
    if contenitore.duration:
        return max(ultimo, contenitore.duration / 1_000_000)
    if traccia.duration and traccia.time_base:
        return max(ultimo, float(traccia.duration * traccia.time_base))
    return ultimo


MAPPE_RICORDATE = 32
_ricordate: OrderedDict = OrderedDict()
_ricordate_chiuse = threading.Lock()


def chiavi(percorso: Path) -> Chiavi:
    formato_di(percorso)
    if not isinstance(percorso, (str, os.PathLike)):
        return mappa_di(percorso)
    try:
        info = os.stat(percorso)
    except OSError:
        return mappa_di(percorso)
    segno = (os.fspath(percorso), info.st_size, info.st_mtime_ns, info.st_ino)
    with _ricordate_chiuse:
        if segno in _ricordate:
            _ricordate.move_to_end(segno)
            return copy.deepcopy(_ricordate[segno])
    mappa = mappa_di(percorso)
    with _ricordate_chiuse:
        _ricordate[segno] = copy.deepcopy(mappa)
        while len(_ricordate) > MAPPE_RICORDATE:
            _ricordate.popitem(last=False)
    return mappa


def mappa_di(percorso) -> Chiavi:
    with apri(percorso) as contenitore:
        traccia = _immagini(contenitore)
        base, zero = traccia.time_base, _inizio(traccia)
        trovate, ultimo = [], 0.0
        tempi: list[int] = []
        davanti: set[int] = set()
        chiave = None
        for pacchetto in contenitore.demux(traccia):
            tempo = pacchetto.pts if pacchetto.pts is not None else pacchetto.dts
            if tempo is None:
                continue
            secondi = float((tempo - zero) * base)
            fine = secondi + float((pacchetto.duration or 0) * base)
            ultimo = max(ultimo, fine)
            tempi.append(tempo)
            if pacchetto.is_keyframe:
                trovate.append(round(secondi, 6))
                chiave = tempo
            elif chiave is not None and tempo < chiave:
                davanti.add(chiave)
        durata = _durata(contenitore, traccia, ultimo)
        ritmo = traccia.average_rate or traccia.guessed_rate
        passo = float(1 / ritmo) if ritmo else 0.0
    trovate = sorted({t for t in trovate if t >= 0})
    if not trovate or trovate[0] > 0:
        trovate.insert(0, 0.0)
    ordinati = sorted(set(tempi))
    aperte = {}
    for chiave in davanti:
        posto = bisect.bisect_right(ordinati, chiave)
        if posto < len(ordinati):
            aperte[round(float((chiave - zero) * base), 6)] = \
                round(float((ordinati[posto] - zero) * base), 6)
    return Chiavi(round(durata, 6), trovate, round(passo, 6), aperte)


def con_le_chiavi_aperte(pezzi, mappa: Chiavi) -> list[tuple[float, float]]:
    fuori = []
    for da, a in pezzi:
        chiave = next((k for k in mappa.aperte if abs(k - a) <= SCARTO), None)
        fuori.append((da, mappa.aperte[chiave]) if chiave is not None else (da, a))
    return fuori


SCARTO = 1e-6


def _prima(valore: float, punti: list[float]) -> float:
    return max((p for p in punti if p <= valore + SCARTO), default=punti[0])


def _dopo(valore: float, punti: list[float]) -> float:
    return min((p for p in punti if p >= valore - SCARTO), default=punti[-1])


def sistema(pezzi, mappa: Chiavi) -> list[tuple[float, float]]:
    punti = sorted(set(mappa.chiavi + [mappa.durata]))
    giusti = []
    for da, a in pezzi:
        da, a = float(da), float(a)
        if a < da:
            da, a = a, da
        inizio = _prima(da, [p for p in punti if p < mappa.durata] or [0.0])
        fine = _dopo(a, punti)
        if fine - inizio >= PIU_CORTO:
            giusti.append((inizio, fine))
    giusti.sort()
    uniti: list[tuple[float, float]] = []
    for da, a in giusti:
        if uniti and da <= uniti[-1][1]:
            uniti[-1] = (uniti[-1][0], max(uniti[-1][1], a))
        else:
            uniti.append((da, a))
    if not uniti:
        raise TaglioFermato(SENZA_PEZZI)
    if len(uniti) == 1 and uniti[0][0] <= 0 and uniti[0][1] >= mappa.durata:
        raise TaglioFermato(TUTTO)
    return uniti


def _nel_pezzo(secondi: float, pezzi: list[tuple[float, float]]) -> int | None:
    for numero, (da, a) in enumerate(pezzi):
        if da <= secondi < a:
            return numero
    return None


def _spostamenti(pezzi: list[tuple[float, float]]) -> list[float]:
    fuori, fatto = [], 0.0
    for da, a in pezzi:
        fuori.append(fatto - da)
        fatto += a - da
    return fuori


def taglia(sorgente: Path, pezzi, uscita: Path, mappa: Chiavi | None = None) -> Fatto:
    formato = formato_di(sorgente)
    mappa = mappa or chiavi(sorgente)
    pezzi = sistema(pezzi, mappa)
    lasciate = _scrivi_tutto([(sorgente, pezzi)], formato, uscita, None)
    return Fatto(pezzi, lasciate)


def unisci(fonti: list[tuple[Path, list[tuple[float, float]]]], tracce: list[dict[int, int]],
           uscita: Path) -> list[str]:
    formato = formato_di(fonti[0][0])
    return _scrivi_tutto(fonti, formato, uscita, tracce)


def _scrivi_tutto(fonti, formato: str, uscita: Path, tracce) -> list[str]:
    try:
        return _scrivi(fonti, formato, uscita, tracce, tutte=True)
    except TaglioFermato:
        raise
    except Exception:                                   # noqa: BLE001
        return _scrivi(fonti, formato, uscita, tracce, tutte=False)


def opzioni_del_contenitore(formato: str, sorgenti) -> dict[str, str]:
    opzioni = {"strict": "unofficial"}
    if formato in ("mov", "mp4", "3gp"):
        opzioni["movflags"] = "use_metadata_tags"
        opzioni["movie_timescale"] = str(tempo_del_film(sorgenti))
    return opzioni


def tempo_del_film(sorgenti) -> int:
    valori = {1000}
    for sorgente in dict.fromkeys(sorgenti):
        with apri(sorgente) as dentro:
            for traccia in dentro.streams:
                if traccia.time_base:
                    valori.add(traccia.time_base.denominator)
                if traccia.type == "audio" and traccia.codec_context.sample_rate:
                    valori.add(traccia.codec_context.sample_rate)
    insieme = math.lcm(*valori)
    return insieme if insieme <= TEMPO_MASSIMO else max(valori)


def _scrivi(fonti, formato: str, uscita: Path, tracce, tutte: bool) -> list[str]:
    av = _av()
    chiusa = isinstance(uscita, DaScrivere)
    parziale = (InCorso(uscita.nuovo()) if chiusa
                else uscita.with_name(uscita.name + PARZIALE))
    lasciate: list[str] = []
    opzioni = opzioni_del_contenitore(formato, [sorgente for sorgente, _ in fonti])
    try:
        with av.open(parziale.apri() if chiusa else str(parziale), "w", format=formato,
                     options=opzioni) as fuori:
            uscite: dict[int, object] = {}
            ultimi: dict[int, int] = {}
            fini: dict[int, Fraction] = {}
            fatto = 0.0
            for numero, (sorgente, pezzi) in enumerate(fonti):
                pezzi = con_le_chiavi_aperte(pezzi, mappa_di(sorgente))
                with apri(sorgente) as dentro:
                    immagini = _immagini(dentro)
                    if numero == 0:
                        _prepara(dentro, fuori, uscite, lasciate, tracce, tutte)
                        if immagini.index not in uscite:
                            raise TaglioFermato(NON_SI_TAGLIA)
                    abbinate = tracce[numero] if tracce else {i: i for i in uscite}
                    copiate = {sua: uscite[mia] for mia, sua in abbinate.items() if mia in uscite}
                    if immagini.index not in copiate:
                        raise TaglioFermato(NON_SI_TAGLIA)
                    spostamenti = [fatto + s for s in _spostamenti(pezzi)]
                    _copia(dentro, copiate, immagini, pezzi, spostamenti, ultimi, fini, fuori)
                    fatto += sum(a - da for da, a in pezzi)
        rimetti_le_descrizioni(parziale, fonti[0][0], formato, uscite)
        if chiusa:
            parziale.finisci()
        else:
            os.replace(parziale, uscita)
    except BaseException:
        if parziale.exists():
            parziale.unlink()
        raise
    finally:
        if chiusa:
            parziale.chiudi()
    return lasciate


def rimetti_le_descrizioni(parziale: Path, sorgente: Path, formato: str, uscite: dict) -> None:
    from officina.ritocco import descrizioni

    if formato not in ("mov", "mp4", "3gp"):
        return
    try:
        descrizioni.rimetti_le_voci(parziale, sorgente,
                                    [(nuova.index, sua) for sua, nuova in uscite.items()])
        descrizioni.metti_i_gruppi_sync(parziale)
    except (OSError, ValueError) as errore:
        raise TaglioFermato(DESCRIZIONI) from errore


def _prepara(dentro, fuori, uscite: dict, lasciate: list[str], tracce, tutte: bool) -> None:
    for chiave, valore in dentro.metadata.items():
        fuori.metadata[chiave] = valore
    tenute = set(tracce[0]) if tracce else None
    for traccia in dentro.streams:
        if (tenute is not None and traccia.index not in tenute) or (
                not tutte and traccia.type not in ("video", "audio")):
            lasciate.append(traccia.type)
            continue
        try:
            nuova = fuori.add_stream_from_template(traccia)
        except Exception:                               # noqa: BLE001
            lasciate.append(traccia.type)
            continue
        for chiave, valore in traccia.metadata.items():
            nuova.metadata[chiave] = valore
        nuova.disposition = traccia.disposition.value
        if traccia.codec_tag:
            nuova.codec_tag = traccia.codec_tag
        uscite[traccia.index] = nuova


def _copia(dentro, copiate: dict, immagini, pezzi, spostamenti, ultimi: dict, fini: dict,
           fuori) -> None:
    gop: int | None = None
    chiave_pts: int | None = None
    correnti: dict[int, tuple[int, Fraction]] = {}
    tracce = [t for t in dentro.streams if t.index in copiate]
    for pacchetto in dentro.demux(tracce):
        if pacchetto.dts is None and pacchetto.pts is None:
            continue
        traccia = pacchetto.stream
        base, zero = traccia.time_base, _inizio(traccia)
        tempo = pacchetto.pts if pacchetto.pts is not None else pacchetto.dts
        secondi = float((tempo - zero) * base)
        nuova = copiate[traccia.index]
        aggiunta = Fraction(0)
        if traccia.index == immagini.index:
            if pacchetto.is_keyframe:
                gop = _nel_pezzo(secondi + 1e-6, pezzi)
                chiave_pts = tempo
            elif chiave_pts is None:
                continue
            elif tempo < chiave_pts and _nel_pezzo(secondi + 1e-6, pezzi) != gop:
                continue
            elif gop is not None and secondi >= pezzi[gop][1] - SCARTO:
                continue
            numero = gop
        elif traccia.type == "audio":
            scelta = _pezzo_del_suono(Fraction(tempo - zero) * base, _durata_del_pacchetto(pacchetto, traccia),
                                      pezzi, spostamenti, fini.get(nuova.index),
                                      correnti.get(nuova.index))
            if scelta is None:
                continue
            numero, aggiunta = scelta
            correnti[nuova.index] = scelta
        else:
            numero = _nel_pezzo(secondi, pezzi)
            if numero is None and secondi < 0 and pezzi[0][0] <= SCARTO \
                    and spostamenti[0] <= SCARTO:
                numero = 0
        if numero is None:
            continue
        di_quanto = int(round((Fraction(spostamenti[numero]).limit_denominator(1_000_000)
                               + aggiunta) / base))
        if pacchetto.pts is not None:
            pacchetto.pts += di_quanto
        if pacchetto.dts is not None:
            pacchetto.dts += di_quanto
            prima = ultimi.get(nuova.index)
            if prima is not None and pacchetto.dts <= prima:
                pacchetto.dts = prima + 1
                if pacchetto.pts is not None and pacchetto.pts < pacchetto.dts:
                    pacchetto.pts = pacchetto.dts
            ultimi[nuova.index] = pacchetto.dts
        if traccia.type == "audio":
            inizio = pacchetto.pts if pacchetto.pts is not None else pacchetto.dts
            durata = _durata_del_pacchetto(pacchetto, traccia)
            fini[nuova.index] = inizio * base + (durata or 0)
        pacchetto.stream = nuova
        fuori.mux(pacchetto)


def _durata_del_pacchetto(pacchetto, traccia) -> Fraction | None:
    if pacchetto.duration:
        return Fraction(pacchetto.duration) * traccia.time_base
    contesto = traccia.codec_context
    if getattr(contesto, "frame_size", 0) and contesto.sample_rate:
        return Fraction(contesto.frame_size, contesto.sample_rate)
    return None


def _pezzo_del_suono(secondi: Fraction, durata: Fraction | None, pezzi, spostamenti,
                     fine: Fraction | None,
                     corrente: tuple[int, Fraction] | None) -> tuple[int, Fraction] | None:
    if corrente is not None:
        numero, aggiunta = corrente
        if pezzi[numero][0] - SCARTO - (durata or 0) <= secondi \
                and secondi + aggiunta < pezzi[numero][1]:
            return corrente
    if fine is None or durata is None:
        numero = _nel_pezzo(float(secondi), pezzi)
        if numero is None and secondi < 0 and pezzi[0][0] <= SCARTO \
                and spostamenti[0] <= SCARTO:
            numero = 0
        if numero is None or (corrente is not None and numero < corrente[0]):
            return None
        return numero, Fraction(0)
    dal = corrente[0] + 1 if corrente is not None else 0
    for numero in range(dal, len(pezzi)):
        da, a = pezzi[numero]
        if secondi >= a or secondi + durata / 2 < da:
            continue
        posto = secondi + Fraction(spostamenti[numero]).limit_denominator(1_000_000)
        if posto < fine - durata / 2:
            return None
        scarto = fine - posto
        return numero, scarto if abs(scarto) <= durata / 2 else Fraction(0)
    return None


def onda(percorso: Path, quante: int) -> list[float]:
    formato_di(percorso)
    quante = max(1, int(quante))
    picchi = [0.0] * quante
    with apri(percorso) as contenitore:
        if not contenitore.streams.audio:
            return []
        traccia = contenitore.streams.audio[0]
        immagini = _immagini(contenitore)
        durata = _durata(contenitore, immagini, 0.0)
        if durata <= 0:
            return []
        base, zero = traccia.time_base, _inizio(traccia)
        for quadro in contenitore.decode(traccia):
            if quadro.pts is None:
                continue
            valori = quadro.to_ndarray()
            if not valori.size:
                continue
            if valori.dtype.kind in "iu":
                meta = 1 << (8 * valori.itemsize - 1)
                if valori.dtype.kind == "u":
                    valori = valori.astype("int64") - meta
                ampiezza = float(abs(valori).max()) / float(meta)
            else:
                ampiezza = float(abs(valori).max())
            secondi = float((quadro.pts - zero) * base)
            posto = min(quante - 1, max(0, int(secondi / durata * quante)))
            picchi[posto] = max(picchi[posto], min(1.0, ampiezza))
    return [round(p, 3) for p in picchi]
