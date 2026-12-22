from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path

from officina import registro
from officina.archivio.database import (adesso, leggi_impostazione, scrivi_impostazione,
                                        tutti, uno)
from officina.errori import ErroreOfficina
from officina.miglioria import attesa, catena, coda, da_guardare, misura, ricomincia, scambio
from officina.modello import file_media
from officina.sicuro.accoglienza import RIMETTI, RIPORTA
from officina.sicuro.dall_archivio import SENZA_ARCHIVIO
from officina.sicuro.elenco import piegato
from officina.sicuro.ricevuti import sul_disco

DAL = "seedvr2_nuova_dal"
SALTATE = "seedvr2_nuova_saltate"
TEMPI_DI_PRIMA = "seedvr2_tempi_di_prima"
DAL_IN_GRANDE = "miglioria_4k_dal"
SALTATE_IN_GRANDE = "miglioria_4k_saltate"
FATTE_IN_GRANDE = "miglioria_4k_fatte"
SALTATE_120 = "miglioria_120_saltate"
DAL_120 = "miglioria_120_dal"
FATTE_120 = "miglioria_120_fatte"
DA_GUARDARE = (coda.DA_RIVEDERE, coda.APPROVATA, coda.RIFIUTATA, coda.FALLITA)
PULITA = {"in_revisione": None, "impronta_migliorata": None, "percorso_migliorata": None,
          "percorso_spostato": None, "motori": None, "fedelta": None, "guasto": None,
          "larghezza_dopo": None, "altezza_dopo": None, "finita_il": None, "decisa_il": None}
IN_CHIARO = ("la copia migliorata è ancora nella cartella di attesa: lo rifaccio quando "
             "è nel Cestino")
CAMBIATO = "l'originale nel programma non è più quello migliorato: non lo tocco"
CHIUSO = "l'Archivio sicuro è chiuso: lo rifaccio al prossimo giro, ad archivio aperto"
SENZA = "l'Archivio sicuro non c'è: non lo tocco"
A_META = "l'Archivio sicuro si è fermato a metà: lo finisco al prossimo giro"
NON_RIMESSO = "l'Archivio sicuro non ha rimesso l'originale"
DALL_ARCHIVIO = {
    "base_non_c_e": ("nell'Archivio sicuro non trovo l'originale in «Originali»: non lo "
                     "tocco"),
    "al_posto_della_base_c_e_altro": ("nell'Archivio sicuro, al posto dell'originale in "
                                      "«Originali», c'è un altro file: non lo tocco"),
    "al_posto_della_copia_c_e_altro": ("nell'Archivio sicuro, al posto della migliorata, "
                                       "c'è un altro file: non lo tocco"),
}
RITOCCO_DA_RIMETTERE = "il ritocco non si è potuto rimettere da solo: riaprilo e salvalo."
_IN_GRANDE = threading.Lock()
_A_CENTOVENTI = threading.Lock()


@dataclass
class Esito:

    rimesse: int = 0
    saltate: list[str] = field(default_factory=list)
    byte: int = 0


def versione_di_adesso() -> str:
    from officina.miglioria.seedvr2 import SeedVR2

    return SeedVR2.versione


def _versioni(versione: str) -> dict[str, str]:
    from officina.miglioria.kandinsky import Kandinsky

    return {"seedvr2": versione, Kandinsky.nome: Kandinsky.versione}


def _di_prima(motori, versione: str) -> bool:
    try:
        lista = json.loads(motori)
    except (TypeError, ValueError):
        return False
    versioni = _versioni(versione)
    return isinstance(lista, list) and any(
        isinstance(motore, dict) and motore.get("nome") in versioni
        and motore.get("versione") != versioni[motore.get("nome")] for motore in lista)


def da_rifare(connessione: sqlite3.Connection, versione: str,
              dal: str | None) -> list[sqlite3.Row]:
    righe = tutti(connessione,
                  "SELECT * FROM migliorie WHERE stato IN (?,?,?,?) ORDER BY id",
                  *DA_GUARDARE)
    return [riga for riga in righe if _di_prima(riga["motori"], versione)
            or (dal is not None and riga["stato"] == coda.FALLITA
                and (riga["finita_il"] or "") < dal)]


def perche_resta(connessione: sqlite3.Connection, riga) -> str | None:
    return None


def _ritoccata_sopra(connessione: sqlite3.Connection, riga) -> bool:
    return riga["stato"] == coda.APPROVATA and uno(
        connessione, "SELECT 1 FROM ritoccate WHERE file_id = ?", riga["file_id"]) is not None


def _versioni_della_sfida(connessione: sqlite3.Connection, miglioria_id: int) -> list[Path]:
    riga = uno(connessione,
               "SELECT percorso_seedvr2, percorso_lucidflux FROM sfide "
               "WHERE miglioria_id = ? AND (voto IS NULL OR voto = 'pari')", miglioria_id)
    if riga is None:
        return []
    return [Path(riga[colonna]) for colonna in ("percorso_seedvr2", "percorso_lucidflux")
            if riga[colonna]]


def _butta_le_versioni_della_sfida(archivio, miglioria_id: int) -> None:
    with archivio.lettura() as connessione:
        versioni = _versioni_della_sfida(connessione, miglioria_id)
    for versione in versioni:
        if attesa.e_dentro(versione):
            versione.unlink(missing_ok=True)


def sfida_lasciata(archivio) -> Esito:
    with archivio.lettura() as connessione:
        righe = tutti(connessione,
                      "SELECT m.* FROM migliorie AS m JOIN sfide AS s ON s.miglioria_id = m.id "
                      "WHERE m.stato = ? AND m.in_revisione IS NULL "
                      "AND (s.voto IS NULL OR s.voto = 'pari') ORDER BY m.id",
                      coda.DA_RIVEDERE)
    esito = Esito()
    for riga in righe:
        _butta_le_versioni_della_sfida(archivio, riga["id"])
        try:
            perche = _una(archivio, riga)
        except (scambio.ScambioFermato, OSError) as errore:
            perche = str(errore) or "non si è potuto rimettere in coda"
        if perche is None:
            esito.rimesse += 1
        elif perche:
            esito.saltate.append(f"{Path(riga['percorso_originale']).name}: {perche}")
    if esito.rimesse or esito.saltate:
        registro.evento("miglioria.sfida_lasciata", rimesse=esito.rimesse,
                        saltate=len(esito.saltate))
    return esito


def _rimetti_il_ritocco(archivio, file_id: int) -> str | None:
    from officina.ritocco import copia as ritocco_copia

    try:
        ritocco_copia.rifai(archivio, file_id)
    except ErroreOfficina as errore:
        return f"{RITOCCO_DA_RIMETTERE} {errore}"
    return None


def ci_sono(connessione: sqlite3.Connection, versione: str) -> bool:
    dal = leggi_impostazione(connessione, DAL)
    return any(perche_resta(connessione, riga) is None
               for riga in da_rifare(connessione, versione, dal if dal else adesso()))


def _rimetti_in_coda(archivio, riga) -> bool:
    with archivio.scrittura() as connessione:
        adesso_e = coda.per_id(connessione, riga["id"])
        if adesso_e is None or adesso_e["stato"] not in (coda.RIFIUTATA, coda.FALLITA):
            return False
        if uno(connessione, "SELECT id FROM migliorie WHERE file_id = ? AND id != ? "
               "AND stato IN ('in_coda','in_lavoro','da_rivedere','in_scambio','approvata')",
               riga["file_id"], riga["id"]) is not None:
            return False
        coda.segna(connessione, riga["id"], coda.IN_CODA, **PULITA)
    return True


def _una(archivio, riga) -> str | None:
    if riga["stato"] == coda.APPROVATA and riga["nell_archivio"]:
        return _dall_archivio(archivio, riga)
    if riga["stato"] == coda.APPROVATA:
        return ricomincia._una(archivio, riga)
    if riga["stato"] == coda.DA_RIVEDERE:
        scambio.rifiuta(archivio, riga["id"])
        da_guardare.togli(archivio.dove, riga["id"])
    return None if _rimetti_in_coda(archivio, riga) else ""


def _richiesta(riga) -> dict:
    copia = riga["percorso_migliorata"] or ""
    richiesta = {"come": RIMETTI, "copia": copia,
                 "impronta": riga["impronta_migliorata"] or "",
                 "base": riga["percorso_spostato"] or "",
                 "impronta_base": riga["impronta_originale"]}
    if piegato(copia) != piegato(riga["percorso_originale"]):
        richiesta.update(come=RIPORTA, verso=riga["percorso_originale"])
    return richiesta


def _rimesso(archivio, riga) -> dict | str:
    from officina.programma import archivio_sicuro
    from officina.sicuro.sottofondo import FINITO

    perche, servizio = archivio_sicuro.per_le_foto()
    if servizio is None:
        return SENZA if perche == SENZA_ARCHIVIO else CHIUSO
    try:
        fatto = servizio.accogli(_richiesta(riga))
    except ErroreOfficina as errore:
        if errore.codice in (scambio.SICURO_CHIUSO, "archivio_chiuso"):
            return CHIUSO
        return f"{NON_RIMESSO}. {errore}"
    except Exception as guasto:
        registro.errore("miglioria.archivio_guasto", **registro.dove_si_e_rotto(guasto))
        return A_META
    if fatto["stato"] == FINITO and fatto["esito"] is not None:
        return fatto["esito"]
    if fatto["scritto"]:
        return A_META
    errore = fatto["errore"]
    return DALL_ARCHIVIO.get(fatto["codice"]) or (f"{NON_RIMESSO}. {errore}" if errore
                                                  else NON_RIMESSO)


def _dall_archivio(archivio, riga) -> str | None:
    if riga["in_revisione"] and not scambio.butta_la_copia(archivio, riga["id"]):
        return IN_CHIARO
    with archivio.lettura() as connessione:
        file = file_media.per_id(connessione, riga["file_id"])
    if file is None or file["impronta"] != riga["impronta_originale"]:
        return CAMBIATO
    esito = _rimesso(archivio, riga)
    if isinstance(esito, str):
        return esito
    with archivio.scrittura() as connessione:
        scambio.cambia_il_percorso(connessione, riga["file_id"],
                                   Path(riga["percorso_spostato"]), Path(esito["verso"]),
                                   presente=False)
        connessione.execute("UPDATE file_media SET miniatura = NULL WHERE id = ?",
                            (riga["file_id"],))
        coda.segna(connessione, riga["id"], coda.IN_CODA, **PULITA)
    registro.evento("miglioria.ricominciata", miglioria=riga["id"], nell_archivio=True,
                    gia_fatto=bool(esito["gia_fatto"]))
    return None


def _tempi_di_prima(connessione: sqlite3.Connection, versione: str) -> list[list]:
    righe = tutti(connessione,
                  "SELECT m.motori, m.finita_il, m.larghezza_dopo, m.altezza_dopo, f.genere "
                  "FROM migliorie AS m JOIN file_media AS f ON f.id = m.file_id "
                  "WHERE m.finita_il IS NOT NULL ORDER BY m.finita_il, m.id")
    return [[riga["genere"], riga["finita_il"],
             int(riga["larghezza_dopo"] or 0) * int(riga["altezza_dopo"] or 0)]
            for riga in righe if _di_prima(riga["motori"], versione)]


def _comincia(archivio, versione: str) -> str:
    with archivio.scrittura() as connessione:
        dal = leggi_impostazione(connessione, DAL)
        if isinstance(dal, str) and dal:
            return dal
        dal = adesso()
        prima = _tempi_di_prima(connessione, versione)
        scrivi_impostazione(connessione, TEMPI_DI_PRIMA, prima)
        scrivi_impostazione(connessione, DAL, dal)
    registro.evento("miglioria.seedvr2_nuova")
    return dal


def _sul_disco(riga) -> int:
    chiave = "in_revisione" if riga["stato"] == coda.DA_RIVEDERE else "percorso_migliorata"
    if riga["stato"] not in (coda.DA_RIVEDERE, coda.APPROVATA) or not riga[chiave]:
        return 0
    if chiave == "percorso_migliorata" and riga["nell_archivio"]:
        return 0
    try:
        return sul_disco(riga[chiave]).stat().st_size
    except OSError:
        return 0


def _rifai(archivio, righe, al_passo=None) -> Esito:
    esito = Esito()
    for fatte, riga in enumerate(righe):
        if al_passo is not None:
            al_passo(fatte, len(righe))
        with archivio.lettura() as connessione:
            adesso_e = coda.per_id(connessione, riga["id"])
            if adesso_e is None or adesso_e["stato"] != riga["stato"]:
                continue
            perche = perche_resta(connessione, adesso_e)
            sopra = _ritoccata_sopra(connessione, adesso_e)
        prima = _sul_disco(adesso_e)
        nome = Path(riga["percorso_originale"]).name
        tolto = False
        if perche is None and sopra:
            from officina.ritocco import copia as ritocco_copia

            try:
                ritocco_copia.torna(archivio, adesso_e["file_id"])
                tolto = True
            except (ErroreOfficina, OSError) as errore:
                perche = str(errore) or "il ritocco non si è potuto togliere"
            with archivio.lettura() as connessione:
                adesso_e = coda.per_id(connessione, riga["id"])
            if adesso_e is None:
                continue
        if perche is None:
            _butta_le_versioni_della_sfida(archivio, adesso_e["id"])
            try:
                perche = _una(archivio, adesso_e)
            except (scambio.ScambioFermato, OSError) as errore:
                perche = str(errore) or "non si è potuto spostare"
        if tolto:
            rimesso = _rimetti_il_ritocco(archivio, adesso_e["file_id"])
            if rimesso:
                esito.saltate.append(f"{nome}: {rimesso}")
        if perche is None:
            esito.byte += prima
            esito.rimesse += 1
        elif perche:
            esito.saltate.append(f"{nome}: {perche}")
    return esito


def tutto(archivio, versione: str | None = None, al_via=None, al_passo=None) -> Esito:
    versione = versione or versione_di_adesso()
    dal = _comincia(archivio, versione)
    with archivio.lettura() as connessione:
        righe = da_rifare(connessione, versione, dal)
    if righe and al_via is not None:
        al_via(len(righe))
    esito = _rifai(archivio, righe, al_passo)
    with archivio.scrittura() as connessione:
        scrivi_impostazione(connessione, SALTATE, esito.saltate)
    if esito.rimesse or esito.saltate:
        registro.evento("miglioria.rifatte_con_la_nuova", rimesse=esito.rimesse,
                        saltate=len(esito.saltate))
    return esito


def saltate(connessione: sqlite3.Connection) -> list[str]:
    lista = leggi_impostazione(connessione, SALTATE)
    return [str(voce) for voce in lista] if isinstance(lista, list) else []


def _fatta_in_piccolo(riga, tetto) -> bool:
    tetto = misura.di_genere(tetto, riga["genere"] if "genere" in riga.keys() else None)
    if riga["stato"] == coda.FALLITA:
        return (riga["guasto"] == catena.GIA_GRANDE and bool(riga["larghezza_prima"])
                and bool(riga["altezza_prima"])
                and not misura.e_gia_grande(riga["larghezza_prima"],
                                            riga["altezza_prima"], tetto))
    if riga["larghezza_dopo"] or riga["altezza_dopo"]:
        return misura.fatta_in_fhd(riga["larghezza_dopo"], riga["altezza_dopo"])
    return True


def da_rifare_in_grande(connessione: sqlite3.Connection, dal: str,
                        tetto) -> list[sqlite3.Row]:
    if misura.pixel_del_tetto(misura.piu_grande(tetto)) <= misura.PIXEL_FHD:
        return []
    righe = tutti(connessione,
                  "SELECT m.*, f.genere FROM migliorie AS m "
                  "LEFT JOIN file_media AS f ON f.id = m.file_id "
                  "WHERE m.stato IN (?,?,?,?) "
                  "AND m.finita_il IS NOT NULL AND m.finita_il < ? ORDER BY m.id",
                  *DA_GUARDARE, dal)
    return [riga for riga in righe if _fatta_in_piccolo(riga, tetto)]


def _dal_in_grande(connessione: sqlite3.Connection) -> str | None:
    dal = leggi_impostazione(connessione, DAL_IN_GRANDE)
    return dal if isinstance(dal, str) and dal else None


def ci_sono_in_grande(connessione: sqlite3.Connection) -> bool:
    dal = _dal_in_grande(connessione)
    if dal is None:
        return False
    tetto = misura.letti(connessione)
    return any(perche_resta(connessione, riga) is None
               for riga in da_rifare_in_grande(connessione, dal, tetto))


def in_grande(archivio, prima_volta: bool = False) -> Esito | None:
    sfida_lasciata(archivio)
    with _IN_GRANDE:
        return _in_grande(archivio, prima_volta)


def _in_grande(archivio, prima_volta: bool) -> Esito | None:
    with archivio.scrittura() as connessione:
        dal = _dal_in_grande(connessione)
        if dal is None:
            if not prima_volta:
                return None
            dal = adesso()
            scrivi_impostazione(connessione, DAL_IN_GRANDE, dal)
            registro.evento("miglioria.in_grande_comincia")
        elif prima_volta or not ci_sono_in_grande(connessione):
            return None
        tetto = misura.letti(connessione)
        righe = da_rifare_in_grande(connessione, dal, tetto)
    esito = _rifai(archivio, righe)
    with archivio.scrittura() as connessione:
        fatte = leggi_impostazione(connessione, FATTE_IN_GRANDE)
        fatte = fatte if isinstance(fatte, dict) else {}
        scrivi_impostazione(connessione, FATTE_IN_GRANDE, {
            "rimesse": int(fatte.get("rimesse") or 0) + esito.rimesse,
            "byte": int(fatte.get("byte") or 0) + esito.byte,
            "misura": misura.nomi(tetto)})
        scrivi_impostazione(connessione, SALTATE_IN_GRANDE, esito.saltate)
    if esito.rimesse or esito.saltate:
        registro.evento("miglioria.rifatte_in_grande", rimesse=esito.rimesse,
                        saltate=len(esito.saltate), byte=esito.byte)
    return esito


def in_grande_a_parole(connessione: sqlite3.Connection) -> dict | None:
    fatte = leggi_impostazione(connessione, FATTE_IN_GRANDE)
    saltate_ = leggi_impostazione(connessione, SALTATE_IN_GRANDE)
    saltate_ = [str(voce) for voce in saltate_] if isinstance(saltate_, list) else []
    if not isinstance(fatte, dict) or not (fatte.get("rimesse") or saltate_):
        return None
    giga = int(fatte.get("byte") or 0) / 1e9
    return {"rimesse": int(fatte.get("rimesse") or 0),
            "liberati": f"{giga:.1f}".replace(".", ",") + " GB",
            "misura": str(fatte.get("misura") or misura.nome()),
            "saltate": saltate_}


def in_grande_visto(connessione: sqlite3.Connection) -> None:
    scrivi_impostazione(connessione, FATTE_IN_GRANDE, {})
    scrivi_impostazione(connessione, SALTATE_IN_GRANDE, [])


def _fatta_senza_120(riga, dal: str) -> bool:
    from officina.miglioria import centoventi

    if riga["genere"] != "video" or centoventi.arrivo(riga["fps"]) is None:
        return False
    if riga["stato"] == coda.FALLITA:
        return riga["guasto"] == catena.GIA_GRANDE and (riga["finita_il"] or "") < dal
    try:
        usati = json.loads(riga["motori"] or "[]")
    except (TypeError, ValueError):
        usati = []
    return centoventi.dai_motori(usati if isinstance(usati, list) else []) is None


def da_rifare_a_120(connessione: sqlite3.Connection, dal: str) -> list[sqlite3.Row]:
    righe = tutti(connessione,
                  "SELECT m.*, f.genere, f.fps FROM migliorie AS m "
                  "JOIN file_media AS f ON f.id = m.file_id "
                  "WHERE m.stato IN (?,?,?) AND m.finita_il IS NOT NULL ORDER BY m.id",
                  coda.DA_RIVEDERE, coda.APPROVATA, coda.FALLITA)
    return [riga for riga in righe if _fatta_senza_120(riga, dal)]


def a_centoventi(archivio) -> Esito | None:
    from officina.miglioria import centoventi

    with _A_CENTOVENTI:
        if centoventi.motore_da_usare(archivio) is None:
            return None
        with archivio.scrittura() as connessione:
            dal = leggi_impostazione(connessione, DAL_120)
            if not isinstance(dal, str) or not dal:
                dal = adesso()
                scrivi_impostazione(connessione, DAL_120, dal)
                registro.evento("miglioria.a_120_comincia")
            righe = da_rifare_a_120(connessione, dal)
            if not any(perche_resta(connessione, riga) is None for riga in righe):
                return None
        esito = _rifai(archivio, righe)
        with archivio.scrittura() as connessione:
            fatte = leggi_impostazione(connessione, FATTE_120)
            fatte = fatte if isinstance(fatte, dict) else {}
            scrivi_impostazione(connessione, FATTE_120, {
                "rimesse": int(fatte.get("rimesse") or 0) + esito.rimesse,
                "byte": int(fatte.get("byte") or 0) + esito.byte})
            scrivi_impostazione(connessione, SALTATE_120, esito.saltate)
    if esito.rimesse or esito.saltate:
        registro.evento("miglioria.rifatte_a_120", rimesse=esito.rimesse,
                        saltate=len(esito.saltate), byte=esito.byte)
    return esito


def saltate_a_120(connessione: sqlite3.Connection) -> list[str]:
    lista = leggi_impostazione(connessione, SALTATE_120)
    return [str(voce) for voce in lista] if isinstance(lista, list) else []


def a_centoventi_a_parole(connessione: sqlite3.Connection) -> dict | None:
    fatte = leggi_impostazione(connessione, FATTE_120)
    saltate_ = saltate_a_120(connessione)
    if not isinstance(fatte, dict) or not (fatte.get("rimesse") or saltate_):
        return None
    giga = int(fatte.get("byte") or 0) / 1e9
    return {"rimesse": int(fatte.get("rimesse") or 0),
            "liberati": f"{giga:.1f}".replace(".", ",") + " GB",
            "saltate": saltate_}


def a_centoventi_visto(connessione: sqlite3.Connection) -> None:
    scrivi_impostazione(connessione, FATTE_120, {})
    scrivi_impostazione(connessione, SALTATE_120, [])
