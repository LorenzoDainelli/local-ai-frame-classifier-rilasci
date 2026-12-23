from __future__ import annotations

import os
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path

from officina import registro
from officina.archivio import copie, in_anticipo, motore
from officina.errori import ErroreOfficina

GB = 1024 ** 3
VALE_LA_PENA = 0.1
PESO_VERO_DEI_RIQUADRI = 1.25
OGNI_ISTRUZIONI = 200_000
TIENI = "c-piccola"
ASPETTA = "Prima aspetta che finisca: {cosa}. Non ho toccato niente."

_basta = threading.Event()
_libero = threading.Event()
_libero.set()
_uno_alla_volta = threading.Lock()


class Fermata(Exception):
    pass


class Cambiata(Exception):
    pass


@dataclass(frozen=True)
class Conto:
    copia: copie.Copia
    dopo: int
    tranne: dict

    @property
    def vale(self) -> bool:
        return self.copia.byte - self.dopo >= max(self.copia.byte * VALE_LA_PENA, 1)


def _riquadri_di_troppo(connessione, cartella_modelli: Path) -> tuple[dict, int]:
    from officina import descrittori

    tabelle = {riga[0] for riga in connessione.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()}
    if "impronte" not in tabelle:
        return {}, 0
    condizioni, byte = [], 0
    for nome, altro in descrittori.RIQUADRI_DI.items():
        if descrittori.usa_i_riquadri(nome, cartella_modelli):
            continue
        scatti = [int(riga[0]) for riga in connessione.execute(
            """
            SELECT DISTINCT scatto_id FROM impronte
            WHERE descrittore = ? AND inquadratura = 'intera'
            INTERSECT
            SELECT DISTINCT scatto_id FROM impronte
            WHERE descrittore = ? AND inquadratura >= 'griglia_' AND inquadratura < 'griglia`'
            """, (nome, altro)).fetchall()]
        if not scatti:
            continue
        condizione = (f"descrittore = '{nome}' AND inquadratura >= 'griglia_' "
                      "AND inquadratura < 'griglia`' AND scatto_id IN "
                      f"({', '.join(str(uno) for uno in scatti)})")
        quante, numeri = connessione.execute(
            "SELECT count(*), coalesce(sum(dimensione), 0) FROM impronte "
            "WHERE " + condizione).fetchone()
        if quante:
            condizioni.append(f"({condizione})")
            byte += 4 * int(numeri)
    return ({"impronte": " OR ".join(condizioni)} if condizioni else {}), byte


def _pesa(copia: copie.Copia, cartella_modelli: Path) -> Conto:
    connessione = motore.solo_per_leggere(copia.percorso, motore.chiave_per(copia.percorso))
    try:
        pagine, vuote, grande = (
            int(connessione.execute(f"PRAGMA {nome}").fetchone()[0])
            for nome in ("page_count", "freelist_count", "page_size"))
        tranne, byte = _riquadri_di_troppo(connessione, cartella_modelli)
    finally:
        connessione.close()
    dopo = (pagine - vuote) * grande - int(byte * PESO_VERO_DEI_RIQUADRI)
    return Conto(copia, max(grande, dopo), tranne)


def conta(archivio) -> tuple[list[Conto], int]:
    conti, illeggibili = [], 0
    prenotata = copie.prenotata(archivio.dove)
    for copia in copie.elenco(archivio.dove):
        if copia.nome == prenotata:
            continue
        try:
            conto = _pesa(copia, Path(archivio.dove.modelli))
        except (*motore.Error, OSError):
            illeggibili += 1
            continue
        if conto.vale:
            conti.append(conto)
    return conti, illeggibili


def stima(archivio) -> dict:
    conti, illeggibili = conta(archivio)
    return {"quante": len(conti), "prima": sum(uno.copia.byte for uno in conti),
            "dopo": sum(uno.dopo for uno in conti), "illeggibili": illeggibili,
            "serve": max((uno.dopo for uno in conti), default=0) + GB,
            "libero": _libero_in(archivio.dove.copie)}


def _libero_in(cartella: Path) -> int:
    try:
        return int(shutil.disk_usage(cartella).free)
    except OSError:
        return 0


def _integra(percorso: Path, chiave: bytes | None) -> None:
    connessione = motore.solo_per_leggere(percorso, chiave)
    try:
        connessione.set_progress_handler(_basta.is_set, OGNI_ISTRUZIONI)
        esito = connessione.execute("PRAGMA integrity_check").fetchone()
    finally:
        connessione.close()
    if not esito or esito[0] != "ok":
        raise motore.Diversi("la versione piccola non è integra")


def _segno(percorso: Path) -> tuple[int, int]:
    stato = percorso.stat()
    return stato.st_size, stato.st_mtime_ns


def _letti(_quanti: int) -> None:
    if _basta.is_set():
        raise Fermata


def _una(archivio, conto: Conto, di) -> int:
    vecchia = conto.copia.percorso
    piccola = Path(f"{vecchia}{copie.IN_ARRIVO}.{TIENI}")
    prima = _segno(vecchia)
    chiave = motore.chiave_per(vecchia)
    try:
        di("la riscrivo più piccola")
        with in_anticipo.leggi(vecchia):
            motore.esporta(vecchia, piccola, chiave, chiave, tranne=conto.tranne,
                           fermati=_basta.is_set)
        di("controllo riga per riga")
        with in_anticipo.leggi(vecchia, piccola):
            motore.confronta(vecchia, chiave, piccola, chiave, _letti, tranne=conto.tranne)
        _integra(piccola, chiave)
        os.utime(piccola, ns=(prima[1], prima[1]))
        dopo = piccola.stat().st_size
        with archivio.mentre_nessuno_copia():
            if _basta.is_set() or not archivio.e_aperto:
                raise Fermata
            if (not vecchia.exists() or _segno(vecchia) != prima
                    or copie.prenotata(archivio.dove) == vecchia.name):
                raise Cambiata
            if dopo >= prima[0]:
                return 0
            os.replace(piccola, vecchia)
        return prima[0] - dopo
    finally:
        for compagno in copie.COMPAGNI:
            Path(f"{piccola}{compagno}").unlink(missing_ok=True)


def rimpicciolisci(archivio, di=lambda testo: None) -> dict:
    if not _uno_alla_volta.acquire(blocking=False):
        raise ErroreOfficina(ASPETTA.format(cosa="le copie che sto già rimpicciolendo"))
    _libero.clear()
    _basta.clear()
    fatte = liberati = intatte = 0
    fermata = poco_disco = False
    try:
        conti, illeggibili = conta(archivio)
        for numero, conto in enumerate(conti, 1):
            if _basta.is_set() or not archivio.e_aperto:
                fermata = True
                break
            if _libero_in(archivio.dove.copie) < conto.dopo + GB:
                poco_disco = True
                break
            try:
                liberati += _una(archivio, conto, lambda cosa, n=numero: di(
                    f"Copia {n} di {len(conti)}: {cosa}…"))
                fatte += 1
            except Fermata:
                fermata = True
                break
            except Cambiata:
                continue
            except (motore.Diversi, *motore.Error, OSError) as guasto:
                if _basta.is_set():
                    fermata = True
                    break
                intatte += 1
                registro.avviso("copie.non_rimpicciolita", tipo=registro.tipo_di(guasto))
        if fatte:
            registro.evento("copie.rimpicciolite", quante=fatte, byte=liberati)
        return {"fatte": fatte, "liberati": liberati, "intatte": intatte + illeggibili,
                "fermata": fermata, "poco_disco": poco_disco}
    finally:
        _libero.set()
        _uno_alla_volta.release()


def ferma_e_aspetta(entro: float = 20.0) -> bool:
    _basta.set()
    return _libero.wait(entro)


def _gb(byte: int) -> str:
    return f"{byte / GB:.1f}".replace(".", ",") + " GB"


def stima_a_parole(conti: dict) -> tuple[str, bool]:
    if not conti["quante"]:
        return "Le copie di riserva sono già piccole: non c'è niente da fare.", False
    quante = "1 copia" if conti["quante"] == 1 else f"{conti['quante']} copie"
    detto = (f"Posso rimpicciolire {quante}: da {_gb(conti['prima'])} a circa "
             f"{_gb(conti['dopo'])} in tutto.")
    if conti["libero"] < conti["serve"]:
        return (f"{detto} Però sul disco servono almeno {_gb(conti['serve'])} liberi: "
                "liberane un po' e riprova."), False
    return f"{detto} Le faccio una alla volta e intanto puoi usare il programma.", True


def esito_a_parole(esito: dict) -> str:
    pezzi = []
    if esito["fatte"]:
        quante = ("1 copia rimpicciolita" if esito["fatte"] == 1
                  else f"{esito['fatte']} copie rimpicciolite")
        pezzi.append(f"{quante}: sul disco hai {_gb(esito['liberati'])} liberi in più.")
    if esito["fermata"]:
        pezzi.append("Mi sono fermato prima della fine: le altre copie sono com'erano.")
    if esito["poco_disco"]:
        pezzi.append("Lo spazio sul disco non bastava per continuare: le altre copie sono com'erano.")
    if esito["intatte"]:
        quante = ("1 copia non è passata" if esito["intatte"] == 1
                  else f"{esito['intatte']} copie non sono passate")
        pezzi.append(f"{quante} al controllo: non l'ho toccata." if esito["intatte"] == 1
                     else f"{quante} al controllo: non le ho toccate.")
    return " ".join(pezzi) or "Le copie di riserva erano già piccole: non ho cambiato niente."


__all__ = ["ASPETTA", "conta", "esito_a_parole", "ferma_e_aspetta", "rimpicciolisci", "stima",
           "stima_a_parole"]
