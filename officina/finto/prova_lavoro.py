from __future__ import annotations

import contextlib
import json
import math
import os
import shutil
import sys
import threading
import time
from pathlib import Path

from officina import registro
from officina.errori import ErroreOfficina
from officina.finto import prova_autori, prova_librerie, prova_scarico, pubblici

FASI = (("scarico", "Scarico le foto e i video", 0.45),
        ("converto", "Li trasformo in scatti da iPhone", 0.38),
        ("importo", "Li importo nell'archivio", 0.12),
        ("risultati", "Scrivo persone, oggetti ed etichette", 0.05))
SPAZIO_PER_BYTE = 3.0
MARGINE = 2_000_000_000
NON_CI_STA = ("Per l'archivio di prova servono circa {serve} liberi, e su questo disco ce ne "
              "sono {liberi}. Libera un po' di spazio e riprova.")
GUASTO = ("La preparazione si è fermata per un errore. Quello che è già fatto resta: premi di "
          "nuovo e riprendo da qui. I dettagli sono nel registro.")


def a_parole(byte: float) -> str:
    if byte >= 1e9:
        return f"{byte / 1e9:.1f}".replace(".", ",") + " GB"
    return f"{math.ceil(byte / 1e6)} MB"


def campione(elenco: dict, foto: int, video: int) -> dict:
    scelti = sorted(elenco["video"], key=lambda v: v["byte"])[:video]
    url = {v["url"] for v in scelti}
    passo = max(1, len(elenco["foto"]) // max(1, foto))
    prese = {f["id"] for f in elenco["foto"][::passo][:foto]}
    for gruppo in ("doppioni", "rotti"):
        prese.update(voce["id"] for voce in elenco[gruppo][:2])
    return {**elenco, "foto": [f for f in elenco["foto"] if f["id"] in prese],
            "video": scelti, "live": [v for v in elenco["live"] if v["video"] in url],
            **{gruppo: [v for v in elenco[gruppo] if v["id"] in prese]
               for gruppo in ("doppioni", "rotti")}}


class Preparazione:

    def __init__(self, prova: Path, archivio, elenco: dict | None = None,
                 rete=contextlib.nullcontext, scarico=prova_scarico.Scarico):
        self.prova = Path(prova)
        self._archivio = archivio
        self.elenco = pubblici.leggi() if elenco is None else elenco
        prova_librerie.metti_nel_percorso(self.prova)
        lettore = None if prova_librerie.c_e() else prova_librerie.voce()
        self.voci = [*([lettore] if lettore else []), *prova_scarico.tutte(self.elenco)]
        self.scaricati = self.prova / "scaricati"
        self.scatti = self.prova / "scatti"
        self._rete = rete
        self._scarico = scarico
        self._basta = threading.Event()
        self._salta = threading.Event()
        self._filo: threading.Thread | None = None
        self._lucchetto = threading.Lock()
        self.errore = ""
        self.avviso = ""
        self.fase = ""
        self.persi: list[str] = list(self._letto().get("persi") or ())
        self._percento = 0.0
        self._scaricati_adesso = 0
        self._pronto = self._letto().get("pronto") is True
        if self._pronto:
            self._percento = 100.0

    @property
    def _foglio(self) -> Path:
        return self.prova / "preparazione.json"

    def _letto(self) -> dict:
        try:
            dentro = json.loads(self._foglio.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return dentro if isinstance(dentro, dict) else {}

    def _segna(self, **campi) -> None:
        nuovo = self._foglio.with_name("preparazione.json.parte")
        nuovo.write_text(json.dumps({**self._letto(), **campi}), encoding="utf-8")
        nuovo.replace(self._foglio)

    @property
    def pronto(self) -> bool:
        return self._pronto

    @property
    def da_finire(self) -> bool:
        return self._pronto and (bool(self.persi) or self._letto().get("completo") is False)

    @property
    def in_corso(self) -> bool:
        return self._filo is not None and self._filo.is_alive()

    def peso(self) -> dict:
        totale = sum(v.byte for v in self.voci)
        resta = self._scarico(self.scaricati, self.voci, self._basta).resta()
        gia = _peso_di(self.prova)
        serve = max(0.0, totale * SPAZIO_PER_BYTE - gia) + MARGINE
        return {"totale": totale, "resta": resta, "serve": serve,
                "liberi": shutil.disk_usage(self.prova).free}

    def carta(self) -> dict:
        peso = self.peso()
        return {**self.stato(), "foto": len(self.elenco["foto"]),
                "lettore": self.voci[0].byte > 0 and self.voci[0].titolo == "PyAV",
                "video": len(self.elenco["video"]), "live": len(self.elenco["live"]),
                "da_scaricare": a_parole(peso["resta"]), "tutto": a_parole(peso["totale"]),
                "cominciato": peso["resta"] < peso["totale"],
                "finito_lo_scarico": peso["resta"] == 0,
                "spazio": a_parole(peso["serve"]), "liberi": a_parole(peso["liberi"]),
                "ci_sta": peso["liberi"] >= peso["serve"], "dove": str(self.prova)}

    def stato(self) -> dict:
        return {"pronto": self._pronto, "in_corso": self.in_corso,
                "percento": min(100, int(self._percento)), "fase": self.fase,
                "avviso": self.avviso, "errore": self.errore,
                "scaricati": a_parole(self._scaricati_adesso) if self._scaricati_adesso else "",
                "persi": len(self.persi), "da_finire": self.da_finire, "si_ferma": self._basta.is_set() and self.in_corso}

    def parti(self) -> None:
        with self._lucchetto:
            if self.in_corso or (self._pronto and not self.da_finire):
                return
            peso = self.peso()
            if peso["liberi"] < peso["serve"]:
                raise ErroreOfficina(NON_CI_STA.format(
                    serve=a_parole(peso["serve"]), liberi=a_parole(peso["liberi"])),
                    codice="prova_spazio")
            self._basta.clear()
            self._salta.clear()
            self.errore = self.avviso = ""
            self._percento = 0.0
            if self._pronto:
                self._segna(importato=False, risultati=False, completo=False)
            elif self.persi and not self._letto().get("risultati"):
                self._segna(importato=False)
            self._filo = threading.Thread(target=self._dentro, name="prova-prepara", daemon=True)
            self._filo.start()

    def salta(self) -> None:
        self._salta.set()

    def ferma(self, aspetta: float = 0.0) -> None:
        self._basta.set()
        filo = self._filo
        if filo is not None and aspetta:
            filo.join(aspetta)

    def _dentro(self) -> None:
        try:
            self.esegui()
        except prova_scarico.Fermato:
            registro.evento("prova.fermata", fase=self.fase)
        except ErroreOfficina as errore:
            self.errore = errore.messaggio
            registro.avviso("prova.preparazione_no", motivo=errore.codice)
        finally:
            self.avviso = ""
            guasto = sys.exception()
            if guasto is not None:
                self.errore = GUASTO
                registro.errore("prova.preparazione_rotta", **registro.dove_si_e_rotto(guasto))

    def _avanti(self, quale: int, parte: float) -> None:
        prima = sum(peso for _, _, peso in FASI[:quale])
        self._percento = max(self._percento,
                             min(99.0, 100 * (prima + FASI[quale][2] * min(1.0, parte))))

    def _comincia(self, quale: int) -> None:
        if self._basta.is_set():
            raise prova_scarico.Fermato()
        self.fase = FASI[quale][1]
        self._avanti(quale, 0.0)

    def esegui(self) -> dict:
        tempi = {}
        prova_autori.scrivi(self.prova, self.elenco)
        for quale, (nome, _, _) in enumerate(FASI):
            self._comincia(quale)
            principio = time.monotonic()
            getattr(self, f"_fase_{nome}")(quale)
            tempi[nome] = round(time.monotonic() - principio, 1)
            registro.evento("prova.fase", secondi=tempi[nome], quale=quale)
        self._segna(pronto=True, completo=True, tempi=tempi, persi=self.persi)
        self._percento = 100.0
        self._pronto = True
        self.fase = "Pronto"
        return tempi

    def _di(self, testo: str) -> None:
        self.avviso = testo

    def _scarico_passo(self, quale: int, totale: int, fatti: int) -> None:
        self._scaricati_adesso = fatti
        self._avanti(quale, fatti / max(1, totale))

    def _fase_scarico(self, quale: int) -> None:
        totale = sum(v.byte for v in self.voci)
        lavoro = self._scarico(self.scaricati, self.voci, self._basta,
                               al_passo=lambda fatti: self._scarico_passo(quale, totale, fatti),
                               di=self._di, rete=self._rete, salta=self._salta)
        self.persi = lavoro.tutto()
        self._segna(persi=self.persi)

    def _fase_converto(self, quale: int) -> None:
        prova_librerie.prepara(self.prova, self.scaricati)
        from officina.finto import prova_scatti

        self.pezzi = prova_scatti.piano(self.elenco)
        self.scatti.mkdir(parents=True, exist_ok=True)
        prova_scatti.butta_i_pezzi_a_meta(self.scatti)
        prova_scatti.scrivi_il_foglio(self.pezzi, self.prova / "scatti.json")
        lavoro = prova_scatti.Conversione(self.scaricati, self.scatti, self.pezzi, self._basta,
                                          al_passo=lambda parte: self._avanti(quale, parte))
        mancanti = lavoro.tutto()
        prova_scatti.foto_da_aggiungere(self.prova / "da-aggiungere")
        registro.evento("prova.convertiti", quanti=len(self.pezzi), mancanti=len(mancanti))

    def _fase_importo(self, quale: int) -> None:
        from officina.importazione.motore import Motore

        if self._letto().get("importato"):
            return
        motore = Motore(self._archivio)
        ultima = motore.aggancia_ultima()
        if self._pronto or ultima is None or not motore.rimetti_in_corso(ultima):
            motore.prepara([self.scatti])

        def al_passo(avanzamento) -> None:
            if self._basta.is_set():
                motore.ferma()
            self._avanti(quale, avanzamento.percentuale / 100)

        motore.esegui(al_passo=al_passo)
        if self._basta.is_set():
            raise prova_scarico.Fermato()
        self._segna(importato=True)

    def _fase_risultati(self, quale: int) -> None:
        from officina.doppioni import decisioni
        from officina.doppioni import motore as doppioni
        from officina.finto import prova_risultati

        if not self._letto().get("risultati"):
            prova_risultati.Risultati(
                self._archivio, self.elenco, self.pezzi, self.scatti, solo_i_nuovi=self._pronto,
                al_passo=lambda parte: self._avanti(quale, 0.9 * parte)).tutto()
            self._segna(risultati=True)
        doppioni.Passata(self._archivio).esegui()
        decisioni.conta_e_scrivi(self._archivio)


def _peso_di(cartella: Path) -> int:
    quanto = 0
    for sopra, _, file in os.walk(cartella):
        for nome in file:
            with contextlib.suppress(OSError):
                quanto += os.lstat(os.path.join(sopra, nome)).st_size
    return quanto
