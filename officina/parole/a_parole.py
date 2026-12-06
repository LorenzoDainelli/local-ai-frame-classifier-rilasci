from __future__ import annotations

import json
import sqlite3
import threading
from collections import OrderedDict
from itertools import pairwise
from pathlib import Path

from officina import registro
from officina.archivio.database import adesso, tutti, uno
from officina.descrittori import vettori
from officina.errori import ErroreOfficina, OperazioneNonPermessa
from officina.modello import frasi
from officina.modello import impronte as magazzino
from officina.parole import volte as contatore

SOGLIA_DI_PARTENZA = 0.055
RISPOSTE_PER_IMPARARE = 2
ESEMPI_DI_VOLTE = 50
ESEMPI_DALLE_ETICHETTE = 100
SOGLIE_TENUTE = 256
QUARTO = 4


def _modello(connessione: sqlite3.Connection, cartella_modelli: Path) -> tuple[str | None, str, str]:
    from officina import ricerca

    nome, avviso = ricerca.per_le_parole(connessione, Path(cartella_modelli))
    if nome is None:
        return None, "", avviso
    return nome, dict(magazzino.modelli_presenti(connessione))[nome], ""


def mancanti(connessione: sqlite3.Connection, cartella_modelli: Path, nodo_id: int) -> dict:
    nome, versione, _ = _modello(connessione, cartella_modelli)
    if nome is None:
        return {"nome": None, "versione": "", "frasi": []}
    dati = frasi.del_nodo(connessione, nodo_id)
    da_fare = [{"id": f["id"], "testo": f["testo"]} for f in dati["si"] + dati["no"] if uno(
        connessione, "SELECT 1 FROM vettori_delle_frasi WHERE frase_id = ? AND descrittore = ? "
        "AND versione = ?", f["id"], nome, versione) is None]
    return {"nome": nome, "versione": versione, "frasi": da_fare}


def _riscritte(cartella_modelli: Path, testi: list[str]) -> list[list[str]]:
    from officina import lingua
    from officina.lingua.riformulatore import forme_fisse

    if not testi:
        return []
    if not lingua.in_casa(Path(cartella_modelli)):
        return [list(forme_fisse(testo).modi) or [testo] for testo in testi]
    riformulatore = lingua.apri(Path(cartella_modelli))
    try:
        return [list(riformulatore.riformula(testo).modi) or [testo] for testo in testi]
    finally:
        riformulatore.chiudi()


def calcola(cartella_modelli: Path, da_fare: dict) -> list[tuple[int, int, bytes]]:
    from officina import ricerca

    fuori = []
    tutte = _riscritte(cartella_modelli, [frase["testo"] for frase in da_fare["frasi"]])
    for frase, modi in zip(da_fare["frasi"], tutte, strict=True):
        righe = ricerca._parole_in_vettori(da_fare["nome"], Path(cartella_modelli), modi)
        fuori.append((frase["id"], len(righe), b"".join(vettori.a_byte(riga) for riga in righe)))
    return fuori


def salva_i_vettori(connessione: sqlite3.Connection, da_fare: dict,
                    calcolati: list[tuple[int, int, bytes]]) -> None:
    for frase_id, modi, dati in calcolati:
        if uno(connessione, "SELECT 1 FROM frasi_dei_nodi WHERE id = ?", frase_id) is None:
            continue
        connessione.execute(
            "INSERT OR REPLACE INTO vettori_delle_frasi (frase_id, descrittore, versione, modi, valori, "
            "creato_il) VALUES (?, ?, ?, ?, ?, ?)",
            (frase_id, da_fare["nome"], da_fare["versione"], modi, dati, adesso()))


def prepara(connessione: sqlite3.Connection, cartella_modelli: Path, nodo_id: int) -> None:
    da_fare = mancanti(connessione, cartella_modelli, nodo_id)
    if da_fare["frasi"]:
        salva_i_vettori(connessione, da_fare, calcola(cartella_modelli, da_fare))


_in_preparazione: set[int] = set()
_serratura_preparazione = threading.Lock()
GIRI_DI_PREPARAZIONE = 3


def prepara_in_disparte(archivio, nodo_id: int) -> bool:
    with _serratura_preparazione:
        if nodo_id in _in_preparazione:
            return False
        _in_preparazione.add(nodo_id)

    def lavora() -> None:
        try:
            for _ in range(GIRI_DI_PREPARAZIONE):
                with archivio.lettura() as connessione:
                    da_fare = mancanti(connessione, archivio.dove.modelli, nodo_id)
                if not da_fare["frasi"]:
                    return
                calcolati = calcola(archivio.dove.modelli, da_fare)
                with archivio.scrittura() as connessione:
                    salva_i_vettori(connessione, da_fare, calcolati)
        except (ErroreOfficina, OSError, RuntimeError, ValueError, sqlite3.Error) as errore:
            registro.avviso("parole.frasi_non_in_numeri", tipo=registro.tipo_di(errore))
        finally:
            with _serratura_preparazione:
                _in_preparazione.discard(nodo_id)

    threading.Thread(target=lavora, daemon=True, name="frasi-in-numeri").start()
    return True


def _matrice_delle_frasi(connessione: sqlite3.Connection, nome: str, versione: str,
                         elenco: list[dict]):
    numpy = vettori.numpy_o_spiega()
    fuori = []
    for frase in elenco:
        riga = uno(connessione, "SELECT modi, valori FROM vettori_delle_frasi WHERE frase_id = ? "
                   "AND descrittore = ? AND versione = ?", frase["id"], nome, versione)
        if riga is None:
            continue
        valori = numpy.frombuffer(riga["valori"], dtype="<f4").reshape(riga["modi"], -1)
        fuori.append((frase, valori))
    return fuori


def _impronte_di(connessione: sqlite3.Connection, nome: str, versione: str,
                 scatti_ids: list[int]) -> dict:
    ids, dati = magazzino.tutti_i_fotogrammi(connessione, nome, versione, "intera", scatti_ids)
    gruppi: dict[int, list[bytes]] = {}
    for scatto_id, valori in zip(ids, dati, strict=True):
        gruppi.setdefault(scatto_id, []).append(valori)
    fuori = {}
    for scatto_id, valori in gruppi.items():
        try:
            fuori[scatto_id] = vettori.matrice(valori)
        except ErroreOfficina:
            continue
    return fuori


def _quanto_somiglia(immagini, frasi_e_vettori) -> list[tuple[dict, float]]:
    numpy = vettori.numpy_o_spiega()
    fuori = []
    for frase, valori in frasi_e_vettori:
        if valori.shape[1] != immagini.shape[1]:
            continue
        per_fotogramma = (immagini @ valori.T).max(axis=1)
        migliori = numpy.sort(per_fotogramma)[::-1][:max(1, len(per_fotogramma) // QUARTO)]
        fuori.append((frase, float(migliori.mean())))
    return fuori


def _punteggi(immagini, si: list, no: list) -> dict | None:
    if immagini is None:
        return None
    pro = _quanto_somiglia(immagini, si)
    contro = _quanto_somiglia(immagini, no)
    if not pro:
        return None
    vicina, simile = max(pro, key=lambda x: x[1])
    lontana, opposta = max(contro, key=lambda x: x[1]) if contro else (None, None)
    return {"simile": simile, "frase": vicina, "contro": opposta, "frase_contro": lontana}


def _ramo(connessione: sqlite3.Connection, nodo_id: int) -> list[int]:
    return [riga["id"] for riga in tutti(
        connessione,
        "WITH RECURSIVE ramo(id) AS (SELECT ? UNION SELECT n.id FROM nodi n JOIN ramo r "
        "ON n.genitore_id = r.id) SELECT id FROM ramo", nodo_id)]


def _risposte_passate(connessione: sqlite3.Connection, nodo_id: int) -> dict[int, bool]:
    ramo = _ramo(connessione, nodo_id)
    segnaposti = ",".join("?" * len(ramo))
    fuori: dict[int, bool] = {}
    for riga in tutti(
            connessione,
            f"SELECT scatto_id, max(stato = 'si') AS si FROM etichette WHERE nodo_id IN ({segnaposti}) "
            "AND origine = 'utente' GROUP BY scatto_id "
            "ORDER BY max(creata_il) DESC LIMIT ?", *ramo, ESEMPI_DALLE_ETICHETTE):
        fuori[riga["scatto_id"]] = bool(riga["si"])
    for riga in tutti(connessione, "SELECT scatto_id, giusta FROM risposte_a_parole "
                      "WHERE nodo_id = ?", nodo_id):
        fuori[riga["scatto_id"]] = bool(riga["giusta"])
    return fuori


def _segno(connessione: sqlite3.Connection, nodo_id: int, nome: str, versione: str,
           si: list, no: list) -> tuple:
    ramo = _ramo(connessione, nodo_id)
    segnaposti = ",".join("?" * len(ramo))
    etichette = tuple(uno(connessione, f"SELECT count(*) AS q, max(rowid) AS m, max(creata_il) AS c "
                          f"FROM etichette WHERE nodo_id IN ({segnaposti})", *ramo))
    risposte = tuple(uno(connessione, "SELECT count(*) AS q, max(id) AS m, max(data_il) AS c "
                         "FROM risposte_a_parole WHERE nodo_id = ?", nodo_id))
    dove = connessione.execute("PRAGMA database_list").fetchone()[2]
    return (dove, nodo_id, nome, versione, tuple(f["id"] for f, _ in si),
            tuple(f["id"] for f, _ in no), etichette, risposte)


_soglie: OrderedDict[tuple, dict] = OrderedDict()
_serratura = threading.Lock()


def _soglia_del_nodo(connessione: sqlite3.Connection, nodo_id: int, nome: str, versione: str,
                     si: list, no: list) -> dict:
    chiave = _segno(connessione, nodo_id, nome, versione, si, no)
    with _serratura:
        gia = _soglie.get(chiave)
        if gia is not None:
            _soglie.move_to_end(chiave)
            return gia
    passate = _risposte_passate(connessione, nodo_id)
    immagini = _impronte_di(connessione, nome, versione, list(passate))
    punti = []
    for scatto_id, giusta in passate.items():
        fatti = _punteggi(immagini.get(scatto_id), si, no)
        if fatti is not None:
            punti.append((fatti["simile"], giusta))
    soglia = soglia_imparata(punti)
    with _serratura:
        _soglie[chiave] = soglia
        while len(_soglie) > SOGLIE_TENUTE:
            _soglie.popitem(last=False)
    return soglia


def _giudica(punti: dict, soglia: dict) -> dict:
    supera = punti["simile"] >= soglia["soglia"]
    batte = punti["contro"] is None or punti["simile"] > punti["contro"]
    incerta = (not soglia["imparata"]
               or soglia["da"] <= punti["simile"] <= soglia["a"]
               or (punti["contro"] is not None and supera and not batte))
    return {
        "propone": supera and batte, "incerta": incerta,
        "simile": round(punti["simile"], 4), "soglia": round(soglia["soglia"], 4),
        "imparata": soglia["imparata"], "risposte": soglia["risposte"],
        "frase": punti["frase"]["testo"],
        "frase_contro": punti["frase_contro"]["testo"] if punti["frase_contro"] and not batte else None,
        "contro": round(punti["contro"], 4) if punti["contro"] is not None else None,
    }


def soglia_imparata(punti_e_risposte: list[tuple[float, bool]]) -> dict:
    si = sorted(p for p, giusta in punti_e_risposte if giusta)
    no = sorted(p for p, giusta in punti_e_risposte if not giusta)
    if len(si) < RISPOSTE_PER_IMPARARE or len(no) < RISPOSTE_PER_IMPARARE:
        return {"soglia": SOGLIA_DI_PARTENZA, "imparata": False, "da": None, "a": None,
                "risposte": len(punti_e_risposte)}
    tutti_i_punti = sorted(set(si + no))
    candidati = [(a + b) / 2 for a, b in pairwise(tutti_i_punti)] or tutti_i_punti
    errori = [(sum(p < c for p in si) + sum(p >= c for p in no), c) for c in candidati]
    meno = min(e for e, _ in errori)
    migliori = [c for e, c in errori if e == meno]
    soglia = migliori[len(migliori) // 2]
    basso, alto = sorted((no[-1], si[0]))
    return {"soglia": soglia, "imparata": True, "da": basso, "a": alto,
            "risposte": len(punti_e_risposte)}


def _serie_della_persona(connessione: sqlite3.Connection, file_id: int, nodo_id: int) -> list:
    return [(r["istante_ms"], r["x"], r["y"], r["w"], r["h"]) for r in tutti(
        connessione,
        "SELECT istante_ms, x, y, w, h FROM sagome WHERE file_id = ? AND nodo_id = ? "
        "AND fotogramma >= 0 AND buona = 1 AND istante_ms IS NOT NULL ORDER BY fotogramma",
        file_id, nodo_id)]


def _salto_imparato(connessione: sqlite3.Connection, nodo_id: int, salvo_file: int | None) -> float:
    esempi = []
    for riga in tutti(connessione,
                      "SELECT file_id, volte_giuste FROM risposte_a_parole WHERE nodo_id = ? "
                      "AND volte_giuste IS NOT NULL AND file_id IS NOT NULL ORDER BY id DESC LIMIT ?",
                      nodo_id, ESEMPI_DI_VOLTE):
        if riga["file_id"] == salvo_file:
            continue
        serie = _serie_della_persona(connessione, riga["file_id"], nodo_id)
        if serie:
            esempi.append((serie, riga["volte_giuste"]))
    return contatore.impara_il_salto(esempi)


def _persone_nel_video(connessione: sqlite3.Connection, scatto_id: int) -> int:
    riga = uno(connessione, "SELECT max(q) AS q FROM (SELECT count(*) AS q FROM corpi "
               "WHERE scatto_id = ? GROUP BY fotogramma)", scatto_id)
    return int(riga["q"] or 0) if riga else 0


def proposta(connessione: sqlite3.Connection, cartella_modelli: Path, scatto_id: int,
             nodo_id: int, file_id: int | None = None, video: bool = False) -> dict:
    dati = frasi.del_nodo(connessione, nodo_id)
    fuori = {"nodo_id": nodo_id, "frasi": len(dati["si"]), "frasi_contro": len(dati["no"]),
             "conta_le_volte": dati["conta_le_volte"], "figli": dati["figli"]}
    risposta = uno(connessione, "SELECT giusta, volte_giuste, segni FROM risposte_a_parole "
                   "WHERE scatto_id = ? AND nodo_id = ?", scatto_id, nodo_id)
    fuori["risposta"] = None if risposta is None else {
        "giusta": bool(risposta["giusta"]), "volte": risposta["volte_giuste"],
        "segni": json.loads(risposta["segni"]) if risposta["segni"] else None}
    if not dati["si"]:
        return {**fuori, "stato": "senza_frasi"}
    nome, versione, avviso = _modello(connessione, cartella_modelli)
    if nome is None:
        return {**fuori, "stato": "senza_modello", "avviso": avviso}
    si = _matrice_delle_frasi(connessione, nome, versione, dati["si"])
    no = _matrice_delle_frasi(connessione, nome, versione, dati["no"])
    punti = _punteggi(_impronte_di(connessione, nome, versione, [scatto_id]).get(scatto_id), si, no)
    if punti is None:
        return {**fuori, "stato": "senza_impronte"}
    soglia = _soglia_del_nodo(connessione, nodo_id, nome, versione, si, no)
    fuori.update({"stato": "pronta", **_giudica(punti, soglia)})
    if dati["conta_le_volte"] and video and file_id is not None:
        fuori["persone"] = _persone_nel_video(connessione, scatto_id)
        serie = _serie_della_persona(connessione, file_id, nodo_id)
        salto = _salto_imparato(connessione, nodo_id, file_id)
        conto = contatore.conta(serie, salto) if serie else None
        if conto is None:
            fuori["volte"] = {"stato": "senza_persona" if not serie else "troppo_corto"}
        else:
            figlio = frasi.il_figlio_per(connessione, nodo_id, conto.volte)
            fuori["volte"] = {"stato": "contate", "volte": conto.volte, "istanti_ms": conto.istanti_ms,
                              "sicuro": conto.sicuro, "dubbi": conto.dubbi, "figlio": figlio,
                              "salto": salto}
    return fuori


def proposte_dello_scatto(connessione: sqlite3.Connection, cartella_modelli: Path,
                          scatto_id: int, escludi: set[int]) -> list[dict]:
    idee = sorted(frasi.con_le_frasi(connessione) - set(escludi))
    if not idee:
        return []
    nome, versione, _ = _modello(connessione, cartella_modelli)
    if nome is None:
        return []
    immagini = _impronte_di(connessione, nome, versione, [scatto_id]).get(scatto_id)
    if immagini is None:
        return []
    fuori = []
    for nodo_id in idee:
        riga = uno(connessione, "SELECT nome, stato FROM nodi WHERE id = ?", nodo_id)
        if riga is None or riga["stato"] != "attivo":
            continue
        dati = frasi.del_nodo(connessione, nodo_id)
        si = _matrice_delle_frasi(connessione, nome, versione, dati["si"])
        no = _matrice_delle_frasi(connessione, nome, versione, dati["no"])
        punti = _punteggi(immagini, si, no)
        if punti is None:
            continue
        giudizio = _giudica(punti, _soglia_del_nodo(connessione, nodo_id, nome, versione, si, no))
        if giudizio["propone"]:
            fuori.append({"nodo_id": nodo_id, "nome": riga["nome"], **giudizio})
    fuori.sort(key=lambda voce: voce["soglia"] - voce["simile"])
    return fuori


def perche_a_parole(voce: dict) -> str:
    testo = f"Somiglia alla tua frase «{voce['frase']}»."
    if voce.get("incerta"):
        testo += (" Non ho ancora abbastanza risposte tue per fidarmi: dimmi se è giusta."
                  if not voce.get("imparata") else " È vicina al confine fra sì e no: controlla.")
    return testo


def rispondi(connessione: sqlite3.Connection, scatto_id: int, nodo_id: int, giusta: bool,
             file_id: int | None = None, volte_ia: int | None = None,
             volte_giuste: int | None = None, segni: list[int] | None = None,
             perche_no: str | None = None) -> dict:
    if uno(connessione, "SELECT 1 FROM scatti WHERE id = ?", scatto_id) is None:
        raise OperazioneNonPermessa("Questo scatto non c'è più.")
    frasi.del_nodo(connessione, nodo_id)
    for numero in (volte_ia, volte_giuste):
        if numero is not None and not 0 <= numero <= contatore_massimo():
            raise OperazioneNonPermessa(f"Al massimo {contatore_massimo()} volte.")
    if segni is not None:
        segni = sorted(int(t) for t in segni if isinstance(t, (int, float)) and t >= 0)
    connessione.execute(
        "INSERT INTO risposte_a_parole (scatto_id, file_id, nodo_id, giusta, volte_ia, volte_giuste, "
        "segni, data_il) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(scatto_id, nodo_id) DO UPDATE SET file_id = excluded.file_id, "
        "giusta = excluded.giusta, volte_ia = excluded.volte_ia, volte_giuste = excluded.volte_giuste, "
        "segni = excluded.segni, data_il = excluded.data_il",
        (scatto_id, file_id, nodo_id, 1 if giusta else 0, volte_ia,
         volte_giuste if giusta else None, json.dumps(segni) if segni is not None else None, adesso()))
    if not giusta and perche_no and perche_no.strip():
        frasi.aggiungi(connessione, nodo_id, perche_no, contro=True)
    figlio = None
    if giusta and volte_giuste is not None:
        figlio = frasi.il_figlio_per(connessione, nodo_id, volte_giuste)
    return {"figlio": figlio}


def contatore_massimo() -> int:
    return frasi.VOLTE_MASSIME
