from __future__ import annotations

import hashlib
import io

LATO_PICCOLO = 256
DI_LATO = 0.42


def seme_di(*pezzi) -> int:
    testo = "|".join(str(p) for p in pezzi)
    return int(hashlib.sha256(testo.encode()).hexdigest()[:8], 16)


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


def _di_lato(immagine, seme: int):
    import numpy
    from PIL import Image

    larga, alta = immagine.size
    stretto = DI_LATO * alta / 2
    if numpy.random.default_rng(seme).integers(0, 2):
        dove = [(0, 0), (larga, stretto), (larga, alta - stretto), (0, alta)]
    else:
        dove = [(0, stretto), (larga, 0), (larga, alta), (0, alta - stretto)]
    da = [(0, 0), (larga, 0), (larga, alta), (0, alta)]
    righe = []
    for (x, y), (u, v) in zip(dove, da, strict=True):
        righe.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        righe.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    valori = numpy.linalg.solve(numpy.asarray(righe, dtype=float),
                                numpy.asarray([c for p in da for c in p], dtype=float))
    return immagine.transform((larga, alta), Image.Transform.PERSPECTIVE,
                              tuple(float(v) for v in valori), Image.Resampling.BICUBIC,
                              fillcolor=(0, 0, 0))


def coperte_di(riquadri, larga: int, alta: int, seme: int) -> list[tuple[int, int, int, int]]:
    import numpy

    caso = numpy.random.default_rng(seme)
    scelti = [r for r in riquadri or () if r[2] > 0 and r[3] > 0]
    if not scelti:
        x = float(caso.uniform(0.1, 0.55))
        y = float(caso.uniform(0.1, 0.45))
        scelti = [(x, y, 0.35, 0.45)]
    fuori = []
    for x, y, w, h in scelti:
        if caso.integers(0, 2):
            x0, x1 = x, x + w / 2
        else:
            x0, x1 = x + w / 2, x + w
        fuori.append((int(x0 * larga), int(y * alta), int(x1 * larga), int((y + h) * alta)))
    return fuori


def rovina(immagine, condizione: str, seme: int, coperte=(), lato_piccolo: int = LATO_PICCOLO):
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
        scala = lato_piccolo / max(immagine.size)
        return immagine.resize((max(16, round(immagine.width * scala)),
                                max(16, round(immagine.height * scala))), Image.BILINEAR)
    if condizione == "coperto":
        coperta = immagine.copy()
        disegno = ImageDraw.Draw(coperta)
        for riquadro in coperte:
            disegno.rectangle(riquadro, fill=(40, 38, 35))
        return coperta
    if condizione == "di_lato":
        return _di_lato(immagine, seme)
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
