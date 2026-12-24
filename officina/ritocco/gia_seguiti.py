from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

OLTRE = "oltre"


@dataclass
class Strada:

    vuoti: tuple[int, ...]
    inizio: int
    fine: int
    soglie: tuple[float, ...]
    fino: int | None = None
    quadri: dict[int, tuple] = field(default_factory=dict)


def indietro(tratto) -> bool:
    return tratto.fine < tratto.da


def in_un_verso(tratto) -> bool:
    return tratto.fine < tratto.da or tratto.inizio > tratto.da


def verso(indietro_: bool) -> str:
    return "indietro" if indietro_ else "avanti"


def riparte(ripresa: dict | None, da: int, inizio: int, fine: int, indietro_: bool) -> bool:
    if ripresa is None:
        return True
    fatto = ripresa[verso(indietro_)]
    if fatto is None:
        return False
    serve = min(fine, da - 1) if indietro_ else max(inizio, da + 1)
    return not (fatto > serve if indietro_ else fatto < serve)


def copia_lo_stato(cosa, fatte: dict | None = None):
    fatte = {} if fatte is None else fatte
    if id(cosa) in fatte:
        return fatte[id(cosa)]
    if isinstance(cosa, dict):
        nuova = type(cosa)()
        fatte[id(cosa)] = nuova
        for nome, voce in cosa.items():
            nuova[nome] = copia_lo_stato(voce, fatte)
        return nuova
    if type(cosa) is list:
        nuova = []
        fatte[id(cosa)] = nuova
        nuova.extend(copia_lo_stato(voce, fatte) for voce in cosa)
        return nuova
    if type(cosa) is set:
        nuova = set(cosa)
        fatte[id(cosa)] = nuova
        return nuova
    return cosa


def oltre(tratti: list) -> list[tuple]:
    da_due_parti = {t.da for t in tratti if indietro(t)} & {t.da for t in tratti
                                                             if not indietro(t)}
    return [(int(t.da), int(t.inizio), int(t.fine), tuple(t.guide)) for t in tratti
            if t.da not in da_due_parti]


def fin_dove(voci, tratto) -> int | None:
    for da, inizio, fine, guide in voci or ():
        if (da, tuple(guide)) != (tratto.da, tuple(tratto.guide)):
            continue
        if (fine < da) != indietro(tratto):
            continue
        if indietro(tratto):
            return inizio if inizio < tratto.inizio else None
        return fine if fine > tratto.fine else None
    return None


class GiaSeguiti:

    def __init__(self) -> None:
        self._chi: tuple | None = None
        self._strade: dict[tuple, list[Strada]] = {}
        self.ripresi = 0

    def comincia(self, chi: tuple) -> None:
        if chi != self._chi:
            self.svuota()
            self._chi = chi

    def svuota(self) -> None:
        self._chi = None
        self._strade.clear()

    def nuova(self, chiave: tuple, vuoti, inizio: int, fine: int, soglie: tuple) -> Strada:
        strada = Strada(tuple(vuoti), int(inizio), int(fine), tuple(soglie))
        self._strade.setdefault(chiave, []).append(strada)
        return strada

    def cerca(self, chiave: tuple, vuoti, inizio: int, fine: int, soglie: tuple,
              indietro_: bool) -> Strada | None:
        for strada in self._strade.get(chiave, ()):
            if strada.fino is None or (soglie and tuple(soglie) != strada.soglie):
                continue
            if indietro_:
                copre = strada.fino <= inizio and strada.fine >= fine
                suoi = [f for f in strada.vuoti if f >= inizio]
            else:
                copre = strada.fino >= fine and strada.inizio <= inizio
                suoi = [f for f in strada.vuoti if f <= fine]
            if copre and suoi == list(vuoti):
                return strada
        return None

    def ridai(self, strada: Strada, inizio: int, fine: int, indietro_: bool,
              dai: Callable[[int, tuple], None], fermati: Callable[[], bool]) -> int | None:
        fatti = 0
        for indice in sorted(strada.quadri, reverse=indietro_):
            if not inizio <= indice <= fine:
                continue
            if fermati():
                return None
            dai(indice, strada.quadri[indice])
            fatti += 1
        self.ripresi += fatti
        return fatti


__all__ = ["OLTRE", "GiaSeguiti", "Strada", "copia_lo_stato", "fin_dove", "in_un_verso",
           "indietro", "oltre", "riparte", "verso"]
