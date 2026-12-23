from __future__ import annotations

from dataclasses import dataclass

from PIL import Image

from officina.descrittori import vettori
from officina.ritocco import maschere

LATO = 256
SCALE = tuple(round(0.85 + passo * 0.01, 2) for passo in range(41))
CANDIDATI = 3
SOMIGLIA_ABBASTANZA = 0.6
DISTACCO = 0.05


@dataclass(frozen=True)
class Allineamento:

    fotogramma: int
    scala: float
    dx: float
    dy: float
    somiglianza: float
    taglio: tuple[float, float, float, float]
    larghezza: int
    altezza: int
    specchiato: bool = False
    distacco: float = 1.0

    @property
    def sicuro(self) -> bool:
        return self.somiglianza >= SOMIGLIA_ABBASTANZA and self.distacco >= DISTACCO


def taglio_al_formato(larghezza: int, altezza: int, formato: float) -> tuple[float, float,
                                                                                 float, float]:
    proprio = larghezza / altezza
    if proprio > formato:
        larga = formato / proprio
        return (1 - larga) / 2, 0.0, larga, 1.0
    alta = proprio / formato
    return 0.0, (1 - alta) / 2, 1.0, alta


def _grigio(immagine: Image.Image, larghezza: int, altezza: int, taglio=None):
    numpy = vettori.numpy_o_spiega()
    grigia = immagine.convert("L")
    if taglio is not None:
        x0, y0, larga, alta = taglio
        w, h = grigia.size
        grigia = grigia.crop((round(x0 * w), round(y0 * h), round((x0 + larga) * w),
                              round((y0 + alta) * h)))
    return numpy.asarray(grigia.resize((larghezza, altezza), Image.BILINEAR), dtype=numpy.float64)


def _scalata(foto, scala: float):
    numpy = vettori.numpy_o_spiega()
    alta, larga = foto.shape
    cx, cy = (larga - 1) / 2, (alta - 1) / 2
    immagine = Image.fromarray(foto.astype(numpy.float32), mode="F")
    girata = immagine.transform((larga, alta), Image.AFFINE,
                                (1 / scala, 0, cx - cx / scala, 0, 1 / scala, cy - cy / scala),
                                resample=Image.BILINEAR, fillcolor=float(foto.mean()))
    return numpy.asarray(girata, dtype=numpy.float64)


def _finestra(alta: int, larga: int):
    numpy = vettori.numpy_o_spiega()
    return numpy.outer(numpy.hanning(alta), numpy.hanning(larga))


def _normale(immagine):
    numpy = vettori.numpy_o_spiega()
    centrata = immagine - immagine.mean()
    scarto = centrata.std()
    return centrata / scarto if scarto > 1e-9 else numpy.zeros_like(centrata)


def _parabola(meno: float, zero: float, piu: float) -> float:
    giu = meno - 2 * zero + piu
    if giu >= 0:
        return 0.0
    return max(-0.5, min(0.5, 0.5 * (meno - piu) / giu))


def spostamento(fotogramma, foto) -> tuple[float, float]:
    numpy = vettori.numpy_o_spiega()
    finestra = _finestra(*fotogramma.shape)
    a = numpy.fft.fft2(_normale(fotogramma) * finestra)
    b = numpy.fft.fft2(_normale(foto) * finestra)
    incrocio = a * numpy.conj(b)
    incrocio /= numpy.abs(incrocio) + 1e-12
    superficie = numpy.real(numpy.fft.ifft2(incrocio))
    alta, larga = superficie.shape
    y, x = numpy.unravel_index(int(numpy.argmax(superficie)), superficie.shape)
    fine_x = _parabola(superficie[y, (x - 1) % larga], superficie[y, x],
                       superficie[y, (x + 1) % larga])
    fine_y = _parabola(superficie[(y - 1) % alta, x], superficie[y, x],
                       superficie[(y + 1) % alta, x])
    dx = x if x <= larga // 2 else x - larga
    dy = y if y <= alta // 2 else y - alta
    return dx + fine_x, dy + fine_y


def somiglianza(fotogramma, foto, dx: float, dy: float) -> float:
    numpy = vettori.numpy_o_spiega()
    alta, larga = fotogramma.shape
    sx, sy = round(float(dx)), round(float(dy))
    if abs(sx) >= larga // 2 or abs(sy) >= alta // 2:
        return -1.0
    a = fotogramma[max(0, sy):alta + min(0, sy), max(0, sx):larga + min(0, sx)]
    b = foto[max(0, -sy):alta + min(0, -sy), max(0, -sx):larga + min(0, -sx)]
    a, b = _normale(a), _normale(b)
    return float(numpy.mean(a * b))


def _prova(fotogramma, foto, scala: float) -> tuple[float, float, float]:
    scalata = _scalata(foto, scala) if scala != 1 else foto
    dx, dy = spostamento(fotogramma, scalata)
    return somiglianza(fotogramma, scalata, dx, dy), dx, dy


def allinea(foto: Image.Image, fotogrammi: dict[int, Image.Image]) -> Allineamento | None:
    if not fotogrammi:
        return None
    primo = next(iter(fotogrammi.values()))
    formato = primo.width / primo.height
    larga = LATO if formato >= 1 else max(16, round(LATO * formato))
    alta = max(16, round(larga / formato))
    taglio = taglio_al_formato(foto.width, foto.height, formato)
    piccola = _grigio(foto, larga, alta, taglio)
    grigi = {numero: _grigio(immagine, larga, alta) for numero, immagine in fotogrammi.items()
             if immagine is not None}
    if not grigi:
        return None
    dritto = _il_migliore(grigi, piccola)
    girato = _il_migliore({numero: grigio[:, ::-1] for numero, grigio in grigi.items()}, piccola)
    specchiato = girato[0] > dritto[0]
    punti, numero, scala, dx, dy = girato if specchiato else dritto
    return Allineamento(numero, scala, dx, dy, punti, taglio, larga, alta, specchiato,
                        abs(girato[0] - dritto[0]))


def _il_migliore(grigi: dict, piccola) -> tuple[float, int, float, float, float]:
    primi = sorted(grigi, key=lambda numero: -_prova(grigi[numero], piccola, 1.0)[0])
    migliore = None
    for numero in primi[:CANDIDATI]:
        for scala in SCALE:
            punti, dx, dy = _prova(grigi[numero], piccola, scala)
            if migliore is None or punti > migliore[0]:
                migliore = (punti, numero, scala, dx, dy)
    return migliore


def trasforma(pezzo: maschere.Pezzo, allineamento: Allineamento, larghezza: int, altezza: int):
    numpy = vettori.numpy_o_spiega()
    x0, y0, larga, alta = allineamento.taglio
    w, h = allineamento.larghezza, allineamento.altezza

    def indici(quanti: int, piccolo: int, spostato: float, inizio: float, parte: float,
               lato_maschera: int, dove: int, lato_pezzo: int):
        centro = (piccolo - 1) / 2
        punti = (numpy.arange(quanti) + 0.5) * piccolo / quanti - 0.5
        nella_foto = ((punti - spostato) - centro) / allineamento.scala + centro
        normale = inizio + (nella_foto + 0.5) / piccolo * parte
        nella_maschera = numpy.floor(normale * lato_maschera).astype(numpy.int64) - dove
        valido = (nella_maschera >= 0) & (nella_maschera < lato_pezzo)
        return numpy.clip(nella_maschera, 0, max(0, lato_pezzo - 1)), valido

    alta_p, larga_p = pezzo.maschera.shape
    colonne, colonne_ok = indici(larghezza, w, allineamento.dx, x0, larga, pezzo.larghezza,
                                 pezzo.x, larga_p)
    righe, righe_ok = indici(altezza, h, allineamento.dy, y0, alta, pezzo.altezza, pezzo.y,
                             alta_p)
    fuori = pezzo.maschera[righe[:, None], colonne[None, :]]
    fatta = fuori & righe_ok[:, None] & colonne_ok[None, :]
    return fatta[:, ::-1] if allineamento.specchiato else fatta
