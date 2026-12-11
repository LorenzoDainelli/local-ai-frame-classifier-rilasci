from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RADICE))
sys.path.insert(0, str(Path(__file__).resolve().parent))

RISPOSTE = ("https://dl.fbaipublicfiles.com/LVIS/lvis_v1_val.json.zip",
            "5cae9a3c79aadb667550c2b5dcf7f4d86e059a41ec91ef690225b667e28e9ba5", 64026968)
FOTO = "http://images.cocodataset.org/val2017/"

OGGETTI = (
    "cellular_telephone", "laptop_computer", "bicycle", "car_(automobile)", "motorcycle",
    "bus_(vehicle)", "dog", "cat", "cup", "mug", "bottle", "wineglass", "book", "backpack",
    "handbag", "umbrella", "chair", "sofa", "bed", "television_set", "remote_control",
    "computer_keyboard", "mouse_(computer_equipment)", "wristwatch", "sunglasses", "guitar",
    "skateboard", "surfboard", "ski", "kite", "frisbee", "teddy_bear", "clock", "bench",
    "pizza", "cake", "knife", "fork", "camera", "suitcase", "vase", "toothbrush",
)
PAROLA = {
    "cellular_telephone": "cell phone", "laptop_computer": "laptop",
    "car_(automobile)": "car", "bus_(vehicle)": "bus", "television_set": "television",
    "remote_control": "remote control", "computer_keyboard": "keyboard",
    "mouse_(computer_equipment)": "computer mouse", "wristwatch": "watch",
    "wineglass": "wine glass", "teddy_bear": "teddy bear",
}
SINONIMI_MASSIMI = 3
CON_OGGETTO = 25
SENZA_OGGETTO = 25

CONDIZIONI = ("originale", "buio", "mosso", "veloce", "sfocato", "rumore", "compresso",
              "piccolo", "coperto", "video", "molto_difficile")
FACILI = ("originale",)
MOLTO_DIFFICILI = ("molto_difficile",)
PICCOLO = 0.01
VISIBILE_MINIMO = 0.3
SOGLIE = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7)
SICUREZZA_PIU_BASSA = 0.05
FALSI_PARI = (2.0, 5.0, 10.0)
VARIANTI = {"parola": "una parola sola", "sinonimi": "la parola e i suoi sinonimi"}


def _sha(percorso: Path) -> str:
    impronta = hashlib.sha256()
    with open(percorso, "rb") as leggi:
        for pezzo in iter(lambda: leggi.read(1 << 20), b""):
            impronta.update(pezzo)
    return impronta.hexdigest()


def _scarica(url: str, dove: Path) -> Path:
    if dove.exists() and dove.stat().st_size:
        return dove
    dove.parent.mkdir(parents=True, exist_ok=True)
    provvisorio = dove.with_name(dove.name + ".parziale")
    richiesta = urllib.request.Request(url, headers={"User-Agent": "officina"})
    for attesa in (2, 8, 30, 0):
        try:
            with urllib.request.urlopen(richiesta, timeout=300) as risposta, \
                    open(provvisorio, "wb") as scrivi:
                shutil.copyfileobj(risposta, scrivi, 1 << 20)
            provvisorio.replace(dove)
            return dove
        except OSError:
            if not attesa:
                raise
            time.sleep(attesa)
    return dove


def scarica(cartella: Path) -> Path:
    url, attesa, peso = RISPOSTE
    dove = _scarica(url, cartella / "lvis_v1_val.json.zip")
    trovata = _sha(dove)
    print("risposte", trovata, dove.stat().st_size, flush=True)
    if trovata != attesa or dove.stat().st_size != peso:
        raise SystemExit(f"risposte: impronta {trovata} ({dove.stat().st_size} byte), "
                         f"attesa {attesa or '(da fissare)'} ({peso} byte)")
    return dove


def leggi_le_risposte(cartella: Path) -> dict:
    with zipfile.ZipFile(scarica(cartella)) as dentro:
        nome = next(n for n in dentro.namelist() if n.endswith(".json"))
        return json.loads(dentro.read(nome))


def pulita(nome: str) -> str:
    testo = re.sub(r"\(.*?\)", " ", nome.replace("_", " "))
    return " ".join(testo.split()).lower()


def parole_di(categoria: dict) -> list[str]:
    prima = PAROLA.get(categoria["name"], pulita(categoria["name"]))
    fuori = [prima]
    for sinonimo in categoria.get("synonyms") or ():
        parola = pulita(sinonimo)
        if parola and parola not in fuori and len(fuori) < SINONIMI_MASSIMI:
            fuori.append(parola)
    return fuori


def _ordine(testo: str) -> str:
    return hashlib.sha256(testo.encode()).hexdigest()


def piano(dati: dict) -> dict:
    per_nome = {c["name"]: c for c in dati["categories"]}
    for categoria in dati["categories"]:
        for sinonimo in categoria.get("synonyms") or ():
            per_nome.setdefault(sinonimo, categoria)
    mancano = [nome for nome in OGGETTI if nome not in per_nome]
    if mancano:
        simili = {nome: sorted(n for n in per_nome if pulita(nome).split()[0] in n)[:6]
                  for nome in mancano}
        raise SystemExit(f"oggetti che LVIS non ha con questo nome: {simili}")
    scelte = {per_nome[nome]["id"]: per_nome[nome] for nome in OGGETTI}
    if len(scelte) != len(OGGETTI):
        raise SystemExit("due oggetti dell'elenco sono la stessa categoria LVIS")
    foto = {f["id"]: f for f in dati["images"] if "/val2017/" in f.get("coco_url", "")}
    con: dict[int, set[int]] = {c: set() for c in scelte}
    for nota in dati["annotations"]:
        if nota["image_id"] in foto and nota["category_id"] in scelte:
            con[nota["category_id"]].add(nota["image_id"])
    senza: dict[int, set[int]] = {c: set() for c in scelte}
    for numero, f in foto.items():
        for categoria in f.get("neg_category_ids") or ():
            if categoria in scelte:
                senza[categoria].add(numero)
    prese: set[int] = set()
    quante = {}
    for categoria in scelte:
        si = sorted(con[categoria], key=lambda n: _ordine(f"{categoria}|si|{n}"))[:CON_OGGETTO]
        no = sorted(senza[categoria] - con[categoria],
                    key=lambda n: _ordine(f"{categoria}|no|{n}"))[:SENZA_OGGETTO]
        prese.update(si)
        prese.update(no)
        quante[scelte[categoria]["name"]] = {"con": len(si), "senza": len(no)}
    elenco = sorted(prese, key=lambda n: _ordine(f"foto|{n}"))
    return {"foto": elenco, "quante": quante,
            "oggetti": {str(c): {"nome": v["name"], "parole": parole_di(v)}
                        for c, v in scelte.items()}}


def indice(dati: dict, scelte: dict) -> tuple[dict, dict]:
    foto = {f["id"]: f for f in dati["images"]}
    note: dict[int, list] = {}
    for nota in dati["annotations"]:
        if str(nota["category_id"]) in scelte:
            note.setdefault(nota["image_id"], []).append(nota)
    return foto, note


def verita(foto_: dict, note_: dict, scelte: dict, foto_id: int) -> dict:
    foto = foto_[foto_id]
    note = note_.get(foto_id, [])
    negative = {str(c) for c in foto.get("neg_category_ids") or ()} & set(scelte)
    incompleti = {str(c) for c in foto.get("not_exhaustive_category_ids") or ()}
    fuori = {}
    for nota in note:
        voce = fuori.setdefault(str(nota["category_id"]), {
            "c_e": True, "poligoni": [], "area_massima": 0.0,
            "completa": str(nota["category_id"]) not in incompleti})
        voce["poligoni"].extend(nota["segmentation"])
        voce["area_massima"] = max(voce["area_massima"],
                                   nota["area"] / (foto["width"] * foto["height"]))
        voce.setdefault("riquadri", []).append(nota["bbox"])
    for categoria in negative - set(fuori):
        fuori[categoria] = {"c_e": False}
    return {"file": foto["coco_url"].rsplit("/", 1)[-1], "larga": foto["width"],
            "alta": foto["height"], "oggetti": fuori}


def _seme(foto: str, condizione: str) -> int:
    return int(_ordine(f"{foto}|{condizione}")[:8], 16)


def _mosso(pixel, passo: int, in_piedi: bool):
    import numpy

    if in_piedi:
        return _mosso(pixel.transpose(1, 0, 2), passo, False).transpose(1, 0, 2)
    largo = numpy.pad(pixel, ((0, 0), (passo, passo), (0, 0)), mode="edge")
    larga = pixel.shape[1]
    return numpy.mean([largo[:, passo + k - passo // 2:passo + k - passo // 2 + larga]
                       for k in range(passo)], axis=0)


def _jpeg(immagine, qualita: int):
    from PIL import Image

    flusso = io.BytesIO()
    immagine.save(flusso, "JPEG", quality=qualita)
    return Image.open(io.BytesIO(flusso.getvalue())).convert("RGB")


def coperture(verita_: dict, seme: int) -> list[tuple[int, int, int, int]]:
    import numpy

    caso = numpy.random.default_rng(seme)
    fuori = []
    for categoria in sorted(verita_["oggetti"]):
        voce = verita_["oggetti"][categoria]
        if not voce["c_e"]:
            continue
        x, y, w, h = max(voce["riquadri"], key=lambda r: r[2] * r[3])
        if caso.integers(0, 2):
            fuori.append((int(x), int(y), int(x + w / 2), int(y + h)))
        else:
            fuori.append((int(x + w / 2), int(y), int(x + w), int(y + h)))
    return fuori


def rovina(immagine, condizione: str, seme: int, coperte=()):
    import numpy
    from PIL import Image, ImageDraw, ImageFilter

    caso = numpy.random.default_rng(seme)
    if condizione == "originale":
        return immagine
    if condizione == "compresso":
        return _jpeg(immagine, 8)
    if condizione == "sfocato":
        return immagine.filter(ImageFilter.GaussianBlur(0.012 * max(immagine.size)))
    if condizione == "piccolo":
        lato = 256
        scala = lato / max(immagine.size)
        return immagine.resize((max(16, round(immagine.width * scala)),
                                max(16, round(immagine.height * scala))), Image.BILINEAR)
    if condizione == "coperto":
        coperta = immagine.copy()
        disegno = ImageDraw.Draw(coperta)
        for riquadro in coperte:
            disegno.rectangle(riquadro, fill=(40, 38, 35))
        return coperta
    pixel = numpy.asarray(immagine, dtype=numpy.float32)
    if condizione == "buio":
        pixel = 255.0 * (pixel / 255.0) ** 1.8 * 0.22 + caso.normal(0.0, 3.0, pixel.shape)
    elif condizione == "rumore":
        pixel = pixel + caso.normal(0.0, 28.0, pixel.shape)
    elif condizione == "mosso":
        pixel = _mosso(pixel, max(3, round(0.04 * immagine.width)), False)
    elif condizione == "veloce":
        in_piedi = bool(caso.integers(0, 2))
        pixel = _mosso(pixel, max(3, round(0.08 * (immagine.height if in_piedi
                                                   else immagine.width))), in_piedi)
    elif condizione == "video":
        pixel = _mosso(pixel, max(3, round(0.015 * immagine.width)), False)
        pixel = pixel + caso.normal(0.0, 6.0, pixel.shape)
        uscita = Image.fromarray(numpy.clip(pixel, 0, 255).astype(numpy.uint8), "RGB")
        return _jpeg(uscita, 25)
    elif condizione == "molto_difficile":
        pixel = 255.0 * (pixel / 255.0) ** 1.8 * 0.25 + caso.normal(0.0, 8.0, pixel.shape)
        pixel = _mosso(pixel, max(3, round(0.06 * immagine.width)), False)
        uscita = Image.fromarray(numpy.clip(pixel, 0, 255).astype(numpy.uint8), "RGB")
        return _jpeg(uscita, 15)
    return Image.fromarray(numpy.clip(pixel, 0, 255).astype(numpy.uint8), "RGB")


def maschera_vera(poligoni: list, larga: int, alta: int, scala_x: float, scala_y: float):
    import numpy
    from PIL import Image, ImageDraw

    tela = Image.new("1", (larga, alta), 0)
    disegno = ImageDraw.Draw(tela)
    for poligono in poligoni:
        punti = [(poligono[i] * scala_x, poligono[i + 1] * scala_y)
                 for i in range(0, len(poligono) - 1, 2)]
        if len(punti) >= 3:
            disegno.polygon(punti, fill=1)
    return numpy.asarray(tela, dtype=bool)


def visibile(vera, coperte, scala_x: float, scala_y: float) -> float:
    import numpy

    if not vera.any():
        return 0.0
    coperta = numpy.zeros_like(vera)
    for x0, y0, x1, y1 in coperte:
        coperta[int(y0 * scala_y):int(y1 * scala_y) + 1,
                int(x0 * scala_x):int(x1 * scala_x) + 1] = True
    return float((vera & ~coperta).sum() / vera.sum())


def sovrapposizione(trovate: list, vera, soglia: float) -> float:
    import numpy

    unione = numpy.zeros_like(vera)
    for sicurezza, maschera in trovate:
        if sicurezza >= soglia:
            unione |= maschera
    somma = (unione | vera).sum()
    return float((unione & vera).sum() / somma) if somma else 0.0


def pezzo_di(elenco: list, pezzo: int, pezzi: int) -> list:
    return [voce for numero, voce in enumerate(elenco) if numero % pezzi == pezzo - 1]


class Cercatore:

    def __init__(self, casa: Path) -> None:
        from officina.corpi import parti

        self.separatore = parti.apri_il_cercatore(casa)

    def cerca(self, immagine, parole: list[str]) -> dict[str, list]:
        from types import SimpleNamespace

        import torch

        sep = self.separatore
        sep.accendi()
        intera = immagine.convert("RGB")
        larga, alta = intera.size
        ingresso = sep._preparatore(images=intera, return_tensors="pt")
        pixel = ingresso["pixel_values"].to(sep._dispositivo, dtype=sep._tipo)
        fuori = {}
        with torch.inference_mode():
            vista = sep._modello.get_vision_features(pixel_values=pixel)
            for parola in parole:
                uscita = sep._modello(vision_embeds=vista, **sep._la_parola(parola))
                leggibile = SimpleNamespace(
                    pred_logits=uscita.pred_logits.float(),
                    pred_boxes=uscita.pred_boxes.float(),
                    pred_masks=uscita.pred_masks.float(),
                    presence_logits=(None if getattr(uscita, "presence_logits", None) is None
                                     else uscita.presence_logits.float()))
                fuori[parola] = [(sicurezza, maschera) for _, sicurezza, maschera in sep.scegli(
                    leggibile, (alta, larga), SICUREZZA_PIU_BASSA)]
        return fuori

    def spegni(self) -> None:
        self.separatore.spegni()


def _prendi_sam3(casa: Path) -> dict:
    import collaudo_corpi as collaudo

    chiave = os.environ.get("HF_TOKEN") or None
    if not chiave:
        raise SystemExit("manca HF_TOKEN nei segreti del deposito")
    return collaudo._sam3(casa / "corpi", chiave)


def corri(cartella: Path, pezzo: int, pezzi: int, cercatore=None) -> dict:
    from PIL import Image

    from officina.corpi import parti

    dati = leggi_le_risposte(cartella)
    disegno = piano(dati)
    scelte = disegno["oggetti"]
    esito: dict = {"pezzo": pezzo, "pezzi": pezzi, "righe": [], "secondi": []}
    if cercatore is None:
        from officina.descrittori import torcia

        torcia.con_la_rete_accesa()
        casa = cartella / "modelli"
        esito["pesi"] = _prendi_sam3(casa)
        cercatore = Cercatore(casa)
    mie = pezzo_di(disegno["foto"], pezzo, pezzi)
    tutte_le_foto, tutte_le_note = indice(dati, scelte)
    for numero, foto_id in enumerate(mie, start=1):
        vera = verita(tutte_le_foto, tutte_le_note, scelte, foto_id)
        if not vera["oggetti"]:
            continue
        percorso = _scarica(FOTO + vera["file"], cartella / "foto" / vera["file"])
        originale = Image.open(percorso).convert("RGB")
        parole = sorted({p for c in vera["oggetti"] for p in scelte[c]["parole"]})
        for condizione in CONDIZIONI:
            seme = _seme(vera["file"], condizione)
            coperte = coperture(vera, seme) if condizione == "coperto" else ()
            lavoro = parti._di_lavoro(rovina(originale, condizione, seme, coperte))
            scala_x, scala_y = lavoro.width / vera["larga"], lavoro.height / vera["alta"]
            partito = time.monotonic()
            trovate = cercatore.cerca(lavoro, parole)
            esito["secondi"].append(round(time.monotonic() - partito, 2))
            for categoria, voce in vera["oggetti"].items():
                proprie = scelte[categoria]["parole"]
                riga = {"foto": foto_id, "oggetto": scelte[categoria]["nome"],
                        "condizione": condizione, "c_e": voce["c_e"]}
                per_variante = {"parola": trovate[proprie[0]],
                                "sinonimi": [t for p in proprie for t in trovate[p]]}
                riga["sicurezza"] = {v: round(max((s for s, _ in t), default=0.0), 4)
                                     for v, t in per_variante.items()}
                if voce["c_e"]:
                    maschera = maschera_vera(voce["poligoni"], lavoro.width, lavoro.height,
                                             scala_x, scala_y)
                    quanto = visibile(maschera, coperte, scala_x, scala_y)
                    if condizione == "coperto" and quanto < VISIBILE_MINIMO:
                        continue
                    riga["piccolo"] = voce["area_massima"] < PICCOLO
                    if voce["completa"]:
                        riga["sagoma"] = {v: [round(sovrapposizione(t, maschera, s), 4)
                                              for s in SOGLIE]
                                          for v, t in per_variante.items()}
                esito["righe"].append(riga)
        if numero % 10 == 0 or numero == len(mie):
            print(f"[{numero}/{len(mie)}] foto provate", flush=True)
    if hasattr(cercatore, "spegni"):
        cercatore.spegni()
    return esito


def _gruppi(riga: dict) -> list[str]:
    fuori = ["tutti", riga["condizione"]]
    fuori.append("facili" if riga["condizione"] in FACILI else "difficili")
    if riga["condizione"] in MOLTO_DIFFICILI or (
            riga.get("piccolo") and riga["condizione"] not in FACILI):
        fuori.append("molto difficili")
    if riga.get("piccolo"):
        fuori.append("oggetti piccoli")
    return fuori


def conta(righe: list[dict], variante: str, soglia: float) -> dict:
    conti: dict[str, list[int]] = {}
    for riga in righe:
        trovato = riga["sicurezza"][variante] >= soglia
        for gruppo in _gruppi(riga):
            voce = conti.setdefault(gruppo, [0, 0, 0, 0])
            if riga["c_e"]:
                voce[0] += trovato
                voce[1] += 1
            else:
                voce[2] += trovato
                voce[3] += 1
    return {g: {"trovati_pct": round(100 * v[0] / v[1], 1) if v[1] else None,
                "con": v[1],
                "falsi_pct": round(100 * v[2] / v[3], 1) if v[3] else None,
                "senza": v[3]} for g, v in conti.items()}


def sagome(righe: list[dict], variante: str, soglia: float) -> dict:
    posto = SOGLIE.index(soglia)
    valori: dict[str, list[float]] = {}
    for riga in righe:
        if "sagoma" not in riga:
            continue
        for gruppo in _gruppi(riga):
            valori.setdefault(gruppo, []).append(riga["sagoma"][variante][posto])
    return {g: {"media_pct": round(100 * sum(v) / len(v), 1),
                "buone_pct": round(100 * sum(x >= 0.5 for x in v) / len(v), 1),
                "quante": len(v)} for g, v in valori.items()}


def unisci(file: list[Path]) -> dict:
    esiti = [json.loads(f.read_text(encoding="utf-8")) for f in file]
    righe = [r for e in esiti for r in e["righe"]]
    secondi = [s for e in esiti for s in e["secondi"]]
    pezzi = sorted(e["pezzo"] for e in esiti)
    fuori: dict = {"pezzi": pezzi, "pezzi_attesi": max((e["pezzi"] for e in esiti), default=0),
                   "righe": len(righe),
                   "secondi_per_foto": round(sum(secondi) / max(1, len(secondi)), 2),
                   "varianti": {}}
    for variante in VARIANTI:
        tabella = {str(s): {"presenza": conta(righe, variante, s),
                            "sagome": sagome(righe, variante, s)} for s in SOGLIE}
        migliori = {}
        for tetto in FALSI_PARI:
            scelta = None
            for s in SOGLIE:
                difficili = tabella[str(s)]["presenza"].get("difficili", {})
                falsi = difficili.get("falsi_pct")
                if falsi is None or falsi > tetto or difficili.get("trovati_pct") is None:
                    continue
                if scelta is None or difficili["trovati_pct"] > scelta[1]:
                    scelta = (s, difficili["trovati_pct"])
            migliori[str(tetto)] = None if scelta is None else scelta[0]
        per_oggetto = {}
        for nome in sorted({r["oggetto"] for r in righe}):
            proprie = [r for r in righe if r["oggetto"] == nome]
            per_oggetto[nome] = {str(s): conta(proprie, variante, s) for s in SOGLIE}
        fuori["varianti"][variante] = {"soglie": tabella, "migliori": migliori,
                                       "per_oggetto": per_oggetto}
    return fuori


def _cella(voce: dict | None) -> str:
    if not voce or voce.get("trovati_pct") is None:
        return "-"
    falsi = "-" if voce.get("falsi_pct") is None else f"{voce['falsi_pct']}%"
    return f"{voce['trovati_pct']}% ({voce['con']}) · falsi {falsi} ({voce['senza']})"


def resoconto(tutto: dict) -> str:
    righe = ["# Gara degli oggetti (SAM 3 cerca per nome)", "",
             (f"Pezzi arrivati: {len(tutto['pezzi'])} di {tutto['pezzi_attesi']} · "
              f"risposte: {tutto['righe']} · secondi per foto: {tutto['secondi_per_foto']}"),
             "", ("«trovati» = foto con l'oggetto in cui lo trova; «falsi» = foto dove LVIS "
                  "ha controllato che l'oggetto non c'è, ma lo trova lo stesso."), ""]
    gruppi = ("facili", "difficili", "molto difficili", "oggetti piccoli") + CONDIZIONI[1:]
    for variante, nome in VARIANTI.items():
        dati = tutto["varianti"][variante]
        righe += [f"## {nome}", "", "| soglia | " + " | ".join(gruppi) + " |",
                  "|" + "---|" * (len(gruppi) + 1)]
        for s in SOGLIE:
            presenza = dati["soglie"][str(s)]["presenza"]
            righe.append(f"| {s} | " + " | ".join(_cella(presenza.get(g)) for g in gruppi)
                         + " |")
        righe += ["", "Soglia migliore sui difficili a pari falsi:"]
        for tetto, s in dati["migliori"].items():
            if s is None:
                righe.append(f"- al massimo {tetto}% di falsi: nessuna soglia")
                continue
            presenza = dati["soglie"][str(s)]["presenza"]
            forme = dati["soglie"][str(s)]["sagome"]
            pezzi = [f"{g} {_cella(presenza.get(g))}" for g in
                     ("facili", "difficili", "molto difficili")]
            sagoma = forme.get("difficili") or {}
            righe.append(f"- al massimo {tetto}% di falsi: **soglia {s}** · " + " · ".join(pezzi)
                         + f" · sagome sui difficili: sovrapposizione media "
                         f"{sagoma.get('media_pct', '-')}%, buone {sagoma.get('buone_pct', '-')}%")
        scelta = dati["migliori"].get("5.0")
        if scelta is not None:
            righe += ["", f"Per oggetto, alla soglia {scelta} (difficili):", "",
                      "| oggetto | facili | difficili |", "|---|---|---|"]
            for oggetto, per_soglia in dati["per_oggetto"].items():
                voci = per_soglia[str(scelta)]
                righe.append(f"| {oggetto} | {_cella(voci.get('facili'))} | "
                             f"{_cella(voci.get('difficili'))} |")
        righe.append("")
    return "\n".join(righe)


def main() -> int:
    scelte = argparse.ArgumentParser()
    scelte.add_argument("--fai", choices=("risposte", "corri", "unisci"), required=True)
    scelte.add_argument("--cartella", type=Path, default=Path("gara-oggetti"))
    scelte.add_argument("--pezzo", type=int, default=1)
    scelte.add_argument("--pezzi", type=int, default=1)
    scelte.add_argument("--uscita", type=Path, required=True)
    scelte.add_argument("file", nargs="*", type=Path)
    argomenti = scelte.parse_args()
    if argomenti.fai == "risposte":
        disegno = piano(leggi_le_risposte(argomenti.cartella))
        print(json.dumps({"foto": len(disegno["foto"]), "quante": disegno["quante"],
                          "parole": {v["nome"]: v["parole"]
                                     for v in disegno["oggetti"].values()}},
                         ensure_ascii=False, indent=1), flush=True)
        argomenti.uscita.write_text(json.dumps(disegno), encoding="utf-8")
        return 0
    if argomenti.fai == "corri":
        fuori = corri(argomenti.cartella, argomenti.pezzo, argomenti.pezzi)
        argomenti.uscita.write_text(json.dumps(fuori), encoding="utf-8")
        return 0
    tutto = unisci(sorted(f for d in argomenti.file for f in
                          (d.rglob("*.json") if d.is_dir() else [d])))
    testo = resoconto(tutto)
    print(testo, flush=True)
    argomenti.uscita.with_suffix(".md").write_text(testo, encoding="utf-8")
    argomenti.uscita.write_text(json.dumps(tutto, ensure_ascii=False, indent=1),
                                encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
