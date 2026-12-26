from __future__ import annotations

import threading
import time
from pathlib import Path

from officina import registro
from officina.archivio import accesso
from officina.archivio.database import tutti, uno
from officina.errori import ErroreOfficina
from officina.modello import sagome
from officina.ritocco import segui
from officina.web import lavori, riallena_sagome
from officina.web import ritocco as ritocco_web

IN_FILA = "segui la sagoma"
SICURA = 0.5
PER_RIPARTIRE = 5.0

FERMA = "ferma"
IN_CODA = "in_coda"
IN_LAVORO = "in_lavoro"
SEGUITA = "seguita"
GUASTA = "guasta"
FERMATA = "fermata"

MENTRE_DISEGNI = "mentre_disegni"
TENUTI_NELLO_STATO = ("mancano", "prossimo", "ms_per_fotogramma", "da_guardare")


def scelte_dell_utente(connessione, file_id: int, nodo_id: int) -> dict[int, dict]:
    return {riga["fotogramma"]: {**dict(riga), "manuale": True} for riga in tutti(
        connessione,
        "SELECT id, scatto_id, fotogramma, maschera, cambiata_il FROM sagome WHERE file_id = ? "
        "AND chiave = ? AND fotogramma >= 0 AND origine_id IS NULL AND come IN "
        f"({','.join('?' * len(sagome.FATTE_DALL_UTENTE))}) ORDER BY fotogramma",
        file_id, nodo_id, *sagome.FATTE_DALL_UTENTE)}


def buone_seguite(connessione, file_id: int, nodo_id: int) -> dict[int, dict]:
    return {riga["fotogramma"]: {**dict(riga), "manuale": False}
            for riga in tutti(
                connessione,
                "SELECT id, scatto_id, fotogramma, maschera, cambiata_il FROM sagome "
                "WHERE file_id = ? AND chiave = ? AND come = ? AND fotogramma >= 0 "
                "AND controllata = 1 AND buona = 1 AND origine_id IS NOT NULL "
                "ORDER BY fotogramma", file_id, nodo_id, sagome.SEGUITA)}


def proposte(connessione, file_id: int, nodo_id: int, con_le_tue: bool = False
             ) -> dict[int, dict]:
    return {riga["fotogramma"]: {"id": riga["id"], "scatto_id": riga["scatto_id"],
                                 "fotogramma": riga["fotogramma"], "maschera": riga["maschera"],
                                 "cambiata_il": riga["cambiata_il"], "manuale": False}
            for riga in tutti(
                connessione,
                "SELECT id, scatto_id, fotogramma, maschera, cambiata_il, controllata FROM sagome "
                "WHERE file_id = ? AND chiave = ? AND come = ? AND fotogramma >= 0 "
                "AND origine_id IS NULL AND buona = 1 ORDER BY fotogramma",
                file_id, nodo_id, sagome.SEGUITA)
            if not con_le_tue or riga["controllata"]}


def partenze(connessione, file_id: int, nodo_id: int) -> dict[int, dict]:
    tue = scelte_dell_utente(connessione, file_id, nodo_id)
    return con_le_buone(connessione, file_id, nodo_id,
                        {**proposte(connessione, file_id, nodo_id, bool(tue)), **tue})


def con_le_buone(connessione, file_id: int, nodo_id: int, scelte: dict[int, dict]) -> dict:
    if not scelte:
        return scelte
    return {**buone_seguite(connessione, file_id, nodo_id), **scelte}


def seguite_da_rivedere(connessione, file_id: int, nodo_id: int) -> dict[int, dict]:
    return {riga["fotogramma"]: dict(riga) for riga in tutti(
        connessione,
        "SELECT id, fotogramma, origine_id, cambiata_il, controllata, buona FROM sagome "
        "WHERE file_id = ? AND chiave = ? AND come = ? AND fotogramma >= 0 "
        "AND NOT (controllata = 1 AND buona = 1)", file_id, nodo_id, sagome.SEGUITA)}


def togli(connessione, quali) -> None:
    connessione.executemany("DELETE FROM sagome WHERE id = ? AND come = ?",
                            [(int(quale), sagome.SEGUITA) for quale in quali])


def rimetti_il_voto(connessione, sagoma_id: int, maschera: bytes, voto: dict | None) -> None:
    if voto is not None and voto["maschera"] == maschera:
        sagome.segna_buona(connessione, sagoma_id, voto["buona"])


def scrivi(connessione, file_id: int, nodo_id: int, scelte: dict[int, dict], istanti: list,
           inizio: int, arrivati, voti: dict[int, dict] | None = None, solo=None,
           vuote: bool = False) -> int:
    scritti = 0
    for indice, da, maschera, sicurezza in arrivati:
        indice, da = int(indice), int(da)
        if indice in scelte or da not in scelte or (solo is not None and indice not in solo):
            continue
        if vuote:
            sagome.togli_vuota(connessione, file_id, nodo_id, indice)
        if not maschera:
            connessione.execute(
                "DELETE FROM sagome WHERE file_id = ? AND chiave = ? AND fotogramma = ? "
                "AND come = ?", (file_id, nodo_id, indice, sagome.SEGUITA))
            if vuote:
                sagome.segna_vuota(connessione, file_id, nodo_id, indice, scelte[da]["id"])
            continue
        try:
            sagoma_id = sagome.salva(
                connessione, scatto_id=scelte[da]["scatto_id"], file_id=file_id,
                nodo_id=nodo_id, maschera=maschera, come=sagome.SEGUITA, fotogramma=indice,
                istante_ms=int(inizio) + int(istanti[indice]) if indice < len(istanti)
                else None,
                sicurezza=float(sicurezza), origine_id=scelte[da]["id"],
                da_controllare=float(sicurezza) < SICURA)
        except sagome.SagomaSbagliata:
            continue
        rimetti_il_voto(connessione, sagoma_id, maschera, (voti or {}).get(indice))
        scritti += 1
    return scritti


def insieme(nodi) -> tuple:
    return tuple(dict.fromkeys(int(nodo) for nodo in nodi))


def _di_un_gruppo(chi) -> bool:
    return chi is not None and isinstance(chi[1], tuple)


def _da_mandare(scelte: dict, progetto, con_tutte: bool = False) -> dict:
    maschere = {f: b"" for f, riga in scelte.items()
                if riga.get("assente") and not riga.get("conferma")}
    servono = {f for tratto in progetto.tratti for f in (tratto.da, *tratto.guide)}
    if con_tutte:
        servono |= {f for f, riga in scelte.items()
                    if not riga.get("assente") and riga.get("maschera")}
    maschere.update({f: scelte[f]["maschera"] for f in servono})
    return maschere


def opzioni_del_seguito(archivio, file_id: int, nodi: dict) -> dict:
    from officina.web import prova_sul_video

    try:
        return prova_sul_video.opzioni(archivio, file_id, nodi)
    except (ErroreOfficina, OSError, ValueError) as guasto:
        registro.avviso("sagome.aiuto_spento", motivo=registro.Parola(type(guasto).__name__))
        return {}


def scrivi_insieme(connessione, file_id: int, scelte_per: dict, istanti: list, inizio: int,
                   arrivati, voti_per: dict[int, dict] | None = None,
                   solo_per: dict | None = None,
                   vuote: bool = False) -> dict[int, int]:
    per_nodo: dict[int, list] = {}
    for nodo, *resto in arrivati:
        per_nodo.setdefault(int(nodo), []).append(resto)
    return {nodo: scrivi(connessione, file_id, nodo, scelte_per[nodo], istanti, inizio, righe,
                         (voti_per or {}).get(nodo),
                         None if solo_per is None else solo_per.get(nodo, ()),
                         vuote)
            for nodo, righe in per_nodo.items() if nodo in scelte_per}


class SeguitoreDelleSagome:

    def __init__(self, al_clic=None):
        self._al_clic = al_clic
        self.lavoro = lavori.Lavoro("segui la sagoma")
        self._lucchetto = threading.Lock()
        self._richieste: dict[tuple[int, int], tuple] = {}
        self._stati: dict[tuple[int, int], dict] = {}
        self._chi: tuple[int, int] | None = None
        self._lasciati: set[tuple[int, int]] = set()
        self._voti: dict[tuple[int, int], dict[int, dict]] = {}
        self._aggiunte: dict[tuple[int, int], dict] = {}
        self._aggiunge: tuple[int, int] | None = None
        self._gira = False

    @property
    def al_clic(self):
        return self._al_clic or ritocco_web.al_clic

    def stato(self, file_id: int, nodo_id: int) -> dict:
        with self._lucchetto:
            return dict(self._stati.get((file_id, nodo_id)) or {"stato": FERMA})

    def parti(self, file_id: int, nodo_id: int, cartella: Path, percorso, chiave: str,
              preparato: dict, dove: int = 0, tutto: bool = False) -> dict:
        chi = (file_id, nodo_id)
        with self._lucchetto:
            self._lasciati.discard(chi)
            self._richieste[chi] = (Path(cartella), percorso, chiave, dict(preparato),
                                    int(dove), bool(tutto))
            if self._gira and (self._aggiunge == chi or chi in self._aggiunte):
                return dict(self._stati.get(chi) or {"stato": IN_CODA})
            prima = self._stati.get(chi) or {}
            self._stati[chi] = {"stato": IN_CODA, "fatti": 0, "quanti": preparato["quanti"],
                                **{chiave_: prima[chiave_] for chiave_ in TENUTI_NELLO_STATO
                                   if chiave_ in prima}}
            if self._gira:
                if self._chi == chi:
                    self.al_clic.ferma()
                return dict(self._stati[chi])
            self._gira = True
        if not self.lavoro.parti(self._giri, nome="segui la sagoma"):
            self.lavoro.aspetta_che_finisca(PER_RIPARTIRE)
            if not self.lavoro.parti(self._giri, nome="segui la sagoma"):
                with self._lucchetto:
                    self._gira = False
        return self.stato(file_id, nodo_id)

    def aggiungi(self, file_id: int, nodo_id: int, cartella: Path, percorso, chiave: str,
                 preparato: dict, fotogramma: int, maschera: bytes) -> dict:
        chi = (file_id, nodo_id)
        with self._lucchetto:
            self._lasciati.discard(chi)
            self._aggiunte[chi] = {"richiesta": (Path(cartella), percorso, chiave, dict(preparato)),
                                   "fotogramma": int(fotogramma), "maschera": maschera,
                                   "arrivate": {}}
            prima = self._stati.get(chi) or {}
            self._stati[chi] = {"stato": IN_CODA, "fatti": 0, "quanti": preparato["quanti"],
                                "aggiunta": True,
                                **{chiave_: prima[chiave_] for chiave_ in TENUTI_NELLO_STATO
                                   if chiave_ in prima}}
            if self._gira:
                if self._chi == chi:
                    self.al_clic.ferma()
                return dict(self._stati[chi])
            self._gira = True
        if not self.lavoro.parti(self._giri, nome="segui la sagoma"):
            self.lavoro.aspetta_che_finisca(PER_RIPARTIRE)
            if not self.lavoro.parti(self._giri, nome="segui la sagoma"):
                with self._lucchetto:
                    self._gira = False
        return self.stato(file_id, nodo_id)

    def stato_insieme(self, file_id: int, nodi) -> dict:
        with self._lucchetto:
            return dict(self._stati.get((file_id, insieme(nodi))) or {"stato": FERMA})

    def parti_insieme(self, file_id: int, nodi, cartella: Path, percorso, chiave: str,
                      preparato: dict, dove: int = 0, tutto: bool = False) -> dict:
        gruppo = insieme(nodi)
        with self._lucchetto:
            for nodo in gruppo:
                self._lasciati.discard((file_id, nodo))
                prima = self._stati.get((file_id, nodo)) or {}
                self._stati[(file_id, nodo)] = {
                    "stato": IN_CODA, "fatti": 0, "quanti": preparato["quanti"],
                    **{chiave_: prima[chiave_] for chiave_ in TENUTI_NELLO_STATO
                       if chiave_ in prima}}
        return self.parti(file_id, gruppo, cartella, percorso, chiave, preparato, dove, tutto)

    def ferma(self, file_id: int, nodo_id: int) -> None:
        chi = (file_id, nodo_id)
        with self._lucchetto:
            self._lasciati.add(chi)
            self._richieste.pop(chi, None)
            self._aggiunte.pop(chi, None)
            for quale in (chi, *self._del_gruppo(chi)):
                if quale in self._stati and self._stati[quale]["stato"] == IN_CODA:
                    self._stati[quale]["stato"] = FERMATA
            if self._chi == chi or self._nel_gruppo(chi):
                lavori.turno.rinuncia(IN_FILA)
                self.al_clic.ferma()

    def lascia_i_file(self, file_ids, entro: float = 20.0) -> bool:
        quali = {int(file_id) for file_id in file_ids}
        fine = time.monotonic() + entro
        while True:
            with self._lucchetto:
                chi = {*self._richieste, *self._aggiunte, *([self._chi] if self._chi else []),
                       *(uno for uno, stato in self._stati.items()
                         if stato.get("stato") in (IN_CODA, IN_LAVORO))}
                chi = [uno for uno in chi if uno[0] in quali]
                if not chi:
                    for voto in [uno for uno in self._voti if uno[0] in quali]:
                        del self._voti[voto]
                    return True
            for file_id, nodo_id in chi:
                self.ferma(file_id, nodo_id)
            if time.monotonic() >= fine:
                return False
            time.sleep(0.05)

    def lascia_tutto(self) -> None:
        with self._lucchetto:
            chi = [*self._richieste, *self._aggiunte, *([self._chi] if self._chi else [])]
        for file_id, nodo_id in chi:
            self.ferma(file_id, nodo_id)

    @staticmethod
    def _del_gruppo(chi) -> list:
        return [(chi[0], nodo) for nodo in chi[1]] if _di_un_gruppo(chi) else []

    def _nel_gruppo(self, chi) -> bool:
        return (_di_un_gruppo(self._chi) and not _di_un_gruppo(chi)
                and self._chi[0] == chi[0] and chi[1] in self._chi[1])

    def sta_girando(self) -> bool:
        with self._lucchetto:
            return self._gira

    def in_ballo(self) -> list[dict]:
        with self._lucchetto:
            return [dict(stato) for stato in self._stati.values()
                    if stato.get("stato") in (IN_CODA, IN_LAVORO)]

    def sta_seguendo(self, file_id: int, nodo_id: int) -> bool:
        with self._lucchetto:
            stato = (self._stati.get((file_id, nodo_id)) or {}).get("stato")
            return stato in (IN_CODA, IN_LAVORO) or self._chi == (file_id, nodo_id) or (
                self._nel_gruppo((file_id, nodo_id)) and self._gira)

    def aspetta(self, entro: float = 30.0) -> bool:
        return self.lavoro.aspetta_che_finisca(entro)

    def _segna(self, chi, **cosa) -> None:
        with self._lucchetto:
            self._stati.setdefault(chi, {}).update(cosa)

    def _giri(self) -> None:
        try:
            while True:
                with self._lucchetto:
                    if not self._richieste and not self._aggiunte:
                        self._gira = False
                        return
                    if self._aggiunte:
                        chi = next(iter(self._aggiunte))
                        richiesta = (self._aggiunte.pop(chi),)
                        self._aggiunge = chi
                    else:
                        chi = next(iter(self._richieste))
                        richiesta = self._richieste.pop(chi)
                    self._chi = chi
                if len(richiesta) == 1:
                    fai = self._un_aggiunta
                else:
                    fai = self._un_giro_insieme if _di_un_gruppo(chi) else self._un_giro
                ceduto = False
                try:
                    ceduto = bool(fai(chi, *richiesta))
                except ErroreOfficina as errore:
                    self._segna_tutti(chi, stato=GUASTA, guasto=errore.messaggio,
                                      dettaglio=getattr(errore, "dettaglio", "") or "")
                    registro.errore("sagome.seguita_guasta", file=chi[0])
                except BaseException as errore:
                    if not isinstance(errore, Exception):
                        raise
                    self._segna_tutti(chi, stato=GUASTA, guasto=ritocco_web.NON_SEGUE,
                                      dettaglio=registro.passi_del_guasto(errore))
                    registro.errore("sagome.seguita_rotta", file=chi[0],
                                    **registro.dove_si_e_rotto(errore))
                finally:
                    with self._lucchetto:
                        self._chi = None
                        self._aggiunge = None
                if ceduto:
                    self._riprendi(chi, richiesta)
        except BaseException:
            with self._lucchetto:
                self._gira = False
            raise

    def _riprendi(self, chi, richiesta: tuple) -> None:
        lasciato = (lambda: chi in self._lasciati
                    or any(quale in self._lasciati for quale in self._del_gruppo(chi)))
        self.al_clic.lascia_passare(fermati=lasciato)
        with self._lucchetto:
            if lasciato():
                return
            if len(richiesta) == 1:
                self._aggiunte.setdefault(chi, richiesta[0])
            else:
                self._richieste.setdefault(chi, richiesta)

    def _ha_ceduto(self, esito: dict, lasciato: bool) -> bool:
        return bool(esito.get("fermato")) and not lasciato and self.al_clic.ha_ceduto()

    def _segna_tutti(self, chi, **cosa) -> None:
        for quale in (chi, *self._del_gruppo(chi)):
            self._segna(quale, **cosa)

    def _piano(self, connessione, file_id: int, nodo: int, quanti: int, dove: int,
               blocco: int | None) -> tuple[dict, segui.Piano]:
        scelte = partenze(connessione, file_id, nodo)
        scelte = {f: v for f, v in scelte.items() if 0 <= f < quanti}
        for fotogramma, riga in sagome.assenti(connessione, file_id, nodo).items():
            if 0 <= fotogramma < quanti and fotogramma not in scelte:
                scelte[fotogramma] = {"id": None, "fotogramma": fotogramma, "assente": True,
                                      "conferma": bool(riga.get("conferma")),
                                      "manuale": True, "maschera": b"",
                                      "cambiata_il": riga["segnata_il"],
                                      "scatto_id": riga["scatto_id"]}
        fatte = {**sagome.vuote(connessione, file_id, nodo),
                 **seguite_da_rivedere(connessione, file_id, nodo)}
        return scelte, segui.piano(scelte, fatte, quanti, dove, blocco)

    def _resta(self, archivio, file_id: int, nodi, quanti: int, dove: int) -> dict:
        with archivio.lettura() as connessione:
            return {nodo: self._piano(connessione, file_id, nodo, quanti, dove, 0)[1]
                    for nodo in nodi}

    def _ricorda_i_voti(self, connessione, file_id: int, nodo: int) -> dict[int, dict]:
        nel_video = sagome.voti_seguiti(connessione, file_id, nodo)
        with self._lucchetto:
            voti = self._voti[(file_id, nodo)] = {**self._voti.get((file_id, nodo), {}),
                                                  **nel_video}
        return voti

    def togli_le_figlie(self, connessione, file_id: int, nodo_id: int, sagoma_id: int) -> None:
        self._ricorda_i_voti(connessione, file_id, nodo_id)
        connessione.execute(
            "DELETE FROM sagome WHERE origine_id = ? AND come = ? "
            "AND NOT (controllata = 1 AND buona = 1)", (int(sagoma_id), sagome.SEGUITA))

    def gia_vuoto(self, connessione, file_id: int, nodo_id: int, fotogramma: int) -> bool:
        return sagome.e_vuota(connessione, file_id, nodo_id, fotogramma) and uno(
            connessione, "SELECT 1 FROM sagome WHERE file_id = ? AND chiave = ? "
            "AND fotogramma = ?", file_id, int(nodo_id), int(fotogramma)) is None

    def togli_oltre_il_vuoto(self, connessione, file_id: int, nodo_id: int,
                             fotogramma: int) -> None:
        self._ricorda_i_voti(connessione, file_id, nodo_id)
        connessione.execute(
            "DELETE FROM sagome WHERE file_id = ? AND chiave = ? AND come = ? "
            "AND NOT (controllata = 1 AND buona = 1) AND id IN ("
            "SELECT figlia.id FROM sagome AS figlia JOIN sagome AS madre "
            "ON madre.id = figlia.origine_id WHERE figlia.file_id = ? AND figlia.chiave = ? "
            "AND ((madre.fotogramma < ? AND figlia.fotogramma > ?) "
            "OR (madre.fotogramma > ? AND figlia.fotogramma < ?)))",
            (file_id, int(nodo_id), sagome.SEGUITA, file_id, int(nodo_id),
             fotogramma, fotogramma, fotogramma, fotogramma))

    def _dopo_il_giro(self, file_id: int, nodo: int, resta: segui.Piano, fermato: bool) -> None:
        with self._lucchetto:
            if not fermato and resta.mancano == 0:
                self._voti.pop((file_id, nodo), None)

    def _un_giro_insieme(self, chi, cartella: Path, percorso, chiave: str, preparato: dict,
                         dove: int = 0, tutto: bool = False) -> bool:
        file_id, gruppo = chi
        archivio = accesso.aperto()
        quanti = int(preparato["quanti"])
        blocco = None if tutto else segui.BLOCCO
        with archivio.lettura() as connessione:
            piani = {nodo: self._piano(connessione, file_id, nodo, quanti, dove, blocco)
                     for nodo in gruppo}
        for nodo, (scelte, progetto) in piani.items():
            if not scelte:
                self._segna((file_id, nodo), stato=FERMA, fatti=0, mancano=0, prossimo=None)
            elif not progetto.tratti:
                self._segna((file_id, nodo), stato=SEGUITA, fatti=0, mancano=0, prossimo=None)
        attivi = {nodo: valori for nodo, valori in piani.items() if valori[0] and valori[1].tratti}
        if not attivi:
            self._segna(chi, stato=SEGUITA if any(s for s, _ in piani.values()) else FERMA,
                        fatti=0, nodi=0, mancano=0, prossimo=None)
            return False
        voti_per: dict[int, dict] = {}
        with archivio.scrittura() as connessione:
            for nodo, (_, progetto) in attivi.items():
                voti_per[nodo] = self._ricorda_i_voti(connessione, file_id, nodo)
                togli(connessione, progetto.da_togliere)
        attesi = sum(len(progetto.da_scrivere) for _, progetto in attivi.values())
        for nodo, (_, progetto) in attivi.items():
            self._segna((file_id, nodo), stato=IN_LAVORO, fatti=0,
                        quanti=len(progetto.da_scrivere), guasto=None, dettaglio="",
                        mancano=progetto.mancano, prossimo=progetto.prossimo, attesa=None)
        self._segna(chi, stato=IN_LAVORO, fatti=0, quanti=attesi, nodi=len(attivi),
                    guasto=None, dettaglio="", attesa=None)
        istanti = list(preparato.get("istanti") or [])
        inizio = int(preparato.get("inizio") or 0)
        scelte_per = {nodo: scelte for nodo, (scelte, _) in attivi.items()}
        solo_per = {nodo: progetto.da_scrivere for nodo, (_, progetto) in attivi.items()}

        def al_passo(dati: dict) -> None:
            arrivati = dati.get("fotogrammi") or []
            if arrivati:
                with archivio.scrittura() as connessione:
                    scrivi_insieme(connessione, file_id, scelte_per, istanti, inizio,
                                   arrivati, voti_per, solo_per, True)
            with self._lucchetto:
                for nodo, indice, *_ in arrivati:
                    stato = self._stati.get((file_id, int(nodo)))
                    if stato is not None and int(indice) in solo_per.get(int(nodo), ()):
                        stato["fatti"] = stato.get("fatti", 0) + 1
                gruppo_ora = self._stati.get(chi)
                if gruppo_ora is not None and dati.get("da_seguire"):
                    gruppo_ora["fatti"] = int(dati.get("seguiti") or 0)
                    gruppo_ora["quanti"] = int(dati["da_seguire"])

        opzioni = opzioni_del_seguito(archivio, file_id, {nodo: nodo for nodo in attivi})
        con_tutte = bool(opzioni.get("lontane"))
        maschere = {nodo: _da_mandare(scelte, progetto, con_tutte)
                    for nodo, (scelte, progetto) in attivi.items()}
        tratti_per = {nodo: list(progetto.tratti) for nodo, (_, progetto) in attivi.items()}
        partito = time.monotonic()
        try:
            esito = self.al_clic.segui_insieme(cartella, chiave, percorso, maschere, al_passo,
                                               None, None, tratti_per=tratti_per,
                                               **_con(opzioni))
        except ritocco_web.SchedaOccupata:
            self._segna_tutti(chi, stato=IN_CODA, attesa=_chi_ha_la_scheda())
            if not lavori.turno.prendi(self.al_clic.lavoro, IN_FILA):
                self._segna_tutti(chi, stato=FERMATA)
                return False
            partito = time.monotonic()
            esito = self.al_clic.segui_insieme(cartella, chiave, percorso, maschere, al_passo,
                                               True, None, tratti_per=tratti_per,
                                               **_con(opzioni))
        tempo = _ms_per_fotogramma(partito, esito)
        with self._lucchetto:
            lasciato = chi in self._lasciati or any(
                (file_id, nodo) in self._lasciati for nodo in attivi)
        ceduto = self._ha_ceduto(esito, lasciato)
        fermato = bool(esito.get("fermato") or lasciato)
        finale = IN_CODA if ceduto else FERMATA if fermato else SEGUITA
        attesa = {"attesa": MENTRE_DISEGNI if ceduto else None}
        resta = self._resta(archivio, file_id, attivi, quanti, dove)
        for nodo in attivi:
            self._dopo_il_giro(file_id, nodo, resta[nodo], fermato)
            self._segna((file_id, nodo), stato=finale, dove=esito.get("dove"),
                        mancano=resta[nodo].mancano, prossimo=resta[nodo].prossimo,
                        **tempo, **attesa)
        self._segna(chi, stato=finale, dove=esito.get("dove"),
                    passaggi=int(esito.get("passaggi") or 0),
                    mancano=sum(piano_.mancano for piano_ in resta.values()),
                    prossimo=_il_piu_vicino([piano_.prossimo for piano_ in resta.values()],
                                            dove), **tempo, **attesa)
        registro.evento("sagome.seguite_insieme", file=file_id, nodi=len(attivi),
                        passaggi=int(esito.get("passaggi") or 0), fatti=esito.get("fatti", 0))
        return ceduto

    def _un_giro(self, chi, cartella: Path, percorso, chiave: str, preparato: dict,
                 dove: int = 0, tutto: bool = False) -> bool:
        file_id, nodo_id = chi
        archivio = accesso.aperto()
        quanti = int(preparato["quanti"])
        with archivio.lettura() as connessione:
            scelte, progetto = self._piano(connessione, file_id, nodo_id, quanti, dove,
                                           None if tutto else segui.BLOCCO)
        if not scelte:
            self._segna(chi, stato=FERMA, fatti=0, mancano=0, prossimo=None)
            return False
        if not progetto.tratti:
            self._segna(chi, stato=SEGUITA, fatti=0, mancano=0, prossimo=None)
            return False
        with archivio.scrittura() as connessione:
            voti = self._ricorda_i_voti(connessione, file_id, nodo_id)
            togli(connessione, progetto.da_togliere)
        self._segna(chi, stato=IN_LAVORO, fatti=0, quanti=len(progetto.da_scrivere),
                    guasto=None, dettaglio="", mancano=progetto.mancano,
                    prossimo=progetto.prossimo, attesa=None)
        istanti = list(preparato.get("istanti") or [])
        inizio = int(preparato.get("inizio") or 0)

        def al_passo(dati: dict) -> None:
            arrivati = dati.get("fotogrammi")
            if not arrivati:
                return
            with archivio.scrittura() as connessione:
                scrivi(connessione, file_id, nodo_id, scelte, istanti, inizio, arrivati,
                       voti, progetto.da_scrivere, True)
            with self._lucchetto:
                stato = self._stati.get(chi)
                if stato is not None:
                    stato["fatti"] = stato.get("fatti", 0) + sum(
                        1 for indice, *_ in arrivati if int(indice) in progetto.da_scrivere)

        opzioni = opzioni_del_seguito(archivio, file_id, {segui.OGGETTO: nodo_id})
        maschere = _da_mandare(scelte, progetto, bool(opzioni.get("lontane")))
        tratti = list(progetto.tratti)
        partito = time.monotonic()
        try:
            esito = self.al_clic.segui(cartella, chiave, percorso, maschere, tratti, al_passo,
                                       None, None, **_con(opzioni))
        except ritocco_web.SchedaOccupata:
            self._segna(chi, stato=IN_CODA, attesa=_chi_ha_la_scheda())
            if not lavori.turno.prendi(self.al_clic.lavoro, IN_FILA):
                self._segna(chi, stato=FERMATA)
                return False
            partito = time.monotonic()
            esito = self.al_clic.segui(cartella, chiave, percorso, maschere, tratti, al_passo,
                                       True, None, **_con(opzioni))
        tempo = _ms_per_fotogramma(partito, esito)
        with self._lucchetto:
            lasciato = chi in self._lasciati
        ceduto = self._ha_ceduto(esito, lasciato)
        fermato = bool(esito.get("fermato") or lasciato)
        resta = self._resta(archivio, file_id, [nodo_id], quanti, dove)[nodo_id]
        self._dopo_il_giro(file_id, nodo_id, resta, fermato)
        self._segna(chi, stato=IN_CODA if ceduto else FERMATA if fermato else SEGUITA,
                    dove=esito.get("dove"), mancano=resta.mancano, prossimo=resta.prossimo,
                    attesa=MENTRE_DISEGNI if ceduto else None, **tempo)
        registro.evento("sagome.seguita", file=file_id, fatti=esito.get("fatti", 0))
        return ceduto


    def _un_aggiunta(self, chi, aggiunta: dict) -> bool:
        file_id, nodo_id = chi
        cartella, percorso, chiave, preparato = aggiunta["richiesta"]
        archivio = accesso.aperto()
        quanti = int(preparato["quanti"])
        da = aggiunta["fotogramma"]
        arrivate = aggiunta["arrivate"]
        self._segna(chi, stato=IN_LAVORO, fatti=len(arrivate), quanti=quanti, aggiunta=True,
                    guasto=None, dettaglio="", attesa=None)

        def al_passo(dati: dict) -> None:
            for indice, _, maschera, _ in dati.get("fotogrammi") or ():
                arrivate[int(indice)] = maschera
            self._segna(chi, fatti=len(arrivate))

        opzioni = opzioni_del_seguito(archivio, file_id, {segui.OGGETTO: nodo_id})
        tratti = [segui.Tratto(da, 0, quanti - 1)]
        maschere = {da: aggiunta["maschera"]}
        try:
            esito = self.al_clic.segui(cartella, chiave, percorso, maschere, tratti, al_passo,
                                       None, None, **_con(opzioni))
        except ritocco_web.SchedaOccupata:
            self._segna(chi, stato=IN_CODA, attesa=_chi_ha_la_scheda())
            if not lavori.turno.prendi(self.al_clic.lavoro, IN_FILA):
                self._segna(chi, stato=FERMATA)
                return False
            esito = self.al_clic.segui(cartella, chiave, percorso, maschere, tratti, al_passo,
                                       True, None, **_con(opzioni))
        with self._lucchetto:
            lasciato = chi in self._lasciati
        ceduto = self._ha_ceduto(esito, lasciato)
        if ceduto:
            self._segna(chi, stato=IN_CODA, attesa=MENTRE_DISEGNI)
            return True
        arrivate.setdefault(da, aggiunta["maschera"])
        with archivio.scrittura() as connessione:
            esiti = sagome.aggiungi_un_altro(connessione, file_id, nodo_id, arrivate, da)
        if any(esito_ == "unita" for esito_ in esiti.values()):
            riallena_sagome.riallenatore.conta(file_id, nodo_id)
        fermato = bool(esito.get("fermato") or lasciato)
        conti = {quale: sum(1 for esito_ in esiti.values() if esito_ == quale)
                 for quale in ("unita", "gia_dentro", "da_rifare", "non_c_e")}
        da_guardare = [f for f, esito_ in esiti.items() if esito_ == "non_c_e"]
        resta = self._resta(archivio, file_id, [nodo_id], quanti, da)[nodo_id]
        self._segna(chi, stato=FERMATA if fermato else SEGUITA, aggiunta=False,
                    aggiunte=conti, da_guardare=da_guardare, mancano=resta.mancano, prossimo=resta.prossimo,
                    dove=esito.get("dove"), attesa=None)
        registro.evento("sagome.aggiunto_un_altro", file=file_id, **conti,
                        fatti=esito.get("fatti", 0))
        return False


def _con(opzioni: dict) -> dict:
    return {"opzioni": opzioni} if opzioni else {}


def _chi_ha_la_scheda() -> str:
    chi = lavori.turno.chi
    if chi is None:
        return lavori.NOMI_NEL_TURNO.get("", "un altro lavoro")
    return lavori.NOMI_NEL_TURNO.get(chi.cosa, chi.cosa)


def _ms_per_fotogramma(partito: float, esito: dict) -> dict:
    fatti = int(esito.get("fatti") or 0)
    if fatti <= 0 or esito.get("fermato"):
        return {}
    return {"ms_per_fotogramma": round((time.monotonic() - partito) * 1000 / fatti, 1)}


def _il_piu_vicino(prossimi: list, dove: int) -> int | None:
    avanti = [p for p in prossimi if p is not None and p >= dove]
    if avanti:
        return min(avanti)
    dietro = [p for p in prossimi if p is not None]
    return max(dietro) if dietro else None


seguitore = SeguitoreDelleSagome()
