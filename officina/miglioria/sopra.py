from __future__ import annotations

import os
from pathlib import Path

from officina import registro
from officina.archivio.database import adesso, tutti
from officina.errori import ErroreOfficina
from officina.importazione import impronta
from officina.miglioria import attesa, coda, scambio
from officina.miglioria.scambio import ScambioFermato, sposta
from officina.modello import file_media
from officina.ritocco import copia as ritocco_copia
from officina.sicuro.dall_archivio import CHIUSO, SENZA_ARCHIVIO, SI_APRE

MESCOLATI = ("La copia ritoccata di «{nome}» è sul disco, ma lo scatto senza ritocchi c'è "
             "solo nell'Archivio sicuro: lo scambio non parte, per non mescolare. Nessun "
             "file è stato toccato.")
ORIGINALE_PERSO = ("Nell'Archivio sicuro non trovo «{nome}» com'era quando è stato "
                   "migliorato: lo scambio non parte. Nessun file è stato toccato.")
MUTO = ("L'Archivio sicuro non ha risposto: riprova fra poco. Nessun file è stato "
        "toccato.")
COPIA_PERSA = ("Nell'Archivio sicuro non trovo la copia ritoccata «{nome}» com'era: lo "
               "scambio non parte. Nessun file è stato toccato.")


def di(connessione, riga) -> object | None:
    ritoccata = ritocco_copia.ritoccata(connessione, riga["file_id"])
    if ritoccata is None or ritoccata["base_e"] != ritocco_copia.ORIGINALE:
        return None
    if ritoccata["percorso_base"] != riga["percorso_originale"]:
        return None
    return ritoccata


def in_corso(riga) -> bool:
    return bool(riga["percorso_spostato"]) and riga["percorso_spostato"] == riga["percorso_originale"]


def dove_va(ritoccata, in_attesa: Path) -> Path:
    copia = Path(ritoccata["percorso_copia"])
    base = Path(ritoccata["percorso_base"])
    return base.parent / ritocco_copia.CARTELLA / copia.with_suffix(in_attesa.suffix).name


def approva(archivio, riga, ritoccata) -> Path:
    if ritoccata["stato"] != ritocco_copia.FATTA:
        raise ScambioFermato("Sto ancora salvando un ritocco di questo scatto: riprova fra "
                             "qualche secondo.")
    originale = Path(riga["percorso_originale"])
    in_attesa = Path(riga["in_revisione"] or "")
    copia = Path(ritoccata["percorso_copia"])
    finale = dove_va(ritoccata, in_attesa)

    if not riga["in_revisione"] or not in_attesa.is_file():
        raise ScambioFermato(
            "La copia migliorata non si trova più nella cartella di attesa: "
            "rifiutala e rimetti il file in coda.")
    if impronta.del_file(in_attesa) != riga["impronta_migliorata"]:
        raise ScambioFermato(
            "La copia migliorata è cambiata da quando è stata fatta: non la "
            "metto al posto dell'originale. Rifiutala e rimetti il file in coda.")
    if not os.path.lexists(originale):
        return _approva_dall_archivio(archivio, riga, ritoccata, originale, copia, finale)
    if not originale.is_file() or impronta.del_file(originale) != riga["impronta_originale"]:
        raise ScambioFermato(
            f"«{originale.name}» in «{attesa.ORIGINALI}» non è più il file che era stato "
            "migliorato: lo scambio non parte. Nessun file è stato toccato.")
    if not copia.is_file() or impronta.del_file(copia) != ritoccata["impronta_copia"]:
        raise ScambioFermato(
            f"«{copia.name}» non è più la copia ritoccata: lo scambio non parte. Nessun "
            "file è stato toccato.")
    if finale.exists():
        raise ScambioFermato(
            f"In «{finale.parent.name}» c'è già «{finale.name}»: lo scambio non parte, "
            "per non coprirlo.")

    with archivio.scrittura() as connessione:
        cambiate = connessione.execute(
            "UPDATE migliorie SET stato = ?, percorso_spostato = ?, "
            "percorso_migliorata = ?, nell_archivio = 0, guasto = NULL "
            "WHERE id = ? AND stato = ?",
            (coda.IN_SCAMBIO, str(originale), str(finale), riga["id"],
             coda.DA_RIVEDERE)).rowcount
    if not cambiate:
        raise ScambioFermato("Questo file non è in attesa di una decisione.")
    registro.evento("miglioria.scambio_sopra_inizio", miglioria=riga["id"])
    return porta_a_termine(archivio, riga["id"])


def _approva_dall_archivio(archivio, riga, ritoccata, originale: Path, copia: Path,
                           finale: Path) -> Path:
    if os.path.lexists(copia):
        raise ScambioFermato(MESCOLATI.format(nome=copia.name))
    with archivio.lettura() as connessione:
        file = file_media.per_id(connessione, riga["file_id"])
    if (file is None or file["impronta"] != riga["impronta_originale"]
            or ritoccata["impronta_base"] != riga["impronta_originale"]):
        raise scambio._cambiato(originale)
    _c_e_nell_archivio(archivio, riga["file_id"], riga["impronta_originale"], originale,
                       ORIGINALE_PERSO.format(nome=originale.name))
    _c_e_nell_archivio(archivio, riga["file_id"], ritoccata["impronta_copia"], copia,
                       COPIA_PERSA.format(nome=copia.name))

    with archivio.scrittura() as connessione:
        cambiate = connessione.execute(
            "UPDATE migliorie SET stato = ?, percorso_spostato = ?, "
            "percorso_migliorata = ?, nell_archivio = 1, guasto = NULL "
            "WHERE id = ? AND stato = ?",
            (coda.IN_SCAMBIO, str(originale), str(finale), riga["id"],
             coda.DA_RIVEDERE)).rowcount
    if not cambiate:
        raise ScambioFermato("Questo file non è in attesa di una decisione.")
    registro.evento("miglioria.scambio_sopra_inizio", miglioria=riga["id"])
    return _nell_archivio(archivio, coda_di(archivio, riga["id"]), appena=True)


def _c_e_nell_archivio(archivio, file_id: int, sua_impronta: str | None, percorso: Path,
                       se_no: str) -> None:
    from officina.programma import archivio_sicuro

    perche, servizio = archivio_sicuro.per_le_foto()
    if servizio is None:
        if perche == SENZA_ARCHIVIO:
            raise scambio._non_c_e(percorso)
        raise scambio._chiuso(percorso)
    try:
        with archivio.lettura() as connessione:
            ricerca = file_media.cerca_uguale(connessione, file_id, sua_impronta, percorso)
    except ErroreOfficina as errore:
        raise ScambioFermato(MUTO, codice=errore.codice) from None
    if ricerca.perche in (CHIUSO, SI_APRE):
        raise scambio._chiuso(percorso)
    trovata = ricerca.trovata
    if trovata is None or trovata.diversa or trovata.blake2b != sua_impronta:
        raise ScambioFermato(se_no)


def coda_di(archivio, miglioria_id: int):
    with archivio.lettura() as connessione:
        return coda.per_id(connessione, miglioria_id)


def _nell_archivio(archivio, riga, appena: bool = False) -> Path:
    from officina.programma import archivio_sicuro
    from officina.sicuro.accoglienza import AGGIUNGI
    from officina.sicuro.sottofondo import FINITO

    miglioria_id = riga["id"]
    originale = Path(riga["percorso_originale"])
    with archivio.lettura() as connessione:
        file = file_media.per_id(connessione, riga["file_id"])
        ritoccata = ritocco_copia.ritoccata(connessione, riga["file_id"])
    if (file is None or file["impronta"] != riga["impronta_originale"]
            or ritoccata is None or ritoccata["impronta_base"] != riga["impronta_originale"]
            or ritoccata["base_e"] != ritocco_copia.ORIGINALE):
        scambio._non_scritto(archivio, miglioria_id, appena,
                             "l'originale nel programma non è più quello migliorato")
        raise scambio._cambiato(originale)
    richiesta = {"come": AGGIUNGI, "nuova": riga["in_revisione"] or "",
                 "verso": riga["percorso_migliorata"] or "", "base": str(originale),
                 "impronta_nuova": riga["impronta_migliorata"] or "",
                 "impronta_base": riga["impronta_originale"]}
    _, servizio = archivio_sicuro.per_le_foto()
    try:
        if servizio is None:
            raise scambio._chiuso(originale)
        fatto = servizio.accogli(richiesta)
    except ErroreOfficina as errore:
        chiuso = errore.codice in (scambio.SICURO_CHIUSO, "archivio_chiuso")
        if appena:
            scambio._torna_indietro(archivio, miglioria_id,
                                    scambio.CHIUSO_ORA if chiuso else scambio.MUTO_ORA)
        else:
            scambio._ferma(archivio, miglioria_id,
                           scambio.CHIUSO_DOPO if chiuso else scambio.MUTO_DOPO)
        if chiuso:
            raise scambio._chiuso(originale) from None
        raise ScambioFermato(
            f"L'Archivio sicuro non ha preso la migliorata: {errore}",
            codice=errore.codice) from None
    except Exception as guasto:
        registro.errore("miglioria.archivio_guasto", **registro.dove_si_e_rotto(guasto))
        scambio._ferma(archivio, miglioria_id, scambio.A_META)
        raise scambio._a_meta() from None
    esito = fatto["esito"]
    if fatto["stato"] != FINITO or esito is None:
        if fatto["scritto"]:
            scambio._ferma(archivio, miglioria_id, scambio.A_META)
            raise scambio._a_meta()
        perche = fatto["errore"] or scambio.NON_PRESA_DALL_ARCHIVIO
        scambio._non_scritto(archivio, miglioria_id, appena, perche)
        raise ScambioFermato(f"Lo scambio non è avvenuto. {perche}", codice=fatto["codice"])
    verso = Path(esito["verso"])
    with archivio.scrittura() as connessione:
        connessione.execute(
            "UPDATE ritoccate SET percorso_base = ?, impronta_base = ?, base_e = ?, "
            "miglioria_id = ?, dimensione_base = NULL, da_rifare = 1 "
            "WHERE file_id = ? AND base_e = ? AND impronta_base = ?",
            (str(verso), riga["impronta_migliorata"], ritocco_copia.MIGLIORATA,
             miglioria_id, riga["file_id"], ritocco_copia.ORIGINALE,
             riga["impronta_originale"]))
        coda.segna(connessione, miglioria_id, coda.APPROVATA, decisa_il=adesso(),
                   percorso_migliorata=str(verso), guasto=None)
    registro.evento("miglioria.scambio_sopra_fatto", miglioria=miglioria_id,
                    nell_archivio=True, gia_fatto=bool(esito["gia_fatto"]))
    scambio.butta_la_copia(archivio, miglioria_id)
    rifai(archivio, riga["file_id"])
    return verso


def porta_a_termine(archivio, miglioria_id: int) -> Path:
    with archivio.lettura() as connessione:
        riga = coda.per_id(connessione, miglioria_id)
        ritoccata = ritocco_copia.ritoccata(connessione, riga["file_id"])
    if riga["nell_archivio"]:
        return _nell_archivio(archivio, riga)
    finale = Path(riga["percorso_migliorata"])
    in_attesa = Path(riga["in_revisione"] or "")

    if not finale.exists():
        if not in_attesa.is_file():
            _ferma(archivio, miglioria_id, "la copia migliorata è sparita")
            raise ScambioFermato(
                "La copia migliorata è sparita a metà scambio. Lo scatto ritoccato è al "
                "suo posto, intatto.")
        sposta(in_attesa, finale)
    if impronta.del_file(finale) != riga["impronta_migliorata"]:
        if not in_attesa.exists():
            sposta(finale, in_attesa)
        with archivio.scrittura() as connessione:
            coda.segna(connessione, miglioria_id, coda.DA_RIVEDERE,
                       percorso_spostato=None, percorso_migliorata=None,
                       guasto="la migliorata spostata non torna bit per bit")
        raise ScambioFermato(
            "La copia migliorata, spostata, non era identica: ho rimesso tutto com'era e "
            "lo scambio non è avvenuto.")

    with archivio.scrittura() as connessione:
        if ritoccata is not None and ritoccata["base_e"] == ritocco_copia.ORIGINALE:
            connessione.execute(
                "UPDATE ritoccate SET percorso_base = ?, impronta_base = ?, base_e = ?, "
                "miglioria_id = ?, da_rifare = 1 WHERE file_id = ?",
                (str(finale), riga["impronta_migliorata"], ritocco_copia.MIGLIORATA,
                 miglioria_id, riga["file_id"]))
        coda.segna(connessione, miglioria_id, coda.APPROVATA,
                   decisa_il=adesso(), in_revisione=None, guasto=None)
    registro.evento("miglioria.scambio_sopra_fatto", miglioria=miglioria_id)
    rifai(archivio, riga["file_id"])
    return finale


def rifai(archivio, file_id: int) -> bool:
    try:
        ritocco_copia.rifai(archivio, file_id)
    except (ritocco_copia.RitoccoFermato, ScambioFermato, OSError):
        registro.errore("miglioria.ripixelato_fermo", file=file_id)
        return False
    return True


def rifai_i_lasciati(archivio) -> int:
    with archivio.lettura() as connessione:
        righe = tutti(connessione,
                      "SELECT r.file_id FROM ritoccate r JOIN file_media f ON f.id = r.file_id "
                      "WHERE r.da_rifare = 1 AND f.genere = 'immagine'")
    return sum(1 for riga in righe if rifai(archivio, riga["file_id"]))


def _ferma(archivio, miglioria_id: int, perche: str) -> None:
    with archivio.scrittura() as connessione:
        connessione.execute("UPDATE migliorie SET guasto = ? WHERE id = ?",
                            (perche, miglioria_id))
    registro.errore("miglioria.scambio_fermo", miglioria=miglioria_id)
