from __future__ import annotations

import sqlite3
import threading
import time

from officina import registro
from officina.archivio import accesso
from officina.archivio.database import tutti
from officina.errori import ErroreOfficina
from officina.immagini import colori_video, fotogrammi, lettura
from officina.modello import file_media
from officina.modello import sagome as magazzino
from officina.ritocco import copia, maschere, riporto
from officina.web import seguire, seguire_sagome
from officina.web.strade import ritocco as ritocco_strade
from officina.web.strade import ritocco_video

QUIETE = 1.5
ATTESA_DEL_VIDEO = 900.0
LATO_FOTO = 1024
NON_COMBACIA = ("Non sono sicuro di dove vada nel movimento, quindi non l'ho portata: "
                "disegnala su un fotogramma e la seguo da lì.")


def chiave_del_ricordo(movimento_id: int, nodo_id: int) -> str:
    return f"sagome_live:{int(movimento_id)}:{int(nodo_id)}"


def movimento_di(connessione, scatto_id: int) -> int | None:
    for riga in file_media.di_scatto(connessione, scatto_id):
        if riga["ruolo"] == "movimento" and riga["genere"] == "video":
            return int(riga["id"])
    return None


def guide(connessione, movimento_id: int, nodo_id: int) -> list[dict]:
    return [dict(riga) for riga in tutti(
        connessione,
        "SELECT id, fotogramma, cambiata_il FROM sagome WHERE file_id = ? AND chiave = ? "
        "AND fotogramma >= 0 AND origine_id IS NULL AND come IN "
        f"({','.join('?' * len(magazzino.FATTE_DALL_UTENTE))})",
        movimento_id, nodo_id, *magazzino.FATTE_DALL_UTENTE)]


def si_puo_riportare(gia: list[dict], ricordo) -> tuple[bool, dict | None]:
    if not gia:
        return True, None
    if len(gia) == 1 and ricordo == f"{gia[0]['id']}:{gia[0]['cambiata_il']}":
        return True, gia[0]
    return False, None


class Riportatore:

    def __init__(self) -> None:
        self._lucchetto = threading.Lock()
        self._richieste: dict[tuple[int, int], tuple] = {}
        self._sveglia = threading.Event()
        self._filo: threading.Thread | None = None
        self._avvisi: dict[tuple[int, int], str] = {}
        self._tolte: dict[int, int] = {}

    def volta(self, scatto_id: int) -> int:
        with self._lucchetto:
            return self._tolte.get(int(scatto_id), 0)

    def dimentica(self, scatto_id: int, movimento_id: int | None) -> None:
        with self._lucchetto:
            self._tolte[int(scatto_id)] = self._tolte.get(int(scatto_id), 0) + 1
            for chi in [uno for uno in self._richieste if uno[0] == int(scatto_id)]:
                del self._richieste[chi]
            for chi in [uno for uno in self._avvisi if uno[0] == movimento_id]:
                del self._avvisi[chi]

    def avviso(self, movimento_id: int, nodo_id: int) -> str | None:
        return self._avvisi.get((int(movimento_id), int(nodo_id)))

    def avvisa(self, movimento_id: int, nodo_id: int, testo: str | None) -> None:
        if testo is None:
            self._avvisi.pop((int(movimento_id), int(nodo_id)), None)
        else:
            self._avvisi[(int(movimento_id), int(nodo_id))] = testo

    def chiedi(self, scatto_id: int, foto_id: int, nodo_id: int, come: str,
               maschera: bytes) -> None:
        with self._lucchetto:
            self._richieste[(int(scatto_id), int(nodo_id))] = (
                int(foto_id), come, bytes(maschera), time.monotonic())
            if self._filo is None or not self._filo.is_alive():
                self._filo = threading.Thread(target=self._gira, name="sagome-live",
                                              daemon=True)
                self._filo.start()
        self._sveglia.set()

    def _prossima(self):
        with self._lucchetto:
            if not self._richieste:
                self._filo = None
                return None, 0.0
            ora = time.monotonic()
            chi, dati = min(self._richieste.items(), key=lambda voce: voce[1][3])
            manca = dati[3] + QUIETE - ora
            if manca > 0:
                return False, manca
            del self._richieste[chi]
            return (chi, dati), 0.0

    def _gira(self) -> None:
        while True:
            pronta, manca = self._prossima()
            if pronta is None:
                return
            if pronta is False:
                self._sveglia.clear()
                self._sveglia.wait(manca)
                continue
            (scatto_id, nodo_id), (foto_id, come, maschera, _) = pronta
            try:
                riporta(scatto_id, foto_id, nodo_id, come, maschera)
            except (ErroreOfficina, OSError, ValueError, RuntimeError,
                    sqlite3.Error) as errore:
                registro.errore("sagome.live_guasta", scatto=scatto_id,
                                dettaglio=registro.passi_del_guasto(errore))


def _aspetta_il_video(movimento_id: int, cartella, chiave: str, percorso) -> dict | None:
    preparato = seguire.inseguitore.prepara(movimento_id, cartella, chiave, percorso)
    fine = time.monotonic() + ATTESA_DEL_VIDEO
    while preparato.get("stato") == seguire.IN_PREPARAZIONE and time.monotonic() < fine:
        threading.Event().wait(1.0)
        preparato = seguire.inseguitore.video(movimento_id)
    if preparato.get("stato") != seguire.PRONTO or preparato.get("chiave") != chiave:
        return None
    return preparato


def riporta(scatto_id: int, foto_id: int, nodo_id: int, come: str, maschera: bytes) -> dict | None:
    archivio = accesso.aperto()
    volta = riportatore.volta(scatto_id)
    with archivio.lettura() as connessione:
        movimento_id = movimento_di(connessione, scatto_id)
    if movimento_id is None:
        return None
    riportatore.avvisa(movimento_id, nodo_id, None)
    pezzo = maschere.apri(maschera)
    if pezzo is None:
        return None
    cartella = ritocco_strade._cartella_di_sam3()
    _, percorso, chiave = ritocco_video._il_video(movimento_id)
    preparato = _aspetta_il_video(movimento_id, cartella, chiave, percorso)
    if preparato is None:
        return None
    ricordo_chiave = chiave_del_ricordo(movimento_id, nodo_id)
    with archivio.lettura() as connessione:
        gia = guide(connessione, movimento_id, nodo_id)
    si, vecchia = si_puo_riportare(gia, archivio.impostazione(ricordo_chiave))
    if not si:
        return None
    inizio = int(preparato.get("inizio") or 0)
    istanti = [int(istante) for istante in preparato["istanti"]]
    letti = dict(fotogrammi.tanti(percorso, [(numero, inizio + istante)
                                             for numero, istante in enumerate(istanti)],
                                  riporto.LATO, colori_video.FINESTRA))
    foto_percorso, _ = copia.base_da_guardare(archivio, foto_id)
    if foto_percorso is None:
        return None
    foto = lettura.copia_di_lavoro(foto_percorso, LATO_FOTO)
    allineamento = riporto.allinea(foto, {numero: immagine for numero, immagine in letti.items()
                                          if immagine is not None})
    if allineamento is None:
        return None
    if not allineamento.sicuro:
        riportatore.avvisa(movimento_id, nodo_id, NON_COMBACIA)
        registro.evento("sagome.live_non_combacia",
                        somiglianza=round(allineamento.somiglianza, 3),
                        distacco=round(allineamento.distacco, 3))
        return None
    larghezza, altezza = int(preparato["larghezza"]), int(preparato["altezza"])
    nuova = maschere.comprimi(riporto.trasforma(pezzo, allineamento, larghezza, altezza),
                              (0, 0), larghezza, altezza)
    if not nuova:
        return None
    fotogramma = allineamento.fotogramma
    with archivio.scrittura() as connessione:
        if riportatore.volta(scatto_id) != volta:
            return None
        if vecchia is not None and int(vecchia["fotogramma"]) != fotogramma:
            seguire_sagome.seguitore.togli_le_figlie(connessione, movimento_id, nodo_id,
                                                     vecchia["id"])
            magazzino.togli(connessione, int(vecchia["id"]))
        sagoma_id = magazzino.salva(connessione, scatto_id=scatto_id, file_id=movimento_id,
                                    nodo_id=nodo_id, maschera=nuova, come=come,
                                    fotogramma=fotogramma,
                                    istante_ms=inizio + istanti[fotogramma],
                                    da_controllare=True)
        seguire_sagome.seguitore.togli_le_figlie(connessione, movimento_id, nodo_id, sagoma_id)
        salvata = magazzino.per_id(connessione, sagoma_id)
    archivio.imposta(ricordo_chiave, f"{sagoma_id}:{salvata['cambiata_il']}")
    registro.evento("sagome.live_riportata", fotogramma=fotogramma,
                    scala=round(allineamento.scala, 2),
                    somiglianza=round(allineamento.somiglianza, 3),
                    specchiato=allineamento.specchiato)
    seguire_sagome.seguitore.parti(movimento_id, nodo_id, cartella, percorso, chiave,
                                   preparato, fotogramma, tutto=True)
    return {"sagoma_id": sagoma_id, "fotogramma": fotogramma}


riportatore = Riportatore()
