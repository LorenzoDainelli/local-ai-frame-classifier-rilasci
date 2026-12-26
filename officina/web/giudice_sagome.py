from __future__ import annotations

import statistics

TUA = "risposta"
TROVATA = "trovata"
INCERTO = "incerto"
VERSIONE = "1"
LATO = 960
D_ACCORDO = 0.9
CAMPIONI = 60
PEZZO_MINIMO = 24
CASELLE = 12
DECISO = 0.5
VOTANO = 0.3
SEPARATI = 0.65
DENTRO = 0.65
FUORI = 0.35
RARO = 5
STACCO = 1.3
AFFIDABILE = 0.8
QUANTI = 12


def _tela(dati: bytes, larga: int, alta: int):
    import cv2

    from officina.ritocco import maschere

    aperta = maschere.apri(dati) if dati else None
    if aperta is None:
        return None
    piena = maschere.intera(aperta).astype("uint8") * 255
    if piena.shape != (alta, larga):
        piena = cv2.resize(piena, (larga, alta), interpolation=cv2.INTER_AREA)
    return piena >= 128


def _disco(raggio: int):
    import cv2

    lato = 2 * max(1, int(raggio)) + 1
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (lato, lato))


def _cresci(maschera, raggio: int):
    import cv2

    return cv2.dilate(maschera.astype("uint8"), _disco(raggio)).astype(bool)


def _stringi(maschera, raggio: int):
    import cv2

    return cv2.erode(maschera.astype("uint8"), _disco(raggio)).astype(bool)


def prepara(immagine):
    import cv2
    import numpy

    larga, alta = immagine.size
    quanto = min(1.0, LATO / max(larga, alta))
    piena = numpy.asarray(immagine.convert("RGB"))
    if quanto < 1.0:
        piena = cv2.resize(piena, (max(1, round(larga * quanto)), max(1, round(alta * quanto))),
                           interpolation=cv2.INTER_AREA)
    lab = cv2.GaussianBlur(cv2.cvtColor(piena, cv2.COLOR_RGB2LAB), (0, 0), 1.0)
    reale = lab.astype(numpy.float32)
    pendenza = numpy.max([numpy.hypot(cv2.Sobel(reale[..., c], cv2.CV_32F, 1, 0),
                                      cv2.Sobel(reale[..., c], cv2.CV_32F, 0, 1))
                          for c in range(3)], axis=0)
    return lab, cv2.dilate(pendenza, numpy.ones((3, 3), numpy.uint8))


def _colori(lab, dove):
    passo = 256 / CASELLE
    scelti = (lab[dove] / passo).astype(int)
    return scelti[:, 0] * CASELLE * CASELLE + scelti[:, 1] * CASELLE + scelti[:, 2]


def _quanti_per_colore(colori):
    import cv2
    import numpy

    conto = numpy.bincount(colori, minlength=CASELLE ** 3).astype(numpy.float32)
    cubo = conto.reshape(CASELLE, CASELLE, CASELLE)
    nucleo = numpy.array([0.25, 0.5, 0.25], numpy.float32)
    for asse in range(3):
        girato = numpy.ascontiguousarray(numpy.moveaxis(cubo, asse, 0)).reshape(CASELLE, -1)
        girato = cv2.filter2D(girato, -1, nucleo[:, None], borderType=cv2.BORDER_CONSTANT)
        cubo = numpy.moveaxis(girato.reshape(CASELLE, CASELLE, CASELLE), 0, asse)
    return cubo.reshape(-1) / max(1, colori.size)


def _che_colore_ha(lab, pezzo, dentro, fuori) -> float | None:
    import numpy

    di_dentro, di_fuori = _colori(lab, dentro), _colori(lab, fuori)
    if min(di_dentro.size, di_fuori.size) < PEZZO_MINIMO:
        return None
    base = 1.0 / CASELLE ** 3
    qui, la = _quanti_per_colore(di_dentro), _quanti_per_colore(di_fuori)
    voto = numpy.log((qui + base) / (la + base))
    if (float((voto[di_dentro] > 0).mean()) + float((voto[di_fuori] < 0).mean())) / 2 < SEPARATI:
        return None
    colori = _colori(lab, pezzo)
    voti = voto[colori]
    come_dentro = qui[colori] >= numpy.percentile(qui[di_dentro], RARO)
    come_fuori = la[colori] >= numpy.percentile(la[di_fuori], RARO)
    si, no = (int(((voti > DECISO) & come_dentro).sum()),
              int(((voti < -DECISO) & come_fuori).sum()))
    if si + no < VOTANO * voti.size:
        return None
    return si / (si + no)


def _bordo(pendenza, maschera, vicino) -> float | None:
    contorno = maschera & ~_stringi(maschera, 1) & vicino
    return float(pendenza[contorno].mean()) if contorno.sum() >= 8 else None


def confronta(pronta, risposta, trovata) -> dict | None:
    lab, pendenza = pronta
    comune, insieme = risposta & trovata, risposta | trovata
    if not comune.any():
        return None
    di_piu = _cresci(_stringi(trovata & ~risposta, 1), 1) & trovata & ~risposta
    di_meno = _cresci(_stringi(risposta & ~trovata, 1), 1) & risposta & ~trovata
    troppo = di_piu.sum() >= di_meno.sum()
    pezzo = di_piu if troppo else di_meno
    if pezzo.sum() < PEZZO_MINIMO:
        return None
    attorno = _cresci(pezzo, max(12, round(0.15 * float(risposta.sum()) ** 0.5)))
    colore = _che_colore_ha(lab, pezzo, _stringi(comune, 2) & attorno,
                            ~_cresci(insieme, 3) & attorno)
    vicino = _cresci(pezzo, 2)
    larga, stretta = (trovata, risposta) if troppo else (risposta, trovata)
    della_larga, della_stretta = (_bordo(pendenza, larga, vicino),
                                  _bordo(pendenza, stretta, vicino))
    chi = INCERTO
    if colore is not None and della_larga is not None and della_stretta is not None:
        if colore >= DENTRO and della_larga >= STACCO * della_stretta:
            chi = TROVATA if troppo else TUA
        elif colore <= FUORI and della_stretta >= STACCO * della_larga:
            chi = TUA if troppo else TROVATA
    return {"chi": chi, "troppo": bool(troppo),
            "quanto": round(float(pezzo.sum()) / float(risposta.sum()), 4),
            "colore": None if colore is None else round(colore, 3)}


def giudica(immagine, risposta: bytes, trovata: bytes, pronta=None) -> dict | None:
    pronta = pronta or prepara(immagine)
    alta, larga = pronta[1].shape
    una, altra = _tela(risposta, larga, alta), _tela(trovata, larga, alta)
    if una is None or altra is None or not una.any() or not altra.any():
        return None
    return confronta(pronta, una, altra)


def allo_specchio(pronta, sagoma: bytes) -> list[bool | None]:
    alta, larga = pronta[1].shape
    vera = _tela(sagoma, larga, alta)
    if vera is None or not vera.any():
        return []
    raggio = max(2, round(0.07 * float(vera.sum()) ** 0.5))
    fuori: list[bool | None] = []
    for risposta, trovata, giusta in ((vera, _cresci(vera, raggio), TUA),
                                      (_stringi(vera, raggio), vera, TROVATA)):
        voto = confronta(pronta, risposta, trovata) if risposta.any() else None
        if voto:
            fuori.append(None if voto["chi"] == INCERTO else voto["chi"] == giusta)
    return fuori


def affidabile(prova: dict | None) -> bool:
    detti = (prova or {}).get("giusti", 0) + (prova or {}).get("sbagliati", 0)
    return detti >= 20 and prova["giusti"] / detti >= AFFIDABILE


def conta_lo_specchio(voti: list) -> dict:
    return {"giusti": sum(1 for v in voti if v is True),
            "sbagliati": sum(1 for v in voti if v is False),
            "incerti": sum(1 for v in voti if v is None)}


def riassumi(voti: dict[int, dict], quali) -> dict | None:
    scelti = [voti[f] for f in quali if f in voti]
    if not scelti:
        return None
    tutto = sum(v["quanto"] for v in scelti) or 1.0
    return {"giudicati": len(scelti),
            **{chi: sum(1 for v in scelti if v["chi"] == chi) for chi in (TUA, TROVATA, INCERTO)},
            **{f"peso_{chi}": round(sum(v["quanto"] for v in scelti if v["chi"] == chi) / tutto, 4)
               for chi in (TUA, TROVATA, INCERTO)}}


def tratti(voti: dict[int, dict], chi: str, lontani: int = 3) -> list[list]:
    gruppi: list[list[int]] = []
    for f in sorted(f for f, v in voti.items() if v["chi"] == chi):
        if gruppi and f - gruppi[-1][-1] <= lontani:
            gruppi[-1].append(f)
        else:
            gruppi.append([f])
    pesati = [[g[0], g[-1], len(g), round(statistics.fmean(voti[f]["quanto"] for f in g), 4)]
              for g in gruppi]
    return sorted(pesati, key=lambda g: (-g[2] * g[3], g[0]))[:QUANTI]
