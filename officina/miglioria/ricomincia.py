from __future__ import annotations

import os
from pathlib import Path

from officina import registro
from officina.importazione import impronta
from officina.miglioria import coda, scambio
from officina.sicuro.ricevuti import percorsi_della_miglioria, presta


def _perche_no(riga) -> str | None:
    originale = Path(riga["percorso_originale"])
    spostato = Path(riga["percorso_spostato"] or "")
    migliorata = Path(riga["percorso_migliorata"] or "")
    if not riga["percorso_spostato"] or not spostato.is_file():
        return "l'originale non è in «Originali»"
    if not riga["percorso_migliorata"] or not migliorata.is_file():
        return "la versione migliorata non c'è più"
    if migliorata != originale and originale.exists():
        return "al posto dell'originale c'è già un altro file"
    if impronta.del_file(spostato) != riga["impronta_originale"]:
        return "l'originale in «Originali» è cambiato"
    if impronta.del_file(migliorata) != riga["impronta_migliorata"]:
        return "la versione migliorata è stata cambiata"
    return None


def _una(archivio, riga) -> str | None:
    with presta(archivio, percorsi_della_miglioria(archivio, riga["id"])):
        return _una_prestata(archivio, riga)


def _una_prestata(archivio, riga) -> str | None:
    perche = _perche_no(riga)
    if perche is not None:
        return perche
    originale = Path(riga["percorso_originale"])
    spostato = Path(riga["percorso_spostato"])
    migliorata = Path(riga["percorso_migliorata"])
    via = migliorata.with_name(f".{migliorata.name}.via")
    os.replace(migliorata, via)
    try:
        scambio.sposta(spostato, originale)
    except (scambio.ScambioFermato, OSError):
        os.replace(via, migliorata)
        raise
    if impronta.del_file(originale) != riga["impronta_originale"]:
        scambio.sposta(originale, spostato)
        os.replace(via, migliorata)
        return "l'originale rimesso al suo posto non tornava identico"
    with archivio.scrittura() as connessione:
        scambio.cambia_il_percorso(connessione, riga["file_id"], spostato, originale)
        connessione.execute("UPDATE file_media SET miniatura = NULL WHERE id = ?",
                            (riga["file_id"],))
        coda.segna(connessione, riga["id"], coda.IN_CODA, in_revisione=None,
                   impronta_migliorata=None, percorso_migliorata=None,
                   percorso_spostato=None, motori=None, fedelta=None, guasto=None,
                   larghezza_dopo=None, altezza_dopo=None, finita_il=None,
                   decisa_il=None)
    via.unlink(missing_ok=True)
    try:
        spostato.parent.rmdir()
    except OSError:
        pass
    registro.evento("miglioria.ricominciata", miglioria=riga["id"])
    return None
