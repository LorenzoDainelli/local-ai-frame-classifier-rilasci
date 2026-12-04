from __future__ import annotations

from officina.errori import ErroreOfficina
from officina.programma import carta

SCELTE: dict[str, tuple[str, ...]] = {
    "tema": ("sistema", "scuro", "chiaro"),
    "accento": ("arancio", "bianco"),
}

PARTENZA: dict[str, str] = {
    "tema": "sistema",
    "accento": "arancio",
}


def leggi() -> dict[str, str]:
    scritto = carta.leggi().get("aspetto")
    fuori = dict(PARTENZA)
    if isinstance(scritto, dict):
        for chiave, valore in scritto.items():
            if chiave in SCELTE and valore in SCELTE[chiave]:
                fuori[chiave] = valore
    return fuori


def imposta(chiave: str, valore: str) -> dict[str, str]:
    if chiave not in SCELTE:
        raise ErroreOfficina(f"Non conosco la voce «{chiave}» dell'aspetto.")
    if valore not in SCELTE[chiave]:
        raise ErroreOfficina(f"«{valore}» non è una scelta possibile per «{chiave}».")
    tutta = carta.leggi()
    attuale = tutta.get("aspetto") if isinstance(tutta.get("aspetto"), dict) else {}
    tutta["aspetto"] = {**attuale, chiave: valore}
    carta.scrivi(tutta)
    return leggi()


def attributi_html(scelte: dict[str, str]) -> str:
    pezzi = []
    if scelte["tema"] == "scuro":
        pezzi.append('data-theme="dark"')
    elif scelte["tema"] == "chiaro":
        pezzi.append('data-theme="light"')
    if scelte["accento"] == "bianco":
        pezzi.append('data-accento="bianco"')
    return " ".join(pezzi)
