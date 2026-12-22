from __future__ import annotations

import contextlib
import email.utils
import hashlib
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from officina import registro
from officina.errori import ErroreOfficina
from officina.finto import pubblici

AGENTE = "LocalAIFrameClassifier-OfficinaProva/1.0"
SITO_DELLE_FOTO = "open-images-dataset.s3.amazonaws.com"
SITO_DEI_VIDEO = "upload.wikimedia.org"
SITO_DELLE_LIBRERIE = "files.pythonhosted.org"
SITI = (SITO_DELLE_FOTO, SITO_DEI_VIDEO, SITO_DELLE_LIBRERIE)

PEZZO = 256 * 1024
TENTATIVI = 5
TEMPO_MUTO = 60.0
PAUSA = {SITO_DELLE_FOTO: 0.0, SITO_DELLE_LIBRERIE: 0.0, SITO_DEI_VIDEO: 1.5}
PRIMA_ATTESA = {SITO_DELLE_FOTO: 2.0, SITO_DEI_VIDEO: 15.0}
ATTESA_MASSIMA = 900.0
DA_RIPROVARE = frozenset({408, 425, 429, 500, 502, 503, 504})
GUASTI_DI_FILA = 3
CADUTE_DI_FILA = 4

SENZA_RETE = ("Non riesco a scaricare: internet non risponde. Quello che è arrivato resta, "
              "e quando premi di nuovo riprendo da qui.")
TROPPE = ("Wikimedia Commons chiede di andare più piano e per ora non dà altri video. Quello che è "
          "arrivato resta: riprova più tardi, oppure vai avanti senza i video che mancano.")
DISCO_PIENO = ("Il disco non ha più posto per l'archivio di prova. Libera un po' di spazio e "
               "riprova: riprendo da qui.")


class Fermato(Exception):
    pass


class Saltato(Exception):
    pass


class NonArrivato(Exception):
    pass


class SenzaRete(ErroreOfficina):
    codice = "prova_senza_rete"


@dataclass(frozen=True)
class Voce:
    nome: str
    url: str
    impronta: str
    come: str
    byte: int
    titolo: str

    @property
    def sito(self) -> str:
        return urlsplit(self.url).hostname or ""


def voci_foto(elenco: dict) -> list[Voce]:
    return [Voce(f"foto/{f['id']}.jpg", f["url"], f["sha256"], "sha256", f["byte"], f["titolo"])
            for f in elenco["foto"]]


def voci_video(elenco: dict) -> list[Voce]:
    return [Voce(f"video/{v['sha1']}.webm", v["url"], v["sha1"], "sha1", v["byte"],
                 v["titolo_file"]) for v in elenco["video"]]


def tutte(elenco: dict | None = None) -> list[Voce]:
    elenco = pubblici.leggi() if elenco is None else elenco
    return voci_foto(elenco) + voci_video(elenco)


def quanto_dice_di_aspettare(intestazioni) -> float | None:
    scritto = (intestazioni.get("Retry-After") or "").strip() if intestazioni else ""
    if not scritto:
        return None
    if scritto.isdecimal():
        return float(scritto)
    momento = email.utils.parsedate_tz(scritto)
    if momento is None:
        return None
    return max(0.0, email.utils.mktime_tz(momento) - time.time())


class Scarico:

    def __init__(self, cartella: Path, voci: list[Voce], basta: threading.Event,
                 al_passo=None, di=None, rete=contextlib.nullcontext, apri=None,
                 aspetta=None, salta: threading.Event | None = None):
        self.cartella = Path(cartella)
        self.voci = voci
        self.basta = basta
        self.salta = salta or threading.Event()
        self.al_passo = al_passo or (lambda _byte: None)
        self.di = di or (lambda _testo: None)
        self.rete = rete
        self.apri = apri or urllib.request.urlopen
        self.aspetta = aspetta or self._aspetta
        self.persi: list[str] = []
        self._fatti = 0
        self._ultima: dict[str, float] = {}

    def dove(self, voce: Voce) -> Path:
        return self.cartella / voce.nome

    def gia_arrivato(self, voce: Voce) -> bool:
        try:
            return self.dove(voce).stat().st_size == voce.byte
        except OSError:
            return False

    def resta(self) -> int:
        return sum(voce.byte for voce in self.voci if not self.gia_arrivato(voce))

    def tutto(self) -> list[str]:
        di_fila = 0
        for voce in self.voci:
            if self.basta.is_set():
                raise Fermato()
            if self.gia_arrivato(voce):
                self._avanti(voce.byte)
                continue
            try:
                if self.salta.is_set():
                    raise Saltato()
                self.uno(voce)
                di_fila = 0
            except Saltato:
                self.di("")
                self.persi.append(voce.nome)
                self._avanti(voce.byte)
            except NonArrivato:
                self.persi.append(voce.nome)
                di_fila += 1
                registro.avviso("prova.file_non_arrivato", di_fila=di_fila)
                if di_fila >= GUASTI_DI_FILA:
                    raise SenzaRete(SENZA_RETE) from None
        return self.persi

    def _avanti(self, byte: int) -> None:
        self._fatti += byte
        self.al_passo(self._fatti)

    def _aspetta(self, secondi: float) -> None:
        scade = time.monotonic() + secondi
        while (resta := scade - time.monotonic()) > 0:
            if self.basta.wait(min(resta, 0.5)):
                raise Fermato()
            if self.salta.is_set():
                raise Saltato()

    def _con_calma(self, sito: str) -> None:
        passato = time.monotonic() - self._ultima.get(sito, -1e9)
        manca = PAUSA.get(sito, 1.0) - passato
        if manca > 0:
            self.aspetta(manca)
        self._ultima[sito] = time.monotonic()

    def uno(self, voce: Voce) -> Path:
        if voce.sito not in SITI or not voce.url.startswith("https://"):
            raise ErroreOfficina("Questo indirizzo non è fra quelli dell'elenco approvato.")
        arrivo = self.dove(voce)
        parte = arrivo.with_name(arrivo.name + ".parte")
        arrivo.parent.mkdir(parents=True, exist_ok=True)
        prima = self._fatti
        attesa = PRIMA_ATTESA.get(voce.sito, 5.0)
        cadute = 0
        troppe = False
        for giro in range(TENTATIVI):
            self._con_calma(voce.sito)
            self._fatti = prima
            detto = None
            try:
                self._prendi(voce, parte, prima)
                if self._e_lui(voce, parte):
                    parte.replace(arrivo)
                    self._fatti = prima
                    self._avanti(voce.byte)
                    return arrivo
                parte.unlink(missing_ok=True)
                registro.avviso("prova.impronta_sbagliata", giro=giro)
                if giro >= 2:
                    break
            except urllib.error.HTTPError as errore:
                errore.close()
                registro.avviso("prova.risposta_no", numero=errore.code, giro=giro)
                if errore.code == 416:
                    parte.unlink(missing_ok=True)
                elif errore.code not in DA_RIPROVARE:
                    break
                detto = quanto_dice_di_aspettare(errore.headers)
                cadute = 0
                troppe = errore.code == 429
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as errore:
                if getattr(errore, "errno", None) == 28 or getattr(errore, "winerror", 0) == 112:
                    raise ErroreOfficina(DISCO_PIENO, codice="prova_disco_pieno") from errore
                registro.avviso("prova.rete_caduta", giro=giro, tipo=registro.tipo_di(errore))
                cadute += 1
                if cadute >= CADUTE_DI_FILA:
                    raise SenzaRete(SENZA_RETE) from errore
            if giro == TENTATIVI - 1:
                break
            quanto = min(max(attesa, detto or 0.0), ATTESA_MASSIMA)
            if quanto >= 5:
                self.di(f"Il sito chiede di andare più piano: riprendo da solo fra "
                        f"{a_parole(quanto)}.")
            self.aspetta(quanto)
            self.di("")
            attesa = min(attesa * 2, ATTESA_MASSIMA)
        self._fatti = prima
        self.al_passo(self._fatti)
        if troppe:
            raise SenzaRete(TROPPE, codice="prova_troppe_richieste")
        raise NonArrivato(voce.nome)

    def _prendi(self, voce: Voce, parte: Path, prima: int) -> None:
        gia = parte.stat().st_size if parte.exists() else 0
        if gia == voce.byte:
            return
        if gia > voce.byte:
            parte.unlink()
            gia = 0
        intestazioni = {"User-Agent": AGENTE}
        if gia:
            intestazioni["Range"] = f"bytes={gia}-"
        richiesta = urllib.request.Request(voce.url, headers=intestazioni)
        with self.rete(), self.apri(richiesta, timeout=TEMPO_MUTO) as risposta:
            riparte = gia and getattr(risposta, "status", 200) == 206
            if not riparte:
                gia = 0
            with open(parte, "ab" if riparte else "wb") as fuori:
                while pezzo := risposta.read(PEZZO):
                    if self.basta.is_set():
                        raise Fermato()
                    if self.salta.is_set():
                        raise Saltato()
                    fuori.write(pezzo)
                    gia += len(pezzo)
                    if gia > voce.byte:
                        return
                    self._fatti = prima + gia
                    self.al_passo(self._fatti)
        if gia < voce.byte:
            raise ConnectionError("il file si è interrotto a metà")

    def _e_lui(self, voce: Voce, parte: Path) -> bool:
        with open(parte, "rb") as file:
            return hashlib.file_digest(file, voce.come).hexdigest() == voce.impronta


def a_parole(secondi: float) -> str:
    if secondi < 90:
        return f"{max(1, round(secondi))} secondi"
    return f"{round(secondi / 60)} minuti"
