from __future__ import annotations

from officina.descrittori import vettori

LATO = 960
LISCIO = 3.0
FORTE = 24.0
DEBOLE = 12.0
SCHIARISCE = DEBOLE / 3
SFONDO_UGUALE = 6.0
QUANTA_PARTE = 80
VICINO = 9
LONTANO = 21
INTORNO = 15
SFONDO_MINIMO = 0.1
PUNTI_MINIMI = 300
SFUMA_AI_LATI = 24


def _allarga(cv2, numpy, dove, quanto: int):
    return cv2.dilate(dove.astype(numpy.uint8), numpy.ones((quanto, quanto))).astype(bool)


def segui(rifatto, originale, buco):
    import cv2

    numpy = vettori.numpy_o_spiega()
    niente = numpy.zeros(buco.shape, dtype=bool)
    alta, larga = buco.shape
    scala = min(1.0, LATO / max(alta, larga))
    misura = (max(1, round(larga * scala)), max(1, round(alta * scala)))
    piccolo = cv2.resize(buco.astype(numpy.uint8), misura,
                         interpolation=cv2.INTER_NEAREST).astype(bool)

    def liscia(pixel):
        ridotti = cv2.resize(pixel, misura, interpolation=cv2.INTER_AREA)
        return cv2.GaussianBlur(ridotti.astype(numpy.float32), (0, 0), LISCIO)

    diverso = liscia(rifatto) - liscia(originale)
    fuori = ~_allarga(cv2, numpy, piccolo, LONTANO)
    if fuori.sum() < PUNTI_MINIMI:
        return niente
    diverso -= numpy.median(diverso[fuori], axis=0)
    schiarito = numpy.where(diverso.min(axis=2) > SCHIARISCE, diverso.max(axis=2), 0.0)
    basso = ((schiarito > DEBOLE) | piccolo).astype(numpy.uint8)
    quanti, pezzi = cv2.connectedComponents(basso, connectivity=8)
    vicino = _allarga(cv2, numpy, piccolo, VICINO)
    toccano = numpy.unique(pezzi[vicino & (basso > 0)])
    forti = numpy.unique(pezzi[(schiarito > FORTE) & ~vicino])
    buoni = numpy.zeros(quanti, dtype=bool)
    buoni[numpy.intersect1d(toccano, forti)] = True
    buoni[0] = False
    ombra = buoni[pezzi] & ~piccolo
    sfondo = fuori & ~_allarga(cv2, numpy, ombra, INTORNO)
    if (not ombra.any() or sfondo.sum() < max(PUNTI_MINIMI, SFONDO_MINIMO * piccolo.size)
            or numpy.percentile(numpy.abs(diverso).max(axis=2)[sfondo],
                                QUANTA_PARTE) > SFONDO_UGUALE):
        return niente
    return cv2.resize(ombra.astype(numpy.uint8), (larga, alta),
                      interpolation=cv2.INTER_NEAREST).astype(bool)


def sfuma_ai_lati(alfa, lati: tuple[bool, bool, bool, bool]):
    numpy = vettori.numpy_o_spiega()
    alta, larga = alfa.shape
    colonne, righe = numpy.arange(larga), numpy.arange(alta)
    peso_x = numpy.full(larga, float(SFUMA_AI_LATI))
    peso_y = numpy.full(alta, float(SFUMA_AI_LATI))
    sinistra, sopra, destra, sotto = lati
    if sinistra:
        peso_x = numpy.minimum(peso_x, colonne)
    if destra:
        peso_x = numpy.minimum(peso_x, larga - 1 - colonne)
    if sopra:
        peso_y = numpy.minimum(peso_y, righe)
    if sotto:
        peso_y = numpy.minimum(peso_y, alta - 1 - righe)
    return alfa * (numpy.minimum(peso_x[None, :], peso_y[:, None]) / SFUMA_AI_LATI)
