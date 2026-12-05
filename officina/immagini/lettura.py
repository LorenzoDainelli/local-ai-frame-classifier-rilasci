from __future__ import annotations

import contextlib
import functools
import threading
from pathlib import Path
from typing import Iterator

from PIL import Image, ImageOps, UnidentifiedImageError

from officina import registro
from officina.errori import FileNonLeggibile
from officina.sicuro.dall_archivio import DallArchivio


SA_LEGGERE_HEIC = False
try:  # pragma: no cover - dipende da cosa e' installato sulla macchina
    import pillow_heif

    pillow_heif.register_heif_opener()
    SA_LEGGERE_HEIC = True
except ImportError:
    pass


FILI_PER_APERTURA = 4


def fili_per_apertura() -> int:
    if SA_LEGGERE_HEIC:
        return max(1, int(pillow_heif.options.DECODE_THREADS))
    return FILI_PER_APERTURA


def quante_aperte_insieme() -> int:
    from officina.web.in_disparte import fili_per_i_lavori

    return max(1, fili_per_i_lavori() // fili_per_apertura())


ESTENSIONI_IMMAGINE = {
    ".heic", ".heif", ".jpg", ".jpeg", ".png", ".tif", ".tiff",
    ".webp", ".avif", ".bmp", ".gif",
}
ESTENSIONI_VIDEO = {".mov", ".mp4", ".m4v", ".avi", ".mkv", ".3gp", ".webm"}

FORMATI_AMMESSI = ("JPEG", "PNG", "TIFF", "WEBP", "GIF", "BMP", "HEIF", "AVIF")
FORMATI_A_BLOCCHI = ("JPEG", "MPO")

PESO_MASSIMO_FILE = 1024 * 1024 * 1024
PIXEL_PNG_DA_DECODIFICARE = 16_000_000

ORIENTAMENTO_EXIF = 0x0112

PIXEL_GRANDI = 40_000_000

RAM_PER_UNA_GRANDE = 2 * 1024 * 1024 * 1024
GRANDI_INSIEME_AL_MASSIMO = 3


def grandi_insieme(libera: int | None) -> int:
    if not libera:
        return 1
    return max(1, min(GRANDI_INSIEME_AL_MASSIMO, libera // (2 * RAM_PER_UNA_GRANDE)))


def _grandi_insieme_all_avvio() -> int:
    from officina.miglioria import ram

    return grandi_insieme(ram.libera_all_avvio())


GRANDI_A_TURNO = threading.Semaphore(_grandi_insieme_all_avvio())


@functools.cache
def formati_aperti() -> tuple[str, ...]:
    Image.init()
    return tuple(nome for nome in FORMATI_AMMESSI if nome in Image.OPEN)


def genere_dal_nome(percorso: Path) -> str | None:
    suffisso = percorso.suffix.lower()
    if suffisso in ESTENSIONI_IMMAGINE:
        return "immagine"
    if suffisso in ESTENSIONI_VIDEO:
        return "video"
    return None


def intestazione(percorso: Path) -> Image.Image:
    try:
        peso = percorso.stat().st_size
    except OSError as errore:
        raise FileNonLeggibile(
            f"Non riesco ad aprire «{percorso.name}»: {errore.strerror or errore}",
            codice="permesso_negato",
        ) from errore

    if not peso:
        raise FileNonLeggibile(
            f"«{percorso.name}» è vuoto: zero byte.", codice="vuoto"
        )
    if peso > PESO_MASSIMO_FILE:
        raise FileNonLeggibile(
            f"«{percorso.name}» pesa più di 1 GB: è troppo grande per leggerlo "
            "come fotografia. Il file non è stato toccato.",
            codice="file_non_leggibile",
        )

    if not isinstance(percorso, DallArchivio):
        return _apri_l_intestazione(percorso, percorso)
    sorgente = percorso.apri()
    try:
        return _apri_l_intestazione(percorso, sorgente)
    except BaseException:
        sorgente.close()
        raise


def _apri_l_intestazione(percorso, sorgente) -> Image.Image:
    try:
        return Image.open(sorgente, formats=formati_aperti())
    except UnidentifiedImageError as errore:
        raise FileNonLeggibile(
            f"«{percorso.name}» non è un'immagine: dentro c'è qualcos'altro, "
            "anche se il nome dice di sì.",
            codice="estensione_bugiarda",
        ) from errore
    except Image.DecompressionBombError as errore:
        raise FileNonLeggibile(
            f"«{percorso.name}» ha un numero di punti così alto che aprirlo "
            "riempirebbe la memoria del computer. Il file non è stato toccato.",
            codice="file_non_leggibile",
        ) from errore
    except OSError as errore:
        if errore.errno is not None:
            raise FileNonLeggibile(
                f"Non riesco ad aprire «{percorso.name}»: {errore.strerror or errore}",
                codice="permesso_negato",
            ) from errore
        registro.avviso("immagine_non_leggibile",
                        **registro.dove_si_e_rotto(errore))
        raise FileNonLeggibile(
            f"«{percorso.name}» si interrompe a metà: il file è rovinato o "
            "è stato copiato male.",
            codice="corrotto",
        ) from errore
    except Exception as errore:
        registro.avviso("immagine_non_leggibile",
                        **registro.dove_si_e_rotto(errore))
        raise FileNonLeggibile(
            f"«{percorso.name}» si interrompe a metà: il file è rovinato o "
            "è stato copiato male.",
            codice="corrotto",
        ) from errore


def _rovinato(percorso: Path, errore: BaseException) -> FileNonLeggibile:
    registro.avviso("immagine_non_leggibile",
                    **registro.dove_si_e_rotto(errore))
    return FileNonLeggibile(
        f"«{percorso.name}» si interrompe a metà: il file è rovinato o "
        "è stato copiato male.",
        codice="corrotto",
    )


def _senza_memoria(percorso: Path) -> FileNonLeggibile:
    return FileNonLeggibile(
        f"«{percorso.name}» ha troppi punti per la memoria del computer: non "
        "riesco ad aprirla. Il file non è stato toccato.",
        codice="file_non_leggibile",
    )


VERDE_VUOTO = (0, 136, 0)
LATO_DEL_RIQUADRO = 256


def _taglio(percorso) -> FileNonLeggibile:
    return FileNonLeggibile(
        f"«{percorso.name}» si interrompe a metà: mancano dei pezzi della foto, "
        "che si vedrebbero come riquadri verdi. Il file è stato copiato male.",
        codice="heif_tagliato",
    )


def _pezzi_mancanti(percorso) -> tuple[int, int] | None:
    from officina.miglioria.heif_scatole import pezzi_mancanti

    if isinstance(percorso, DallArchivio):
        try:
            sorgente = percorso.apri()
        except Exception:
            return None
        try:
            return pezzi_mancanti(sorgente)
        finally:
            sorgente.close()
    return pezzi_mancanti(percorso)


def heif_tagliato(immagine: Image.Image, percorso) -> bool:
    if immagine.format not in ("HEIF", "AVIF"):
        return False
    esito = _pezzi_mancanti(percorso)
    return bool(esito and esito[0])


def _e_verde(punto) -> bool:
    return (punto[0] <= 3 and punto[2] <= 3
            and abs(punto[1] - VERDE_VUOTO[1]) <= 5)


def _blocco_tutto_verde(immagine: Image.Image, sinistra: int, alto: int) -> bool:
    import numpy as np

    lato = LATO_DEL_RIQUADRO
    punti = np.asarray(immagine.crop((sinistra, alto, sinistra + lato, alto + lato)))
    rosso, verde, blu = (punti[..., i].astype(np.int16) for i in range(3))
    return bool(((rosso <= 3) & (blu <= 3)
                 & (np.abs(verde - VERDE_VUOTO[1]) <= 5)).all())


def riquadri_verdi(immagine: Image.Image) -> bool:
    if immagine.format not in ("HEIF", "AVIF") or immagine.mode not in ("RGB", "RGBA"):
        return False
    lato = LATO_DEL_RIQUADRO
    larga, alta = immagine.size
    if larga < lato or alta < lato:
        return False
    assaggi = (0, lato // 2, lato - 1)
    for alto in range(0, (alta // lato) * lato, lato):
        for sinistra in range(0, (larga // lato) * lato, lato):
            if all(_e_verde(immagine.getpixel((sinistra + x, alto + y)))
                   for y in assaggi for x in assaggi) \
                    and _blocco_tutto_verde(immagine, sinistra, alto):
                return True
    return False


def _controlla_heif(immagine: Image.Image, percorso) -> None:
    if immagine.format not in ("HEIF", "AVIF"):
        return
    if heif_tagliato(immagine, percorso):
        registro.avviso("immagine_tagliata", formato=immagine.format.lower())
        raise _taglio(percorso)


def _dopo_il_carico(immagine: Image.Image, percorso) -> None:
    if riquadri_verdi(immagine):
        registro.avviso("immagine_con_riquadri_verdi", formato=immagine.format.lower())
        raise _taglio(percorso)


def controlla_fino_in_fondo(immagine: Image.Image, percorso: Path) -> None:
    _controlla_heif(immagine, percorso)
    try:
        if immagine.format in FORMATI_A_BLOCCHI:
            immagine.draft("RGB", (1, 1))
            immagine.load()
        elif (immagine.format == "PNG"
              and immagine.width * immagine.height > PIXEL_PNG_DA_DECODIFICARE):
            immagine.verify()
        else:
            immagine.load()
    except MemoryError as errore:
        raise _senza_memoria(percorso) from errore
    except Exception as errore:
        raise _rovinato(percorso, errore) from errore
    _dopo_il_carico(immagine, percorso)


def senza_exif_pesante(immagine: Image.Image) -> bool:
    return (immagine.format == "PNG" and "exif" not in immagine.info
            and immagine.width * immagine.height > PIXEL_PNG_DA_DECODIFICARE)


@contextlib.contextmanager
def _a_turno_se_grande(immagine: Image.Image) -> Iterator[None]:
    if immagine.width * immagine.height > PIXEL_GRANDI:
        with GRANDI_A_TURNO:
            yield
    else:
        yield


def _carica(immagine: Image.Image, percorso: Path, lato_massimo: int | None) -> Image.Image:
    try:
        _controlla_heif(immagine, percorso)
    except BaseException:
        immagine.close()
        raise
    try:
        if lato_massimo and immagine.format in FORMATI_A_BLOCCHI:
            immagine.draft("RGB", (lato_massimo * 2, lato_massimo * 2))
        immagine.load()
    except MemoryError as errore:
        immagine.close()
        raise _senza_memoria(percorso) from errore
    except Exception as errore:
        immagine.close()
        raise _rovinato(percorso, errore) from errore
    try:
        _dopo_il_carico(immagine, percorso)
    except BaseException:
        immagine.close()
        raise
    return immagine


def apri(percorso: Path, lato_massimo: int | None = None) -> Image.Image:
    immagine = intestazione(percorso)
    with _a_turno_se_grande(immagine):
        return _carica(immagine, percorso, lato_massimo)


def copia_di_lavoro(percorso: Path, lato_massimo: int | None = None) -> Image.Image:
    return _lavora(intestazione(percorso), percorso, lato_massimo)


def intera_se_non_si_riduce(percorso: Path) -> Image.Image | None:
    immagine = intestazione(percorso)
    if immagine.format in FORMATI_A_BLOCCHI:
        immagine.close()
        return None
    return _lavora(immagine, percorso, None)


def ridotta(intera: Image.Image, lato_massimo: int) -> Image.Image:
    copia = intera.copy()
    if max(copia.size) > lato_massimo:
        copia.thumbnail((lato_massimo, lato_massimo), Image.Resampling.LANCZOS)
    return copia


def _lavora(immagine: Image.Image, percorso: Path, lato_massimo: int | None) -> Image.Image:
    with _a_turno_se_grande(immagine):
        immagine = _carica(immagine, percorso, lato_massimo)
        try:
            orientamento = immagine.getexif().get(ORIENTAMENTO_EXIF, 1)
        except Exception:
            orientamento = 1
        if orientamento in (2, 3, 4, 5, 6, 7, 8):
            raddrizzata = ImageOps.exif_transpose(immagine)
            immagine.close()
            immagine = raddrizzata
        if immagine.mode not in ("RGB", "L"):
            immagine = immagine.convert("RGB")
        if lato_massimo and max(immagine.size) > lato_massimo:
            immagine.thumbnail((lato_massimo, lato_massimo), Image.Resampling.LANCZOS)
        return immagine


def misure_raddrizzate(larghezza: int, altezza: int, orientamento: int | None) -> tuple[int, int]:
    if orientamento in (5, 6, 7, 8):
        return altezza, larghezza
    return larghezza, altezza
