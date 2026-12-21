from __future__ import annotations

import copy
import json
from pathlib import Path

FILE = Path(__file__).with_name("pubblici.json")
FALSI_SOTTINTESI = ("coperto", "tagliato", "gruppo", "raffigurazione", "dentro")
ORDINE_DEL_RIQUADRO = ("id_etichetta", "etichetta", "x0", "x1", "y0", "y1", *FALSI_SOTTINTESI)


def compatta(elenco: dict) -> dict:
    fuori = copy.deepcopy(elenco)
    nomi: dict[str, str] = {}

    def ricorda(chiave: str, nome: str) -> None:
        if nomi.setdefault(chiave, nome) != nome:
            raise ValueError(f"l'etichetta {chiave} ha due nomi")

    for foto in fuori["foto"]:
        for etichetta in foto["etichette"]:
            ricorda(etichetta["id"], etichetta.pop("nome"))
        for riquadro in foto["riquadri"]:
            ricorda(riquadro["id_etichetta"], riquadro.pop("etichetta"))
            for campo in FALSI_SOTTINTESI:
                if riquadro.get(campo) is False:
                    del riquadro[campo]
        for sagoma in foto["sagome"]:
            ricorda(sagoma["id_etichetta"], sagoma.pop("etichetta"))
    fuori["nomi"] = dict(sorted(nomi.items()))
    return fuori


def espandi(elenco: dict) -> dict:
    if "nomi" not in elenco:
        return elenco
    fuori = copy.deepcopy(elenco)
    nomi = fuori.pop("nomi")
    for foto in fuori["foto"]:
        foto["etichette"] = [{"id": e["id"], "nome": nomi[e["id"]]} for e in foto["etichette"]]
        riquadri = []
        for riquadro in foto["riquadri"]:
            pieno = {"id_etichetta": riquadro["id_etichetta"],
                     "etichetta": nomi[riquadro["id_etichetta"]]}
            pieno.update((k, v) for k, v in riquadro.items() if k != "id_etichetta")
            for campo in FALSI_SOTTINTESI:
                pieno.setdefault(campo, False)
            in_fila = {k: pieno[k] for k in ORDINE_DEL_RIQUADRO if k in pieno}
            in_fila.update((k, v) for k, v in pieno.items() if k not in in_fila)
            riquadri.append(in_fila)
        foto["riquadri"] = riquadri
        sagome = []
        for sagoma in foto["sagome"]:
            pieno = {}
            for chiave, valore in sagoma.items():
                pieno[chiave] = valore
                if chiave == "id_etichetta":
                    pieno["etichetta"] = nomi[valore]
            sagome.append(pieno)
        foto["sagome"] = sagome
    return fuori


def testo(elenco: dict) -> str:
    return json.dumps(compatta(elenco), ensure_ascii=False, separators=(",", ":")) + "\n"


def leggi(percorso: Path = FILE) -> dict:
    return espandi(json.loads(percorso.read_text(encoding="utf-8")))
