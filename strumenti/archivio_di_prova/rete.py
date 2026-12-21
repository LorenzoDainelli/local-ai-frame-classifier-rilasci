from __future__ import annotations

import time
import urllib.error
import urllib.request
from pathlib import Path

AGENTE = "OfficinaArchivioDiProva/1.0"


def scarica(url: str, destinazione: Path, tentativi: int = 5) -> int:
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    ultimo: Exception | None = None
    for giro in range(tentativi):
        try:
            richiesta = urllib.request.Request(url, headers={"User-Agent": AGENTE})
            with urllib.request.urlopen(richiesta, timeout=60) as risposta:
                dati = risposta.read()
            parziale = destinazione.with_suffix(destinazione.suffix + ".parte")
            parziale.write_bytes(dati)
            parziale.replace(destinazione)
            return len(dati)
        except urllib.error.HTTPError as errore:
            ultimo = errore
            if errore.code == 404:
                break
            time.sleep(2 ** giro)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as errore:
            ultimo = errore
            time.sleep(2 ** giro)
    raise RuntimeError(f"download fallito: {url}: {ultimo}")


def leggi_json(url: str, tentativi: int = 20) -> bytes:
    ultimo: Exception | None = None
    for giro in range(tentativi):
        try:
            richiesta = urllib.request.Request(url, headers={"User-Agent": AGENTE})
            with urllib.request.urlopen(richiesta, timeout=60) as risposta:
                return risposta.read()
        except urllib.error.HTTPError as errore:
            ultimo = errore
            attesa = min(20 * (giro + 1), 120) if errore.code == 429 else min(2 ** giro, 60)
            time.sleep(attesa)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as errore:
            ultimo = errore
            time.sleep(2 ** giro)
    raise RuntimeError(f"richiesta fallita: {url}: {ultimo}")
