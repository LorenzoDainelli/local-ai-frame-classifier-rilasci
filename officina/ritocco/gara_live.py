from __future__ import annotations

from pathlib import Path

from PIL import Image, UnidentifiedImageError

from officina import registro
from officina.descrittori import vettori
from officina.ritocco import gara_raccolta, togliere

CARTELLA = "live"
MARGINE = 0.15


def _nome(giro: str, chi: str, numero: int) -> str:
    return f"{giro}-{chi}-{int(numero)}.png"


def tieni(cartella: Path, clip: str, giro: str, chi: str, numero: int, messo, buco) -> None:
    numpy = vettori.numpy_o_spiega()
    x0, y0, x1, y1 = togliere.riquadro(buco, MARGINE)
    dove = Path(cartella) / CARTELLA / clip
    dove.mkdir(parents=True, exist_ok=True)
    ritaglio = Image.fromarray(numpy.ascontiguousarray(messo[y0:y1, x0:x1]), "RGB")
    forma = buco[y0:y1, x0:x1].astype(numpy.uint8) * 255
    ritaglio.putalpha(Image.fromarray(forma, "L"))
    verso = dove / _nome(giro, chi, numero)
    parziale = verso.with_name(verso.name + ".parziale")
    ritaglio.save(parziale, format="PNG", compress_level=1)
    parziale.replace(verso)


def _leggi(percorso: Path):
    numpy = vettori.numpy_o_spiega()
    with Image.open(percorso) as aperta:
        return numpy.asarray(aperta.convert("RGBA")).astype(numpy.float32)


def salto(foto: Path, video: Path) -> float | None:
    numpy = vettori.numpy_o_spiega()
    try:
        prima, dopo = _leggi(foto), _leggi(video)
    except (OSError, UnidentifiedImageError):
        registro.avviso("gara_live.pezzo_illeggibile")
        return None
    if prima.shape != dopo.shape:
        return None
    dentro = prima[..., 3] > 0
    if not dentro.any():
        return None
    return float(numpy.abs(prima[..., :3] - dopo[..., :3])[dentro].mean())


def _salto_della_clip(cartella: Path, clip: str, foto: str, video: str) -> float | None:
    dove = Path(cartella) / CARTELLA / clip
    visti = []
    for una in sorted(dove.glob(_nome("foto", foto, 0).replace("-0.png", "-*.png"))):
        altra = dove / una.name.replace(f"foto-{foto}-", f"video-{video}-", 1)
        quanto = salto(una, altra) if altra.is_file() else None
        if quanto is None:
            return None
        visti.append(quanto)
    return sum(visti) / len(visti) if visti else None


def _riga(foto: str, video: str, clip: dict, quali: list[str]) -> dict | None:
    if not quali:
        return None
    voti = [clip[nome] for nome in quali]
    return {"foto": foto, "video": video, "quante": len(voti),
            "resta": round(sum(voto["resta"] for voto in voti) / len(voti), 3),
            "tremola": round(sum(voto["tremola"] for voto in voti) / len(voti), 3),
            "salto": round(sum(voto["salto"] for voto in voti) / len(voti), 2)}


def classifica(cartella: Path, voti_foto: dict, voti_video: dict,
               primi_foto: list[str], primi_video: list[str]) -> list[dict]:
    coppie: dict[tuple[str, str], dict] = {}
    for foto in primi_foto:
        for video in primi_video:
            fatte_foto, fatte_video = voti_foto[foto]["clip"], voti_video[video]["clip"]
            clip = {}
            for nome in sorted(set(fatte_foto) & set(fatte_video)):
                quanto = _salto_della_clip(cartella, nome, foto, video)
                if quanto is not None:
                    clip[nome] = {
                        "salto": quanto, "tremola": bool(fatte_video[nome]["tremola"]),
                        "resta": bool(fatte_foto[nome]["resta"] or fatte_video[nome]["resta"])}
            if clip:
                coppie[foto, video] = clip
    comuni = sorted(set.intersection(*map(set, coppie.values()))) if coppie else []
    if not comuni:
        return []
    difficili = [nome for nome in comuni if gara_raccolta.difficile(nome)]
    righe = [{**_riga(foto, video, clip, comuni),
              "difficili": _riga(foto, video, clip, difficili)}
             for (foto, video), clip in coppie.items()]
    return sorted(righe, key=_ordine)


def _ordine(riga: dict) -> tuple:
    conta = riga["difficili"] or riga
    return conta["resta"], conta["tremola"], conta["salto"], riga["foto"], riga["video"]
