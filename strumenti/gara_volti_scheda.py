from __future__ import annotations

import argparse
import json
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import collaudo_volti_difficili as base
import gara_volti_persi as gvp

MINUTI = 60
GRUPPI = ("facili", "difficili", "molto difficili", "tutti")


def nuovo_caso() -> dict:
    return {"confronti": 0, "uguali": 0, "motivi": {}, "secondi": [0.0, 0.0],
            "processore": base.nuovi_conti(), "scheda": base.nuovi_conti()}


def segna(caso: dict, veri: list, sul_processore: list, sulla_scheda: list,
          secondi: tuple[float, float]) -> None:
    from officina.volti import scheda

    caso["confronti"] += 1
    motivo = scheda.perche_diverse(sul_processore, sulla_scheda)
    if motivo is None:
        caso["uguali"] += 1
    else:
        caso["motivi"][motivo] = caso["motivi"].get(motivo, 0) + 1
    caso["secondi"][0] += secondi[0]
    caso["secondi"][1] += secondi[1]
    for dove, facce in (("processore", sul_processore), ("scheda", sulla_scheda)):
        base.conta(veri, [(f.riquadro, f.sicurezza) for f in facce], caso[dove])


def i_due(casa: Path):
    import onnxruntime

    from officina.volti import insight, scheda

    fornitori = onnxruntime.get_available_providers()
    print("FORNITORI", fornitori, onnxruntime.__version__, flush=True)
    if scheda.FORNITORE not in fornitori:
        return None, None
    processore = insight.Rilevatore(casa)
    processore.accendi()
    processore._prova = None
    processore._sulla_scheda = None
    processore._trova, processore._riconosce = processore._sul_processore
    sulla = insight.Rilevatore(casa)
    sulla.accendi()
    sulla._prova = None
    sulla._sulla_scheda = sulla._sessioni(onnxruntime, [scheda.FORNITORE], sulla_scheda=True)
    insight._scalda(*sulla._sulla_scheda)
    sulla._trova, sulla._riconosce = sulla._sulla_scheda
    return processore, sulla


def gareggia(scelti) -> int:
    from officina.volti import scaricamento

    casa = Path(scelti.cartella)
    casa.mkdir(parents=True, exist_ok=True)
    archivio, foto, _pesi = base.prendi_tutto(casa)
    if archivio is None:
        return 1
    rapporto = scaricamento.scarica(casa, al_passo=lambda riga: print(riga, flush=True))
    print("MODELLI", rapporto, flush=True)
    processore, sulla = i_due(casa)
    if processore is None:
        print("la scheda non c'è: niente da confrontare", flush=True)
        return 1
    scelte = gvp.ordine(foto, scelti.pezzo, scelti.pezzi)
    casi: dict[str, dict] = {}
    lavoro = casa / "foto.jpg"
    inizio = time.monotonic()
    fatte = 0
    with zipfile.ZipFile(archivio) as z:
        voci = {n.split("images/", 1)[-1]: n for n in z.namelist() if n.endswith(".jpg")}
        for numero, nome in enumerate(scelte):
            if time.monotonic() - inizio > scelti.minuti * 60:
                print("TEMPO_FINITO", flush=True)
                break
            dati = z.read(voci[nome])
            lavoro.write_bytes(dati)
            for caso, immagine, veri in gvp.casi_di(str(lavoro), dati, foto[nome], numero):
                da = time.perf_counter()
                su_uno = processore.guarda(immagine)
                mezzo = time.perf_counter()
                su_altro = sulla.guarda(immagine)
                fine = time.perf_counter()
                segna(casi.setdefault(caso, nuovo_caso()), veri, su_uno, su_altro,
                      (mezzo - da, fine - mezzo))
            fatte += 1
            if fatte % 25 == 0:
                print(f"fatte {fatte} di {len(scelte)} in "
                      f"{(time.monotonic() - inizio) / 60:.0f} min", flush=True)
    Path(scelti.uscita).write_text(json.dumps(
        {"pezzo": scelti.pezzo, "foto": fatte, "previste": len(scelte), "casi": casi},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


def _somma(dentro, aggiunta):
    if isinstance(aggiunta, dict):
        for chiave, valore in aggiunta.items():
            if chiave in dentro:
                dentro[chiave] = _somma(dentro[chiave], valore)
            else:
                dentro[chiave] = json.loads(json.dumps(valore))
        return dentro
    if isinstance(aggiunta, list):
        return [_somma(a, b) for a, b in zip(dentro, aggiunta, strict=True)]
    return dentro + aggiunta


def unisci(pezzi: list[dict]) -> dict:
    tutto = {"pezzi": len(pezzi), "foto": 0, "previste": 0, "casi": {}}
    for pezzo in pezzi:
        tutto["foto"] += pezzo["foto"]
        tutto["previste"] += pezzo["previste"]
        _somma(tutto["casi"], pezzo["casi"])
    return tutto


def _percento(coppia) -> str:
    presi, su = coppia
    return f"{100 * presi / su:.1f}% ({presi}/{su})" if su else "—"


def resoconto(tutto: dict) -> str:
    righe = ["# Volti: processore contro scheda video (WIDER FACE, risposte controllate)", "",
             f"Pezzi: {tutto['pezzi']}. Foto: {tutto['foto']} di {tutto['previste']}.", "",
             "| caso | confronti | uguali | diversi (perché) | s processore | s scheda |",
             "|---|---|---|---|---|---|"]
    for nome, caso in tutto["casi"].items():
        motivi = ", ".join(f"{m} {q}" for m, q in sorted(caso["motivi"].items())) or "—"
        righe.append(f"| {nome} | {caso['confronti']} | {caso['uguali']} | {motivi} | "
                     f"{caso['secondi'][0]:.0f} | {caso['secondi'][1]:.0f} |")
    righe += ["", "## Volti trovati (processore / scheda)", "",
              "| caso | " + " | ".join(GRUPPI) + " | falsi |",
              "|---|" + "---|" * (len(GRUPPI) + 1)]
    for nome, caso in tutto["casi"].items():
        celle = [f"{_percento(caso['processore'][g])} / {_percento(caso['scheda'][g])}"
                 for g in GRUPPI]
        righe.append(f"| {nome} | " + " | ".join(celle)
                     + f" | {caso['processore']['falsi']} / {caso['scheda']['falsi']} |")
    return "\n".join(righe) + "\n"


def main() -> int:
    argomenti = argparse.ArgumentParser()
    argomenti.add_argument("--cartella")
    argomenti.add_argument("--uscita", required=True)
    argomenti.add_argument("--pezzo", type=int, default=1)
    argomenti.add_argument("--pezzi", type=int, default=1)
    argomenti.add_argument("--minuti", type=float, default=MINUTI)
    argomenti.add_argument("--unisci")
    scelti = argomenti.parse_args()
    if scelti.unisci:
        pezzi = [json.loads(p.read_text(encoding="utf-8"))
                 for p in sorted(Path(scelti.unisci).rglob("*.json"))]
        tutto = unisci(pezzi)
        Path(scelti.uscita).write_text(resoconto(tutto), encoding="utf-8")
        Path(scelti.uscita).with_suffix(".json").write_text(
            json.dumps(tutto, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return 0
    return gareggia(scelti)


if __name__ == "__main__":
    raise SystemExit(main())
