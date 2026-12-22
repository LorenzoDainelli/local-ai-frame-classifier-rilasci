from __future__ import annotations

import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

import av
from PIL import Image

from officina.finto import generatore
from officina.immagini import lettura

MODELLO_IPHONE = "iPhone 15 Pro"
MARCA_IPHONE = "Apple"
SOFTWARE_IPHONE = "27.2.1"
OBIETTIVO_IPHONE = "iPhone 15 Pro back triple camera 6.765mm f/1.78"

CRF_QUALITA_ALTA = 18
PRESET_X265 = "medium"
FREQUENZA_AUDIO = 48000
BIT_AUDIO = 192000
DURATA_LIVE_S = 3.0
QUALITA_HEIC = 92
SCARTO_FOTOGRAMMA_S = 1 / 120


@dataclass(frozen=True)
class Scatto:
    quando: datetime
    fuso_minuti: int = 60
    luogo: tuple[float, float] | None = None
    modello: str = MODELLO_IPHONE

    @property
    def istante_utc(self) -> datetime:
        return (self.quando - timedelta(minutes=self.fuso_minuti)).replace(tzinfo=timezone.utc)


def nuovo_identificatore() -> str:
    return str(uuid.uuid4()).upper()


def data_apple(scatto: Scatto) -> str:
    segno = "+" if scatto.fuso_minuti >= 0 else "-"
    assoluto = abs(scatto.fuso_minuti)
    return (f"{scatto.quando.strftime('%Y-%m-%dT%H:%M:%S')}"
            f"{segno}{assoluto // 60:02d}{assoluto % 60:02d}")


def luogo_iso6709(luogo: tuple[float, float]) -> str:
    latitudine, longitudine = luogo
    return f"{latitudine:+08.4f}{longitudine:+09.4f}+000.000/"


def dati_del_contenitore(scatto: Scatto, identificatore: str | None) -> dict[str, str]:
    dati = {
        "com.apple.quicktime.make": MARCA_IPHONE,
        "com.apple.quicktime.model": scatto.modello,
        "com.apple.quicktime.software": SOFTWARE_IPHONE,
        "com.apple.quicktime.creationdate": data_apple(scatto),
        "creation_time": scatto.istante_utc.strftime("%Y-%m-%dT%H:%M:%S.000000Z"),
    }
    if scatto.luogo:
        dati["com.apple.quicktime.location.ISO6709"] = luogo_iso6709(scatto.luogo)
    if identificatore:
        dati["com.apple.quicktime.content.identifier"] = identificatore
    return dati


def frequenza_di(flusso) -> Fraction:
    grezza = flusso.average_rate or flusso.guessed_rate or Fraction(30)
    return Fraction(grezza).limit_denominator(1001)


def _tempo(frame) -> float | None:
    if frame.pts is None or frame.time_base is None:
        return None
    return float(frame.pts * frame.time_base)


def _prepara_video(contenitore, larghezza: int, altezza: int, frequenza: Fraction, crf: int,
                   preset: str = PRESET_X265):
    flusso = contenitore.add_stream("libx265", rate=frequenza)
    flusso.width = larghezza
    flusso.height = altezza
    flusso.pix_fmt = "yuv420p"
    flusso.codec_context.time_base = 1 / frequenza
    flusso.codec_context.codec_tag = "hvc1"
    flusso.codec_context.options = {
        "crf": str(crf),
        "preset": preset,
        "x265-params": "log-level=error",
    }
    return flusso


def converti_video(origine: Path, destinazione: Path, scatto: Scatto,
                   identificatore: str | None = None, inizio_s: float = 0.0,
                   durata_s: float | None = None, crf: int = CRF_QUALITA_ALTA,
                   preset: str = PRESET_X265, frequenza: Fraction | None = None,
                   al_fotogramma=None) -> Path:
    destinazione = Path(destinazione)
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    fine_s = None if durata_s is None else inizio_s + durata_s

    with av.open(str(origine)) as entrata:
        video_in = entrata.streams.video[0]
        audio_in = entrata.streams.audio[0] if entrata.streams.audio else None
        frequenza = frequenza or frequenza_di(video_in)
        larghezza = video_in.codec_context.width & ~1
        altezza = video_in.codec_context.height & ~1
        if inizio_s > 0:
            entrata.seek(int(inizio_s * av.time_base), backward=True, any_frame=False)

        with av.open(str(destinazione), mode="w", format="mov",
                     container_options={"movflags": "use_metadata_tags"}) as uscita:
            for chiave, valore in dati_del_contenitore(scatto, identificatore).items():
                uscita.metadata[chiave] = valore
            video_out = _prepara_video(uscita, larghezza, altezza, frequenza, crf, preset)
            audio_out = None
            ricampionatore = None
            if audio_in is not None:
                audio_out = uscita.add_stream("aac", rate=FREQUENZA_AUDIO, layout="stereo")
                audio_out.bit_rate = BIT_AUDIO
                ricampionatore = av.AudioResampler(format="fltp", layout="stereo",
                                                   rate=FREQUENZA_AUDIO)

            ultimo_indice = -1
            ultimo_frame = None
            campioni_audio = None
            flussi = [video_in] + ([audio_in] if audio_in is not None else [])

            def scrivi_video(frame, indice: int) -> None:
                copia = frame.reformat(width=larghezza, height=altezza, format="yuv420p")
                copia.pts = indice
                copia.time_base = 1 / frequenza
                for pacchetto in video_out.encode(copia):
                    uscita.mux(pacchetto)
                if al_fotogramma is not None:
                    al_fotogramma(indice)

            fatto = False
            for pacchetto in entrata.demux(*flussi):
                if fatto:
                    break
                for frame in pacchetto.decode():
                    tempo = _tempo(frame)
                    if tempo is None:
                        continue
                    if pacchetto.stream is video_in:
                        if tempo < inizio_s - SCARTO_FOTOGRAMMA_S:
                            continue
                        if fine_s is not None and tempo >= fine_s:
                            fatto = True
                            break
                        indice = round((tempo - inizio_s) * frequenza)
                        if indice <= ultimo_indice:
                            continue
                        if ultimo_frame is not None:
                            for vuoto in range(ultimo_indice + 1, indice):
                                scrivi_video(ultimo_frame, vuoto)
                        scrivi_video(frame, indice)
                        ultimo_indice = indice
                        ultimo_frame = frame
                    elif audio_out is not None:
                        if tempo < inizio_s or (fine_s is not None and tempo >= fine_s):
                            continue
                        if campioni_audio is None:
                            campioni_audio = round((tempo - inizio_s) * frame.sample_rate)
                        frame.pts = campioni_audio
                        frame.time_base = Fraction(1, frame.sample_rate)
                        campioni_audio += frame.samples
                        for convertito in ricampionatore.resample(frame):
                            for fuori in audio_out.encode(convertito):
                                uscita.mux(fuori)

            for fuori in video_out.encode(None):
                uscita.mux(fuori)
            if audio_out is not None:
                for convertito in ricampionatore.resample(None):
                    for fuori in audio_out.encode(convertito):
                        uscita.mux(fuori)
                for fuori in audio_out.encode(None):
                    uscita.mux(fuori)
    return destinazione


def fotogramma_a(origine: Path, istante_s: float) -> Image.Image:
    with av.open(str(origine)) as entrata:
        flusso = entrata.streams.video[0]
        entrata.seek(int(max(istante_s - 2.0, 0) * av.time_base), backward=True,
                     any_frame=False)
        migliore = None
        for frame in entrata.decode(flusso):
            tempo = _tempo(frame)
            if tempo is None:
                continue
            migliore = frame.to_image()
            if tempo >= istante_s:
                break
        if migliore is None:
            raise ValueError("nessun fotogramma vicino all'istante chiesto")
        return migliore


def live_photo(origine: Path, istante_s: float, cartella: Path, nome_base: str,
               scatto: Scatto, durata_s: float = DURATA_LIVE_S,
               durata_origine_s: float | None = None, preset: str = PRESET_X265,
               frequenza: Fraction | None = None) -> tuple[Path, Path, str]:
    identificatore = nuovo_identificatore()
    cartella = Path(cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    meta = durata_s / 2
    inizio = max(istante_s - meta, 0.0)
    if durata_origine_s is not None:
        inizio = min(inizio, max(durata_origine_s - durata_s, 0.0))

    if not lettura.SA_LEGGERE_HEIC:
        raise RuntimeError("manca pillow-heif: non posso scrivere le foto HEIC")
    percorso_foto = cartella / f"{nome_base}.HEIC"
    percorso_video = cartella / f"{nome_base}.MOV"

    immagine = fotogramma_a(origine, istante_s).convert("RGB")
    exif = generatore.costruisci_exif(scatto.quando, scatto.fuso_minuti, scatto.modello,
                                      identificatore, scatto.luogo)
    immagine.save(percorso_foto, format="HEIF", quality=QUALITA_HEIC, exif=exif)

    converti_video(origine, percorso_video, scatto, identificatore, inizio, durata_s,
                   preset=preset, frequenza=frequenza)
    return percorso_foto, percorso_video, identificatore


def _salva_jpeg(origine: Path, destinazione: Path, lato_lungo: int | None, qualita: int,
                ingrandisci: bool) -> Path:
    destinazione = Path(destinazione)
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(origine) as immagine:
        exif = immagine.info.get("exif")
        lavoro = immagine.convert("RGB")
    grande = max(lavoro.size)
    if lato_lungo is not None and grande != lato_lungo and (ingrandisci or grande > lato_lungo):
        fattore = lato_lungo / grande
        lavoro = lavoro.resize((max(1, round(lavoro.width * fattore)),
                                max(1, round(lavoro.height * fattore))),
                               Image.Resampling.LANCZOS)
    parametri = {"format": "JPEG", "quality": qualita}
    if exif:
        parametri["exif"] = exif
    lavoro.save(destinazione, **parametri)
    return destinazione


def foto_a_misura(origine: Path, destinazione: Path, lato_lungo: int,
                  qualita: int = 92) -> Path:
    return _salva_jpeg(origine, destinazione, lato_lungo, qualita, True)


def doppione_identico(origine: Path, destinazione: Path) -> Path:
    destinazione = Path(destinazione)
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(origine, destinazione)
    return destinazione


def doppione_ricompresso(origine: Path, destinazione: Path, qualita: int = 70) -> Path:
    return _salva_jpeg(origine, destinazione, None, qualita, False)


def doppione_rimpicciolito(origine: Path, destinazione: Path, lato_lungo: int = 640,
                           qualita: int = 90) -> Path:
    return _salva_jpeg(origine, destinazione, lato_lungo, qualita, False)


def file_troncato(origine: Path, destinazione: Path, tieni_frazione: float = 0.5) -> Path:
    dati = Path(origine).read_bytes()
    tenuti = max(1, int(len(dati) * tieni_frazione))
    destinazione = Path(destinazione)
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    destinazione.write_bytes(dati[:tenuti])
    return destinazione


def intestazione_rovinata(origine: Path, destinazione: Path, byte_rovinati: int = 16) -> Path:
    dati = bytearray(Path(origine).read_bytes())
    quanti = min(byte_rovinati, len(dati))
    dati[:quanti] = bytes((0x5A + indice) % 256 for indice in range(quanti))
    destinazione = Path(destinazione)
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    destinazione.write_bytes(bytes(dati))
    return destinazione
