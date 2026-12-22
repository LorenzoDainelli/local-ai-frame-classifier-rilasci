from __future__ import annotations

import threading
from pathlib import Path

from officina import registro
from officina.archivio.database import tutti, uno
from officina.sicuro.ricevuti import sul_disco

CANDIDATI_AL_MASSIMO = 40
_ricordati: dict[tuple[str, str], bool] = {}
_serratura = threading.Lock()


def _gia_visto(rotta: str, sana: str) -> bool | None:
    with _serratura:
        return _ricordati.get((rotta, sana))


def _ricorda(rotta: str, sana: str, esito: bool) -> None:
    with _serratura:
        if len(_ricordati) > 5000:
            _ricordati.clear()
        _ricordati[(rotta, sana)] = esito


def _e_l_inizio(corto: Path, lungo: Path) -> bool:
    from officina.impronte.giusto import primo_byte_diverso

    try:
        return primo_byte_diverso(corto, lungo) is None
    except OSError:
        return False


def sano_che_lo_contiene(connessione, scatto_id: int) -> int | None:
    rotto = uno(connessione,
                "SELECT f.id, f.impronta, f.dimensione, f.genere, s.data_locale, "
                "p.percorso, p.nome FROM file_media f JOIN scatti s ON s.id = f.scatto_id "
                "JOIN percorsi p ON p.file_id = f.id AND p.presente = 1 "
                "WHERE f.scatto_id = ? ORDER BY f.ruolo = 'principale' DESC, f.id LIMIT 1",
                scatto_id)
    if rotto is None or not rotto["dimensione"]:
        return None
    corto = sul_disco(rotto["percorso"])
    try:
        if corto.stat().st_size != rotto["dimensione"]:
            return None
    except OSError:
        return None
    candidati = tutti(
        connessione,
        "SELECT f.id, f.impronta, f.scatto_id, f.dimensione, "
        "(SELECT percorso FROM percorsi q WHERE q.file_id = f.id AND q.presente = 1 "
        "ORDER BY q.id LIMIT 1) AS percorso "
        "FROM file_media f WHERE f.id IN ("
        "SELECT n.file_id FROM percorsi n WHERE n.nome = ? COLLATE NOCASE "
        "UNION SELECT g.id FROM scatti t JOIN file_media g ON g.scatto_id = t.id "
        "WHERE t.giorno = substr(?, 1, 10) AND t.data_locale = ?) "
        "AND f.id != ? AND f.scatto_id != ? AND f.genere = ? AND f.dimensione > ? "
        "AND EXISTS (SELECT 1 FROM impronte i WHERE i.scatto_id = f.scatto_id) "
        "ORDER BY f.dimensione LIMIT ?",
        rotto["nome"], rotto["data_locale"], rotto["data_locale"], rotto["id"], scatto_id,
        rotto["genere"], rotto["dimensione"], CANDIDATI_AL_MASSIMO)
    for candidato in candidati:
        if not candidato["percorso"]:
            continue
        esito = _gia_visto(rotto["impronta"], candidato["impronta"])
        if esito is None:
            esito = _e_l_inizio(corto, sul_disco(candidato["percorso"]))
            _ricorda(rotto["impronta"], candidato["impronta"], esito)
        if esito:
            return candidato["scatto_id"]
    return None


def gemello_probabile(connessione, scatto_id: int) -> int | None:
    rotto = uno(connessione,
                "SELECT f.id, f.genere, f.larghezza, f.altezza, f.marca, f.modello, "
                "s.data_locale FROM file_media f JOIN scatti s ON s.id = f.scatto_id "
                "WHERE f.scatto_id = ? ORDER BY f.ruolo = 'principale' DESC, f.id LIMIT 1",
                scatto_id)
    if rotto is None or not rotto["data_locale"] or not rotto["larghezza"]:
        return None
    gemelli = {riga["scatto_id"] for riga in tutti(
        connessione,
        "SELECT g.scatto_id, g.larghezza, g.altezza, g.marca, g.modello "
        "FROM scatti t JOIN file_media g ON g.scatto_id = t.id "
        "WHERE t.giorno = substr(?, 1, 10) AND t.data_locale = ? AND t.id != ? "
        "AND t.fuori_archivio = 0 AND g.genere = ? AND g.ruolo = 'principale' "
        "AND EXISTS (SELECT 1 FROM impronte i WHERE i.scatto_id = t.id)",
        rotto["data_locale"], rotto["data_locale"], scatto_id, rotto["genere"])
        if _stessa_misura(rotto, riga) and _stessa_macchina(rotto, riga)}
    return gemelli.pop() if len(gemelli) == 1 else None


def _stessa_misura(una, altra) -> bool:
    return sorted((una["larghezza"] or 0, una["altezza"] or 0)) == sorted(
        (altra["larghezza"] or 0, altra["altezza"] or 0))


def _stessa_macchina(una, altra) -> bool:
    for chiave in ("marca", "modello"):
        if una[chiave] and altra[chiave] and una[chiave] != altra[chiave]:
            return False
    return True


TOCCATO_DA_TE = (
    "SELECT 1 FROM etichette WHERE scatto_id = ?1 "
    "UNION ALL SELECT 1 FROM persone_negli_scatti WHERE scatto_id = ?1 "
    "UNION ALL SELECT 1 FROM posti_negli_scatti WHERE scatto_id = ?1 "
    "UNION ALL SELECT 1 FROM scatti WHERE id = ?1 AND (nessuna_persona = 1 "
    "OR posto_non_so = 1 OR cuore = 1 OR evidenziato = 1 OR trim(coalesce(nota, '')) != '') "
    "LIMIT 1"
)


def _si_puo_togliere_da_solo(connessione, scatto_id: int) -> bool:
    from officina.modello import tolti

    if uno(connessione, TOCCATO_DA_TE, scatto_id) is not None:
        return False
    if tolti.perche_no(connessione, scatto_id) is not None:
        return False
    if tolti.tagli_di(connessione, [scatto_id]):
        return False
    riga = uno(connessione, "SELECT impronta FROM file_media WHERE scatto_id = ?", scatto_id)
    return bool(riga and riga["impronta"]
                and not tolti.rimesso_a_mano(connessione, riga["impronta"]))


def togli_i_pezzi_dei_sani(archivio, al_massimo: int = 500) -> list[dict]:
    from officina.modello import segnalazioni, tolti

    with archivio.lettura() as connessione:
        rotti = [riga["scatto_id"] for riga
                 in segnalazioni.non_si_aprono(connessione, al_massimo)]
    fatti = []
    for scatto_id in rotti:
        with archivio.lettura() as connessione:
            if not _si_puo_togliere_da_solo(connessione, scatto_id):
                continue
            sano = sano_che_lo_contiene(connessione, scatto_id)
        if sano is None:
            continue
        with archivio.scrittura() as connessione:
            if not _si_puo_togliere_da_solo(connessione, scatto_id):
                continue
            fatto = tolti.togli(connessione, scatto_id)
        registro.evento("scatti.pezzo_di_un_sano_tolto", scatto=scatto_id, sano=sano)
        fatti.append({**fatto, "scatto": scatto_id, "sano": sano})
    return fatti
