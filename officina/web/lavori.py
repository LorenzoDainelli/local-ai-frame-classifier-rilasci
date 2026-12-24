from __future__ import annotations

import threading
import time
import weakref
from collections import deque
from typing import Callable

from officina import avvisi, registro
from officina.errori import ErroreOfficina
from officina.web.avanzamento import Avanzamento

QUANTE_RIGHE = 60

ATTESA_DOPO_FERMA = 0.5

GUASTO_IMPREVISTO = (
    "Qualcosa è andato storto e non è un caso che avessi "
    "previsto. È un difetto del programma.")


NOMI_NEL_TURNO = {"miglioramento": "il miglioramento", "ritocco": "lo strumento Ritocca",
                  "ritocchi": "la coda del ritocco", "gara_video": "la gara di «Togli»"}


class TurnoDellaScheda:

    def __init__(self):
        self._cambiato = threading.Condition()
        self._chi: Lavoro | None = None
        self._rinunce: set[str] = set()
        self._in_attesa: set[str] = set()

    @property
    def chi(self) -> Lavoro | None:
        return self._chi

    @property
    def libera(self) -> bool:
        with self._cambiato:
            return self._chi is None and not self._in_attesa

    @property
    def qualcuno_aspetta(self) -> bool:
        with self._cambiato:
            return bool(self._in_attesa)

    def prendi(self, lavoro: Lavoro, nome: str) -> bool:
        with self._cambiato:
            self._rinunce.discard(nome)
            if self._chi is not None and lavoro in self._chi.figli:
                return True
            self._in_attesa.add(nome)
            try:
                return self._aspetta(lavoro, nome)
            finally:
                self._in_attesa.discard(nome)

    def _aspetta(self, lavoro: Lavoro, nome: str) -> bool:
        avvisato = False
        while self._chi is not None and self._chi is not lavoro:
            if nome in self._rinunce:
                self._rinunce.discard(nome)
                lavoro.numeri.pop("in_attesa_della_scheda", None)
                lavoro.in_pausa(False)
                return False
            if not avvisato:
                lavoro.numeri["in_attesa_della_scheda"] = self._chi.cosa
                lavoro.in_pausa(True)
                lavoro.di("in attesa della scheda: la sta usando "
                          + NOMI_NEL_TURNO.get(self._chi.cosa, self._chi.cosa))
                avvisato = True
            self._cambiato.wait(0.5)
        self._chi = lavoro
        lavoro.numeri.pop("in_attesa_della_scheda", None)
        lavoro.in_pausa(False)
        if avvisato:
            lavoro.di("la scheda è libera: parto")
        return True

    def prendi_se_libera(self, lavoro: Lavoro) -> bool:
        with self._cambiato:
            if self._chi is lavoro:
                return True
            if self._chi is not None or self._in_attesa:
                return False
            self._chi = lavoro
            return True

    def lascia(self, lavoro: Lavoro) -> None:
        with self._cambiato:
            if self._chi is lavoro:
                self._chi = None
            self._cambiato.notify_all()

    def passa(self, da: Lavoro, a: Lavoro) -> bool:
        with self._cambiato:
            if self._chi is not da:
                return False
            self._chi = a
            self._cambiato.notify_all()
            return True

    def rinuncia(self, nome: str) -> None:
        with self._cambiato:
            self._rinunce.add(nome)
            self._cambiato.notify_all()

    def rinunciano_tutti(self) -> None:
        with self._cambiato:
            self._rinunce.update(self._in_attesa)
            self._cambiato.notify_all()


turno = TurnoDellaScheda()


_nati: weakref.WeakSet = weakref.WeakSet()
_serratura_dei_nati = threading.Lock()


def lunghi_in_corso() -> list[str]:
    with _serratura_dei_nati:
        tutti = list(_nati)
    return sorted({uno.cosa for uno in tutti if uno.avvisa and uno.sta_lavorando})


class Lavoro:

    def __init__(self, cosa: str, quante_righe: int = QUANTE_RIGHE, scheda: bool = False,
                 avvisa: bool = False):
        self.cosa = cosa
        self.scheda = scheda
        self.avvisa = avvisa
        with _serratura_dei_nati:
            _nati.add(self)
        self.figli: tuple[Lavoro, ...] = ()
        self.righe: deque[str] = deque(maxlen=quante_righe)
        self.numeri: dict = {}
        self.guasto = ""
        self.dettaglio = ""
        self.finito = False
        self._filo: threading.Thread | None = None
        self._lucchetto = threading.Lock()
        self.riflesso: dict | None = None
        self.avanzamento = Avanzamento()

    @property
    def sta_lavorando(self) -> bool:
        filo_vivo = self._filo is not None and self._filo.is_alive()
        if self.riflesso is not None:
            return bool(self.riflesso.get("sta_lavorando")) or filo_vivo
        return filo_vivo

    def _numeri(self) -> dict:
        if self.riflesso is not None:
            return dict(self.numeri)
        return {**self.numeri, **self.avanzamento.numeri()}

    def fasi(self, **pesi: float) -> None:
        self.avanzamento.fasi(pesi)

    def fase(self, nome: str) -> None:
        self.avanzamento.fase(nome)

    def in_pausa(self, ferma: bool) -> None:
        self.avanzamento.pausa(ferma)

    def fotografia(self) -> dict:
        return {"sta_lavorando": self.sta_lavorando, "righe": list(self.righe),
                "numeri": self._numeri(), "guasto": self.guasto,
                "dettaglio": self.dettaglio, "finito": self.finito}

    def rifletti(self, dati: dict) -> None:
        self.righe.clear()
        self.righe.extend(dati.get("righe", []))
        self.numeri = dict(dati.get("numeri", {}))
        self.guasto = dati.get("guasto", "")
        self.dettaglio = dati.get("dettaglio", "")
        self.finito = bool(dati.get("finito"))
        self.riflesso = dati

    def smetti_di_riflettere(self) -> None:
        if self.riflesso is not None and self.riflesso.get("sta_lavorando"):
            self.finito = True
        self.riflesso = None

    def di(self, riga: str) -> None:
        testo = str(riga).strip()
        if testo:
            self.righe.append(testo)

    def a_che_punto(self, fatti: int, attesi: int, unita: str = "byte") -> None:
        quota = 0
        if attesi > 0:
            quota = min(99, int(fatti * 100 / attesi))
        self.numeri["scaricati"] = fatti
        self.numeri["da_scaricare"] = attesi
        self.numeri["percento"] = quota
        self.numeri["unita"] = unita
        self.avanzamento.passo(fatti, attesi)

    def a_che_punto_a_pezzi(self, fatti: int, attesi: int) -> None:
        self.a_che_punto(fatti, attesi, "pezzi")

    def senza_numeri(self) -> None:
        for chiave in ("scaricati", "da_scaricare", "percento", "unita"):
            self.numeri.pop(chiave, None)

    def parti(self, funzione: Callable[[], None], nome: str = "lavoro") -> bool:
        with self._lucchetto:
            if self.sta_lavorando:
                return False
            self.righe.clear()
            self.numeri.clear()
            self.avanzamento.ricomincia()
            self.guasto = ""
            self.dettaglio = ""
            self.finito = False
            self._filo = threading.Thread(target=self._dentro, args=(funzione, nome),
                                          name=nome, daemon=True)
            self._filo.start()
        return True

    def _dentro(self, funzione: Callable[[], None], nome: str = "lavoro") -> None:
        preso = False
        inizio = time.perf_counter()
        try:
            if self.scheda:
                preso = turno.prendi(self, nome)
                if not preso:
                    self.di("fermato prima di partire: la scheda era occupata")
                    return
            funzione()
        except ErroreOfficina as errore:
            self.guasto = errore.messaggio
            self.dettaglio = getattr(errore, "dettaglio", "") or ""
            registro.errore("lavoro.fallito", motivo=registro.Parola(errore.codice))
        except Exception as errore:
            self.guasto = GUASTO_IMPREVISTO
            self.dettaglio = registro.passi_del_guasto(errore)
            registro.errore("lavoro.rotto", **registro.dove_si_e_rotto(errore))
        finally:
            if preso:
                turno.lascia(self)
            self.finito = True
            if self.avvisa:
                avvisi.finito(self.cosa, time.perf_counter() - inizio, self.guasto)

    def aspetta_che_finisca(self, secondi: float = ATTESA_DOPO_FERMA) -> bool:
        if self.riflesso is not None:
            scadenza = time.monotonic() + secondi
            while self.sta_lavorando and time.monotonic() < scadenza:
                time.sleep(0.05)
            return not self.sta_lavorando
        filo = self._filo
        if filo is None:
            return True
        filo.join(timeout=secondi)
        return not filo.is_alive()

    def aspetta_del_tutto(self, secondi: float) -> bool:
        filo = self._filo
        if filo is not None:
            filo.join(timeout=secondi)
        return filo is None or not filo.is_alive()

    def come_va(self) -> dict:
        return {
            "cosa": self.cosa,
            "righe": list(self.righe),
            "sta_lavorando": self.sta_lavorando,
            "finito": self.finito and not self.sta_lavorando,
            "guasto": self.guasto,
            "dettaglio": self.dettaglio,
            **self._numeri(),
        }


FERMO = {"cosa": "", "righe": [], "sta_lavorando": False, "finito": False,
         "guasto": "", "dettaglio": ""}
