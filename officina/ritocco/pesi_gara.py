from __future__ import annotations

import functools
import json
import os
import shutil
import threading
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Self

from officina import registro
from officina.descrittori.scaricamento import (
    ScaricamentoFallito,
    Sorvegliante,
    _dettaglio_tecnico,
)
from officina.miglioria import da_hf, scaricamento
from officina.ritocco.pellicola import Fermato

COSA = "modelli_togli"
CARTELLA = "togli"
IN_ARRIVO = "_in_arrivo"
ELENCO = Path(__file__).with_name("pesi_gara.json")
MARGINE = 2 * 10 ** 9
ATTESA_RETE = 10.0


@functools.lru_cache(maxsize=1)
def elenco() -> dict:
    return json.loads(ELENCO.read_text(encoding="utf-8"))


def file_di(modello: str) -> list[tuple[str, str]]:
    return [(repo, nome) for repo, nome in elenco()["modelli"][modello]["file"]]


def tutti_i_file() -> list[tuple[str, str]]:
    return list(dict.fromkeys(voce for modello in elenco()["modelli"] for voce in file_di(modello)))


def _impronta_e_byte(repo: str, nome: str) -> tuple[str, int]:
    impronta, byte = elenco()["file"][repo][nome]
    return impronta, byte


def dove(cartella_modelli: Path, repo: str) -> Path:
    return Path(cartella_modelli) / CARTELLA / repo.replace("/", "--")


def _in_arrivo(cartella_modelli: Path, repo: str) -> Path:
    return Path(cartella_modelli) / CARTELLA / IN_ARRIVO / repo.replace("/", "--")


def _c_e(cartella_modelli: Path, repo: str, nome: str) -> bool:
    try:
        return ((dove(cartella_modelli, repo) / nome).stat().st_size
                == _impronta_e_byte(repo, nome)[1])
    except OSError:
        return False


def e_in_casa(cartella_modelli: Path, modello: str) -> bool:
    return all(_c_e(cartella_modelli, *voce) for voce in file_di(modello))


def _mancano(cartella_modelli: Path) -> list[tuple[str, str]]:
    return [voce for voce in tutti_i_file() if not _c_e(cartella_modelli, *voce)]


def _gia_arrivati(cartella_modelli: Path, repo: str, nome: str) -> int:
    intero = _in_arrivo(cartella_modelli, repo) / nome
    for posto in (intero, da_hf.parte_di(intero)):
        try:
            return min(posto.stat().st_size, _impronta_e_byte(repo, nome)[1])
        except OSError:
            continue
    return 0


def byte_in_tutto() -> int:
    return sum(_impronta_e_byte(*voce)[1] for voce in tutti_i_file())


def byte_che_mancano(cartella_modelli: Path) -> int:
    return sum(_impronta_e_byte(*voce)[1] - _gia_arrivati(cartella_modelli, *voce)
               for voce in _mancano(cartella_modelli))


def byte_liberi(cartella_modelli: Path) -> int | None:
    posto = Path(cartella_modelli)
    while not posto.exists() and posto.parent != posto:
        posto = posto.parent
    try:
        return shutil.disk_usage(posto).free
    except OSError:
        return None


def _controlla_lo_spazio(cartella_modelli: Path) -> None:
    liberi = byte_liberi(cartella_modelli)
    serve = byte_che_mancano(cartella_modelli) + MARGINE
    if liberi is not None and liberi < serve:
        raise ScaricamentoFallito(
            f"Sul disco dei modelli servono circa {serve / 1e9:.0f} GB liberi e ce ne sono "
            f"{liberi / 1e9:.0f}. Libera spazio e riprova.")


class _Lettura:

    def __init__(self, risposta, fermati: threading.Event):
        self._risposta = risposta
        self._fermati = fermati

    def __enter__(self) -> Self:
        self._risposta.__enter__()
        return self

    def __exit__(self, *guasto) -> bool | None:
        return self._risposta.__exit__(*guasto)

    def __getattr__(self, nome: str):
        return getattr(self._risposta, nome)

    def read(self, quanti: int) -> bytes:
        if self._fermati.is_set():
            raise Fermato()
        return self._risposta.read(quanti)


def _porta(cartella_modelli: Path, repo: str, nome: str, di: Callable[[str], None],
           chiave: str | None, fermati: threading.Event, apri, c_e_rete) -> None:
    voluta, byte = _impronta_e_byte(repo, nome)
    arrivo = _in_arrivo(cartella_modelli, repo)

    def apri_fermabile(richiesta, timeout):
        if fermati.is_set():
            raise Fermato()
        return _Lettura(apri(richiesta, timeout=timeout), fermati)

    def aspetta(secondi: float) -> None:
        if fermati.wait(secondi):
            raise Fermato()

    while True:
        prima = _gia_arrivati(cartella_modelli, repo, nome)
        di(f"scarico «{nome}»")
        try:
            preso = da_hf.prendi(repo, nome, elenco()["revisioni"][repo], arrivo, chiave,
                                 apri=apri_fermabile, aspetta=aspetta)
            break
        except da_hf.RispostaRifiutata as errore:
            raise ScaricamentoFallito(
                f"Hugging Face non mi dà «{nome}». Riprova più tardi.\n"
                + _dettaglio_tecnico(errore, chiave)) from errore
        except OSError as errore:
            if not c_e_rete():
                di("La rete se n'è andata: aspetto che torni, poi riprendo da dove ero.")
                while not c_e_rete():
                    aspetta(ATTESA_RETE)
            elif _gia_arrivati(cartella_modelli, repo, nome) <= prima:
                raise ScaricamentoFallito(
                    f"Non sono riuscito a scaricare «{nome}». Quello che è arrivato resta: "
                    "riprova più tardi.\n" + _dettaglio_tecnico(errore, chiave)) from errore
    di(f"controllo «{nome}»")
    if preso.stat().st_size != byte or scaricamento.impronta(preso) != voluta:
        preso.unlink(missing_ok=True)
        raise ScaricamentoFallito(
            f"«{nome}» scaricato non è identico a quello previsto: per sicurezza non lo uso. "
            "Riprova più tardi.")
    posto = dove(cartella_modelli, repo) / nome
    posto.parent.mkdir(parents=True, exist_ok=True)
    os.replace(preso, posto)


def scarica(cartella_modelli: Path, di: Callable[[str], None] = lambda _testo: None,
            a_che_punto: Callable[[int, int], None] = lambda _fatti, _attesi: None,
            chiave: str | None = None, fermati: threading.Event | None = None,
            apri=None, c_e_rete: Callable[[], bool] | None = None) -> None:
    from officina.modelli_in_casa import c_e_la_rete

    fermati = fermati or threading.Event()
    apri = apri or urllib.request.urlopen
    c_e_rete = c_e_rete or c_e_la_rete
    radice = Path(cartella_modelli) / CARTELLA
    _controlla_lo_spazio(cartella_modelli)
    radice.mkdir(parents=True, exist_ok=True)
    with Sorvegliante(radice, byte_in_tutto(), a_che_punto):
        for repo, nome in _mancano(cartella_modelli):
            if fermati.is_set():
                raise Fermato()
            _porta(cartella_modelli, repo, nome, di, chiave, fermati, apri, c_e_rete)
    registro.evento("ritocco.modelli_togli_scaricati")


class Scaricatore:

    def __init__(self, cartella_modelli: Path, scarica: Callable[..., None] = scarica):
        from officina.web.lavori import Lavoro

        self.cartella = Path(cartella_modelli)
        self.lavoro = Lavoro(COSA, avvisa=True)
        self._scarica = scarica
        self._fermati = threading.Event()

    def parti(self) -> bool:
        if self.lavoro.sta_lavorando:
            return False
        self._fermati.clear()
        return self.lavoro.parti(self._gira, nome=COSA)

    def ferma(self, aspetta: float = 0.0) -> None:
        self._fermati.set()
        if aspetta:
            self.lavoro.aspetta_che_finisca(aspetta)

    def _gira(self) -> None:
        from officina.programma import segreti

        self.lavoro.fasi(scarico=1)
        self.lavoro.fase("scarico")
        try:
            self._scarica(self.cartella, di=self.lavoro.di, a_che_punto=self.lavoro.a_che_punto,
                          chiave=segreti.chiave_hf(), fermati=self._fermati)
            self.lavoro.di("I modelli sono in casa.")
        except Fermato:
            self.lavoro.di("Fermato: riprende da qui.")

    def come_va(self) -> dict:
        stato = self.lavoro.come_va()
        stato.pop("dettaglio", None)
        mancano = byte_che_mancano(self.cartella)
        stato.update(byte_mancano=mancano, byte_totali=byte_in_tutto(),
                     byte_liberi=byte_liberi(self.cartella),
                     in_casa=not _mancano(self.cartella),
                     modelli=[{"titolo": voce["titolo"], "in_casa": e_in_casa(self.cartella, chi)}
                              for chi, voce in elenco()["modelli"].items()])
        return stato
