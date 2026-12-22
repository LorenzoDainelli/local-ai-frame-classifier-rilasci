from __future__ import annotations

import os
from pathlib import Path

from officina.errori import ErroreOfficina
from officina.sicuro import elenco as registro
from officina.sicuro import formato
from officina.sicuro.copia import STATI_BUONI
from officina.sicuro.diretto import Lettore
from officina.sicuro.disco import fissa_cartella, percorso_lungo

GIA_NUOVO = "gia_nuovo"
CONVERTITO = "convertito"
NON_SANO = "non_sano"
NUOVO = ".nuovo"


def _segno(percorso: Path) -> tuple:
    stato = os.lstat(percorso_lungo(percorso))
    return stato.st_size, stato.st_mtime_ns, stato.st_ino


def converti(cartella: Path, elenco: registro.Elenco, chiave, numero: str, *,
             apri=Lettore) -> str:
    informazioni = elenco.contenuto(numero)
    if informazioni is None or informazioni["stato"] not in STATI_BUONI:
        return NON_SANO
    if not elenco.ferma_i_programmi_vecchi():
        raise ErroreOfficina(
            "Non riesco a riscrivere l'elenco dell'archivio: non converto niente.",
            codice="elenco_non_fissato")
    blob = registro.percorso_contenuto(Path(cartella), numero)
    provvisorio = blob.with_name(blob.name + NUOVO)
    impronte = {"blake2b": informazioni["blake2b"], "sha256": informazioni["sha256"]}
    segno = _segno(blob)
    fatto = False
    try:
        with apri(blob, True) as vecchio:
            contenuto = formato.Contenuto(vecchio, chiave, numero=bytes.fromhex(numero),
                                          testa=informazioni["testa"])
            dati = contenuto.dati
            if (dati is None or contenuto.da_riparare
                    or contenuto.dimensione != informazioni["dimensione"]):
                return NON_SANO
            if contenuto.forma.versione >= formato.VERSIONE:
                _segna(elenco, informazioni, contenuto.forma)
                return GIA_NUOVO
            with open(provvisorio, "wb") as fuori:
                scrittore = formato.Scrittore(fuori, chiave, contenuto.dimensione, dati,
                                              contenuto.forma.numero, formato.VERSIONE)
                controllo = formato.controlla(
                    vecchio, chiave, numero=contenuto.forma.numero,
                    testa=informazioni["testa"], impronte=impronte,
                    ogni_pezzo=scrittore.write)
                if not controllo.buono:
                    return NON_SANO
                scrittore.finisci()
                fuori.flush()
                os.fsync(fuori.fileno())
        _rileggi(apri, provvisorio, chiave, scrittore.forma, impronte, dati,
                 informazioni["dimensione"])
        if _segno(blob) != segno:
            raise ErroreOfficina("Il file dell'archivio è cambiato mentre lo "
                                 "riscrivevo: tengo quello che c'è.", codice="cambiato")
        os.replace(provvisorio, blob)
        fatto = True
        fissa_cartella(blob.parent)
    finally:
        if not fatto:
            provvisorio.unlink(missing_ok=True)
    _segna(elenco, informazioni, scrittore.forma)
    return CONVERTITO


def _rileggi(apri, percorso: Path, chiave, forma: formato.Forma, impronte: dict,
             dati: dict, dimensione: int) -> None:
    with apri(percorso, True) as nuovo:
        controllo = formato.controlla(nuovo, chiave, numero=forma.numero,
                                      testa=forma.testa(), impronte=impronte)
        riletto = formato.Contenuto(nuovo, chiave, numero=forma.numero)
        if (not controllo.buono or controllo.testa != forma.testa()
                or riletto.dati != dati or riletto.dimensione != dimensione):
            raise ErroreOfficina(
                "Il file riscritto, riletto, non è uguale: tengo quello di prima.",
                codice="scritto_male")


def _segna(elenco: registro.Elenco, informazioni: dict, forma: formato.Forma) -> None:
    if informazioni["testa"] == forma.testa() and informazioni["peso"] == forma.peso:
        return
    elenco.registra([registro.fatto_forma(informazioni["numero"], forma.testa(),
                                          forma.peso)])
    elenco.salva()
