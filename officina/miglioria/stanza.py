from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

from officina.sicuro import figli


def _canale():
    uscita = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return uscita


def entrata_tutta_mia():
    propria = os.dup(0)
    nulla = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nulla, 0)
    os.close(nulla)
    if os.name == "nt":
        import ctypes
        import msvcrt

        ctypes.windll.kernel32.SetStdHandle(ctypes.c_uint32(0xFFFFFFF6),
                                            ctypes.c_void_p(msvcrt.get_osfhandle(0)))
    sys.stdin = os.fdopen(0, "r", encoding="utf-8", closefd=False)
    return os.fdopen(propria, "r", encoding="utf-8")


def lontano(manda, entrata=None):
    from officina.sicuro import sportello, tubo

    filo = tubo.DaVerso(sys.stdin if entrata is None else entrata, manda)
    return sportello.DaLontano(filo, filo, filo)


def trova(da_lontano, cercata: dict, intero: bool):
    from officina.errori import ErroreOfficina
    from officina.sicuro import dall_archivio

    ricerca = da_lontano.cerca(cercata["impronta"], cercata["dimensione"],
                               cercata["percorsi"], nome=cercata["nome"], intero=intero)
    trovata = ricerca.trovata
    if trovata is None:
        if ricerca.perche in (dall_archivio.CHIUSO, dall_archivio.SI_APRE):
            raise dall_archivio.da_rifare(dall_archivio.CHIUSO_ADESSO)
        raise ErroreOfficina("Nell'Archivio sicuro non trovo l'originale.",
                             codice="originale_assente")
    if trovata.diversa or trovata.blake2b != cercata["impronta"]:
        raise ErroreOfficina(
            "Nell'Archivio sicuro c'è una versione diversa dell'originale.",
            codice=dall_archivio.DIVERSA)
    return trovata


def _dall_archivio(lavoro: dict, manda, entrata=None) -> dict:
    cercata = lavoro.get("dall_archivio")
    if not cercata:
        return lavoro
    trovata = trova(lontano(manda, entrata), cercata, lavoro["genere"] == "immagine")
    return dict(lavoro, originale=trovata)


def main() -> int:
    figli.nella_stanza()
    manda = manda_su(_canale())
    entrata = entrata_tutta_mia()

    try:
        lavoro = json.loads(entrata.readline() or "{}")
    except ValueError:
        manda({"guasto": "lavoro_illeggibile"})
        return 2
    return un_lavoro(lavoro, manda, entrata)


def manda_su(canale):
    serratura = threading.Lock()

    def manda(messaggio: dict) -> None:
        riga = json.dumps(messaggio) + "\n"
        with serratura:
            canale.write(riga)
            canale.flush()
    return manda


def un_lavoro(lavoro: dict, manda, entrata) -> int:
    manda({"dentro": {"fase": "comincio"}})
    for percorso in lavoro.get("percorsi", []):
        if Path(percorso).is_dir() and percorso not in sys.path:
            sys.path.append(percorso)

    from officina.miglioria import rete

    rete.chiudi()

    from officina.descrittori import torcia
    from officina.errori import ErroreOfficina
    from officina.miglioria import catena
    from officina.sicuro.dall_archivio import attento

    freno = torcia.Freno(int(lavoro.get("intensita", 100)))

    def al_passo(fatti: int, totale: int) -> None:
        manda({"fatti": int(fatti), "totale": int(totale or 0)})

    manda({"dentro": {"fase": "librerie_pronte"}})
    try:
        if lavoro.get("dall_archivio"):
            manda({"dentro": {"fase": "dall_archivio"}})
        lavoro = _dall_archivio(lavoro, manda, entrata)
        with attento(lavoro.get("originale")):
            esito = catena.esegui(lavoro, al_passo, freno, manda)
    except ErroreOfficina as errore:
        messaggio = {"guasto": errore.codice}
        from officina.miglioria.seedvr2_blocchi import RamPoca

        if isinstance(errore, RamPoca):
            messaggio.update(errore.dati())
        if getattr(errore, "senza_nomi", False):
            messaggio["spiegazione"] = str(errore)
        manda(messaggio)
        return 1
    except MemoryError:
        manda({"guasto": "memoria_finita"})
        return 1
    except Exception as errore:
        codice = "rotto"
        if torcia.memoria_finita(errore):
            codice = ("memoria_finita" if "can't allocate memory" in str(errore).lower()
                      else "memoria_scheda_finita")
        from officina import registro

        dove = registro.dove_si_e_rotto(errore)
        manda({**{chiave: str(valore) for chiave, valore in dove.items()},
               "tipo": str(dove.get("guasto", "")), "guasto": codice})
        return 1
    manda({"fatto": esito})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
