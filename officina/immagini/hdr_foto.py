from __future__ import annotations

import io
import math
import struct
from dataclasses import replace

import numpy as np
from PIL import Image, ImageOps

from officina import registro
from officina.immagini import lettura
from officina.miglioria import heif_scatole as hs

ISO = b"urn:iso:std:iso:ts:21496:-1\0"
MAPPA_APPLE = "urn:com:apple:photo:2020:aux:hdrgainmap"
ORIENTAMENTO_EXIF = 274
MAKER_NOTE = 0x927C
IFD_EXIF = 0x8769
ALTEZZA_APPLE = 33
GUADAGNO_APPLE = 48
QUALITA_BASE = 95
QUALITA_MAPPA = 95
DENOMINATORE = 1_000_000
TOLLERANZA = 0.02
STOP_DELLA_PROVA = 2.0
LATO_DELLA_PROVA = 240
BASE_E_COLORI = 0x40


def rec709_in_luce(valore: np.ndarray) -> np.ndarray:
    return np.where(valore < 0.081, valore / 4.5,
                    np.power((valore + 0.099) / 1.099, 1 / 0.45))


def stop_apple(maker33: float, maker48: float) -> float:
    if maker33 < 1.0:
        stops = -20.0 * maker48 + 1.8 if maker48 <= 0.01 else -0.101 * maker48 + 1.601
    else:
        stops = -70.0 * maker48 + 3.0 if maker48 <= 0.01 else -0.303 * maker48 + 2.303
    return max(stops, 0.0)


def _numero_tiff(dati: bytes, dove: int, tipo: int, ordine: str) -> float | None:
    if tipo in (5, 10):
        if dove + 8 > len(dati):
            return None
        sopra, sotto = struct.unpack(ordine + ("II" if tipo == 5 else "ii"), dati[dove:dove + 8])
        return sopra / sotto if sotto else None
    if tipo == 11:
        return struct.unpack(ordine + "f", dati[dove:dove + 4])[0]
    if tipo == 12:
        return struct.unpack(ordine + "d", dati[dove:dove + 8])[0]
    if tipo in (3, 8):
        return float(struct.unpack(ordine + ("H" if tipo == 3 else "h"), dati[dove:dove + 2])[0])
    if tipo in (4, 9):
        return float(struct.unpack(ordine + ("I" if tipo == 4 else "i"), dati[dove:dove + 4])[0])
    return None


def nota_apple(nota: bytes) -> dict[int, float]:
    if not nota.startswith(b"Apple iOS\0") or len(nota) < 16:
        return {}
    ordine = {b"MM": ">", b"II": "<"}.get(nota[12:14])
    if ordine is None:
        return {}
    quante = struct.unpack(ordine + "H", nota[14:16])[0]
    misure = {3: 2, 4: 4, 5: 8, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
    valori = {}
    for i in range(quante):
        voce = 16 + 12 * i
        if voce + 12 > len(nota):
            break
        etichetta, tipo, conta = struct.unpack(ordine + "HHI", nota[voce:voce + 8])
        if etichetta not in (ALTEZZA_APPLE, GUADAGNO_APPLE) or conta != 1 or tipo not in misure:
            continue
        dove = voce + 8 if misure[tipo] <= 4 else struct.unpack(ordine + "I", nota[voce + 8:voce + 12])[0]
        valore = _numero_tiff(nota, dove, tipo, ordine)
        if valore is not None and math.isfinite(valore):
            valori[etichetta] = valore
    return valori


def _gira(mappa: Image.Image, heif: hs.Heif) -> Image.Image | None:
    for scatola in hs._proprieta_di(heif, heif.primaria, hs.TRASFORMA):
        tipo = scatola[4:8]
        if tipo == b"clap":
            return None
        if len(scatola) < 9:
            return None
        if tipo == b"irot":
            quarti = scatola[8] & 3
            if quarti:
                mappa = mappa.rotate(90 * quarti, expand=True)
        elif tipo == b"imir":
            mappa = ImageOps.mirror(mappa) if scatola[8] & 1 == 0 else ImageOps.flip(mappa)
    return mappa


def _sola(heif: hs.Heif, numero: int) -> bytes:
    famiglia = hs._famiglia(heif, [numero])
    voci = {n: replace(heif.voci[n], bandiere=0) if n == numero else heif.voci[n] for n in famiglia}
    contenuti = {n: (heif.dove[n].metodo, hs.contenuto(heif, n)) for n in famiglia if n in heif.dove}
    rimandi = [(tipo, da, verso) for tipo, da, verso in heif.rimandi
               if da in famiglia and tipo == hs.DERIVATA and all(v in famiglia for v in verso)]
    legami = {n: heif.legami[n] for n in famiglia if n in heif.legami}
    sola = replace(heif, primaria=numero, altre=[s for s in heif.altre if s.tipo != hs.GRUPPI], dopo=[])
    return hs.scrivi(sola, voci, contenuti, rimandi, list(heif.proprieta), legami)


def _apri_heif(dati: bytes) -> Image.Image:
    import pillow_heif

    return pillow_heif.open_heif(dati, convert_hdr_to_8bit=True).to_pillow()


def _mappa_iso(heif: hs.Heif) -> tuple[Image.Image, bytes] | None:
    trovate = hs.mappe_iso(heif)
    if len(trovate) != 1:
        return None
    mappa, guadagno = trovate[0]
    metadati = hs.contenuto(heif, mappa)
    if len(metadati) < 6 or metadati[0] != 0:
        return None
    iso = metadati[1:]
    bandiere = iso[4]
    if not bandiere & BASE_E_COLORI:
        return None
    if hs._girate(heif, mappa) != hs._girate(heif, heif.primaria):
        return None
    immagine = _apri_heif(_sola(heif, guadagno))
    if immagine.mode not in ("L", "RGB"):
        immagine = immagine.convert("RGB" if bandiere & 0x80 else "L")
    return immagine, iso


def _metadati_iso_apple(stops: float) -> bytes:
    massimo = round(stops * DENOMINATORE)
    return (struct.pack(">HHB", 0, 0, BASE_E_COLORI)
            + struct.pack(">IIII", 0, 1, massimo, DENOMINATORE)
            + struct.pack(">iIiIIIiIiI", 0, 1, massimo, DENOMINATORE, 1, 1, 0, 1, 0, 1))


def _mappa_apple(dati: bytes, exif) -> tuple[np.ndarray, float] | None:
    import pillow_heif

    try:
        nota = exif.get_ifd(IFD_EXIF).get(MAKER_NOTE)
    except Exception:
        return None
    if not isinstance(nota, bytes):
        return None
    valori = nota_apple(nota)
    if ALTEZZA_APPLE not in valori or GUADAGNO_APPLE not in valori:
        return None
    stops = stop_apple(valori[ALTEZZA_APPLE], valori[GUADAGNO_APPLE])
    if stops <= 0:
        return None
    file_heif = pillow_heif.open_heif(dati, convert_hdr_to_8bit=True)
    numeri = (file_heif.info.get("aux") or {}).get(MAPPA_APPLE) or []
    if len(numeri) != 1:
        return None
    mappa = file_heif.get_aux_image(numeri[0]).to_pillow()
    if mappa.mode != "L":
        mappa = mappa.convert("L")
    return np.asarray(mappa), stops


def _stessa_forma(mappa: Image.Image, misura: tuple[int, int]) -> bool:
    forma = misura[0] / misura[1]
    return abs(mappa.width / mappa.height - forma) <= TOLLERANZA * forma


def _orienta(mappa: Image.Image, orientamento: int) -> Image.Image:
    if orientamento not in (2, 3, 4, 5, 6, 7, 8):
        return mappa
    finta = Image.new(mappa.mode, mappa.size)
    finta.paste(mappa)
    exif = finta.getexif()
    exif[ORIENTAMENTO_EXIF] = orientamento
    finta.info["exif"] = exif.tobytes()
    return ImageOps.exif_transpose(finta)


def _jpeg(immagine: Image.Image, qualita: int, **altro) -> bytes:
    uscita = io.BytesIO()
    immagine.save(uscita, "JPEG", quality=qualita, optimize=True, subsampling=0, **altro)
    return uscita.getvalue()


def _segmento(marca: int, corpo: bytes) -> bytes:
    if len(corpo) + 2 > 0xFFFF:
        raise ValueError("segmento troppo lungo")
    return bytes([0xFF, marca]) + struct.pack(">H", len(corpo) + 2) + corpo


def _pezzi_della_testa(jpeg: bytes) -> tuple[list[bytes], list[bytes], int]:
    app, altri, dove = [], [], 2
    while dove + 4 <= len(jpeg) and jpeg[dove] == 0xFF:
        marca = jpeg[dove + 1]
        if marca == 0xDA:
            return app, altri, dove
        lungo = struct.unpack(">H", jpeg[dove + 2:dove + 4])[0]
        pezzo = jpeg[dove:dove + 2 + lungo]
        (app if 0xE0 <= marca <= 0xEF else altri).append(pezzo)
        dove += 2 + lungo
    raise ValueError("inizio dei dati non trovato")


def _mpf(misura_prima: int, misura_seconda: int, scarto_seconda: int) -> bytes:
    voci = struct.pack(">IIIHH", 0x030000, misura_prima, 0, 0, 0)
    voci += struct.pack(">IIIHH", 0, misura_seconda, scarto_seconda, 0, 0)
    ifd = struct.pack(">H", 3)
    inizio_voci = 8 + 2 + 3 * 12 + 4
    ifd += struct.pack(">HHI4s", 0xB000, 7, 4, b"0100")
    ifd += struct.pack(">HHII", 0xB001, 4, 1, 2)
    ifd += struct.pack(">HHII", 0xB002, 7, 32, inizio_voci)
    ifd += struct.pack(">I", 0)
    return b"MPF\0" + b"MM\0*" + struct.pack(">I", 8) + ifd + voci


def con_mappa(base: bytes, mappa: bytes, iso: bytes) -> bytes:
    seconda = mappa[:2] + _segmento(0xE2, ISO + iso) + mappa[2:]
    app, altri, sos = _pezzi_della_testa(base)
    testa = base[:2] + b"".join(app) + _segmento(0xE2, ISO + iso[:4]) + b"".join(altri)
    lungo_mpf = len(_segmento(0xE2, _mpf(0, 0, 0)))
    prima = len(testa) + lungo_mpf + len(base) - sos
    tiff = len(testa) + 8
    finita = testa + _segmento(0xE2, _mpf(prima, len(seconda), prima - tiff)) + base[sos:]
    if len(finita) != prima:
        raise ValueError("misura sbagliata")
    return finita + seconda


def _apple_in_iso(pixel: np.ndarray, stops: float, misura: tuple[int, int]) -> Image.Image:
    grande = Image.fromarray(pixel).resize(misura, Image.Resampling.BILINEAR)
    luce = rec709_in_luce(np.asarray(grande).astype(np.float32) / 255.0)
    altezza = 2.0 ** stops
    guadagno = 1.0 + (altezza - 1.0) * luce
    passo = np.log2(guadagno) / stops
    return Image.fromarray(np.clip(np.rint(passo * 255.0), 0, 255).astype(np.uint8), "L")


def in_hdr(percorso, base: Image.Image) -> bytes | None:
    try:
        testa = lettura.intestazione(percorso)
        try:
            formato = testa.format
            exif = testa.getexif()
            orientamento = exif.get(ORIENTAMENTO_EXIF, 1)
        finally:
            testa.close()
        if formato != "HEIF":
            return None
        dati = hs._byte_di(percorso)
        heif = hs.leggi(dati)
        icc = base.info.get("icc_profile")
        altro = {"icc_profile": icc} if icc else {}
        trovata = _mappa_iso(heif)
        if trovata is not None:
            mappa, iso = trovata
            mappa = _gira(mappa, heif)
            if mappa is None:
                return None
            mappa = _orienta(mappa, orientamento)
        else:
            apple = _mappa_apple(dati, exif)
            if apple is None:
                return None
            pixel, stops = apple
            girata = _gira(Image.fromarray(pixel), heif)
            if girata is None:
                return None
            girata = _orienta(girata, orientamento)
            if not _stessa_forma(girata, base.size):
                return None
            mappa = _apple_in_iso(np.asarray(girata), stops, base.size)
            iso = _metadati_iso_apple(stops)
        if not _stessa_forma(mappa, base.size):
            return None
        base_rgb = base if base.mode == "RGB" else base.convert("RGB")
        return con_mappa(_jpeg(base_rgb, QUALITA_BASE, **altro), _jpeg(mappa, QUALITA_MAPPA), iso)
    except Exception as errore:
        registro.avviso("hdr_foto.senza_mappa", motivo=registro.tipo_di(errore))
        return None


def prova_della_luce() -> tuple[bytes, bytes]:
    misura = (LATO_DELLA_PROVA, LATO_DELLA_PROVA)
    bianco = _jpeg(Image.new("RGB", misura, (255, 255, 255)), QUALITA_BASE)
    piena = _jpeg(Image.new("L", misura, 255), QUALITA_MAPPA)
    return bianco, con_mappa(bianco, piena, _metadati_iso_apple(STOP_DELLA_PROVA))
