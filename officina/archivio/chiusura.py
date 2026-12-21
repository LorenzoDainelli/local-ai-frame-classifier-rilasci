from __future__ import annotations

import copy
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from officina import registro
from officina.archivio import motore
from officina.impostazioni import Posizione

SEGNO = "aperto.segno"
ESITO = "dopo-la-chiusura.json"
SANO = "sano"
ROVINATO = "rovinato"
QUANTI_DIFETTI = 20
TOLLERANZA_ACCENSIONE = 5.0
TENTATIVI = 10
PAUSA = 0.2
PROVVISORIO = re.compile(r"\.\d+(\.\d+)?\.tmp$")


def _segno(dove: Posizione) -> Path:
    return dove.radice / SEGNO


def _esito(dove: Posizione) -> Path:
    return dove.radice / ESITO


def _acceso_dal() -> float | None:
    try:
        import psutil

        return float(psutil.boot_time())
    except Exception:
        return None


def _vivo(pid: int) -> bool:
    if pid == os.getpid():
        return True
    try:
        import psutil

        return bool(psutil.pid_exists(pid))
    except Exception:
        return False


def era_aperto(dove: Posizione) -> bool:
    try:
        scritto = json.loads(_segno(dove).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    if not isinstance(scritto, dict):
        return True
    pid = scritto.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool):
        return True
    if pid == os.getpid():
        return False
    allora, adesso = scritto.get("acceso_dal"), _acceso_dal()
    if isinstance(allora, (int, float)) and adesso is not None:
        if abs(float(allora) - adesso) > TOLLERANZA_ACCENSIONE:
            return True
    return not _vivo(pid)


def di_un_altro(dove: Posizione) -> bool:
    try:
        scritto = json.loads(_segno(dove).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    pid = scritto.get("pid") if isinstance(scritto, dict) else None
    if not isinstance(pid, int) or isinstance(pid, bool) or pid == os.getpid():
        return False
    return not era_aperto(dove)


def segna_aperto(dove: Posizione) -> None:
    if di_un_altro(dove):
        return
    provvisorio = _segno(dove).with_name(SEGNO + ".nuovo")
    provvisorio.write_text(json.dumps({"pid": os.getpid(), "acceso_dal": _acceso_dal()}),
                           encoding="utf-8")
    os.replace(provvisorio, _segno(dove))


FASI = {
    "lavori": "fermavo i lavori in corso",
    "sicuro": "chiudevo l'Archivio sicuro",
    "statistiche": "aggiornavo le statistiche del database",
    "copia": "facevo e controllavo la copia di chiusura",
    "database": "chiudevo il database",
}


def segna_la_fase(dove: Posizione, fase: str) -> None:
    if fase not in FASI or di_un_altro(dove):
        return
    try:
        scritto = json.loads(_segno(dove).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(scritto, dict) or scritto.get("pid") != os.getpid():
        return
    adesso = datetime.now(timezone.utc).timestamp()
    scritto["fase"] = fase
    scritto["fase_dal"] = adesso
    scritto.setdefault("chiusura_dal", adesso)
    provvisorio = _segno(dove).with_name(SEGNO + ".nuovo")
    try:
        provvisorio.write_text(json.dumps(scritto), encoding="utf-8")
        os.replace(provvisorio, _segno(dove))
    except OSError:
        registro.errore("chiusura.fase_non_segnata")


def ultima_fase(dove: Posizione) -> dict | None:
    try:
        scritto = json.loads(_segno(dove).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(scritto, dict) or scritto.get("fase") not in FASI:
        return None
    inizio = scritto.get("chiusura_dal")
    fase_dal = scritto.get("fase_dal")
    if not isinstance(inizio, (int, float)) or not isinstance(fase_dal, (int, float)):
        return {"fase": scritto["fase"]}
    return {"fase": scritto["fase"], "secondi": max(0, round(fase_dal - inizio))}


def segna_chiuso(dove: Posizione) -> None:
    if di_un_altro(dove):
        return
    for volta in range(TENTATIVI):
        try:
            _segno(dove).unlink(missing_ok=True)
            return
        except PermissionError:
            if volta == TENTATIVI - 1:
                raise
            time.sleep(PAUSA)


def _cartelle_del_programma(dove: Posizione) -> tuple[Path, ...]:
    return (dove.miniature, dove.stanze, dove.superfici, dove.aiuti, dove.imparato,
            dove.profili)


def togli_i_provvisori(dove: Posizione) -> int:
    tolti = 0
    for cartella in _cartelle_del_programma(dove):
        if not cartella.is_dir():
            continue
        for resto in cartella.rglob("*.tmp"):
            if not PROVVISORIO.search(resto.name) or not resto.is_file():
                continue
            try:
                resto.unlink()
            except OSError:
                registro.errore("chiusura.provvisorio_non_tolto")
                continue
            tolti += 1
    return tolti


def _difetti(connessione: sqlite3.Connection) -> list[str]:
    try:
        righe = connessione.execute(f"PRAGMA integrity_check({QUANTI_DIFETTI})").fetchall()
    except motore.DatabaseError as guasto:
        return [type(guasto).__name__]
    detti = [str(riga[0]) for riga in righe]
    return [] if detti == ["ok"] else detti


def _legami_rotti(connessione: sqlite3.Connection) -> int:
    try:
        return len(connessione.execute("PRAGMA foreign_key_check").fetchall())
    except motore.DatabaseError:
        return -1


def controlla(connessione: sqlite3.Connection, dove: Posizione,
              fase: dict | None = None) -> dict:
    difetti = _difetti(connessione)
    legami = 0 if difetti else _legami_rotti(connessione)
    try:
        provvisori = togli_i_provvisori(dove)
    except OSError:
        registro.errore("chiusura.provvisori_non_guardati")
        provvisori = 0
    sano = not difetti and legami == 0
    esito = {"quando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "archivio": SANO if sano else ROVINATO, "difetti": len(difetti),
             "legami_rotti": max(legami, 0), "provvisori": provvisori, "visto": False}
    if fase:
        esito["fase"] = FASI[fase["fase"]]
        if "secondi" in fase:
            esito["fase_dopo"] = fase["secondi"]
    if sano:
        registro.avviso("chiusura.di_colpo_tutto_a_posto", provvisori=provvisori)
    else:
        registro.errore("chiusura.di_colpo_archivio_rovinato", difetti=len(difetti),
                        legami_rotti=max(legami, 0))
    scrivi(dove, esito)
    return esito


def scrivi(dove: Posizione, esito: dict) -> None:
    provvisorio = _esito(dove).with_name(ESITO + ".nuovo")
    provvisorio.write_text(json.dumps(esito), encoding="utf-8")
    os.replace(provvisorio, _esito(dove))


_esito_letto: list = [None, None]


def _leggi_l_esito(file: Path) -> dict | None:
    stato = os.stat(file)
    segno = (str(file), stato.st_ino, stato.st_mtime_ns, stato.st_size)
    if _esito_letto[0] != segno:
        _esito_letto[1] = json.loads(file.read_text(encoding="utf-8"))
        _esito_letto[0] = segno
    return copy.deepcopy(_esito_letto[1])


def da_dire(dove: Posizione) -> dict | None:
    try:
        esito = _leggi_l_esito(_esito(dove))
    except (OSError, ValueError):
        return None
    if not isinstance(esito, dict) or esito.get("archivio") not in (SANO, ROVINATO):
        return None
    if esito.get("visto") and esito["archivio"] == SANO:
        return None
    return esito


def visto(dove: Posizione) -> None:
    esito = da_dire(dove)
    if esito is None or esito["archivio"] != SANO:
        return
    scrivi(dove, {**esito, "visto": True})
