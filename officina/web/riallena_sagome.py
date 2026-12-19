from __future__ import annotations

import threading
import time
from collections.abc import Callable

from officina import registro
from officina.errori import ErroreOfficina

COSA = "il riallenamento mentre sagomi"
PER_RIPARTIRE = 5.0
PER_CEDERE = 0.5


def ogni_quante() -> int:
    from officina.corpi import imparate

    return imparate.MINIMO_SAGOME


class Fermato(Exception):
    pass


class Riallenatore:

    def __init__(self, archivio: Callable[[], object] | None = None, turno=None,
                 allena_oggetto: Callable | None = None, allena_parti: Callable | None = None,
                 acceso: Callable[[object, int], bool] | None = None):
        from officina.web.lavori import Lavoro

        self._archivio = archivio
        self._turno = turno
        self._allena_oggetto = allena_oggetto
        self._allena_parti = allena_parti
        self._acceso = acceso
        self.lavoro = Lavoro(COSA)
        self._lucchetto = threading.Lock()
        self._conti: dict[int, int] = {}
        self._da_fare: dict[int, int] = {}
        self._gira = False
        self.fatti = 0
        self.ceduti = 0

    @property
    def archivio(self):
        if self._archivio is not None:
            return self._archivio()
        from officina.archivio import accesso

        return accesso.aperto()

    @property
    def turno(self):
        if self._turno is not None:
            return self._turno
        from officina.web import lavori

        return lavori.turno

    def _e_acceso(self, archivio, file_id: int) -> bool:
        if self._acceso is not None:
            return bool(self._acceso(archivio, file_id))
        from officina.web import prova_sul_video

        return prova_sul_video.acceso(archivio, prova_sul_video.IMPARA, file_id)

    def conta(self, file_id: int, chiave: int) -> bool:
        archivio = self.archivio
        if not self._e_acceso(archivio, int(file_id)):
            return False
        with self._lucchetto:
            self._conti[int(chiave)] = self._conti.get(int(chiave), 0) + 1
            if self._conti[int(chiave)] < ogni_quante():
                return False
            self._conti[int(chiave)] = 0
            self._da_fare[int(chiave)] = int(file_id)
            if self._gira:
                return True
            self._gira = True
        if not self.lavoro.parti(self._giri, nome=COSA):
            self.lavoro.aspetta_che_finisca(PER_RIPARTIRE)
            if not self.lavoro.parti(self._giri, nome=COSA):
                with self._lucchetto:
                    self._gira = False
                return False
        return True

    def in_attesa(self) -> list[int]:
        with self._lucchetto:
            return sorted(self._da_fare)

    def aspetta(self, entro: float = 10.0) -> bool:
        return self.lavoro.aspetta_che_finisca(entro)

    def basta(self) -> None:
        with self._lucchetto:
            self._da_fare.clear()
        self.turno.rinuncia(COSA)

    def riprova(self) -> bool:
        with self._lucchetto:
            if not self._da_fare or self._gira:
                return False
            self._gira = True
        if not self.lavoro.parti(self._giri, nome=COSA):
            with self._lucchetto:
                self._gira = False
            return False
        return True

    def _fermata(self) -> bool:
        return bool(getattr(self.turno, "qualcuno_aspetta", False))

    def _controlla(self) -> None:
        if self._fermata():
            raise Fermato()

    def _giri(self) -> None:
        try:
            while True:
                with self._lucchetto:
                    if not self._da_fare:
                        return
                    chiave = next(iter(self._da_fare))
                if self._fermata():
                    time.sleep(PER_CEDERE)
                    continue
                if not self.turno.prendi(self.lavoro, COSA):
                    return
                try:
                    self._una(chiave)
                    with self._lucchetto:
                        self._da_fare.pop(chiave, None)
                    self.fatti += 1
                except Fermato:
                    self.ceduti += 1
                except (ErroreOfficina, OSError, ValueError, RuntimeError) as guasto:
                    if isinstance(guasto, RuntimeError):
                        from officina.descrittori import torcia

                        if not torcia.memoria_finita(guasto):
                            raise
                        torcia.libera()
                    with self._lucchetto:
                        self._da_fare.pop(chiave, None)
                    registro.avviso("sagome.riallenamento_saltato",
                                    motivo=registro.Parola(type(guasto).__name__))
                finally:
                    self.turno.lascia(self.lavoro)
        finally:
            with self._lucchetto:
                self._gira = False

    def _una(self, chiave: int) -> None:
        from officina.modello import sagome as magazzino

        archivio = self.archivio
        if magazzino.e_un_oggetto(chiave):
            fai = self._allena_oggetto or _allena_l_oggetto
            fai(archivio, -int(chiave), self._controlla)
        else:
            fai = self._allena_parti or _allena_le_parti
            fai(archivio, self._controlla)
        registro.evento("sagome.riallenato", oggetto=magazzino.e_un_oggetto(chiave))


def _allena_l_oggetto(archivio, oggetto_id: int, controlla: Callable[[], None]) -> None:
    from officina.corpi import oggetti as cercatore_oggetti
    from officina.corpi import prova_oggetti_imparati as prova_imp

    if cercatore_oggetti.cosa_manca(archivio.dove.modelli):
        return
    descrittore, carta = prova_imp.apri_il_descrittore(archivio)
    if descrittore is None:
        return
    cercatore = cercatore_oggetti.apri_il_cercatore(archivio.dove.modelli)

    def fermata() -> bool:
        try:
            controlla()
        except Fermato:
            return True
        return False

    try:
        descrittore.apri()
        prova_imp.Misuratore(archivio, cercatore, descrittore, carta,
                             fermata=fermata).misura_oggetto(oggetto_id)
    except prova_imp.Fermata as fermo:
        raise Fermato() from fermo
    finally:
        cercatore.spegni()
        descrittore.chiudi()


def _allena_le_parti(archivio, controlla: Callable[[], None]) -> None:
    from officina.corpi import imparate

    def fermata() -> bool:
        try:
            controlla()
        except Fermato:
            return True
        return False

    imparate.Passata(archivio, fermato=fermata).allena_le_cambiate()


riallenatore = Riallenatore()
