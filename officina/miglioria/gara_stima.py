from __future__ import annotations

from dataclasses import dataclass
from statistics import fmean

from officina.miglioria import gara_motori_stanza as gs

LATO_DEL_GETTONE = 16
LARGHEZZA_DEL_FLUSSO = 3072
GETTONI_PARI = 6 * LARGHEZZA_DEL_FLUSSO
QUOTA_FIDATA = 0.1
VOLTI = tuple(f"volti_{volti}" for volti in gs.VOLTI)
NOMI = {gs.MEZZO_LUCIDFLUX: "LucidFlux", gs.SETTE: "SeedVR2 7B",
        gs.LUCIDFLUX: "SeedVR2 7B su LucidFlux", gs.TRE: "SeedVR2 3B",
        gs.KANDINSKY: "Kandinsky", "volti_niente": "Rifinitura dei volti",
        "volti_faceme": "FaceMe", "volti_codeformer": "CodeFormer"}


@dataclass(frozen=True)
class Pezzo:
    foto: int
    chiave: str
    quanto: int
    fatto: bool
    secondi: float | None = None


def costo(chiave: str, quanto: int) -> float:
    if chiave != gs.MEZZO_LUCIDFLUX:
        return float(quanto)
    gettoni = quanto / LATO_DEL_GETTONE ** 2
    return gettoni * (1 + gettoni / GETTONI_PARI)


def previsti(chiave: str, quanto: int, campioni: list[tuple[int, float]]) -> float | None:
    if not campioni:
        return None
    stessi = [secondi for misura, secondi in campioni if misura == quanto]
    if stessi:
        return fmean(stessi)
    pesi = sum(costo(chiave, misura) for misura, _ in campioni)
    if pesi <= 0:
        return None
    return sum(secondi for _, secondi in campioni) / pesi * costo(chiave, quanto)


def stima(pezzi: list[Pezzo], dentro: dict | None, adesso: float) -> dict | None:
    campioni: dict[str, list[tuple[int, float]]] = {}
    for pezzo in pezzi:
        if pezzo.fatto and pezzo.secondi and pezzo.quanto > 0:
            campioni.setdefault(pezzo.chiave, []).append((pezzo.quanto, pezzo.secondi))
    dentro = dentro or {}
    fatto, manca, ignoti = 0.0, 0.0, set()
    for pezzo in pezzi:
        if pezzo.quanto <= 0:
            continue
        attesi = previsti(pezzo.chiave, pezzo.quanto, campioni.get(pezzo.chiave, []))
        if pezzo.fatto:
            if pezzo.secondi:
                fatto += pezzo.secondi
            elif attesi is not None:
                fatto += attesi
            continue
        if (pezzo.foto, pezzo.chiave) == (dentro.get("foto_id"), dentro.get("chiave")):
            passati = max(0.0, adesso - float(dentro.get("da", adesso)))
            quota = float(dentro.get("quota") or 0)
            fatto += passati
            if quota >= QUOTA_FIDATA:
                manca += passati * (1 - quota) / quota
                continue
            if attesi is not None:
                manca += max(0.0, attesi - passati)
                continue
        if attesi is None:
            ignoti.add(pezzo.chiave)
            continue
        manca += attesi
    if not manca and not ignoti:
        return None
    esito = {"manca": round(manca), "ignoti": sorted(NOMI.get(c, c) for c in ignoti)}
    if not ignoti and fatto + manca > 0:
        esito["tutto"] = max(1, min(99, int(fatto * 100 / (fatto + manca))))
    return esito


__all__ = ["NOMI", "VOLTI", "Pezzo", "costo", "previsti", "stima"]
