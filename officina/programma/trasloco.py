from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from officina import registro
from officina.programma import carta

SEGNO = "spostamento"
RINOMINA = "rinomina"
PERCORSI = "percorsi"
TESTI = (".json", ".txt")
MASSIMO_TESTO = 5 * 1024 * 1024
NON_SI_GUARDANO = {"modelli", "copie"}
CASA = "casa"
TENTATIVI = 12
ATTESA = 0.25


def _varianti(da: Path, a: Path) -> list[list[str]]:
    coppie: list[list[str]] = []
    for vecchio in (str(da),):
        for separatore in ("\\", "/"):
            v = vecchio.replace("\\", separatore).replace("/", separatore)
            n = str(a).replace("\\", separatore).replace("/", separatore)
            for coppia in ([v + separatore, n + separatore],
                           [json.dumps(v + separatore)[1:-1], json.dumps(n + separatore)[1:-1]]):
                if coppia not in coppie:
                    coppie.append(coppia)
    return coppie


def _uguali(da: Path, a: Path) -> list[list[str]]:
    return [[str(da), str(a)], [da.as_posix(), a.as_posix()]]


def _perche_no(da: Path, a: Path, vecchia_risponde: Callable[[], bool]) -> str:
    if os.environ.get("OFFICINA_ARCHIVIO"):
        return "archivio_scelto_a_mano"
    dati = carta.cartella_dati()
    if dati is None or os.path.normcase(str(dati)) != os.path.normcase(str(da.resolve())):
        return "non_e_la_cartella_vecchia"
    if not da.is_dir():
        return "manca_la_cartella_vecchia"
    if a.exists() and any(a.iterdir()):
        return "la_nuova_non_e_vuota"
    a.parent.mkdir(parents=True, exist_ok=True)
    if os.stat(da).st_dev != os.stat(a.parent).st_dev:
        return "dischi_diversi"
    if vecchia_risponde():
        return "versione_vecchia_aperta"
    return ""


def _riscrivi(testo: str, coppie: list[list[str]], uguali: list[list[str]]) -> str:
    for vecchio, nuovo in uguali:
        if testo == vecchio:
            return nuovo
    for vecchio, nuovo in coppie:
        testo = testo.replace(vecchio, nuovo)
    return testo


def _riscrivi_la_carta(coppie, uguali) -> None:
    def dentro(valore):
        if isinstance(valore, str):
            return _riscrivi(valore, coppie, uguali)
        if isinstance(valore, list):
            return [dentro(v) for v in valore]
        if isinstance(valore, dict):
            return {k: dentro(v) for k, v in valore.items()}
        return valore

    scritta = carta.leggi()
    rifatta = {k: (v if k == SEGNO else dentro(v)) for k, v in scritta.items()}
    if rifatta != scritta:
        carta.scrivi(rifatta)


def _riscrivi_i_file(radice: Path, coppie, uguali) -> int:
    cambiati = 0
    della_carta = Path(radice) / carta.FILE_CARTA
    for cartella, sotto, file in os.walk(radice):
        sotto[:] = [s for s in sotto if not (Path(cartella) == radice and s in NON_SI_GUARDANO)]
        for nome in file:
            percorso = Path(cartella) / nome
            if percorso.suffix.lower() not in TESTI or percorso == della_carta:
                continue
            try:
                if percorso.stat().st_size > MASSIMO_TESTO:
                    continue
                testo = percorso.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            nuovo = _riscrivi(testo, coppie, uguali)
            if nuovo == testo:
                continue
            provvisorio = percorso.with_name(percorso.name + ".trasloco")
            provvisorio.write_text(nuovo, encoding="utf-8")
            os.replace(provvisorio, percorso)
            cambiati += 1
    return cambiati


def _dopo_la_rinomina(segno: dict) -> None:
    a = Path(segno["a"])
    if segno.get(CASA):
        file = _dopo_la_casa(a, segno)
    else:
        carta.aggiorna(cartella_dati=str(a), **{SEGNO: {**segno, "fase": PERCORSI}})
        file = _riscrivi_i_file(a, segno["coppie"], segno["uguali"])
        _riscrivi_la_carta(segno["coppie"], segno["uguali"])
    registro.evento("trasloco.fatto", file=file)


def _dopo_la_casa(a: Path, segno: dict) -> int:
    _riscrivi_la_carta(segno["coppie"], segno["uguali"])
    dati = carta.cartella_dati()
    con_i_dati = dati is not None and dati.is_relative_to(a) and dati.is_dir()
    file = _riscrivi_i_file(dati, segno["coppie"], segno["uguali"]) if con_i_dati else 0
    carta.aggiorna(**{SEGNO: {**segno, "fase": PERCORSI} if con_i_dati else None})
    return file


def rinomina_la_casa(tentativi: int = TENTATIVI) -> str:
    if os.environ.get("OFFICINA_CASA_PROGRAMMA"):
        return "casa_scelta_a_mano"
    a, da = carta.case_possibili()
    segno = carta.leggi().get(SEGNO)
    if segno and not (segno.get(CASA) and segno.get("fase") == RINOMINA):
        return "prima_finisce_l_altro"
    if segno:
        _riprendi(segno)
        if not da.is_dir():
            return "ripreso"
    if carta.casa() != da or not da.is_dir():
        return "niente_da_rinominare"
    if a.exists() and (not a.is_dir() or any(a.iterdir())):
        return "la_nuova_non_e_vuota"
    da = da.resolve()
    segno = {CASA: True, "da": str(da), "a": str(a), "fase": RINOMINA,
             "coppie": _varianti(da, a), "uguali": _uguali(da, a)}
    carta.aggiorna(**{SEGNO: segno})
    if not _rinomina(da, a, tentativi):
        carta.aggiorna(**{SEGNO: None})
        return "file_aperto"
    _dopo_la_rinomina(segno)
    return "fatto"


def _rinomina(da: Path, a: Path, tentativi: int) -> bool:
    for giro in range(tentativi):
        try:
            if a.exists():
                a.rmdir()
            os.rename(da, a)
            return True
        except OSError:
            if giro + 1 < tentativi:
                time.sleep(ATTESA)
    return False


@contextlib.contextmanager
def _con_la_casa(casa: Path):
    prima = os.environ.get("OFFICINA_CASA_PROGRAMMA")
    os.environ["OFFICINA_CASA_PROGRAMMA"] = str(casa)
    try:
        yield
    finally:
        if prima is None:
            os.environ.pop("OFFICINA_CASA_PROGRAMMA", None)
        else:
            os.environ["OFFICINA_CASA_PROGRAMMA"] = prima


def rinomina_la_prova(da: Path, a: Path, firma: Callable[[Path], None],
                      tentativi: int = TENTATIVI) -> bool:
    segno = {CASA: True, "da": str(da), "a": str(a), "fase": RINOMINA,
             "coppie": _varianti(da, a), "uguali": _uguali(da, a)}
    with _con_la_casa(da):
        carta.aggiorna(**{SEGNO: segno})
        if not _rinomina(da, a, tentativi):
            carta.aggiorna(**{SEGNO: None})
            return False
    finisci_la_prova(a, firma)
    return True


def finisci_la_prova(a: Path, firma: Callable[[Path], None]) -> None:
    with _con_la_casa(a):
        segno = carta.leggi().get(SEGNO)
        if not segno or not segno.get(CASA) or segno.get("fase") != RINOMINA:
            return
        _riscrivi_i_file(a, segno["coppie"], segno["uguali"])
        firma(a)
        carta.aggiorna(**{SEGNO: {**segno, "fase": PERCORSI}})


def _riprendi(segno: dict) -> None:
    da, a = Path(segno["da"]), Path(segno["a"])
    if segno.get("fase") == PERCORSI:
        return
    if a.is_dir() and not da.exists():
        _dopo_la_rinomina(segno)
        registro.evento("trasloco.ripreso")
        return
    carta.aggiorna(**{SEGNO: None})
    registro.evento("trasloco.lasciato", c_e_la_vecchia=da.exists(), c_e_la_nuova=a.exists())


def sposta_se_serve(vecchia_risponde: Callable[[], bool]) -> str:
    segno = carta.leggi().get(SEGNO)
    if segno:
        _riprendi(segno)
        return "ripreso"
    da = carta.cartella_della_versione_1()
    a = carta.cartella_dati_nuova()
    perche = _perche_no(da, a, vecchia_risponde)
    if perche:
        if perche != "non_e_la_cartella_vecchia":
            registro.evento("trasloco.non_fatto", perche=registro.Parola(perche))
        return perche
    da = da.resolve()
    segno = {"da": str(da), "a": str(a), "fase": RINOMINA,
             "coppie": _varianti(da, a), "uguali": _uguali(da, a)}
    carta.aggiorna(**{SEGNO: segno})
    try:
        if a.exists():
            a.rmdir()
        os.rename(da, a)
    except OSError as errore:
        carta.aggiorna(**{SEGNO: None})
        registro.evento("trasloco.non_fatto", perche=registro.Parola("file_aperto"),
                        numero=int(getattr(errore, "winerror", None) or errore.errno or 0))
        return "file_aperto"
    _dopo_la_rinomina(segno)
    return "fatto"


def _colonne_di_testo(connessione: sqlite3.Connection) -> dict[str, list[str]]:
    trovate: dict[str, list[str]] = {}
    for (tabella,) in connessione.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").fetchall():
        for colonna in connessione.execute(f'PRAGMA table_info("{tabella}")').fetchall():
            tipo = (colonna[2] or "").upper()
            if tipo == "" or "TEXT" in tipo or "CHAR" in tipo or "CLOB" in tipo:
                trovate.setdefault(tabella, []).append(colonna[1])
    return trovate


def _una_colonna(colonna: str, segno: dict) -> tuple[str, str, list]:
    c = f'"{colonna}"'
    nuovo, valori = c, []
    for vecchio, rifatto in segno["coppie"]:
        nuovo = f"replace({nuovo}, ?, ?)"
        valori += [vecchio, rifatto]
    casi, valori_casi = "", []
    for vecchio, rifatto in segno["uguali"]:
        casi += f" WHEN {c} = ? THEN ?"
        valori_casi += [vecchio, rifatto]
    espressione = f"CASE WHEN typeof({c}) <> 'text' THEN {c}{casi} ELSE {nuovo} END"
    condizioni = [f"{c} = ?" for _ in segno["uguali"]] + [f"instr({c}, ?) > 0" for _ in segno["coppie"]]
    valori_dove = [v for v, _ in segno["uguali"]] + [v for v, _ in segno["coppie"]]
    dove = f"(typeof({c}) = 'text' AND ({' OR '.join(condizioni)}))"
    return f"{c} = {espressione}", dove, [valori_casi + valori, valori_dove]


def da_sistemare(radice: Path) -> bool:
    segno = carta.leggi().get(SEGNO)
    if not segno or segno.get("fase") != PERCORSI:
        return False
    return Path(radice).resolve().is_relative_to(Path(segno["a"]).resolve())


def sistema_il_database(connessione: sqlite3.Connection, radice: Path) -> int:
    if not da_sistemare(radice):
        return 0
    segno = carta.leggi()[SEGNO]
    cambiate = 0
    with connessione:
        for tabella, colonne in _colonne_di_testo(connessione).items():
            pezzi = [_una_colonna(colonna, segno) for colonna in colonne]
            insieme = ", ".join(p[0] for p in pezzi)
            dove = " OR ".join(p[1] for p in pezzi)
            valori = [v for p in pezzi for v in p[2][0]] + [v for p in pezzi for v in p[2][1]]
            cambiate += connessione.execute(
                f'UPDATE "{tabella}" SET {insieme} WHERE {dove}', valori).rowcount
    carta.aggiorna(**{SEGNO: None})
    registro.evento("trasloco.database", righe=cambiate)
    return cambiate
