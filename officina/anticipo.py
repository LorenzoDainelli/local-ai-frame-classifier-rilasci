from __future__ import annotations

import collections
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor

_FINE = object()
_FINITO = object()


def avanti(elementi: Iterable, nome: str = "anticipo") -> Iterator:
    sorgente = iter(elementi)

    def prossimo():
        try:
            return next(sorgente)
        except StopIteration:
            return _FINE

    try:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix=nome) as cucina:
            in_arrivo = cucina.submit(prossimo)
            try:
                while True:
                    elemento = in_arrivo.result()
                    if elemento is _FINE:
                        return
                    in_arrivo = cucina.submit(prossimo)
                    yield elemento
            finally:
                in_arrivo.cancel()
    finally:
        chiudi = getattr(sorgente, "close", None)
        if chiudi is not None:
            chiudi()


class Esaurite(Exception):
    pass


class Letture:

    def __init__(self, chiavi: Iterable, leggi: Callable, fermato: Callable[[], bool],
                 nome: str = "anticipo", insieme: int = 1,
                 tutto_subito: Callable[[object], bool] | None = None):
        self._leggi = leggi
        self._fermato = fermato
        self._salta = None
        self.testa = None
        if insieme > 1 and tutto_subito is not None:
            self._flusso = _insieme(list(chiavi), leggi, fermato, nome, insieme,
                                    tutto_subito, lambda: self._salta)
        else:
            self._flusso = avanti(self._genera(list(chiavi)), nome)

    def _genera(self, chiavi: list):
        for chiave in chiavi:
            if self._fermato():
                return
            testa = None
            try:
                testa, pezzi = self._leggi(chiave)
                try:
                    for pezzo in pezzi:
                        yield chiave, testa, pezzo, None
                        if self._salta == chiave:
                            break
                finally:
                    chiudi = getattr(pezzi, "close", None)
                    if chiudi is not None:
                        chiudi()
            except Exception as errore:          # noqa: BLE001
                yield chiave, testa, _FINITO, errore
                continue
            yield chiave, testa, _FINITO, None

    def di(self, chiave):
        for presa, testa, pezzo, errore in self._flusso:
            if presa != chiave:
                raise RuntimeError(f"letto {presa!r} al posto di {chiave!r}")
            self.testa = testa
            if errore is not None:
                raise errore
            if pezzo is _FINITO:
                return
            yield testa, pezzo
        raise Esaurite()

    def scarta(self, chiave, pezzi) -> None:
        self._salta = chiave
        try:
            for _ in pezzi:
                pass
        except Exception:          # noqa: BLE001
            pass

    def close(self) -> None:
        self._flusso.close()


def _insieme(chiavi: list, leggi: Callable, fermato: Callable[[], bool], nome: str,
             insieme: int, tutto_subito: Callable[[object], bool],
             da_saltare: Callable[[], object]) -> Iterator:
    def prepara(chiave):
        testa = None
        pezzi = None
        try:
            testa, pezzi = leggi(chiave)
            if not tutto_subito(testa):
                return testa, pezzi, None
            try:
                return testa, list(pezzi), None
            finally:
                chiudi = getattr(pezzi, "close", None)
                if chiudi is not None:
                    chiudi()
        except Exception as errore:          # noqa: BLE001
            return testa, None, errore

    cucina = ThreadPoolExecutor(max_workers=insieme, thread_name_prefix=nome)
    in_arrivo: collections.deque = collections.deque()
    prossime = iter(chiavi)

    def riempi() -> None:
        while len(in_arrivo) < insieme and not fermato():
            chiave = next(prossime, _FINE)
            if chiave is _FINE:
                return
            in_arrivo.append((chiave, cucina.submit(prepara, chiave)))

    try:
        riempi()
        while in_arrivo:
            chiave, pronto = in_arrivo.popleft()
            testa, pezzi, errore = pronto.result()
            riempi()
            if errore is not None:
                yield chiave, testa, _FINITO, errore
                continue
            sorgente = pezzi if isinstance(pezzi, list) else avanti(pezzi, nome)
            errore = None
            try:
                for pezzo in sorgente:
                    yield chiave, testa, pezzo, None
                    if da_saltare() == chiave:
                        break
            except Exception as guasto:          # noqa: BLE001
                errore = guasto
            finally:
                chiudi = getattr(sorgente, "close", None)
                if chiudi is not None:
                    chiudi()
            yield chiave, testa, _FINITO, errore
    finally:
        for _, pronto in in_arrivo:
            pronto.cancel()
        cucina.shutdown(wait=True, cancel_futures=True)
        for _, pronto in in_arrivo:
            if pronto.done() and not pronto.cancelled():
                _, pezzi, _ = pronto.result()
                chiudi = getattr(pezzi, "close", None)
                if chiudi is not None:
                    chiudi()


__all__ = ["Esaurite", "Letture", "avanti"]
