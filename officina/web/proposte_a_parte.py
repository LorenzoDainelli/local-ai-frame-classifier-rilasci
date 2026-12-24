from __future__ import annotations

import threading

from officina import registro
from officina.web import in_disparte, lavori

NOME = "proposte"
DI_LA = "officina.web.proposte_a_parte:di_la"
FALLITE_AL_MASSIMO = 3
ENTRO = 1800.0

lavoro = lavori.Lavoro("le proposte da imparare")
_arrivato: list[dict] = []
_uno_alla_volta = threading.Lock()
_fallite = [0]
_smesso = threading.Event()


def riaddestra(bottega) -> bool:
    if not in_disparte.A_PARTE or _fallite[0] >= FALLITE_AL_MASSIMO:
        return False
    if _smesso.is_set():
        return True
    from officina.archivio import accesso

    with _uno_alla_volta:
        _arrivato.clear()
        partito = in_disparte.lancia(
            lavoro, NOME, accesso.aperto().dove.nome, DI_LA, (bottega.stato(),),
            racconta="officina.web.proposte_a_parte:racconta",
            applica="officina.web.proposte_a_parte:applica")
        if partito and not lavoro.aspetta_del_tutto(ENTRO):
            in_disparte.subito(NOME)
            lavoro.aspetta_del_tutto(10.0)
        if _arrivato:
            _fallite[0] = 0
            bottega.prendi_lo_stato(_arrivato.pop())
        elif not _smesso.is_set():
            _fallite[0] += 1
            registro.avviso("proposte.a_parte_fallite", volte=_fallite[0])
    return True


def applica(stato: dict) -> None:
    _arrivato[:] = [stato]


def ferma() -> None:
    _smesso.set()
    in_disparte.subito(NOME)


def di_la(archivio, stato: dict):
    from officina.apprendimento import proposte

    def impara() -> None:
        bottega = proposte.Bottega()
        bottega.prendi_lo_stato(stato)
        with archivio.lettura() as connessione:
            if bottega.scaduta(connessione):
                bottega.riaddestra(connessione)
        _arrivato[:] = [bottega.stato()]

    lavoro.parti(impara, NOME)
    return lavoro


def racconta() -> dict | None:
    return _arrivato.pop() if _arrivato else None
