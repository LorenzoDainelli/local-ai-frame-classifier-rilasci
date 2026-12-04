from __future__ import annotations

import re

OMESSO = "<omesso>"
QUANTI_PASSI = 80
_PAROLA = re.compile(r"^[A-Za-z0-9_+\-]{1,60}$")
_VERSIONE = re.compile(r"^[0-9][0-9A-Za-z.+\-]{0,30}$")
_SCHEDA = re.compile(r"^[A-Za-z0-9 ._\-()]{1,60}$")
_PEZZO = r"[A-Za-z0-9_<>]{1,61}"
_PASSO = re.compile(rf"^(Guasto|Causato da): {_PEZZO}$"
                    rf"|^  (\(libreria\) )?{_PEZZO} · {_PEZZO} · riga \d{{1,7}}$")
_ORA = re.compile(r"^\d{2}/\d{2} \d{2}:\d{2}$")


def parola(valore) -> str:
    if isinstance(valore, bool):
        return "sì" if valore else "no"
    if isinstance(valore, int):
        return str(valore)
    if isinstance(valore, float):
        return f"{valore:g}"
    if valore is None:
        return "-"
    if isinstance(valore, str) and _PAROLA.match(valore):
        return valore
    return OMESSO


def versione(valore) -> str:
    return valore if isinstance(valore, str) and _VERSIONE.match(valore) else OMESSO


def scheda(valore) -> str:
    if isinstance(valore, str) and _SCHEDA.match(valore):
        return valore
    return "-" if valore is None else OMESSO


def ora(valore) -> str:
    return valore if isinstance(valore, str) and _ORA.match(valore) else OMESSO


def passi(testo, rientro: str = "") -> list[str]:
    if not isinstance(testo, str):
        return []
    righe = testo.splitlines()
    tenute = [rientro + (riga if _PASSO.match(riga) else OMESSO)
              for riga in righe[:QUANTI_PASSI]]
    if len(righe) > QUANTI_PASSI:
        tenute.append(f"{rientro}… altre {len(righe) - QUANTI_PASSI} righe")
    return tenute


def numeri(dati) -> str:
    if not isinstance(dati, dict):
        return OMESSO
    return " · ".join(f"{parola(chiave)} {parola(valore)}" for chiave, valore in dati.items()
                      if isinstance(valore, (int, float)) and not isinstance(valore, bool))


def misura(coppia) -> str:
    if (isinstance(coppia, (list, tuple)) and len(coppia) == 2
            and all(isinstance(n, int) and not isinstance(n, bool) for n in coppia)):
        return f"{coppia[0]}×{coppia[1]}"
    return "-"


def voce(dati: dict) -> list[str]:
    if not isinstance(dati, dict):
        return [f"  {OMESSO}"]
    campi = [f"{parola(chiave)} {parola(valore)}" for chiave, valore in dati.items()
             if chiave not in ("ora", "cosa", "passi")]
    testa = " · ".join([ora(dati.get("ora")), parola(dati.get("cosa")), *campi])
    return [f"  {testa}", *passi(dati.get("passi"), "    ")]


__all__ = ["OMESSO", "misura", "numeri", "ora", "parola", "passi", "scheda", "versione", "voce"]
