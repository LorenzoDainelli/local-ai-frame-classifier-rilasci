from __future__ import annotations

import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from types import SimpleNamespace

PEZZO = 1024 * 1024
TENTATIVI = 5
ATTESA = 5.0
SCADENZA = 60


class RispostaRifiutata(Exception):

    def __init__(self, codice: int, indirizzo: str):
        super().__init__(f"HTTP {codice} per {indirizzo}")
        self.response = SimpleNamespace(status_code=codice)


def indirizzo(repo: str, nome: str, revisione: str | None, tipo: str = "model") -> str:
    casa = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    davanti = "datasets/" if tipo == "dataset" else ""
    return (f"{casa}/{davanti}{repo}/resolve/"
            f"{urllib.parse.quote(revisione or 'main', safe='')}/"
            f"{urllib.parse.quote(nome)}")


def via_i_resti(cartella: Path) -> None:
    resti = cartella / ".cache" / "huggingface" / "download"
    if not resti.is_dir():
        return
    for resto in resti.rglob("*.incomplete"):
        try:
            resto.unlink(missing_ok=True)
        except OSError:
            continue


def parte_di(arrivo: Path) -> Path:
    return arrivo.with_name(arrivo.name + ".parte")


def prendi(repo: str, nome: str, revisione: str | None, cartella: Path,
           chiave: str | None, tipo: str = "model", apri=None,
           aspetta=time.sleep) -> Path:
    arrivo = Path(cartella) / nome
    if arrivo.is_file():
        return arrivo
    arrivo.parent.mkdir(parents=True, exist_ok=True)
    via_i_resti(Path(cartella))
    dove = indirizzo(repo, nome, revisione, tipo)
    apertura = apri if apri is not None else urllib.request.urlopen
    ultimo: Exception | None = None
    for giro in range(TENTATIVI):
        if giro:
            aspetta(ATTESA * giro)
        try:
            if _un_giro(dove, parte_di(arrivo), chiave, apertura):
                os.replace(parte_di(arrivo), arrivo)
                return arrivo
        except RispostaRifiutata:
            raise
        except (OSError, urllib.error.URLError) as errore:
            ultimo = errore
    raise ultimo or OSError(f"Scaricamento non finito: {dove}")


def _un_giro(dove: str, parte: Path, chiave: str | None, apertura) -> bool:
    fatti = parte.stat().st_size if parte.is_file() else 0
    richiesta = urllib.request.Request(dove, headers={"User-Agent": "Local-AI-Frame-Classifier"})
    if chiave:
        richiesta.add_unredirected_header("Authorization", f"Bearer {chiave}")
    if fatti:
        richiesta.add_header("Range", f"bytes={fatti}-")
    try:
        risposta = apertura(richiesta, timeout=SCADENZA)
    except urllib.error.HTTPError as errore:
        if errore.code == 416 and fatti:
            parte.unlink(missing_ok=True)
            return False
        if errore.code in (401, 403, 404):
            raise RispostaRifiutata(errore.code, dove) from None
        raise
    with risposta:
        stato = getattr(risposta, "status", None) or risposta.getcode()
        if fatti and stato != 206:
            fatti = 0
        resto = risposta.headers.get("Content-Length")
        atteso = fatti + int(resto) if resto and resto.isdigit() else None
        with open(parte, "ab" if fatti else "wb") as fuori:
            while True:
                pezzo = risposta.read(PEZZO)
                if not pezzo:
                    break
                fuori.write(pezzo)
                fatti += len(pezzo)
    if atteso is not None and fatti != atteso:
        raise OSError(f"Arrivati {fatti} byte su {atteso}: riprendo.")
    return True
