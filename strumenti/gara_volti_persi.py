from __future__ import annotations

import argparse
import io
import json
import random
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import collaudo_volti_difficili as base

SEME = 7
LATO_DI_LAVORO = 1280
VICINO_MINIMO = 160
QUANTO_DENTRO = 0.6
VICINI = (0.4, 0.6, 0.8)
GIRATE = (90, 180, 270)
OGNI_GIRATE = 2
OGNI_ROVINATE = 4
RIMEDI = (("se non trova nessun volto", 0), ("se trova al massimo un volto", 1))
MINUTI = 75
NON_LO_VEDE = "il modello non lo vede"
MOTIVI = (NON_LO_VEDE, "sicurezza", "conferma", "piccolo", "raddrizza")
GRUPPI_DEL_RESOCONTO = ("facili", "medi", "piccoli", "difficili", "molto difficili", "tutti")


def ordine(nomi, pezzo: int, pezzi: int) -> list:
    tutti = sorted(nomi)
    random.Random(SEME).shuffle(tutti)
    return tutti[pezzo - 1::pezzi]


def girato(volto: dict, larga: int, alta: int, gradi: int) -> dict:
    x, y, l, a = volto["x"], volto["y"], volto["l"], volto["a"]
    if gradi == 90:
        nuovo = (y, larga - x - l, a, l)
    elif gradi == 180:
        nuovo = (larga - x - l, alta - y - a, l, a)
    else:
        nuovo = (alta - y - a, x, a, l)
    return {**volto, "x": nuovo[0], "y": nuovo[1], "l": nuovo[2], "a": nuovo[3]}


def misure_girate(larga: int, alta: int, gradi: int) -> tuple[int, int]:
    return (larga, alta) if gradi == 180 else (alta, larga)


def gira(immagine, gradi: int):
    from PIL import Image

    return immagine.transpose({90: Image.Transpose.ROTATE_90,
                               180: Image.Transpose.ROTATE_180,
                               270: Image.Transpose.ROTATE_270}[gradi])


def indietro(riquadro, larga: int, alta: int, gradi: int) -> tuple:
    x, y, l, a = riquadro
    ritorno = (360 - gradi) % 360
    volto = girato({"x": x * larga, "y": y * alta, "l": l * larga, "a": a * alta},
                   larga, alta, ritorno)
    lo, ao = misure_girate(larga, alta, ritorno)
    return volto["x"] / lo, volto["y"] / ao, volto["l"] / lo, volto["a"] / ao


def la_girata_migliore(rilevatore, immagine) -> list:
    larga, alta = immagine.size
    migliore, punti = [], (0, 0.0)
    diario, rilevatore.scartate = rilevatore.scartate, None
    try:
        for gradi in GIRATE:
            facce = rilevatore.guarda(gira(immagine, gradi))
            ora = (len(facce), sum(f.sicurezza for f in facce))
            if ora > punti:
                l2, a2 = misure_girate(larga, alta, gradi)
                migliore = [indietro(f.riquadro, l2, a2, gradi) for f in facce]
                punti = ora
    finally:
        rilevatore.scartate = diario
    return migliore


def il_piu_grande(volti: list[dict]) -> dict | None:
    adatti = [v for v in volti if not v["non_valido"] and min(v["l"], v["a"]) >= VICINO_MINIMO]
    return max(adatti, key=lambda v: v["l"] * v["a"]) if adatti else None


def finestra(volto: dict, larga: int, alta: int, frazione: float):
    lato = round(volto["l"] / frazione)
    altezza = round(lato * 4 / 3)
    if lato > larga or altezza > alta:
        return None
    cx = volto["x"] + volto["l"] / 2
    cy = volto["y"] + volto["a"] / 2
    sinistra = min(max(0, round(cx - lato / 2)), larga - lato)
    sopra = min(max(0, round(cy - altezza / 2)), alta - altezza)
    return sinistra, sopra, lato, altezza


def ritagliati(volti: list[dict], riquadro) -> list[dict]:
    sinistra, sopra, lato, altezza = riquadro
    fuori = []
    for volto in volti:
        if volto["l"] <= 0 or volto["a"] <= 0:
            continue
        x0, y0 = max(volto["x"], sinistra), max(volto["y"], sopra)
        x1 = min(volto["x"] + volto["l"], sinistra + lato)
        y1 = min(volto["y"] + volto["a"], sopra + altezza)
        if x1 <= x0 or y1 <= y0:
            continue
        dentro = (x1 - x0) * (y1 - y0) / (volto["l"] * volto["a"])
        fuori.append({**volto, "x": x0 - sinistra, "y": y0 - sopra, "l": x1 - x0,
                      "a": y1 - y0,
                      "non_valido": volto["non_valido"] or int(dentro < QUANTO_DENTRO)})
    return fuori


def abbinati(veri: list, trovati: list) -> set[int]:
    presi: set[int] = set()
    for riquadro in trovati:
        migliore, quanto = -1, 0.0
        for numero, (vero, _gruppi) in enumerate(veri):
            if numero in presi:
                continue
            ora = base.sovrapposti(riquadro, vero)
            if ora > quanto:
                migliore, quanto = numero, ora
        if quanto >= base.STESSO_VOLTO:
            presi.add(migliore)
    return presi


def perche_perso(vero, scartate: list) -> str:
    migliore, motivo = 0.0, NON_LO_VEDE
    for riquadro, _sicurezza, quale in scartate:
        ora = base.sovrapposti(riquadro, vero)
        if ora >= base.STESSO_VOLTO and ora > migliore:
            migliore, motivo = ora, quale
    return motivo


def nuovo_caso() -> dict:
    return {"conti": base.nuovi_conti(),
            "persi": {gruppo: dict.fromkeys(MOTIVI, 0) for gruppo in base.GRUPPI},
            "rimedio": {nome: {"ritrovati": dict.fromkeys(base.GRUPPI, 0), "falsi": 0,
                               "girate": 0}
                        for nome, _quanti in RIMEDI}}


def segna(caso: dict, veri: list, facce: list, scartate: list, rimedi: dict,
          secondi: float) -> None:
    trovati = [f.riquadro for f in sorted(facce, key=lambda f: -f.sicurezza)]
    base.conta(veri, [(f.riquadro, f.sicurezza) for f in facce], caso["conti"])
    caso["conti"]["secondi"] += secondi
    presi = abbinati(veri, trovati)
    rimasti = [v for n, v in enumerate(veri) if n not in presi]
    for numero, (vero, gruppi) in enumerate(veri):
        if numero in presi:
            continue
        motivo = perche_perso(vero, scartate)
        for gruppo in gruppi:
            caso["persi"][gruppo][motivo] += 1
    for nome, aggiunti in rimedi.items():
        if aggiunti is None:
            continue
        conto = caso["rimedio"][nome]
        conto["girate"] += 1
        nuovi = [r for r in aggiunti
                 if not any(base.sovrapposti(r, t) >= base.STESSO_VOLTO for t in trovati)]
        for numero in abbinati(rimasti, nuovi):
            for gruppo in rimasti[numero][1]:
                conto["ritrovati"][gruppo] += 1
        conto["falsi"] += sum(
            1 for r in nuovi
            if not any(base.sovrapposti(r, vero) >= base.VICINO for vero, _g in veri))


def rimedi_di(rilevatore, immagine, facce: list) -> dict:
    if len(facce) > max(quanti for _nome, quanti in RIMEDI):
        return dict.fromkeys((nome for nome, _q in RIMEDI), None)
    girate = la_girata_migliore(rilevatore, immagine)
    return {nome: (girate if len(facce) <= quanti else None) for nome, quanti in RIMEDI}


def casi_di(nome: str, dati: bytes, volti: list[dict], numero: int) -> list:
    from PIL import Image

    from officina.immagini import lettura

    with Image.open(io.BytesIO(dati)) as prima:
        originale = prima.convert("RGB")
    larga, alta = originale.size
    lavoro = Path(nome)
    immagine = lettura.copia_di_lavoro(lavoro, LATO_DI_LAVORO).convert("RGB")
    casi = [("come sono", immagine, base.veri_di(volti, larga, alta))]
    grande = il_piu_grande(volti)
    if grande is not None:
        for frazione in VICINI:
            riquadro = finestra(grande, larga, alta, frazione)
            if riquadro is None:
                continue
            sinistra, sopra, lato, altezza = riquadro
            pezzo = originale.crop((sinistra, sopra, sinistra + lato, sopra + altezza))
            casi.append((f"vicino {round(frazione * 100)}%", pezzo,
                         base.veri_di(ritagliati(volti, riquadro), lato, altezza)))
    if not numero % OGNI_GIRATE:
        for gradi in GIRATE:
            l2, a2 = misure_girate(larga, alta, gradi)
            casi.append((f"girata {gradi}°", gira(immagine, gradi),
                         base.veri_di([girato(v, larga, alta, gradi) for v in volti],
                                      l2, a2)))
    if not numero % OGNI_ROVINATE:
        casi += [(come, base.rovina(immagine, come, numero), casi[0][2])
                 for come in base.ROVINE]
    return casi


def gareggia(scelti) -> int:
    import onnxruntime

    from officina.volti import insight

    casa = Path(scelti.cartella)
    casa.mkdir(parents=True, exist_ok=True)
    archivio, foto, pesi = base.prendi_tutto(casa)
    if archivio is None:
        return 1
    rilevatore = insight.Rilevatore(casa)
    rilevatore._trova = onnxruntime.InferenceSession(
        str(pesi), providers=["CPUExecutionProvider"])
    rilevatore._riconosce = object()
    rilevatore._impronta_di = lambda dritta, numpy: None

    scelte = ordine(foto, scelti.pezzo, scelti.pezzi)
    print("FOTO_SCELTE", len(scelte), flush=True)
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
            for caso, immagine, veri in casi_di(str(lavoro), dati, foto[nome], numero):
                rilevatore.scartate = []
                da = time.monotonic()
                facce = rilevatore.guarda(immagine)
                secondi = time.monotonic() - da
                scartate = rilevatore.scartate
                segna(casi.setdefault(caso, nuovo_caso()), veri, facce, scartate,
                      rimedi_di(rilevatore, immagine, facce), secondi)
            fatte += 1
            if fatte % 100 == 0:
                print(f"fatte {fatte} di {len(scelte)} in "
                      f"{(time.monotonic() - inizio) / 60:.0f} min", flush=True)
    Path(scelti.uscita).write_text(json.dumps(
        {"pezzo": scelti.pezzo, "foto": fatte, "previste": len(scelte), "casi": casi},
        ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


def somma(dentro, aggiunta):
    if isinstance(aggiunta, dict):
        for chiave, valore in aggiunta.items():
            dentro[chiave] = somma(dentro.get(chiave), valore) if chiave in dentro else valore
        return dentro
    if isinstance(aggiunta, list):
        return [somma(a, b) for a, b in zip(dentro, aggiunta, strict=True)]
    return dentro + aggiunta


def unisci(pezzi: list[dict]) -> dict:
    tutto = {"pezzi": len(pezzi), "foto": 0, "previste": 0, "casi": {}}
    for pezzo in pezzi:
        tutto["foto"] += pezzo["foto"]
        tutto["previste"] += pezzo["previste"]
        for nome, caso in pezzo["casi"].items():
            if nome in tutto["casi"]:
                somma(tutto["casi"][nome], caso)
            else:
                tutto["casi"][nome] = json.loads(json.dumps(caso))
    return tutto


def percento(presi: int, su: int) -> str:
    return f"{100 * presi / su:.1f}% ({presi}/{su})" if su else "—"


def resoconto(tutto: dict) -> str:
    righe = ["# Gara dei volti persi (WIDER FACE, risposte controllate)", "",
             (f"Foto guardate: {tutto['foto']} di {tutto['previste']}, "
              f"in {tutto['pezzi']} pezzi."), "",
             "## Quanti volti veri trova il programma di oggi", "",
             "| caso | " + " | ".join(GRUPPI_DEL_RESOCONTO) + " | falsi ogni 100 foto |",
             "|---|" + "---|" * (len(GRUPPI_DEL_RESOCONTO) + 1)]
    for nome, caso in tutto["casi"].items():
        conti = caso["conti"]
        celle = [percento(*conti[g]) for g in GRUPPI_DEL_RESOCONTO]
        falsi = 100 * conti["falsi"] / conti["foto"] if conti["foto"] else 0.0
        righe.append(f"| {nome} | " + " | ".join(celle) + f" | {falsi:.1f} |")
    righe += ["", "## Perché si perdono i volti facili (grandi e ben visibili)", "",
              "| caso | " + " | ".join(MOTIVI) + " |", "|---|" + "---|" * len(MOTIVI)]
    for nome, caso in tutto["casi"].items():
        persi = caso["persi"]["facili"]
        righe.append(f"| {nome} | " + " | ".join(str(persi[m]) for m in MOTIVI) + " |")
    righe += ["", "## Perché si perdono tutti i volti", "",
              "| caso | " + " | ".join(MOTIVI) + " |", "|---|" + "---|" * len(MOTIVI)]
    for nome, caso in tutto["casi"].items():
        persi = caso["persi"]["tutti"]
        righe.append(f"| {nome} | " + " | ".join(str(persi[m]) for m in MOTIVI) + " |")
    righe += ["", "## Rimedio: guardare anche la foto girata, solo quando serve", "",
              ("Si guarda la foto girata di 90°, 180° e 270° e si tiene il verso con "
               "più volti. Ogni foto girata costa 3 passate in più."), "",
              ("| caso | quando | foto girate | tempo in più | facili ritrovati | "
               "tutti ritrovati | falsi nuovi |"),
              "|---|---|---|---|---|---|---|"]
    for nome, caso in tutto["casi"].items():
        foto = caso["conti"]["foto"]
        for quando, rimedio in caso["rimedio"].items():
            girate = rimedio["girate"]
            righe.append(
                f"| {nome} | {quando} | {percento(girate, foto)} | "
                f"{300 * girate / foto if foto else 0:.0f}% | "
                f"{rimedio['ritrovati']['facili']} | {rimedio['ritrovati']['tutti']} | "
                f"{rimedio['falsi']} |")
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
