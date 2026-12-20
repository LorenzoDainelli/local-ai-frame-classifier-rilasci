from __future__ import annotations

from officina.archivio.database import adesso, tutti, uno
from officina.modello import etichette, oggetti, sagome


def _nome(connessione, chiave: int) -> str | None:
    nodo, oggetto = sagome.colonne(chiave)
    if oggetto is not None:
        riga = uno(connessione, "SELECT nome FROM oggetti WHERE id = ?", oggetto)
    else:
        riga = uno(connessione, "SELECT nome FROM nodi WHERE id = ? AND stato = 'attivo'", nodo)
    return None if riga is None else riga["nome"]


def _togli_da_scatto(connessione, scatto_id: int, da: int, a: int) -> None:
    nodo, oggetto = sagome.colonne(da)
    if nodo is not None:
        etichette.togli(connessione, scatto_id, nodo)
        return
    _, verso = sagome.colonne(a)
    if verso is not None and (verso == oggetto or oggetto in oggetti.antenati(connessione, verso)):
        return
    oggetti.non_c_e(connessione, scatto_id, oggetto)


def _metti_su_scatto(connessione, scatto_id: int, a: int) -> None:
    nodo, oggetto = sagome.colonne(a)
    if nodo is not None:
        etichette.metti(connessione, scatto_id, nodo)
    else:
        oggetti.c_e(connessione, scatto_id, oggetto)


def sposta(connessione, scatto_id: int, da: int, a: int) -> int:
    da, a = int(da), int(a)
    if da == a:
        raise sagome.SagomaSbagliata("Scegli dove spostarle: è la stessa cosa di adesso.")
    if _nome(connessione, a) is None:
        raise sagome.SagomaSbagliata("Quello su cui vuoi spostarle non c'è più.")
    spostate = tutti(connessione,
                     "SELECT id, file_id, fotogramma FROM sagome WHERE scatto_id = ? AND chiave = ?",
                     scatto_id, da)
    vuoti = tutti(connessione,
                  "SELECT file_id, fotogramma FROM sagome_assenti WHERE scatto_id = ? "
                  "AND chiave = ?", scatto_id, da)
    if not spostate and not vuoti:
        raise sagome.SagomaSbagliata("Qui non ci sono sagome da spostare.")
    for riga in [*spostate, *vuoti]:
        connessione.execute(
            "DELETE FROM sagome_assenti WHERE file_id = ? AND fotogramma = ? AND chiave = ?",
            (riga["file_id"], riga["fotogramma"], a))
    for riga in vuoti:
        connessione.execute(
            "DELETE FROM sagome WHERE file_id = ? AND fotogramma = ? AND chiave = ?",
            (riga["file_id"], riga["fotogramma"], a))
    nuova = {(riga["file_id"], riga["fotogramma"]): riga["id"] for riga in spostate}
    for riga in tutti(connessione,
                      "SELECT id, file_id, fotogramma FROM sagome WHERE scatto_id = ? AND chiave = ?",
                      scatto_id, a):
        al_posto = nuova.get((riga["file_id"], riga["fotogramma"]))
        if al_posto is None:
            continue
        connessione.execute("UPDATE sagome SET origine_id = ? WHERE origine_id = ?",
                            (al_posto, riga["id"]))
        connessione.execute("DELETE FROM sagome WHERE id = ?", (riga["id"],))
    connessione.execute(
        "DELETE FROM sagome_vuote WHERE chiave IN (?, ?) AND file_id IN "
        "(SELECT id FROM file_media WHERE scatto_id = ?)", (da, a, scatto_id))
    nodo, oggetto = sagome.colonne(a)
    connessione.execute(
        "UPDATE sagome SET nodo_id = ?, oggetto_id = ?, parte_persa = NULL, cambiata_il = ? "
        "WHERE scatto_id = ? AND chiave = ?", (nodo, oggetto, adesso(), scatto_id, da))
    connessione.execute(
        "UPDATE sagome_assenti SET nodo_id = ?, oggetto_id = ? WHERE scatto_id = ? AND chiave = ?",
        (nodo, oggetto, scatto_id, da))
    _togli_da_scatto(connessione, scatto_id, da, a)
    _metti_su_scatto(connessione, scatto_id, a)
    return len(spostate) + len(vuoti)


def _con_la_via(righe, segno: int) -> list[dict]:
    per_id = {riga["id"]: riga for riga in righe}
    fuori = []
    for riga in righe:
        via, attuale, giri = [], per_id.get(riga["genitore_id"]), 0
        while attuale is not None and giri < 64:
            via.append(attuale["nome"])
            attuale, giri = per_id.get(attuale["genitore_id"]), giri + 1
        fuori.append({"id": segno * riga["id"], "nome": riga["nome"],
                      "via": " › ".join(reversed(via)), "oggetto": segno < 0})
    return sorted(fuori, key=lambda voce: (voce["nome"].casefold(), voce["via"].casefold()))


def dove(connessione) -> list[dict]:
    deinodi = tutti(connessione,
                    "SELECT id, nome, genitore_id FROM nodi WHERE stato = 'attivo'")
    deglioggetti = tutti(connessione, "SELECT id, nome, genitore_id FROM oggetti")
    return _con_la_via(deinodi, 1) + _con_la_via(deglioggetti, -1)
