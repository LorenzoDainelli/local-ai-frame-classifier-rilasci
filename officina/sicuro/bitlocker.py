from __future__ import annotations

import ntpath
import re
import subprocess
import sys
import threading

from officina import registro

PROTETTO = "protetto"
SPENTO = "spento"
NON_SO = "non_so"

STATI = {1: PROTETTO, 3: PROTETTO, 6: PROTETTO, 2: SPENTO, 4: SPENTO, 8: SPENTO}
ATTESA = 20.0
SENZA_FINESTRA = 0x08000000
_DISCO = re.compile(r"^[A-Za-z]:$")

TITOLO = "Il disco non è cifrato"
AVVISO = (
    "Su questo disco la cifratura di Windows (BitLocker) è spenta. Il forziere "
    "protegge l'archivio quando è chiuso, ma i file che il programma toglie alla "
    "chiusura si possono ancora recuperare con programmi appositi. Per accenderla: "
    "Impostazioni di Windows, Privacy e sicurezza, Crittografia del dispositivo "
    "(o BitLocker).")

_saputi: dict[str, str] = {}
_lucchetto = threading.Lock()


def disco_di(percorso) -> str | None:
    disco = ntpath.splitdrive(str(percorso))[0]
    return disco.upper() if _DISCO.match(disco) else None


def da_numero(testo: str) -> str:
    try:
        return STATI.get(int(testo.strip()), NON_SO)
    except ValueError:
        return NON_SO


def _chiedi_a_windows(disco: str, esegui) -> str:
    comando = ("(New-Object -ComObject Shell.Application).NameSpace('" + disco + "\\')"
               ".Self.ExtendedProperty('System.Volume.BitLockerProtection')")
    try:
        risultato = esegui(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            comando], capture_output=True, text=True, timeout=ATTESA,
                           creationflags=SENZA_FINESTRA)
    except (OSError, subprocess.SubprocessError) as guasto:
        registro.evento("bitlocker.non_so", perche=registro.tipo_di(guasto))
        return NON_SO
    if risultato.returncode != 0:
        registro.evento("bitlocker.non_so", perche=registro.Parola("risposta"),
                        uscita=risultato.returncode)
        return NON_SO
    return da_numero(risultato.stdout or "")


def stato(percorso, *, sistema: str = sys.platform, esegui=subprocess.run) -> str:
    if sistema != "win32":
        registro.evento("bitlocker.non_so", perche=registro.Parola("non_windows"))
        return NON_SO
    disco = disco_di(percorso)
    if disco is None:
        registro.evento("bitlocker.non_so", perche=registro.Parola("disco_di_rete"))
        return NON_SO
    with _lucchetto:
        if disco in _saputi:
            return _saputi[disco]
    detto = _chiedi_a_windows(disco, esegui)
    with _lucchetto:
        _saputi[disco] = detto
    registro.evento("bitlocker.stato", stato=registro.Parola(detto))
    return detto


def gia_saputo(percorso) -> str:
    disco = disco_di(percorso)
    with _lucchetto:
        return _saputi.get(disco, NON_SO) if disco else NON_SO


def dimentica() -> None:
    with _lucchetto:
        _saputi.clear()
