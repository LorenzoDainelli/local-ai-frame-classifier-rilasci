from __future__ import annotations

import threading
from datetime import datetime, timezone

from officina import registro
from officina.archivio.database import tutti, uno
from officina.errori import ErroreOfficina
from officina.miglioria import coda, da_guardare, scambio
from officina.web.lavori import Lavoro

APPROVA = "approva"
RIFIUTA = "rifiuta"
SCELTE = (APPROVA, RIFIUTA)
DOPO_L_USCITA = 3.0
NON_IN_ATTESA = "Questo file non è in attesa di una decisione."
BLOCCATA = ("Sto applicando questa scelta proprio adesso: non si può più cambiare. "
            "Quando ho finito, se non è riuscita, torna qui da decidere.")
GUASTO_DEL_DISCO = "Il disco non ha lasciato spostare o cancellare i file: {}"

lavoro = Lavoro("le scelte di Rivedi")
_lucchetto = threading.Lock()
_in_applicazione: set[int] = set()
_numeri = {"fatte": 0, "totale": 0, "riuscite": 0, "non_riuscite": 0}
_ancora = False
_uscita: threading.Timer | None = None


def quando() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def bloccata(miglioria_id: int) -> bool:
    with _lucchetto:
        return lavoro.sta_lavorando and miglioria_id in _in_applicazione


def bloccate() -> list[int]:
    with _lucchetto:
        return sorted(_in_applicazione) if lavoro.sta_lavorando else []


def in_sospeso(connessione) -> list:
    return tutti(connessione,
                 "SELECT * FROM migliorie WHERE in_sospeso IS NOT NULL AND stato = ? "
                 "ORDER BY sospesa_il, id", coda.DA_RIVEDERE)


def quante(connessione) -> int:
    return uno(connessione,
               "SELECT count(*) AS q FROM migliorie WHERE in_sospeso IS NOT NULL "
               "AND stato = ?", coda.DA_RIVEDERE)["q"]


def scelte(connessione) -> dict[int, str]:
    return {riga["id"]: riga["in_sospeso"] for riga in in_sospeso(connessione)}


def segna(archivio, ids: list[int], scelta: str) -> int:
    if scelta not in SCELTE:
        raise ErroreOfficina("Scelta sconosciuta.")
    if any(bloccata(numero) for numero in ids):
        raise ErroreOfficina(BLOCCATA)
    ora = quando()
    with archivio.scrittura() as connessione:
        cambiate = sum(connessione.execute(
            "UPDATE migliorie SET in_sospeso = ?, sospesa_il = ?, non_applicata = NULL "
            "WHERE id = ? AND stato = ?",
            (scelta, ora, numero, coda.DA_RIVEDERE)).rowcount for numero in ids)
    if not cambiate:
        raise ErroreOfficina(NON_IN_ATTESA)
    registro.evento("miglioria.scelta_segnata", scelta=registro.Parola(scelta),
                    quante=cambiate)
    return cambiate


def annulla(archivio, ids: list[int]) -> int:
    if any(bloccata(numero) for numero in ids):
        raise ErroreOfficina(BLOCCATA)
    with archivio.scrittura() as connessione:
        return sum(connessione.execute(
            "UPDATE migliorie SET in_sospeso = NULL, sospesa_il = NULL "
            "WHERE id = ? AND stato = ?", (numero, coda.DA_RIVEDERE)).rowcount
            for numero in ids)


def la_live(archivio, miglioria_id: int, per_approvare: bool) -> list[int]:
    with archivio.lettura() as connessione:
        compagne = coda.compagne(connessione, miglioria_id)
    insieme = []
    for _, riga in compagne:
        stato = riga["stato"] if riga is not None else None
        if stato == coda.DA_RIVEDERE:
            insieme.append(riga["id"])
        elif not per_approvare or stato == coda.APPROVATA:
            continue
        elif stato in (coda.IN_CODA, coda.IN_LAVORO, coda.IN_SCAMBIO):
            raise ErroreOfficina(
                "È una Live: la foto e il suo video si approvano insieme, e l'altra metà "
                "non è ancora pronta. Nessun file è stato toccato: torna quando arriva qui.")
        else:
            raise ErroreOfficina(
                "È una Live, ma è migliorata solo a metà: una Live a metà si vedrebbe "
                "strana. Nessun file è stato toccato: rifiutala, oppure rimetti in coda "
                "lo scatto intero.")
    return insieme


def _approva_una(archivio, miglioria_id: int) -> str:
    from officina.web import miglioramento as miglioramento_web

    with archivio.lettura() as connessione:
        prima = coda.per_id(connessione, miglioria_id)
    scambio.approva(archivio, miglioria_id)
    da_guardare.togli(archivio.dove, miglioria_id)
    with archivio.lettura() as connessione:
        dopo = coda.per_id(connessione, miglioria_id)
    if dopo is None or not dopo["nell_archivio"]:
        return ""
    return miglioramento_web.avviso_dopo_il_si(
        dopo, prima["in_revisione"] if prima is not None else None)


def approva_subito(archivio, miglioria_id: int) -> list[str]:
    insieme = la_live(archivio, miglioria_id, per_approvare=True)
    avvisi = [_approva_una(archivio, miglioria_id)]
    for altra in insieme:
        try:
            avvisi.append(_approva_una(archivio, altra))
        except scambio.ScambioFermato as errore:
            avvisi.append("Attenzione: l'altra metà della Live non è stata approvata, e "
                          f"così la Live è a metà. {errore.messaggio}")
    return [avviso for avviso in avvisi if avviso]


def rifiuta_subito(archivio, miglioria_id: int) -> None:
    with archivio.lettura() as connessione:
        compagne = coda.compagne(connessione, miglioria_id)
    scambio.rifiuta(archivio, miglioria_id)
    da_guardare.togli(archivio.dove, miglioria_id)
    for _, riga in compagne:
        if riga is None:
            continue
        if riga["stato"] == coda.DA_RIVEDERE:
            scambio.rifiuta(archivio, riga["id"])
            da_guardare.togli(archivio.dove, riga["id"])
        elif riga["stato"] == coda.IN_CODA:
            with archivio.scrittura() as connessione:
                coda.togli(connessione, riga["id"])


def _non_riuscita(archivio, riga, perche: str, resta: bool) -> None:
    with archivio.lettura() as connessione:
        compagne = coda.compagne(connessione, riga["id"])
    ids = [riga["id"]] + [altra["id"] for _, altra in compagne
                          if altra is not None and altra["in_sospeso"] == riga["in_sospeso"]]
    with archivio.scrittura() as connessione:
        for numero in ids:
            if resta:
                connessione.execute(
                    "UPDATE migliorie SET in_sospeso = ?, sospesa_il = ?, non_applicata = ? "
                    "WHERE id = ? AND stato = ?",
                    (riga["in_sospeso"], riga["sospesa_il"], perche, numero,
                     coda.DA_RIVEDERE))
            else:
                connessione.execute(
                    "UPDATE migliorie SET in_sospeso = NULL, sospesa_il = NULL, "
                    "non_applicata = ? WHERE id = ?", (perche, numero))
    registro.avviso("miglioria.scelta_non_applicata", miglioria=riga["id"],
                    resta=resta)


def _una(archivio, riga) -> bool | None:
    with archivio.lettura() as connessione:
        adesso_e = coda.per_id(connessione, riga["id"])
    if (adesso_e is None or adesso_e["stato"] != coda.DA_RIVEDERE
            or adesso_e["in_sospeso"] is None):
        return None
    scelta = adesso_e["in_sospeso"]
    try:
        if scelta == APPROVA:
            for avviso in approva_subito(archivio, riga["id"]):
                lavoro.di(avviso)
        else:
            rifiuta_subito(archivio, riga["id"])
    except ErroreOfficina as errore:
        resta = errore.codice == scambio.SICURO_CHIUSO
        _non_riuscita(archivio, adesso_e, errore.messaggio, resta)
        lavoro.di(errore.messaggio)
        return False
    except OSError as errore:
        perche = GUASTO_DEL_DISCO.format(errore.strerror or errore.__class__.__name__)
        _non_riuscita(archivio, adesso_e, perche, False)
        lavoro.di(perche)
        return False
    return True


def _giro(archivio, provate: set[int]) -> bool:
    global _ancora
    with _lucchetto:
        _ancora = False
    with archivio.lettura() as connessione:
        righe = [riga for riga in in_sospeso(connessione) if riga["id"] not in provate]
    if not righe:
        return False
    with _lucchetto:
        _in_applicazione.clear()
        _in_applicazione.update(riga["id"] for riga in righe)
        _numeri.update(fatte=0, totale=len(righe))
    for numero, riga in enumerate(righe, start=1):
        provate.add(riga["id"])
        esito = _una(archivio, riga)
        with _lucchetto:
            _numeri["fatte"] = numero
            if esito is True:
                _numeri["riuscite"] += 1
            elif esito is False:
                _numeri["non_riuscite"] += 1
            _in_applicazione.discard(riga["id"])
        lavoro.a_che_punto_a_pezzi(numero, len(righe))
    with _lucchetto:
        return _ancora


def applica_tutte(archivio) -> dict:
    provate: set[int] = set()
    with _lucchetto:
        _numeri.update(fatte=0, totale=0, riuscite=0, non_riuscite=0)
    try:
        while _giro(archivio, provate):
            pass
    finally:
        with _lucchetto:
            _in_applicazione.clear()
    with _lucchetto:
        esito = dict(_numeri)
    if esito["riuscite"] or esito["non_riuscite"]:
        registro.evento("miglioria.scelte_applicate", riuscite=esito["riuscite"],
                        non_riuscite=esito["non_riuscite"])
    return esito


def applica(archivio) -> bool:
    global _ancora
    ferma_l_uscita()
    with _lucchetto:
        if lavoro.sta_lavorando:
            _ancora = True
            return False
    with archivio.lettura() as connessione:
        if not quante(connessione):
            return False
    return lavoro.parti(lambda: applica_tutte(archivio), "scelte_di_rivedi")


def all_uscita(archivio, dopo: float = DOPO_L_USCITA) -> None:
    global _uscita
    with _lucchetto:
        if _uscita is not None:
            _uscita.cancel()
        _uscita = threading.Timer(dopo, _applica_dopo_l_uscita, args=(archivio,))
        _uscita.daemon = True
        _uscita.start()


def _applica_dopo_l_uscita(archivio) -> None:
    global _uscita
    with _lucchetto:
        _uscita = None
    try:
        applica(archivio)
    except ErroreOfficina as errore:
        registro.avviso("miglioria.scelte_non_partite", motivo=registro.Parola(errore.codice))


def ferma_l_uscita() -> None:
    global _uscita
    with _lucchetto:
        if _uscita is not None:
            _uscita.cancel()
        _uscita = None


def all_avvio(archivio, aspetta: bool = False) -> bool:
    partito = applica(archivio)
    while partito and aspetta and not lavoro.aspetta_che_finisca(60.0):
        pass
    return partito


def come_va() -> dict:
    with _lucchetto:
        numeri = dict(_numeri)
        ferme = sorted(_in_applicazione) if lavoro.sta_lavorando else []
    stato = lavoro.come_va()
    return {"sta_lavorando": stato["sta_lavorando"], "finito": stato["finito"],
            "guasto": stato["guasto"], "righe": stato["righe"][-3:],
            "bloccate": ferme, **numeri}


def non_applicate(connessione) -> list:
    return tutti(connessione,
                 "SELECT id, file_id, percorso_originale, non_applicata, in_sospeso "
                 "FROM migliorie WHERE non_applicata IS NOT NULL AND stato = ? "
                 "ORDER BY id", coda.DA_RIVEDERE)
