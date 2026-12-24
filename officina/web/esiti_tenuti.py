from __future__ import annotations

import base64
import binascii
import hashlib
import json
import zlib

from officina.archivio import accesso

MISURA = "1"
PRECISO = 10000
STUDIO = "studio"
COME = "come"


def _semplice(valore):
    if isinstance(valore, (bytes, bytearray, memoryview)):
        return hashlib.sha256(bytes(valore)).hexdigest()
    if isinstance(valore, dict):
        return sorted([str(k), _semplice(v)] for k, v in valore.items())
    if isinstance(valore, (list, tuple)):
        return [_semplice(v) for v in valore]
    if valore is None or isinstance(valore, (bool, int, float, str)):
        return valore
    raise TypeError(type(valore).__name__)


def firma(risposte: dict[int, bytes], tenute: list[int], nascoste: list[int], tratti: list,
          opzioni: dict | None) -> str | None:
    try:
        testo = json.dumps([
            MISURA, _semplice(risposte), _semplice(tenute), _semplice(nascoste),
            [[t.da, t.inizio, t.fine, list(t.guide)] for t in tratti], _semplice(opzioni or {})])
    except TypeError:
        return None
    return hashlib.sha256(testo.encode("utf-8")).hexdigest()


def firma_dei_dati(*dati) -> str | None:
    try:
        testo = json.dumps([MISURA, _semplice(dati)])
    except TypeError:
        return None
    return hashlib.sha256(testo.encode("utf-8")).hexdigest()


def _chiave(file_id: int, chiave: int, modo: str) -> str:
    return f"{accesso.SOLO_NUMERI_DELLE_PROVE}{int(file_id)}:{int(chiave)}:{modo}"


def _stretto(uno: dict) -> list[int]:
    if not uno["c_e"]:
        return [int(uno["inventato"])]
    return [int(uno["trovato"]), *(round(uno[k] * PRECISO) for k in ("iou", "troppo", "manca"))]


def _largo(numeri: list[int]) -> dict:
    if len(numeri) == 1:
        return {"c_e": False, "inventato": bool(numeri[0])}
    trovato, iou, troppo, manca = numeri
    return {"c_e": True, "iou": iou / PRECISO, "trovato": bool(trovato),
            "troppo": troppo / PRECISO, "manca": manca / PRECISO}


def tieni(archivio, file_id: int, chiave: int, modo: str, segno: str | None,
          esiti: dict[int, dict], altro: dict | None = None) -> None:
    if segno is None:
        return
    dati = json.dumps([segno, [_stretto(esiti[n]) for n in range(len(esiti))], altro or {}],
                      separators=(",", ":")).encode("utf-8")
    archivio.imposta(_chiave(file_id, chiave, modo),
                     base64.b64encode(zlib.compress(dati, 9)).decode("ascii"))


def pezzo(modo: str, da: int) -> str:
    return f"{modo}#{int(da)}"


def butta_i_pezzi(archivio, file_id: int, chiave: int, modo: str) -> None:
    inizio = _chiave(file_id, chiave, f"{modo}#")
    with archivio.scrittura() as connessione:
        connessione.execute("DELETE FROM impostazioni WHERE substr(chiave, 1, ?) = ?",
                            (len(inizio), inizio))


def tieni_i_dati(archivio, file_id: int, chiave: int, quali: str, segno: str | None,
                 dati) -> None:
    if segno is None:
        return
    testo = json.dumps([MISURA, segno, dati], separators=(",", ":")).encode("utf-8")
    archivio.imposta(_chiave(file_id, chiave, quali),
                     base64.b64encode(zlib.compress(testo, 9)).decode("ascii"))


def prendi_i_dati(archivio, file_id: int, chiave: int, quali: str, segno: str | None):
    testo = archivio.impostazione(_chiave(file_id, chiave, quali)) if segno else None
    if not testo:
        return None
    try:
        misura, letto, dati = json.loads(zlib.decompress(base64.b64decode(testo)))
    except (binascii.Error, zlib.error, TypeError, ValueError):
        return None
    return dati if (misura, letto) == (MISURA, segno) else None


def tieni_lo_studio(archivio, file_id: int, chiave: int, segno: str | None, spec: dict) -> None:
    tieni_i_dati(archivio, file_id, chiave, STUDIO, segno, {
        **spec, "pesi": base64.b64encode(spec["pesi"]).decode("ascii")})


def prendi_lo_studio(archivio, file_id: int, chiave: int, segno: str | None) -> dict | None:
    dati = prendi_i_dati(archivio, file_id, chiave, STUDIO, segno)
    try:
        return dati and {**dati, "pesi": base64.b64decode(dati["pesi"])}
    except (binascii.Error, KeyError, TypeError, ValueError):
        return None


def prendi(archivio, file_id: int, chiave: int, modo: str, segno: str | None,
           quanti: int) -> tuple[dict[int, dict], dict] | None:
    testo = archivio.impostazione(_chiave(file_id, chiave, modo)) if segno else None
    if not testo:
        return None
    try:
        letto, esiti, altro = json.loads(zlib.decompress(base64.b64decode(testo)))
        if letto != segno or len(esiti) != quanti:
            return None
        return {n: _largo(uno) for n, uno in enumerate(esiti)}, altro
    except (binascii.Error, zlib.error, KeyError, TypeError, ValueError):
        return None
