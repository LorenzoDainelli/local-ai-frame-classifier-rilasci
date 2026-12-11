from __future__ import annotations

import threading
from pathlib import Path

from officina import registro
from officina.archivio import accesso
from officina.archivio.database import tutti
from officina.errori import ErroreOfficina
from officina.modello import sagome
from officina.ritocco import segui
from officina.web import lavori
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


def scelte_dell_utente(connessione, file_id: int, nodo_id: int) -> dict[int, dict]:
    return {riga["fotogramma"]: dict(riga) for riga in tutti(
        connessione,
        "SELECT id, scatto_id, fotogramma, maschera FROM sagome WHERE file_id = ? "
        "AND nodo_id = ? AND fotogramma >= 0 AND origine_id IS NULL AND come IN "
        f"({','.join('?' * len(sagome.FATTE_DALL_UTENTE))}) ORDER BY fotogramma",
        file_id, nodo_id, *sagome.FATTE_DALL_UTENTE)}


def buone_seguite(connessione, file_id: int, nodo_id: int) -> dict[int, dict]:
    return {riga["fotogramma"]: {"id": riga["origine_id"], "scatto_id": riga["scatto_id"],
                                 "fotogramma": riga["fotogramma"], "maschera": riga["maschera"]}
            for riga in tutti(
                connessione,
                "SELECT scatto_id, fotogramma, maschera, origine_id FROM sagome "
                "WHERE file_id = ? AND nodo_id = ? AND come = ? AND fotogramma >= 0 "
                "AND controllata = 1 AND buona = 1 AND origine_id IS NOT NULL "
                "ORDER BY fotogramma", file_id, nodo_id, sagome.SEGUITA)}


def con_le_buone(connessione, file_id: int, nodo_id: int, scelte: dict[int, dict]) -> dict:
    if not scelte:
        return scelte
    return {**buone_seguite(connessione, file_id, nodo_id), **scelte}


TOGLI_LE_SEGUITE = ("DELETE FROM sagome WHERE file_id = ? AND nodo_id = ? AND come = ? "
                    "AND NOT (controllata = 1 AND buona = 1)")


def rimetti_il_voto(connessione, sagoma_id: int, maschera: bytes, voto: dict | None) -> None:
    if voto is not None and voto["maschera"] == maschera:
        sagome.segna_buona(connessione, sagoma_id, voto["buona"])


def scrivi(connessione, file_id: int, nodo_id: int, scelte: dict[int, dict], istanti: list,
           inizio: int, arrivati, voti: dict[int, dict] | None = None) -> int:
    scritti = 0
    for indice, da, maschera, sicurezza in arrivati:
        indice, da = int(indice), int(da)
        if indice in scelte or da not in scelte:
            continue
        if not maschera:
            connessione.execute(
                "DELETE FROM sagome WHERE file_id = ? AND nodo_id = ? AND fotogramma = ? "
                "AND come = ?", (file_id, nodo_id, indice, sagome.SEGUITA))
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


def scrivi_insieme(connessione, file_id: int, scelte_per: dict, istanti: list, inizio: int,
                   arrivati, voti_per: dict[int, dict] | None = None) -> dict[int, int]:
    per_nodo: dict[int, list] = {}
    for nodo, *resto in arrivati:
        per_nodo.setdefault(int(nodo), []).append(resto)
    return {nodo: scrivi(connessione, file_id, nodo, scelte_per[nodo], istanti, inizio, righe,
                         (voti_per or {}).get(nodo))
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
        self._gira = False

    @property
    def al_clic(self):
        return self._al_clic or ritocco_web.al_clic

    def stato(self, file_id: int, nodo_id: int) -> dict:
        with self._lucchetto:
            return dict(self._stati.get((file_id, nodo_id)) or {"stato": FERMA})

    def parti(self, file_id: int, nodo_id: int, cartella: Path, percorso, chiave: str,
              preparato: dict) -> dict:
        chi = (file_id, nodo_id)
        with self._lucchetto:
            self._lasciati.discard(chi)
            self._richieste[chi] = (Path(cartella), percorso, chiave, dict(preparato))
            self._stati[chi] = {"stato": IN_CODA, "fatti": 0, "quanti": preparato["quanti"]}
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
                      preparato: dict) -> dict:
        gruppo = insieme(nodi)
        with self._lucchetto:
            for nodo in gruppo:
                self._lasciati.discard((file_id, nodo))
                self._stati[(file_id, nodo)] = {"stato": IN_CODA, "fatti": 0,
                                                "quanti": preparato["quanti"]}
        return self.parti(file_id, gruppo, cartella, percorso, chiave, preparato)

    def ferma(self, file_id: int, nodo_id: int) -> None:
        chi = (file_id, nodo_id)
        with self._lucchetto:
            self._lasciati.add(chi)
            self._richieste.pop(chi, None)
            for quale in (chi, *self._del_gruppo(chi)):
                if quale in self._stati and self._stati[quale]["stato"] == IN_CODA:
                    self._stati[quale]["stato"] = FERMATA
            if self._chi == chi or self._nel_gruppo(chi):
                lavori.turno.rinuncia(IN_FILA)
                self.al_clic.ferma()

    def lascia_tutto(self) -> None:
        with self._lucchetto:
            chi = [*self._richieste, *([self._chi] if self._chi else [])]
        for file_id, nodo_id in chi:
            self.ferma(file_id, nodo_id)

    @staticmethod
    def _del_gruppo(chi) -> list:
        return [(chi[0], nodo) for nodo in chi[1]] if _di_un_gruppo(chi) else []

    def _nel_gruppo(self, chi) -> bool:
        return (_di_un_gruppo(self._chi) and not _di_un_gruppo(chi)
                and self._chi[0] == chi[0] and chi[1] in self._chi[1])

    def aspetta(self, entro: float = 30.0) -> bool:
        return self.lavoro.aspetta_che_finisca(entro)

    def _segna(self, chi, **cosa) -> None:
        with self._lucchetto:
            self._stati.setdefault(chi, {}).update(cosa)

    def _giri(self) -> None:
        try:
            while True:
                with self._lucchetto:
                    if not self._richieste:
                        self._gira = False
                        return
                    chi = next(iter(self._richieste))
                    cartella, percorso, chiave, preparato = self._richieste.pop(chi)
                    self._chi = chi
                fai = self._un_giro_insieme if _di_un_gruppo(chi) else self._un_giro
                ceduto = False
                try:
                    ceduto = bool(fai(chi, cartella, percorso, chiave, preparato))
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
                if ceduto:
                    self._riprendi(chi, cartella, percorso, chiave, preparato)
        except BaseException:
            with self._lucchetto:
                self._gira = False
            raise

    def _riprendi(self, chi, cartella: Path, percorso, chiave: str, preparato: dict) -> None:
        lasciato = (lambda: chi in self._lasciati
                    or any(quale in self._lasciati for quale in self._del_gruppo(chi)))
        self.al_clic.lascia_passare(fermati=lasciato)
        with self._lucchetto:
            if lasciato():
                return
            self._richieste.setdefault(chi, (cartella, percorso, chiave, preparato))

    def _ha_ceduto(self, esito: dict, lasciato: bool) -> bool:
        return bool(esito.get("fermato")) and not lasciato and self.al_clic.ha_ceduto()

    def _segna_tutti(self, chi, **cosa) -> None:
        for quale in (chi, *self._del_gruppo(chi)):
            self._segna(quale, **cosa)

    def _un_giro_insieme(self, chi, cartella: Path, percorso, chiave: str,
                         preparato: dict) -> bool:
        file_id, gruppo = chi
        archivio = accesso.aperto()
        quanti = int(preparato["quanti"])
        with archivio.lettura() as connessione:
            scelte_per = {nodo: con_le_buone(connessione, file_id, nodo,
                                             scelte_dell_utente(connessione, file_id, nodo))
                          for nodo in gruppo}
        scelte_per = {nodo: {f: v for f, v in scelte.items() if 0 <= f < quanti}
                      for nodo, scelte in scelte_per.items()}
        senza = [nodo for nodo, scelte in scelte_per.items() if not scelte]
        for nodo in senza:
            self._segna((file_id, nodo), stato=FERMA, fatti=0)
            del scelte_per[nodo]
        if not scelte_per:
            self._segna(chi, stato=FERMA, fatti=0, nodi=0)
            return
        voti_per: dict[int, dict] = {}
        with archivio.scrittura() as connessione:
            for nodo in scelte_per:
                nel_video = sagome.voti_seguiti(connessione, file_id, nodo)
                with self._lucchetto:
                    voti_per[nodo] = self._voti[(file_id, nodo)] = {
                        **self._voti.get((file_id, nodo), {}), **nel_video}
                connessione.execute(TOGLI_LE_SEGUITE, (file_id, nodo, sagome.SEGUITA))
        for nodo in scelte_per:
            self._segna((file_id, nodo), stato=IN_LAVORO, fatti=0, quanti=quanti,
                        guasto=None, dettaglio="")
        self._segna(chi, stato=IN_LAVORO, fatti=0, quanti=quanti, nodi=len(scelte_per),
                    guasto=None, dettaglio="")
        istanti = list(preparato.get("istanti") or [])
        inizio = int(preparato.get("inizio") or 0)

        def al_passo(dati: dict) -> None:
            arrivati = dati.get("fotogrammi") or []
            if arrivati:
                with archivio.scrittura() as connessione:
                    scrivi_insieme(connessione, file_id, scelte_per, istanti, inizio, arrivati,
                                   voti_per)
            with self._lucchetto:
                for nodo, *_ in arrivati:
                    stato = self._stati.get((file_id, int(nodo)))
                    if stato is not None:
                        stato["fatti"] = stato.get("fatti", 0) + 1
                gruppo_ora = self._stati.get(chi)
                if gruppo_ora is not None and dati.get("da_seguire"):
                    gruppo_ora["fatti"] = int(dati.get("seguiti") or 0)
                    gruppo_ora["quanti"] = int(dati["da_seguire"])

        maschere = {nodo: {f: v["maschera"] for f, v in scelte.items()}
                    for nodo, scelte in scelte_per.items()}
        try:
            esito = self.al_clic.segui_insieme(cartella, chiave, percorso, maschere, al_passo,
                                               None, None)
        except ritocco_web.SchedaOccupata:
            self._segna_tutti(chi, stato=IN_CODA)
            if not lavori.turno.prendi(self.al_clic.lavoro, IN_FILA):
                self._segna_tutti(chi, stato=FERMATA)
                return
            esito = self.al_clic.segui_insieme(cartella, chiave, percorso, maschere, al_passo,
                                               True, None)
        with self._lucchetto:
            lasciato = chi in self._lasciati or any(
                (file_id, nodo) in self._lasciati for nodo in scelte_per)
            if not (esito.get("fermato") or lasciato):
                for nodo in scelte_per:
                    self._voti.pop((file_id, nodo), None)
        ceduto = self._ha_ceduto(esito, lasciato)
        finale = IN_CODA if ceduto else FERMATA if esito.get("fermato") or lasciato else SEGUITA
        for nodo in scelte_per:
            self._segna((file_id, nodo), stato=finale, dove=esito.get("dove"))
        self._segna(chi, stato=finale, dove=esito.get("dove"),
                    passaggi=int(esito.get("passaggi") or 0))
        registro.evento("sagome.seguite_insieme", file=file_id, nodi=len(scelte_per),
                        passaggi=int(esito.get("passaggi") or 0), fatti=esito.get("fatti", 0))
        return ceduto

    def _un_giro(self, chi, cartella: Path, percorso, chiave: str, preparato: dict) -> bool:
        file_id, nodo_id = chi
        archivio = accesso.aperto()
        with archivio.lettura() as connessione:
            scelte = con_le_buone(connessione, file_id, nodo_id,
                                  scelte_dell_utente(connessione, file_id, nodo_id))
        quanti = int(preparato["quanti"])
        scelte = {f: v for f, v in scelte.items() if 0 <= f < quanti}
        if not scelte:
            self._segna(chi, stato=FERMA, fatti=0)
            return
        tratti = segui.regioni(scelte, quanti)
        with archivio.scrittura() as connessione:
            nel_video = sagome.voti_seguiti(connessione, file_id, nodo_id)
            with self._lucchetto:
                voti = self._voti[chi] = {**self._voti.get(chi, {}), **nel_video}
            connessione.execute(TOGLI_LE_SEGUITE, (file_id, nodo_id, sagome.SEGUITA))
        self._segna(chi, stato=IN_LAVORO, fatti=0, quanti=quanti, guasto=None, dettaglio="")
        istanti = list(preparato.get("istanti") or [])
        inizio = int(preparato.get("inizio") or 0)

        def al_passo(dati: dict) -> None:
            arrivati = dati.get("fotogrammi")
            if not arrivati:
                return
            with archivio.scrittura() as connessione:
                scrivi(connessione, file_id, nodo_id, scelte, istanti, inizio, arrivati, voti)
            with self._lucchetto:
                stato = self._stati.get(chi)
                if stato is not None:
                    stato["fatti"] = stato.get("fatti", 0) + len(arrivati)

        maschere = {f: v["maschera"] for f, v in scelte.items()}
        try:
            esito = self.al_clic.segui(cartella, chiave, percorso, maschere, tratti, al_passo,
                                       None, None)
        except ritocco_web.SchedaOccupata:
            self._segna(chi, stato=IN_CODA)
            if not lavori.turno.prendi(self.al_clic.lavoro, IN_FILA):
                self._segna(chi, stato=FERMATA)
                return
            esito = self.al_clic.segui(cartella, chiave, percorso, maschere, tratti, al_passo,
                                       True, None)
        with self._lucchetto:
            lasciato = chi in self._lasciati
            if not (esito.get("fermato") or lasciato):
                self._voti.pop(chi, None)
        ceduto = self._ha_ceduto(esito, lasciato)
        self._segna(chi, stato=IN_CODA if ceduto else FERMATA if esito.get("fermato") or lasciato
                    else SEGUITA, dove=esito.get("dove"))
        registro.evento("sagome.seguita", file=file_id, fatti=esito.get("fatti", 0))
        return ceduto


seguitore = SeguitoreDelleSagome()
