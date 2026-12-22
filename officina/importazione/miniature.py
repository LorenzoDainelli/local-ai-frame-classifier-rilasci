from __future__ import annotations

import io
import json
import sqlite3
import threading
import time
from collections import OrderedDict
from pathlib import Path

from PIL import Image

from officina import registro
from officina.archivio.accesso import Archivio
from officina.errori import FileNonLeggibile
from officina.immagini import colori_video, consegna, fotogrammi, lettura
from officina.importazione import quicktime
from officina.modello import file_media
from officina.sicuro.cache_cifrata import CHIUSA
from officina.sicuro.dall_archivio import DallArchivio

RICETTA_DEI_VIDEO = "chiara:colori:finestra"
LATO_DEI_FOTOGRAMMI_TENUTI = 480

COLORI_TENUTI = 256

_colori_appena_fatti: OrderedDict[str, str | None] = OrderedDict()
_lucchetto_dei_colori = threading.Lock()


def _tieni_il_colore(nome: str, dati: bytes) -> None:
    colore = colore_di(dati)
    with _lucchetto_dei_colori:
        _colori_appena_fatti[nome] = colore
        while len(_colori_appena_fatti) > COLORI_TENUTI:
            _colori_appena_fatti.popitem(last=False)


def _colore_appena_fatto(nome: str) -> tuple[bool, str | None]:
    with _lucchetto_dei_colori:
        if nome in _colori_appena_fatti:
            return True, _colori_appena_fatti.pop(nome)
    return False, None


def formato_in_cache() -> tuple[str, str]:
    return ("avif", "AVIF") if consegna.capacita()["avif"] else ("jpg", "JPEG")


def fai(archivio: Archivio, impronta: str, percorso: Path, genere: str,
        lato: int = 640, intera: Image.Image | None = None) -> str | None:
    coda, formato = formato_in_cache()
    nome = archivio.nome_miniatura(impronta if genere == "immagine" else
                                   f"{quicktime.col_verso(percorso, impronta)}:{RICETTA_DEI_VIDEO}",
                                   lato, coda)

    if archivio.c_e_miniatura(nome):
        return nome
    if archivio.cache_delle_miniature()[0] == CHIUSA:
        return None

    if genere == "immagine" and intera is not None:
        immagine = lettura.ridotta(intera, lato)
    elif genere == "immagine":
        immagine = lettura.copia_di_lavoro(percorso, lato)
    else:
        immagine = fotogrammi.copertina(percorso, lato, scansa_il_buio=True,
                                        resa=colori_video.FINESTRA)
        if immagine is None:
            return None
        immagine.thumbnail((lato, lato), Image.Resampling.LANCZOS)

    appoggio = io.BytesIO()
    if immagine.mode not in ("RGB", "L"):
        immagine = immagine.convert("RGB")
    if formato == "AVIF":
        immagine.save(appoggio, "AVIF", quality=72)
    else:
        immagine.save(appoggio, "JPEG", quality=84, optimize=True)

    if archivio.scrivi_miniatura(nome, appoggio.getvalue()) is None:
        return None
    _tieni_il_colore(nome, appoggio.getvalue())
    return nome


def nome_copertina_grande(archivio: Archivio, impronta: str) -> str:
    coda, _ = formato_in_cache()
    return archivio.nome_miniatura(f"{impronta}:{RICETTA_DEI_VIDEO}:primo",
                                   consegna.LATO_PER_GUARDARE, coda)


def copertina_grande(archivio: Archivio, impronta: str,
                     percorso: Path) -> tuple[bytes, str] | None:
    if archivio.cache_delle_miniature()[0] == CHIUSA:
        return None
    nome = nome_copertina_grande(archivio, impronta)
    dati = archivio.leggi_miniatura(nome)
    if dati:
        return dati, "image/avif" if nome.endswith(".avif") else "image/jpeg"
    immagine = fotogrammi.uno(percorso, 0, None, consegna.LATO_PER_GUARDARE,
                              colori_video.FINESTRA)
    if immagine is None:
        return None
    fatta = consegna.da_immagine(immagine)
    archivio.scrivi_miniatura(nome, fatta[0])
    return fatta


def nome_del_fotogramma(archivio: Archivio, impronta: str, numero: int, istante: int,
                        lato: int) -> str:
    coda, _ = formato_in_cache()
    return archivio.nome_miniatura(f"{impronta}:{RICETTA_DEI_VIDEO}:{numero}:{istante}",
                                   lato, coda)


def fotogramma_tenuto(archivio: Archivio, impronta: str, percorso: Path, numero: int,
                      istante: int, lato: int) -> tuple[bytes, str] | None:
    if lato > LATO_DEI_FOTOGRAMMI_TENUTI or archivio.cache_delle_miniature()[0] == CHIUSA:
        return None
    nome = nome_del_fotogramma(archivio, impronta, numero, istante, lato)
    dati = archivio.leggi_miniatura(nome)
    if dati:
        return dati, "image/avif" if nome.endswith(".avif") else "image/jpeg"
    immagine = fotogrammi.uno(percorso, numero, istante or None, lato, colori_video.FINESTRA)
    if immagine is None:
        return None
    fatta = consegna.da_immagine(immagine)
    archivio.scrivi_miniatura(nome, fatta[0])
    return fatta


def per_file(archivio: Archivio, riga: sqlite3.Row, lato: int = 640, *,
             anche_dall_archivio: bool = False,
             con_la_copertina: bool = False) -> str | None:
    if archivio.cache_delle_miniature()[0] == CHIUSA:
        return None
    with archivio.lettura() as connessione:
        percorso, migliorata = file_media.da_mostrare(
            connessione, riga["id"], anche_dall_archivio=anche_dall_archivio)
    if percorso is None or (isinstance(percorso, DallArchivio) and percorso.diversa):
        return None
    try:
        nome = fai(archivio, migliorata or riga["impronta"], percorso, riga["genere"],
                   lato)
    except FileNonLeggibile:
        registro.avviso("miniature.fallita", genere=riga["genere"])
        return None
    if nome:
        trovato, colore = _colore_appena_fatto(nome)
        if not trovato:
            dati = archivio.leggi_miniatura(nome)
            colore = colore_di(dati) if dati else None
        with archivio.scrittura() as connessione:
            file_media.imposta_miniatura(connessione, riga["id"], nome, colore)
    if con_la_copertina and riga["genere"] == "video":
        impronta = migliorata or (percorso.blake2b if isinstance(percorso, DallArchivio)
                                  else riga["impronta"])
        try:
            copertina_grande(archivio, quicktime.col_verso(percorso, impronta), percorso)
        except FileNonLeggibile:
            registro.avviso("miniature.copertina_non_fatta")
    return nome


def colore_di(dati: bytes) -> str | None:
    try:
        with Image.open(io.BytesIO(dati), formats=lettura.formati_aperti()) as immagine:
            immagine.draft("RGB", (32, 32))
            medio = immagine.convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    except Exception:
        return None
    return "#%02x%02x%02x" % tuple(medio[:3])


def colora(archivio: Archivio, file_ids: list[int], secondi: float = 0.15) -> dict[int, str]:
    numeri = sorted({int(n) for n in file_ids if n})
    if not numeri:
        return {}
    with archivio.lettura() as connessione:
        righe = connessione.execute(
            "SELECT id, miniatura FROM file_media WHERE id IN (SELECT value FROM json_each(?)) "
            "AND colore IS NULL AND miniatura IS NOT NULL", (json.dumps(numeri),)).fetchall()
    fine = time.monotonic() + secondi
    fatti: dict[int, str] = {}
    visto = archivio.cache_delle_miniature() if righe else None
    for riga in righe:
        if time.monotonic() > fine:
            break
        dati = archivio.leggi_miniatura(riga["miniatura"], visto)
        colore = colore_di(dati) if dati else None
        if colore:
            fatti[riga["id"]] = colore
    if fatti:
        threading.Thread(target=_scrivi_i_colori, args=(archivio, dict(fatti)),
                         daemon=True).start()
    return fatti


def _scrivi_i_colori(archivio: Archivio, fatti: dict[int, str]) -> None:
    try:
        with archivio.scrittura() as connessione:
            connessione.executemany("UPDATE file_media SET colore = ? WHERE id = ?",
                                    [(c, n) for n, c in fatti.items()])
    except Exception as guasto:
        registro.errore("miniature.colori_non_scritti", **registro.dove_si_e_rotto(guasto))


def rigenera_mancanti(archivio: Archivio, lato: int = 640, quante: int = 500) -> int:
    fatte = 0
    with archivio.lettura() as connessione:
        righe = file_media.senza_miniatura(connessione, quante)
    for riga in righe:
        if per_file(archivio, riga, lato):
            fatte += 1
    registro.evento("miniature.rigenerate", quante=fatte)
    return fatte
