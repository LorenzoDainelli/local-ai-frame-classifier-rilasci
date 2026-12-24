from __future__ import annotations

import shutil
from pathlib import Path

from officina import forziere
from officina.archivio import accesso
from officina.archivio.database import tutti

PAROLA = "tre parole che ricordo"


def nel_forziere(archivio):
    dove = archivio.dove
    with archivio.scrittura() as connessione:
        for riga in tutti(connessione, "SELECT p.id, p.percorso, f.impronta FROM percorsi p "
                          "JOIN file_media f ON f.id = p.file_id"):
            da = Path(riga["percorso"])
            verso = (dove.ricevute / riga["impronta"][:2]
                     / f"{riga['impronta']}-{riga['id']}{da.suffix.lower()}")
            verso.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(da, verso)
            connessione.execute("UPDATE percorsi SET percorso = ?, cartella_id = NULL "
                                "WHERE id = ?", (str(verso), riga["id"]))
        connessione.execute("DELETE FROM cartelle_sorgente")
    accesso.chiudi(con_copia=False)
    forziere.Forziere(dove).accendi(PAROLA)
    return accesso.apri("finto", password=PAROLA)


def in_chiaro(archivio) -> list[str]:
    radice = archivio.dove.radice
    return sorted(
        file.relative_to(radice).as_posix()
        for cartella in ("ricevute", "rovinati", ".in-revisione", "giusti-in-arrivo", "miniature")
        for file in (radice / cartella).rglob("*")
        if file.is_file() and not file.name.endswith((".chiuso", ".sicuro")))


def chiusi(archivio) -> list[str]:
    radice = archivio.dove.radice
    return sorted(file.relative_to(radice).as_posix() for file in radice.rglob("*.chiuso"))
