from __future__ import annotations

import json
import shutil
import threading
import time

from officina import modelli_in_casa
from officina.archivio import copie, memoria
from officina.archivio.database import tutti, uno
from officina.doppioni import decisioni as doppioni_decisioni
from officina.modello import salute_file
from officina.modello.segnalazioni import ANCORA_CON_UN_FILE, NON_SI_APRE
from officina.prova import SPAZIO_CHE_SERVE
from officina.web import vista

DOPPIONI = "doppioni"
ROVINATI = "rovinati"
NON_TROVATI = "non-trovati"
MESSI_DA_PARTE = "messi-da-parte"
NON_IMPORTATI = "non-importati"
DATA_INDOVINATA = "data-indovinata"
SENZA_DATA = "senza-data"
SCHERMATE = "schermate"
COPPIE = "coppie"
STESSO_FILE = "stesso-file"
COPIA = "copia"
MODELLI = "modelli"
SPAZIO = "spazio"

ORDINE = (DOPPIONI, SENZA_DATA, ROVINATI, DATA_INDOVINATA, SCHERMATE,
          MESSI_DA_PARTE, NON_TROVATI, COPPIE, STESSO_FILE,
          COPIA, SPAZIO, NON_IMPORTATI, MODELLI)

DA_SCEGLIERE = (SENZA_DATA, DATA_INDOVINATA, SCHERMATE)
CON_ELENCO = (*DA_SCEGLIERE, ROVINATI, NON_TROVATI, MESSI_DA_PARTE, NON_IMPORTATI,
              COPPIE, STESSO_FILE)
SEGNALAZIONI = {COPPIE: "coppia_incerta", STESSO_FILE: "doppione_percorso"}

_QUALI_SCATTI = {
    SENZA_DATA: (
        "SELECT s.id FROM scatti s WHERE s.fuori_archivio = 0 AND +s.evidenziato = 0 "
        "AND s.data_locale IS NULL AND NOT EXISTS (SELECT 1 FROM segnalazioni g "
        "WHERE g.scatto_id = s.id AND g.tipo = 'senza_data' AND g.risolta = 1)"),
    SCHERMATE: (
        "SELECT s.id FROM scatti s WHERE s.fuori_archivio = 0 AND +s.evidenziato = 0 "
        "AND s.sembra_schermata = 1 AND NOT EXISTS (SELECT 1 FROM segnalazioni g "
        "WHERE g.scatto_id = s.id AND g.tipo = 'schermata' AND g.risolta = 1)"),
    DATA_INDOVINATA: (
        "SELECT s.id FROM scatti s WHERE s.fuori_archivio = 0 AND +s.evidenziato = 0 "
        "AND s.origine_data IN ('nome', 'file')"),
}
_ROVINATI = ("SELECT p.id FROM salute_file s JOIN percorsi p "
             "ON s.percorso_id = p.id AND s.file_id = p.file_id AND s.percorso = p.percorso "
             "WHERE s.esito IN ('rovinato', 'cambiato') "
             "AND (s.dettaglio IS NULL OR s.dettaglio != ?)")
_SPARITI = ("SELECT p.file_id FROM percorsi p WHERE p.presente = 0 AND NOT EXISTS (SELECT 1 FROM percorsi q "
            "WHERE q.file_id = p.file_id AND q.presente = 1)")
_SEGNALATI = "SELECT g.file_id FROM segnalazioni g WHERE g.tipo = ? AND g.risolta = 0"
_CHE_NON_SI_APRONO = _SEGNALATI + ANCORA_CON_UN_FILE

_TIENE_PER = 60.0

_dell_archivio = memoria.Ricordo("le domande dell'archivio")
_del_computer: dict[str, tuple[float, dict]] = {}
_lucchetto = threading.Lock()


def _c_e(connessione, quali: str, *valori) -> bool:
    return uno(connessione, f"{quali} LIMIT 1", *valori) is not None


def _conta(connessione, quali: str, *valori) -> int:
    return uno(connessione, f"WITH trovati AS ({quali}) SELECT count(*) AS q FROM trovati", *valori)["q"]


def _aperti_nell_archivio(connessione) -> dict:
    fuori = {
        DOPPIONI: doppioni_decisioni.il_conto(connessione)["restano"] > 0,
        ROVINATI: _c_e(connessione, _ROVINATI, salute_file.ACCETTATO),
        NON_TROVATI: _c_e(connessione, _SPARITI),
        MESSI_DA_PARTE: _c_e(connessione, _CHE_NON_SI_APRONO, NON_SI_APRE),
        NON_IMPORTATI: _c_e(connessione, "SELECT id FROM non_importati"),
        "scatti": _c_e(connessione, "SELECT id FROM scatti"),
    }
    fuori.update({caso: _c_e(connessione, _QUALI_SCATTI[caso]) for caso in DA_SCEGLIERE})
    fuori.update({caso: _c_e(connessione, _SEGNALATI, tipo)
                  for caso, tipo in SEGNALAZIONI.items()})
    return fuori


def _guarda_il_computer(archivio) -> dict:
    from officina.web.strade import modelli

    dove = archivio.dove
    mancano = [riga for riga in modelli.come_stanno_i_modelli(dove.modelli)
               if not riga["in_casa"]]
    try:
        liberi = shutil.disk_usage(dove.radice).free
    except OSError:
        liberi = None
    return {
        "senza_copia": not copie.elenco(dove),
        "mancano": mancano,
        "liberi": liberi,
    }


def il_computer(archivio, di_nuovo: bool = False) -> dict:
    chiave = str(archivio.dove.radice)
    with _lucchetto:
        tenuto = _del_computer.get(chiave)
    if not di_nuovo and tenuto is not None and time.monotonic() - tenuto[0] < _TIENE_PER:
        return tenuto[1]
    visto = _guarda_il_computer(archivio)
    with _lucchetto:
        _del_computer.clear()
        _del_computer[chiave] = (time.monotonic(), visto)
    return visto


def scorda() -> None:
    _dell_archivio.scorda()
    with _lucchetto:
        _del_computer.clear()


def aperti(archivio, connessione) -> tuple[str, ...]:
    from officina.web.strade import comune

    si = _dell_archivio.prendi(connessione, lambda: _aperti_nell_archivio(connessione))
    trovati = {caso for caso in ORDINE if si.get(caso)}
    if si["scatti"]:
        computer = il_computer(archivio)
        if computer["senza_copia"]:
            trovati.add(COPIA)
        if computer["mancano"] and not comune.lavoro_modelli.sta_lavorando:
            trovati.add(MODELLI)
        if computer["liberi"] is not None and computer["liberi"] <= SPAZIO_CHE_SERVE:
            trovati.add(SPAZIO)
    return tuple(caso for caso in ORDINE if caso in trovati)


def quanti(connessione, caso: str) -> int:
    if caso in _QUALI_SCATTI:
        return _conta(connessione, _QUALI_SCATTI[caso])
    if caso == ROVINATI:
        return _conta(connessione, _ROVINATI, salute_file.ACCETTATO)
    if caso == NON_TROVATI:
        return _conta(connessione, f"{_SPARITI} GROUP BY p.file_id")
    if caso == MESSI_DA_PARTE:
        return _conta(connessione, _CHE_NON_SI_APRONO, NON_SI_APRE)
    if caso == NON_IMPORTATI:
        return _conta(connessione, "SELECT id FROM non_importati")
    if caso == STESSO_FILE:
        return _conta(connessione, f"{_SEGNALATI} GROUP BY g.file_id", SEGNALAZIONI[caso])
    if caso == COPPIE:
        return _conta(connessione, _SEGNALATI, SEGNALAZIONI[caso])
    raise ValueError(caso)


def scatti_del_caso(connessione, caso: str) -> list[int]:
    return [riga["id"] for riga in tutti(
        connessione, f"{_QUALI_SCATTI[caso]} ORDER BY s.per_ordinare DESC, s.id DESC")]


def pagina_di_scatti(connessione, caso: str, da: int, quante: int) -> list[dict]:
    quali = [riga["id"] for riga in tutti(
        connessione,
        f"{_QUALI_SCATTI[caso]} ORDER BY s.per_ordinare DESC, s.id DESC LIMIT ? OFFSET ?",
        quante, da)]
    return [dict(riga) for riga in tutti(
        connessione,
        "SELECT s.id, s.genere, s.data_locale, s.origine_data, "
        "(SELECT f.id FROM file_media f WHERE f.scatto_id = s.id AND f.ruolo = 'principale' "
        "ORDER BY f.id LIMIT 1) AS file_id "
        "FROM json_each(?) quali CROSS JOIN scatti s ON s.id = quali.value ORDER BY quali.key",
        json.dumps(quali))]


def peso_che_manca(mancano: list[dict]) -> str:
    byte = sum(modelli_in_casa.peso_che_manca(riga["quale"]) for riga in mancano
               if not riga["solo_librerie"])
    return vista.peso_a_parole(byte) if byte else ""


def per_genere(connessione, caso: str) -> dict[str, int]:
    return {riga["genere"]: riga["q"] for riga in tutti(
        connessione,
        "SELECT genere, count(*) AS q FROM scatti WHERE id IN (SELECT value FROM json_each(?)) "
        "GROUP BY genere", json.dumps(scatti_del_caso(connessione, caso)))}
