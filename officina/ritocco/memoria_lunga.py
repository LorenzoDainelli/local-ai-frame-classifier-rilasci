from __future__ import annotations

import copy
import hashlib
import math
from collections.abc import Callable
from dataclasses import dataclass

LATO_DI_SAM = 1008
PASSO_DI_SAM = 14
CANALI = 256
TENUTI_PER_GUIDA = 4
DI_PASSAGGIO_PER_GUIDA = 8
BYTE_AL_PEGGIO = 4
CANALI_DELLA_VISTA = 1024
ALLARGA_LA_VISTA = 4.625
VIVI_NELLA_VISTA = 1 + 1 + ALLARGA_LA_VISTA + 1
SCALE_DEL_COLLO = (4.0, 2.0, 1.0)
TENUTI = 32
GUIDE_VICINE = 3
BLOCCO = 100
FINESTRA = BLOCCO // 2
DISTANZA = 6
TROPPO_DIVERSA = 4.0
SICURA = 0.5

LONTANE = "lontane"
IMPARATI = "imparati"
DESCRITTORE = "descrittore"


def griglia_di_sam() -> int:
    return (LATO_DI_SAM // PASSO_DI_SAM) ** 2


def costo_di_una_guida() -> int:
    return griglia_di_sam() * CANALI * (TENUTI_PER_GUIDA + DI_PASSAGGIO_PER_GUIDA) * BYTE_AL_PEGGIO


def tenuta_di_un_fotogramma() -> int:
    return griglia_di_sam() * CANALI * TENUTI_PER_GUIDA * BYTE_AL_PEGGIO


def riserva_della_vista() -> int:
    lato = LATO_DI_SAM // PASSO_DI_SAM
    blocchi = griglia_di_sam() * CANALI_DELLA_VISTA * VIVI_NELLA_VISTA
    collo = sum((lato * scala) ** 2 for scala in SCALE_DEL_COLLO) * CANALI
    return int((blocchi + collo) * BYTE_AL_PEGGIO)


def riagganci_al_massimo() -> int:
    return math.ceil(BLOCCO / TENUTI)


def fotogrammi_dello_stato() -> int:
    return 2 * TENUTI + 2 + GUIDE_VICINE + 1 + riagganci_al_massimo()


def riserva(oggetti: int) -> int:
    return fotogrammi_dello_stato() * tenuta_di_un_fotogramma() * max(1, int(oggetti)) \
        + riserva_della_vista()


def quante_ci_stanno(libera: int | None, oggetti: int) -> int:
    if libera is None or libera <= 0:
        return 0
    resta = int(libera) - riserva(oggetti)
    if resta <= 0:
        return 0
    return resta // (costo_di_una_guida() * max(1, int(oggetti)))


def simili(una, altra) -> float:
    from officina.descrittori import vettori

    numpy = vettori.numpy_o_spiega()
    a = numpy.asarray(una, dtype=numpy.float64).reshape(-1)
    b = numpy.asarray(altra, dtype=numpy.float64).reshape(-1)
    norma = float(numpy.linalg.norm(a) * numpy.linalg.norm(b))
    if a.shape != b.shape or norma <= 0 or not math.isfinite(norma):
        return -1.0
    return float(a @ b) / norma


def candidate(fotogrammi, da: int, inizio: int, fine: int, vicine) -> list[int]:
    vicine = {int(f) for f in vicine}
    basso, alto = min(inizio, da), max(fine, da)
    return sorted(int(f) for f in fotogrammi
                  if abs(int(f) - da) > FINESTRA and int(f) not in vicine
                  and not basso <= int(f) <= alto)


def scegli_lontane(impronte: dict, da: int, punto: int, candidati: list[int],
                   quante: int) -> list[int]:
    if quante <= 0 or punto not in impronte or da not in impronte:
        return []
    base = simili(impronte[da], impronte[punto])
    voti = [(simili(impronte[f], impronte[punto]), f) for f in candidati if f in impronte]
    ordine = sorted(((voto, f) for voto, f in voti if voto > base), key=lambda v: (-v[0], v[1]))
    prese: list[int] = []
    for _, f in ordine:
        if len(prese) == quante:
            break
        if all(abs(f - altra) >= DISTANZA for altra in prese):
            prese.append(f)
    return prese


def riquadro_della_maschera(maschera) -> tuple[float, float, float, float] | None:
    from officina.descrittori import vettori

    numpy = vettori.numpy_o_spiega()
    piena = numpy.asarray(maschera, dtype=bool)
    if piena.ndim != 2 or not piena.any():
        return None
    righe = numpy.flatnonzero(piena.any(axis=1))
    colonne = numpy.flatnonzero(piena.any(axis=0))
    alta, larga = piena.shape
    return (colonne[0] / larga, righe[0] / alta, (colonne[-1] + 1 - colonne[0]) / larga,
            (righe[-1] + 1 - righe[0]) / alta)


def fuori_misura(maschera, larga: float | None, alta: float | None) -> bool:
    if not larga or not alta:
        return False
    riquadro = riquadro_della_maschera(maschera)
    if riquadro is None:
        return False
    rapporto = (riquadro[2] * riquadro[3]) / (float(larga) * float(alta))
    return rapporto > TROPPO_DIVERSA or rapporto < 1.0 / TROPPO_DIVERSA


def persa(maschera, sicurezza: float) -> bool:
    from officina.descrittori import vettori

    numpy = vettori.numpy_o_spiega()
    return sicurezza < SICURA or not numpy.asarray(maschera, dtype=bool).any()


def lontano_da(indice: int, fissi) -> bool:
    return all(abs(int(indice) - int(f)) > TENUTI for f in fissi)


def in_angoli(riquadro) -> tuple[float, float, float, float] | None:
    x, y, w, h = (float(v) for v in riquadro)
    x1, y1 = max(0.0, x), max(0.0, y)
    x2, y2 = min(1.0, x + w), min(1.0, y + h)
    if x2 <= x1 or y2 <= y1:
        return None
    return (x1, y1, x2, y2)


@dataclass
class Imparato:
    pesi: bytes
    soglia: float
    larga: float | None = None
    alta: float | None = None


def imparato_da(voce) -> Imparato | None:
    if not isinstance(voce, dict):
        return None
    try:
        soglia = float(voce["soglia"])
        larga = float(voce["larga"]) if voce.get("larga") is not None else None
        alta = float(voce["alta"]) if voce.get("alta") is not None else None
    except (KeyError, TypeError, ValueError):
        return None
    pesi = voce.get("pesi")
    if not isinstance(pesi, (bytes, bytearray)) or not 0.0 < soglia < 1.0:
        return None
    if (larga is None) != (alta is None):
        return None
    if larga is not None and not (0.0 < larga <= 1.0 and 0.0 < alta <= 1.0):
        return None
    return Imparato(bytes(pesi), soglia, larga, alta)


class Aiuto:

    def __init__(self, filmato, opzioni: dict, apri_descrittore: Callable[[str], tuple],
                 libera: Callable[[], int | None], ricordo: dict | None = None):
        self.filmato = filmato
        self.opzioni = dict(opzioni or {})
        self._apri = apri_descrittore
        self._libera = libera
        self._ricordo = ricordo if ricordo is not None else {}
        self._casa: dict = {"descrittore": None, "carta": None}
        self._modelli: dict = {}
        self.imparati = {chi: imparato
                         for chi, voce in (self.opzioni.get(IMPARATI) or {}).items()
                         if (imparato := imparato_da(voce)) is not None}
        self.riagganci = 0
        self.lontane_date = 0

    @property
    def con_lontane(self) -> bool:
        return bool(self.opzioni.get(LONTANE)) and bool(self.opzioni.get(DESCRITTORE))

    @property
    def con_imparati(self) -> bool:
        return bool(self.imparati) and bool(self.opzioni.get(DESCRITTORE))

    def acceso(self) -> bool:
        return self.con_lontane or self.con_imparati

    def _strumenti(self):
        if self._casa["descrittore"] is None:
            descrittore, carta = self._apri(str(self.opzioni[DESCRITTORE]))
            descrittore.apri()
            self._casa.update(descrittore=descrittore, carta=carta)
        return self._casa["descrittore"], self._casa["carta"]

    def chiudi(self) -> None:
        descrittore = self._casa["descrittore"]
        self._casa.update(descrittore=None, carta=None)
        if descrittore is not None:
            descrittore.chiudi()

    def segno(self) -> str:
        somma = hashlib.sha256(repr((self.con_lontane, self.opzioni.get(DESCRITTORE),
                                     sorted(map(repr, self.imparati)))).encode("utf-8"))
        for chi in sorted(self.imparati, key=repr):
            imparato = self.imparati[chi]
            somma.update(repr((chi, imparato.soglia, imparato.larga, imparato.alta)).encode())
            somma.update(imparato.pesi)
        return somma.hexdigest()

    def per_oggetti(self, quali: dict) -> Aiuto:
        copia = copy.copy(self)
        copia.imparati = {int(oggetto): self.imparati[quale] for oggetto, quale in quali.items()
                          if quale in self.imparati}
        copia._modelli = {}
        return copia

    def _impronte(self, fotogrammi) -> dict:
        from officina.descrittori import vettori

        numpy = vettori.numpy_o_spiega()
        mancano = [int(f) for f in fotogrammi if int(f) not in self._ricordo]
        if mancano:
            descrittore, _ = self._strumenti()
            for f in mancano:
                numeri = descrittore.descrivi([self.filmato.quadro(f)])
                if numeri:
                    self._ricordo[f] = numpy.asarray(numeri[0], dtype=numpy.float32)
        return {int(f): self._ricordo[int(f)] for f in fotogrammi if int(f) in self._ricordo}

    def lontane(self, scelte_per: dict, da: int, inizio: int, fine: int, indietro: bool,
                vicine) -> list[tuple]:
        if not self.con_lontane:
            return []
        con_maschera: dict[int, list] = {}
        for oggetto, scelte in scelte_per.items():
            for f, maschera in scelte.items():
                if maschera is not None:
                    con_maschera.setdefault(int(f), []).append((int(oggetto), maschera))
        candidati = candidate(con_maschera, da, inizio, fine, vicine)
        if not candidati:
            return []
        quante = quante_ci_stanno(self._libera(), len(scelte_per))
        if quante <= 0:
            return []
        punto = inizio if indietro else fine
        impronte = self._impronte([da, punto, *candidati])
        prese = scegli_lontane(impronte, da, punto, candidati, quante)
        self.lontane_date += len(prese)
        return [(oggetto, f, maschera) for f in sorted(prese)
                for oggetto, maschera in con_maschera[f]]

    def _modello(self, chi: int):
        from officina.corpi import oggetti_imparati as imp

        if chi not in self._modelli:
            _, carta = self._strumenti()
            self._modelli[chi] = imp.leggi_i_pesi(self.imparati[chi].pesi,
                                                  getattr(carta, "dimensione", None))
        return self._modelli[chi]

    def serve(self, chi: int, maschera, sicurezza: float) -> bool:
        imparato = self.imparati.get(chi)
        if imparato is None or not self.con_imparati:
            return False
        return persa(maschera, sicurezza) or fuori_misura(maschera, imparato.larga, imparato.alta)

    def riquadro(self, chi: int, indice: int) -> tuple | None:
        from officina.corpi import imparate
        from officina.corpi import oggetti_imparati as imp
        from officina.descrittori import griglia

        imparato = self.imparati.get(chi)
        if imparato is None:
            return None
        modello = self._modello(chi)
        if modello is None:
            return None
        descrittore, carta = self._strumenti()
        immagine = self.filmato.quadro(int(indice))
        impronte = imparate.impronte_delle_caselle(descrittore, carta, immagine)
        caselle = griglia.caselle(immagine.size[0], immagine.size[1], imparate.CASELLE)
        if getattr(impronte, "ndim", 0) != 2 or len(caselle) != len(impronte) \
                or impronte.shape[1] != len(modello.pesi):
            return None
        trovata = imparate.zona(modello.punteggi(impronte), caselle, imparato.soglia)
        if trovata is None:
            return None
        (cx, cy), regione, _ = trovata
        if imparato.larga is not None:
            regione = imp.in_cornice(cx, cy, imparato.larga, imparato.alta)
        return in_angoli(regione)


__all__ = ["Aiuto", "Imparato", "candidate", "costo_di_una_guida", "fuori_misura",
           "imparato_da", "in_angoli", "lontano_da", "persa", "quante_ci_stanno",
           "riquadro_della_maschera", "riserva", "scegli_lontane", "simili"]
