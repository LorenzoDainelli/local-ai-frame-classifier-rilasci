from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from officina.importazione import gruppi
from officina.archivio.database import adesso, inserisci, tutti, uno
from officina.miglioria import misura
from officina.modello import file_media
from officina.sicuro.accoglienza import SENZA_CASA
from officina.sicuro.dall_archivio import CHIUSO, DIVERSA, SI_APRE

IN_CODA = "in_coda"
IN_LAVORO = "in_lavoro"
DA_RIVEDERE = "da_rivedere"
IN_SCAMBIO = "in_scambio"
APPROVATA = "approvata"
RIFIUTATA = "rifiutata"
FALLITA = "fallita"

ATTIVE = (IN_CODA, IN_LAVORO, DA_RIVEDERE, IN_SCAMBIO)

FORMATI_FOTO = {"heic", "heif", "jpg", "jpeg", "png", "tif", "tiff", "webp",
                "avif", "bmp"}
FORMATI_VIDEO = {"mov", "mp4", "m4v", "avi", "mkv", "3gp", "webm"}


@dataclass
class Esito:

    messi: int = 0
    gia_grandi: list[str] = field(default_factory=list)
    gia_in_coda: int = 0
    gia_migliorati: int = 0
    non_adatti: list[str] = field(default_factory=list)
    assenti: list[str] = field(default_factory=list)
    ritoccati: int = 0
    con_ritocchi: int = 0
    lasciati: int = 0
    video_ritoccati: int = 0
    dall_archivio: int = 0
    chiusi: list[str] = field(default_factory=list)
    diversi: list[str] = field(default_factory=list)
    senza_casa: list[str] = field(default_factory=list)
    scatti_chiusi: int = 0
    fermo: bool = False
    altri: int = 0
    tetto: str | dict = misura.PREDEFINITO
    fps120: bool = False
    generi_grandi: set = field(default_factory=set)
    interi_coi_tagli: int = 0
    live_a_meta: int = 0

    def _misura_dei_grandi(self) -> str:
        if len(self.generi_grandi) == 1:
            return misura.nome(misura.di_genere(self.tetto, next(iter(self.generi_grandi))))
        return misura.nomi(self.tetto)

    def a_parole(self) -> str:
        pezzi = []
        if self.messi:
            pezzi.append(f"{self.messi} in coda")
        if self.interi_coi_tagli:
            pezzi.append("1 video intero resta fuori: si migliorano i suoi tagli, l'intero "
                         "solo dalla sua pagina" if self.interi_coi_tagli == 1 else
                         f"{self.interi_coi_tagli} video interi restano fuori: si migliorano "
                         "i loro tagli, gli interi solo dalla loro pagina")
        if self.dall_archivio:
            pezzi.append(f"{self.dall_archivio} dall'Archivio sicuro")
        if self.gia_grandi:
            pezzi.append(f"{len(self.gia_grandi)} scartati: sono già "
                         f"{self._misura_dei_grandi()} o più")
        if self.gia_in_coda:
            pezzi.append(f"{self.gia_in_coda} c'erano già")
        if self.gia_migliorati:
            pezzi.append(f"{self.gia_migliorati} già migliorati")
        if self.non_adatti:
            pezzi.append(f"{len(self.non_adatti)} in un formato che non si migliora")
        if self.assenti:
            pezzi.append(f"{len(self.assenti)} non sono sul disco")
        if self.chiusi:
            pezzi.append(f"{len(self.chiusi)} sono solo nell'Archivio sicuro, che è chiuso")
        if self.diversi:
            pezzi.append(f"{len(self.diversi)} nell'Archivio sicuro hanno una versione "
                         "diversa dell'originale")
        if self.senza_casa:
            pezzi.append(f"{len(self.senza_casa)} sono nell'Archivio sicuro, ma non so in "
                         "che cartella stavano")
        if self.con_ritocchi:
            pezzi.append("1 ritoccato: il pixelato si rifà sopra quando lo tieni"
                         if self.con_ritocchi == 1 else
                         f"{self.con_ritocchi} ritoccati: il pixelato si rifà sopra quando li "
                         "tieni")
        if self.lasciati:
            pezzi.append(f"{self.lasciati} ritoccati lasciati come sono")
        if self.video_ritoccati:
            pezzi.append("1 video ritoccato: per ora i video ritoccati non si migliorano"
                         if self.video_ritoccati == 1 else
                         f"{self.video_ritoccati} video ritoccati: per ora i video ritoccati "
                         "non si migliorano")
        if self.live_a_meta:
            pezzi.append("1 Live lasciata com'è: la foto o il video non si migliora, e una Live "
                         "a metà si vedrebbe strana" if self.live_a_meta == 1 else
                         f"{self.live_a_meta} Live lasciate come sono: la foto o il video non "
                         "si migliora, e una Live a metà si vedrebbe strana")
        if self.ritoccati:
            pezzi.append("1 ritoccato aspetta che tu dica sì" if self.ritoccati == 1 else
                         f"{self.ritoccati} ritoccati aspettano che tu dica sì")
        return " · ".join(pezzi) if pezzi else "niente da mettere in coda"


def _formato(riga: sqlite3.Row, percorso: Path) -> str:
    return str(riga["formato"] or percorso.suffix.lstrip(".")).casefold()


def si_migliora(riga: sqlite3.Row, percorso: Path) -> bool:
    formato = _formato(riga, percorso)
    if riga["genere"] == "immagine":
        return formato in FORMATI_FOTO
    return formato in FORMATI_VIDEO


def file_da_guardare(connessione: sqlite3.Connection,
                     scatto_id: int) -> list[sqlite3.Row]:
    return [riga for riga in file_media.di_scatto(connessione, scatto_id)
            if riga["ruolo"] in ("principale", "movimento")]


def e_una_live(connessione: sqlite3.Connection, scatto_id: int) -> bool:
    riga = uno(connessione, "SELECT genere FROM scatti WHERE id = ?", scatto_id)
    return riga is not None and riga["genere"] == "live"


def compagne(connessione: sqlite3.Connection,
             miglioria_id: int) -> list[tuple[int, sqlite3.Row | None]]:
    riga = per_id(connessione, miglioria_id)
    if riga is None or not e_una_live(connessione, riga["scatto_id"]):
        return []
    suoi = [r["id"] for r in file_da_guardare(connessione, riga["scatto_id"])]
    if riga["file_id"] not in suoi:
        return []
    return [(file_id, uno(connessione, "SELECT * FROM migliorie WHERE file_id = ? "
                                       "ORDER BY id DESC LIMIT 1", file_id))
            for file_id in suoi if file_id != riga["file_id"]]


def _gia(connessione: sqlite3.Connection, file_id: int) -> sqlite3.Row | None:
    return uno(connessione,
               "SELECT stato FROM migliorie WHERE file_id = ? AND stato IN "
               "('in_coda','in_lavoro','da_rivedere','in_scambio','approvata')",
               file_id)


def e_ritoccato(connessione: sqlite3.Connection, file_id: int) -> bool:
    return uno(connessione, "SELECT 1 FROM ritoccate WHERE file_id = ?",
               file_id) is not None


def _ritoccati(connessione: sqlite3.Connection, righe) -> list[sqlite3.Row]:
    return [riga for riga in righe
            if _gia(connessione, riga["id"]) is None and e_ritoccato(connessione, riga["id"])]


def _con_video(ritoccati: list[sqlite3.Row]) -> bool:
    return any(riga["genere"] != "immagine" for riga in ritoccati)


def ritoccati_da_chiedere(connessione: sqlite3.Connection, scatti) -> int:
    conta = 0
    for scatto_id in scatti:
        suoi_ritocchi = _ritoccati(connessione, file_da_guardare(connessione, scatto_id))
        if suoi_ritocchi and not _con_video(suoi_ritocchi):
            conta += 1
    return conta


def coi_tagli(connessione: sqlite3.Connection, scatti) -> dict[int, list[int]]:
    from officina.modello import tolti

    voluti = {int(s) for s in scatti}
    trovati: dict[int, list[int]] = {}
    for taglio, originale in tolti.legami_dei_tagli(connessione):
        if originale in voluti:
            trovati.setdefault(originale, []).append(taglio)
    return {originale: sorted(set(tagli)) for originale, tagli in trovati.items()}


def _coi_loro_tagli(connessione: sqlite3.Connection, scelti: list[int], esito: Esito,
                    anche_gli_interi: bool) -> list[int]:
    tagli = coi_tagli(connessione, scelti)
    fuori: list[int] = []
    for scatto_id in scelti:
        fuori.extend(tagli.get(scatto_id, []))
        if scatto_id not in tagli or anche_gli_interi:
            fuori.append(scatto_id)
        else:
            esito.interi_coi_tagli += 1
    return list(dict.fromkeys(fuori))


def metti(connessione: sqlite3.Connection, scatti: list[int],
          ritoccati: bool | None = None, *, chiedi_l_archivio: bool = False,
          fps120: bool = False, anche_gli_interi: bool = False) -> Esito:
    esito = Esito(tetto=misura.letti(connessione), fps120=bool(fps120))
    scelti = list(dict.fromkeys(int(s) for s in scatti))
    scelti = _coi_loro_tagli(connessione, scelti, esito, anche_gli_interi)
    if ritoccati is None:
        esito.ritoccati = ritoccati_da_chiedere(connessione, scelti)
        if esito.ritoccati:
            return esito
    connessione.execute("SAVEPOINT metti_in_coda")
    try:
        _metti_tutti(connessione, scelti, ritoccati, esito)
        if chiedi_l_archivio and esito.chiusi:
            connessione.execute("ROLLBACK TO metti_in_coda")
            return Esito(chiusi=esito.chiusi, scatti_chiusi=esito.scatti_chiusi, fermo=True,
                         altri=esito.messi, interi_coi_tagli=esito.interi_coi_tagli)
    finally:
        connessione.execute("RELEASE metti_in_coda")
    return esito


def _metti_tutti(connessione: sqlite3.Connection, scelti: list[int],
                 ritoccati: bool | None, esito: Esito) -> None:
    for scatto_id in scelti:
        righe = file_da_guardare(connessione, scatto_id)
        suoi_ritocchi = _ritoccati(connessione, righe)
        ritoccato = bool(suoi_ritocchi)
        if ritoccato and _con_video(suoi_ritocchi):
            esito.video_ritoccati += 1
            continue
        if ritoccato and not ritoccati:
            esito.lasciati += 1
            continue
        messi, chiusi = esito.messi, len(esito.chiusi)
        live = len(righe) > 1 and e_una_live(connessione, scatto_id)
        if live:
            connessione.execute("SAVEPOINT una_live")
            dall_archivio = esito.dall_archivio
        for riga in righe:
            _metti_uno(connessione, riga, esito)
        if live:
            if all(_gia(connessione, riga["id"]) is not None for riga in righe):
                connessione.execute("RELEASE una_live")
            else:
                connessione.execute("ROLLBACK TO una_live")
                connessione.execute("RELEASE una_live")
                esito.messi, esito.dall_archivio = messi, dall_archivio
                esito.live_a_meta += 1
        if ritoccato and esito.messi > messi:
            esito.con_ritocchi += 1
        if len(esito.chiusi) > chiusi:
            esito.scatti_chiusi += 1


def _metti_uno(connessione: sqlite3.Connection, riga: sqlite3.Row,
               esito: Esito) -> None:
    gia = _gia(connessione, riga["id"])
    if gia is not None:
        if gia["stato"] == APPROVATA:
            esito.gia_migliorati += 1
        else:
            esito.gia_in_coda += 1
        return

    percorso = file_media.percorso_migliore(connessione, riga["id"])
    dall_archivio = percorso is None
    if dall_archivio:
        percorso, perche = file_media.casa_nell_archivio(connessione, riga["id"])
        if percorso is None:
            _non_messo(esito, perche).append(_un_nome(connessione, riga["id"]))
            return
    nome = percorso.name
    if not si_migliora(riga, percorso):
        esito.non_adatti.append(nome)
        return
    larghezza, altezza = riga["larghezza"], riga["altezza"]
    if (larghezza and altezza and misura.e_gia_grande(
            larghezza, altezza, misura.di_genere(esito.tetto, riga["genere"]))
            and not _da_fare_a_120(riga, esito)):
        esito.gia_grandi.append(nome)
        esito.generi_grandi.add(riga["genere"])
        return

    inserisci(
        connessione,
        "INSERT INTO migliorie (file_id, scatto_id, stato, impronta_originale, "
        "percorso_originale, larghezza_prima, altezza_prima, messa_il) "
        "VALUES (?,?,?,?,?,?,?,?)",
        riga["id"], riga["scatto_id"], IN_CODA, riga["impronta"],
        str(percorso), larghezza, altezza, adesso())
    esito.messi += 1
    esito.dall_archivio += dall_archivio


def _da_fare_a_120(riga: sqlite3.Row, esito: Esito) -> bool:
    from officina.miglioria import centoventi

    if not esito.fps120 or riga["genere"] != "video":
        return False
    return centoventi.arrivo(riga["fps"]) is not None


def _non_messo(esito: Esito, perche: str) -> list[str]:
    if perche in (CHIUSO, SI_APRE):
        return esito.chiusi
    if perche == DIVERSA:
        return esito.diversi
    if perche == SENZA_CASA:
        return esito.senza_casa
    return esito.assenti


def _un_nome(connessione: sqlite3.Connection, file_id: int) -> str:
    riga = uno(connessione,
               "SELECT nome FROM percorsi WHERE file_id = ? ORDER BY id LIMIT 1",
               file_id)
    return riga["nome"] if riga else f"file {file_id}"


def per_id(connessione: sqlite3.Connection, miglioria_id: int) -> sqlite3.Row | None:
    return uno(connessione, "SELECT * FROM migliorie WHERE id = ?", miglioria_id)


def prossime(connessione: sqlite3.Connection, salta=(), quante: int = 1) -> list:
    return tutti(connessione,
                 "SELECT m.*, f.genere AS genere_del_file FROM migliorie m "
                 "JOIN file_media f ON f.id = m.file_id "
                 "JOIN scatti s ON s.id = f.scatto_id WHERE m.stato = ? "
                 "AND m.id NOT IN (SELECT value FROM json_each(?))"
                 + gruppi.clausola(connessione, "miglioramento")
                 + " ORDER BY m.id LIMIT ?",
                 IN_CODA, json.dumps(sorted({int(numero) for numero in salta})),
                 int(quante))


def prossima(connessione: sqlite3.Connection, salta=()) -> sqlite3.Row | None:
    return uno(connessione,
               "SELECT m.* FROM migliorie m JOIN file_media f ON f.id = m.file_id "
               "JOIN scatti s ON s.id = f.scatto_id WHERE m.stato = ? "
               "AND m.id NOT IN (SELECT value FROM json_each(?))"
               + gruppi.clausola(connessione, "miglioramento")
               + " ORDER BY m.id LIMIT 1",
               IN_CODA, json.dumps(sorted({int(numero) for numero in salta})))


def in_stato(connessione: sqlite3.Connection, stato: str) -> list[sqlite3.Row]:
    return tutti(connessione,
                 "SELECT * FROM migliorie WHERE stato = ? ORDER BY id", stato)


def conteggi(connessione: sqlite3.Connection) -> dict[str, int]:
    fuori = {stato: 0 for stato in (IN_CODA, IN_LAVORO, DA_RIVEDERE, IN_SCAMBIO,
                                    APPROVATA, RIFIUTATA, FALLITA)}
    for riga in tutti(connessione,
                      "SELECT stato, count(*) AS q FROM migliorie GROUP BY stato"):
        fuori[riga["stato"]] = riga["q"]
    return fuori


AGGIORNA = {
    "fedelta": "UPDATE migliorie SET fedelta = ? WHERE id = ?",
    "in_revisione": "UPDATE migliorie SET in_revisione = ? WHERE id = ?",
    "impronta_migliorata":
        "UPDATE migliorie SET impronta_migliorata = ? WHERE id = ?",
    "percorso_migliorata":
        "UPDATE migliorie SET percorso_migliorata = ? WHERE id = ?",
    "percorso_spostato": "UPDATE migliorie SET percorso_spostato = ? WHERE id = ?",
    "motori": "UPDATE migliorie SET motori = ? WHERE id = ?",
    "guasto": "UPDATE migliorie SET guasto = ? WHERE id = ?",
    "larghezza_dopo": "UPDATE migliorie SET larghezza_dopo = ? WHERE id = ?",
    "altezza_dopo": "UPDATE migliorie SET altezza_dopo = ? WHERE id = ?",
    "larghezza_prima": "UPDATE migliorie SET larghezza_prima = ? WHERE id = ?",
    "altezza_prima": "UPDATE migliorie SET altezza_prima = ? WHERE id = ?",
    "finita_il": "UPDATE migliorie SET finita_il = ? WHERE id = ?",
    "decisa_il": "UPDATE migliorie SET decisa_il = ? WHERE id = ?",
}


def segna(connessione: sqlite3.Connection, miglioria_id: int, stato: str,
          **campi) -> None:
    sconosciuti = set(campi) - set(AGGIORNA)
    if sconosciuti:
        raise ValueError(f"campi sconosciuti: {sorted(sconosciuti)}")
    connessione.execute(
        "UPDATE migliorie SET in_sospeso = CASE WHEN stato = ? THEN in_sospeso END, "
        "sospesa_il = CASE WHEN stato = ? THEN sospesa_il END, stato = ? WHERE id = ?",
        (stato, stato, stato, miglioria_id))
    for nome, valore in campi.items():
        connessione.execute(AGGIORNA[nome], (valore, miglioria_id))


def togli(connessione: sqlite3.Connection, miglioria_id: int) -> bool:
    return connessione.execute(
        "DELETE FROM migliorie WHERE id = ? AND stato = ?",
        (miglioria_id, IN_CODA)).rowcount > 0


def ultima_in_coda(connessione: sqlite3.Connection) -> int | None:
    return uno(connessione, "SELECT MAX(id) AS id FROM migliorie WHERE stato = ?",
               IN_CODA)["id"]


def togli_quelle_in_coda(connessione: sqlite3.Connection,
                         fino_a: int) -> list[sqlite3.Row]:
    tolte = tutti(connessione, "SELECT * FROM migliorie WHERE stato = ? AND id <= ? "
                  "ORDER BY id", IN_CODA, int(fino_a))
    connessione.execute("DELETE FROM migliorie WHERE stato = ? AND id <= ?",
                        (IN_CODA, int(fino_a)))
    return tolte


def riprendi_interrotte(connessione: sqlite3.Connection) -> list[sqlite3.Row]:
    interrotte = in_stato(connessione, IN_LAVORO)
    connessione.execute(
        "UPDATE migliorie SET stato = ?, in_revisione = NULL, guasto = NULL "
        "WHERE stato = ?", (IN_CODA, IN_LAVORO))
    return interrotte


def di_impronta_migliorata(connessione: sqlite3.Connection,
                           impronta: str) -> sqlite3.Row | None:
    return uno(connessione,
               "SELECT * FROM migliorie WHERE impronta_migliorata = ? "
               "AND stato IN ('da_rivedere','in_scambio','approvata') ORDER BY id DESC LIMIT 1",
               impronta)
