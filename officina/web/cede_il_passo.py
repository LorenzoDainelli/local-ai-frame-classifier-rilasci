from __future__ import annotations

from collections.abc import Callable

from officina.web import perche_in_pausa

CALMA = 8.0
IN_PAUSA = "in pausa: stai usando le Sagome"
RIPARTE = "riparto da dove ero"


class Rinuncia(Exception):
    pass


def _le_sagome_seguono() -> bool:
    from officina.web import seguire_sagome

    return seguire_sagome.seguitore.sta_girando()


class CedeIlPasso:

    def __init__(self, lavoro, nome: str, turno, al_clic, fermati: Callable[[], bool],
                 seguono: Callable[[], bool] = _le_sagome_seguono, calma: float | None = None):
        self.lavoro = lavoro
        self.nome = nome
        self.turno = turno
        self.al_clic = al_clic
        self.fermati = fermati
        self.seguono = seguono
        self.calma = CALMA if calma is None else calma
        self._con_altro = False
        self.pause = 0
        self.diario = perche_in_pausa.Diario()

    @property
    def mia(self) -> bool:
        return self.turno.chi is self.lavoro

    @property
    def bussano(self) -> bool:
        return self._con_altro and self.al_clic.bussano

    def prendi(self, con_altro: bool = False) -> None:
        while not self.mia:
            if self.fermati():
                raise Rinuncia()
            if self.turno.chi is self.al_clic.lavoro:
                self._aspetta_le_sagome()
            elif not self.turno.prendi(self.lavoro, self.nome):
                raise Rinuncia()
        self._con_altro = con_altro
        self.al_clic.prenota(self.lavoro, con_altro)

    def lascia(self) -> None:
        self._con_altro = False
        self.al_clic.lascia_lo_sfondo(self.lavoro)
        self.turno.lascia(self.lavoro)

    def cedi(self) -> None:
        con_altro = self._con_altro
        self.turno.passa(self.lavoro, self.al_clic.lavoro)
        self._aspetta_le_sagome()
        self.prendi(con_altro)

    def _aspetta_le_sagome(self) -> None:
        self.pause += 1
        self.lavoro.in_pausa(True)
        self.lavoro.di(IN_PAUSA)
        self.diario.comincia()

        def fermati() -> bool:
            self.diario.segna(perche_in_pausa.motivo(self.al_clic, self.turno, self.seguono,
                                                     self.calma))
            return self.fermati()

        try:
            self.al_clic.riprendi_lo_sfondo(self.lavoro, self.calma, fermati, self.seguono)
        finally:
            self.diario.finisci()
            self.lavoro.in_pausa(False)
        if self.fermati():
            raise Rinuncia()
        self.lavoro.di(RIPARTE)
