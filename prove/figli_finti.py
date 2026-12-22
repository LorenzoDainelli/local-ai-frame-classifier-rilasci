from __future__ import annotations

import os
import sys
import time
from pathlib import Path

SCELTI = {"foto": "finto", "video": "finto", "volti": None}
_miglioratore = None


def ferma() -> None:
    if _miglioratore is not None:
        _miglioratore.ferma()


def migliora(archivio):
    return _parti(archivio, None)


def _parti(archivio, lancia):
    from officina.miglioria import lavoro

    global _miglioratore
    _miglioratore = lavoro.Miglioratore(archivio, lancia=lancia, motori_scelti=SCELTI)
    _miglioratore.parti()
    return _miglioratore.lavoro


def migliora_con_calma(archivio, segnale: str):
    from officina.miglioria import lavoro

    segni = Path(segnale)

    def lancia(da_fare, al_passo, ricorda):
        (segni / "dentro").write_text("si", encoding="utf-8")
        aspetta(segni / "via")
        assert Path(da_fare["originale"]).read_bytes()
        return lavoro.lancia_la_stanza(da_fare, al_passo, ricorda)

    return _parti(archivio, lancia)


def migliora_senza_fine(archivio, segnale: str):
    from officina.miglioria import lavoro

    def lancia(da_fare, al_passo, ricorda):
        return lavoro.lancia_la_stanza({**da_fare, "segnale": segnale}, al_passo, ricorda,
                                       "prove.stanza_ferma")

    return _parti(archivio, lancia)


def conta_nella_fila(archivio) -> None:
    from officina.archivio import accesso
    from officina.web.strade import comune, intelligenza

    sotto = intelligenza.sotto_lavoro_ia("volti")

    def fai() -> None:
        accesso.aperto().salva_stato("di_la", 7)
        with archivio.lettura() as connessione:
            quanti = connessione.execute("SELECT count(*) FROM scatti").fetchone()[0]
        sotto.numeri = {"fatti": quanti, "totale": quanti}
        sotto.di(f"pid {os.getpid()}")

    comune.fila_ia["adesso"] = "volti"
    sotto.parti(fai, "volti")
    sotto.aspetta_che_finisca(60)
    comune.fila_ia["adesso"] = ""


def aspetta(file: Path, entro: float = 90.0) -> None:
    scadenza = time.monotonic() + entro
    while not file.exists():
        if time.monotonic() > scadenza:
            raise AssertionError(f"non arriva {file.name}")
        time.sleep(0.05)


def programma() -> None:
    from officina.archivio import accesso
    from officina.web import in_disparte
    from officina.web.lavori import Lavoro

    segnale = sys.argv[1]
    archivio = accesso.apri("finto", password=sys.stdin.readline().strip())
    lavoro = Lavoro("finto")
    in_disparte.lancia(lavoro, "miglioramento", archivio.dove.nome,
                       "prove.figli_finti:migliora_senza_fine", (segnale,))
    aspetta(Path(segnale) / "nipote")
    figlio = in_disparte._processi["miglioramento"]["processo"]
    (Path(segnale) / "figlio").write_text(str(figlio.pid), encoding="utf-8")
    lavoro.aspetta_che_finisca(120)


if __name__ == "__main__":
    programma()
