from __future__ import annotations

import ipaddress
import threading
import time
from dataclasses import dataclass

from officina import forziere, registro, schermo

QUI = "qui"
PORTATILE = "portatile"
DALLA_COPERTA = ("/api/schermo", "/api/in-corso", "/schermo/coperta", "/schermo/stacca")

NON_E_ATTIVITA = ("/api/lavori", "/api/coda", "/api/importazione",
                  "/api/telefono", "/api/avvisi", "/api/in-corso", "/api/schermo",
                  "/statici/", "/miniatura/")

PASSA_COMUNQUE = ("/blocco", "/statici/", "/api/telefono/cavo/")


@dataclass
class Stato:
    dopo_minuti: int = 0
    bloccato: bool = False
    ultimo_movimento: float = 0.0


@dataclass
class _Schermo:
    bloccato: bool = False
    ultimo: float = 0.0
    usato: float | None = None
    bloccato_dal: float = 0.0
    tenuto: bool = False


class Guardia:

    def __init__(self) -> None:
        self._lucchetto = threading.Lock()
        self._schermi: dict[str, _Schermo] = {}
        self._nata = time.monotonic()

    def _suo(self, chi: str) -> _Schermo:
        schermo = self._schermi.get(chi)
        if schermo is None:
            schermo = _Schermo(ultimo=time.monotonic())
            self._schermi[chi] = schermo
        return schermo


    def stato(self, chi: str, dopo_minuti: int) -> Stato:
        with self._lucchetto:
            schermo = self._suo(chi)
            return Stato(dopo_minuti=dopo_minuti, bloccato=schermo.bloccato,
                         ultimo_movimento=schermo.ultimo)

    def e_bloccato(self, chi: str) -> bool:
        with self._lucchetto:
            return self._suo(chi).bloccato


    def visto_qualcuno(self, chi: str) -> None:
        with self._lucchetto:
            self._suo(chi).ultimo = time.monotonic()

    def usato_adesso(self, chi: str) -> None:
        with self._lucchetto:
            self._suo(chi).usato = time.monotonic()

    def usato_da_poco(self, secondi: float) -> bool:
        adesso = time.monotonic()
        with self._lucchetto:
            return any(schermo.usato is not None and adesso - schermo.usato < secondi
                       for schermo in self._schermi.values())

    def controlla(self, chi: str, dopo_minuti: int, acceso: bool) -> bool:
        if not acceso or dopo_minuti <= 0:
            with self._lucchetto:
                self._suo(chi)
                for uno in self._schermi.values():
                    uno.tenuto = uno.tenuto and acceso
                    uno.bloccato = uno.tenuto
                return self._suo(chi).bloccato
        with self._lucchetto:
            schermo = self._suo(chi)
            if schermo.bloccato:
                return True
            if time.monotonic() - schermo.ultimo >= dopo_minuti * 60:
                schermo.bloccato = True
                schermo.bloccato_dal = time.monotonic()
                registro.evento("blocco.scattato")
                return True
            return False


    def blocca_adesso(self, chi: str) -> None:
        with self._lucchetto:
            schermo = self._suo(chi)
            if not schermo.bloccato:
                schermo.bloccato = True
                schermo.bloccato_dal = time.monotonic()
                registro.evento("blocco.scattato")

    def e_entrato_il_portatile(self) -> None:
        adesso = time.monotonic()
        with self._lucchetto:
            portatile, fisso = self._suo(PORTATILE), self._suo(QUI)
            portatile.bloccato = portatile.tenuto = False
            portatile.ultimo = adesso
            if not fisso.bloccato:
                fisso.bloccato_dal = adesso
            fisso.bloccato = fisso.tenuto = True
        registro.evento("blocco.fisso_bloccato_dal_portatile")

    def blocca_tutti(self) -> None:
        adesso = time.monotonic()
        with self._lucchetto:
            for schermo in self._schermi.values():
                if not schermo.bloccato:
                    schermo.bloccato = True
                    schermo.bloccato_dal = adesso

    def fermi_da(self, dopo_minuti: int) -> float:
        adesso = time.monotonic()
        with self._lucchetto:
            schermi = list(self._schermi.values())
            if not schermi:
                return adesso - self._nata - dopo_minuti * 60
            return min(adesso - schermo.bloccato_dal if schermo.bloccato
                       else adesso - schermo.ultimo - dopo_minuti * 60
                       for schermo in schermi)

    def sblocca(self, chi: str, posizione, password: str) -> bool:
        if not forziere.per(posizione).la_password_e_giusta(password):
            registro.avviso("blocco.password_sbagliata")
            return False
        with self._lucchetto:
            schermo = self._suo(chi)
            schermo.bloccato = schermo.tenuto = False
            schermo.ultimo = time.monotonic()
        registro.evento("blocco.aperto")
        return True


    def dimentica_tutti(self) -> None:
        with self._lucchetto:
            self._schermi.clear()


guardia = Guardia()


def chi_e(richiesta) -> str:
    if schermo.dal_portatile():
        return PORTATILE
    cliente = richiesta.client.host if richiesta.client else "?"
    try:
        if ipaddress.ip_address(cliente).is_loopback:
            return QUI
    except ValueError:
        pass
    return cliente


def passa_comunque(percorso: str) -> bool:
    return any(percorso.startswith(pezzo) for pezzo in PASSA_COMUNQUE)


def e_attivita(percorso: str) -> bool:
    return not any(percorso.startswith(pezzo) for pezzo in NON_E_ATTIVITA)
