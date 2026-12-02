from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

from officina import registro
from officina.descrittori import vettori
from officina.immagini import fotogrammi, lettura
from officina.miglioria import profonda

LATO_DEL_CONFRONTO = 96
SFOCATURA = 1.2
DIFFERENZA_MEDIA_MASSIMA = 10.0
SALTO_FORTE = 40
PARTE_CAMBIATA_MASSIMA = 0.03
VOLTO_UGUALE = 0.75
LATO_PER_I_VOLTI = 1280
BANDA_FINE = 1.0
BANDA_LARGA = 3.0
GRANA_TENUTA_MINIMA = 0.5
GRANA_MINIMA = 0.5
LATO_MINIMO_GUANCIA = 16
GUANCE = ((0.10, 0.42, 0.35, 0.68), (0.65, 0.42, 0.90, 0.68))

CAMBIATA = "immagine_cambiata"
PEZZI_CAMBIATI = "pezzi_cambiati"
VOLTO_CAMBIATO = "volto_cambiato"
VOLTI_DIVERSI = "volti_diversi"
PELLE_LISCIA = "pelle_liscia"

MAPPA_HDR = "mappa_hdr"
PROFONDITA = "profondita"
BIT = "bit"
MAPPE_HDR = ("urn:com:apple:photo:2020:aux:hdrgainmap", "urn:iso:std:iso:ts:21496:-1")

PERSE = {
    MAPPA_HDR: "La migliorata non ha la luce HDR dell'originale: sugli schermi HDR "
               "dell'iPhone e del Mac le luci brillano meno.",
    PROFONDITA: "La migliorata non ha la mappa di profondità dell'originale (effetto "
                "ritratto).",
    BIT: "L'originale ha più di 8 bit per colore, la migliorata 8: nelle sfumature "
         "possono vedersi delle strisce.",
}

PAROLE = {
    CAMBIATA: "L'immagine nel suo insieme è diversa dall'originale.",
    PEZZI_CAMBIATI: "In alcuni punti sono comparsi o spariti dei dettagli.",
    VOLTO_CAMBIATO: "Un volto non sembra più la stessa persona.",
    VOLTI_DIVERSI: "Il numero di volti trovati è cambiato.",
    PELLE_LISCIA: "La pelle dei volti ha perso la sua grana naturale: può sembrare "
                  "di plastica.",
}


def _in_piccolo(immagine: Image.Image, misura: tuple[int, int]) -> Image.Image:
    return (immagine.convert("L").resize(misura, Image.Resampling.LANCZOS)
            .filter(ImageFilter.GaussianBlur(SFOCATURA)))


def quanto_cambia(prima: Image.Image, dopo: Image.Image) -> tuple[float, float]:
    base = prima.copy()
    base.thumbnail((LATO_DEL_CONFRONTO, LATO_DEL_CONFRONTO), Image.Resampling.LANCZOS)
    misura = base.size
    uno = _in_piccolo(prima, misura)
    altro = _in_piccolo(dopo, misura)
    conti = ImageChops.difference(uno, altro).histogram()
    quanti = sum(conti)
    if not quanti:
        return 0.0, 0.0
    media = sum(valore * volte for valore, volte in enumerate(conti)) / quanti
    forti = sum(conti[SALTO_FORTE + 1:]) / quanti
    return round(media, 2), round(forti, 4)


def _centro(faccia) -> tuple[float, float]:
    x, y, larga, alta = faccia.riquadro
    return x + larga / 2, y + alta / 2


def confronta_volti(rilevatore, prima: Image.Image, dopo: Image.Image,
                    facce_prima=None) -> dict:
    if facce_prima is None:
        facce_prima = rilevatore.guarda(prima)
    facce_prima = [f for f in facce_prima if f.impronta]
    facce_dopo = [f for f in rilevatore.guarda(dopo) if f.impronta]
    peggiore = None
    for faccia in facce_prima:
        cx, cy = _centro(faccia)
        vicina = min(
            facce_dopo,
            key=lambda f: (_centro(f)[0] - cx) ** 2 + (_centro(f)[1] - cy) ** 2,
            default=None)
        if vicina is None:
            continue
        simile = vettori.somiglianza(faccia.impronta, vicina.impronta)
        peggiore = simile if peggiore is None else min(peggiore, simile)
    return {"prima": len(facce_prima), "dopo": len(facce_dopo),
            "somiglianza": None if peggiore is None else round(peggiore, 3)}


def _banda(immagine: Image.Image):
    import cv2
    import numpy as np

    luce = np.asarray(immagine.convert("L"), dtype=np.float64)
    fine = cv2.GaussianBlur(luce, (0, 0), BANDA_FINE, borderType=cv2.BORDER_REFLECT)
    larga = cv2.GaussianBlur(luce, (0, 0), BANDA_LARGA, borderType=cv2.BORDER_REFLECT)
    return fine - larga


def _guance(banda, riquadro) -> list | None:
    alta, larga = banda.shape
    x, y, w, h = riquadro
    pezzi = []
    for a, b, c, d in GUANCE:
        x0, x1 = round((x + w * a) * larga), round((x + w * c) * larga)
        y0, y1 = round((y + h * b) * alta), round((y + h * d) * alta)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(larga, x1), min(alta, y1)
        if x1 - x0 < LATO_MINIMO_GUANCIA or y1 - y0 < LATO_MINIMO_GUANCIA:
            return None
        pezzi.append(banda[y0:y1, x0:x1])
    return pezzi


def _forza(pezzi) -> float:
    import numpy as np

    return float(np.sqrt(np.concatenate([(p ** 2).ravel() for p in pezzi]).mean()))


def grana_che_resta(prima: Image.Image, dopo: Image.Image, facce) -> float | None:
    if not facce:
        return None
    if dopo.size != prima.size:
        dopo = dopo.resize(prima.size, Image.Resampling.LANCZOS)
    banda_prima, banda_dopo = _banda(prima), _banda(dopo)
    peggiore = None
    for faccia in facce:
        vere = _guance(banda_prima, faccia.riquadro)
        if vere is None:
            continue
        forza_vera = _forza(vere)
        if forza_vera < GRANA_MINIMA:
            continue
        resta = _forza(_guance(banda_dopo, faccia.riquadro)) / forza_vera
        peggiore = resta if peggiore is None else min(peggiore, resta)
    return None if peggiore is None else round(peggiore, 3)


def giudica(media: float, forti: float, volti: dict | None,
            pelle: float | None = None) -> list[str]:
    motivi = []
    if media > DIFFERENZA_MEDIA_MASSIMA:
        motivi.append(CAMBIATA)
    if forti > PARTE_CAMBIATA_MASSIMA:
        motivi.append(PEZZI_CAMBIATI)
    if volti:
        if volti["prima"] != volti["dopo"]:
            motivi.append(VOLTI_DIVERSI)
        if volti["somiglianza"] is not None and volti["somiglianza"] < VOLTO_UGUALE:
            motivi.append(VOLTO_CAMBIATO)
    if pelle is not None and pelle < GRANA_TENUTA_MINIMA:
        motivi.append(PELLE_LISCIA)
    return motivi


def _intere(genere: str, originale: Path, migliorata: Path):
    return _coppia(genere, originale, migliorata, None)


def _coppia(genere: str, originale: Path, migliorata: Path, lato: int | None):
    if genere == "video":
        return (fotogrammi.copertina(originale, lato),
                fotogrammi.copertina(migliorata, lato))
    return (lettura.copia_di_lavoro(originale, lato),
            lettura.copia_di_lavoro(migliorata, lato))


def _cosa_ha(percorso) -> set[str]:
    immagine = lettura.intestazione(percorso)
    try:
        info = immagine.info
        cose = set()
        if any(tipo in MAPPE_HDR for tipo in (info.get("aux") or {})):
            cose.add(MAPPA_HDR)
        if info.get("depth_images"):
            cose.add(PROFONDITA)
        if (info.get("bit_depth") or profonda.bit_del_file(percorso)) > 8:
            cose.add(BIT)
        return cose
    finally:
        immagine.close()


def cosa_perde(originale, migliorata) -> list[str]:
    try:
        perse = _cosa_ha(originale) - _cosa_ha(migliorata)
    except Exception as errore:
        registro.avviso("miglioria.perse_non_guardate", motivo=registro.tipo_di(errore))
        return []
    return [cosa for cosa in PERSE if cosa in perse]


def controlla(genere: str, originale: Path, migliorata: Path,
              rilevatore=None) -> dict:
    perde = cosa_perde(originale, migliorata) if genere != "video" else []
    try:
        prima, dopo = _coppia(genere, originale, migliorata, LATO_PER_I_VOLTI)
        if prima is None or dopo is None:
            return {"fatto": False, "perde": perde}
        media, forti = quanto_cambia(prima, dopo)
        volti = None
        pelle = None
        if rilevatore is not None:
            facce = None
            try:
                facce = rilevatore.guarda(prima)
                volti = confronta_volti(rilevatore, prima, dopo, facce)
            except Exception as errore:                  # noqa: BLE001
                registro.avviso("miglioria.fedelta_volti_non_guardati",
                                motivo=registro.tipo_di(errore))
            if facce:
                try:
                    intera_prima, intera_dopo = _intere(genere, originale, migliorata)
                    if intera_prima is not None and intera_dopo is not None:
                        pelle = grana_che_resta(intera_prima, intera_dopo, facce)
                except Exception as errore:  # noqa: BLE001
                    registro.avviso("miglioria.fedelta_pelle_non_guardata",
                                    motivo=registro.tipo_di(errore))
        motivi = giudica(media, forti, volti, pelle)
        return {"fatto": True, "media": media, "forti": forti, "volti": volti,
                "pelle": pelle, "motivi": motivi, "perde": perde}
    except Exception as errore:                          # noqa: BLE001
        registro.avviso("miglioria.fedelta_non_misurata",
                        motivo=registro.tipo_di(errore))
        return {"fatto": False, "perde": perde}


def in_parole(testo: str | None) -> dict:
    try:
        esito = json.loads(testo) if testo else {}
    except ValueError:
        esito = {}
    motivi = esito.get("motivi") or []
    return {
        "misurata": bool(esito.get("fatto")),
        "sconsigliata": bool(motivi),
        "motivi": [PAROLE[m] for m in motivi if m in PAROLE],
        "perde": [PERSE[m] for m in esito.get("perde") or [] if m in PERSE],
    }
