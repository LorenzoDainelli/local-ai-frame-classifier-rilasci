from __future__ import annotations

from dataclasses import dataclass

from officina.descrittori import vettori

FORZA = 1.0

PASSI = 300
ANDATURA = 0.35
INERZIA = 0.9


@dataclass
class Modello:

    pesi: object
    scarto: float
    esempi_si: int
    esempi_no: int
    forza: float = FORZA

    @property
    def esempi(self) -> int:
        return self.esempi_si + self.esempi_no

    def punteggi(self, tabella):
        numpy = vettori.numpy_o_spiega()
        return 1.0 / (1.0 + numpy.exp(-(tabella @ self.pesi + self.scarto)))

    def punteggio_di(self, impronta: bytes) -> float:
        numpy = vettori.numpy_o_spiega()
        riga = numpy.frombuffer(impronta, dtype="<f4")
        return float(self.punteggi(riga.reshape(1, -1))[0])


def addestra(tabella, risposte, forza: float = FORZA, passi: int = PASSI) -> Modello:
    numpy = vettori.numpy_o_spiega()
    tabella = numpy.asarray(tabella, dtype=numpy.float64)
    risposte = numpy.asarray(risposte, dtype=numpy.float64)
    quanti, larghezza = tabella.shape

    quanti_si = int(risposte.sum())
    quanti_no = quanti - quanti_si

    peso = numpy.where(risposte > 0.5,
                       quanti / (2.0 * max(quanti_si, 1)),
                       quanti / (2.0 * max(quanti_no, 1)))
    peso = peso / peso.sum()

    pesi = numpy.zeros(larghezza)
    scarto = 0.0
    spinta_pesi = numpy.zeros(larghezza)
    spinta_scarto = 0.0

    for _ in range(passi):
        previsione = 1.0 / (1.0 + numpy.exp(-(tabella @ pesi + scarto)))
        errore = (previsione - risposte) * peso
        pendenza_pesi = tabella.T @ errore + forza * pesi / max(quanti, 1)
        pendenza_scarto = float(errore.sum())

        spinta_pesi = INERZIA * spinta_pesi - ANDATURA * pendenza_pesi
        spinta_scarto = INERZIA * spinta_scarto - ANDATURA * pendenza_scarto
        pesi = pesi + spinta_pesi
        scarto = scarto + spinta_scarto

    return Modello(pesi=pesi, scarto=float(scarto), esempi_si=quanti_si,
                   esempi_no=quanti_no, forza=forza)



COLONNE_INSIEME = 192


@dataclass
class Gruppo:

    righe: object
    risposte: object
    maschere: object
    aggiunte: object = None
    risposte_aggiunte: object = None


def addestra_a_gruppi(comune, gruppi: list[Gruppo], forza: float = FORZA,
                      passi: int = PASSI) -> list[list[Modello | None]]:
    numpy = vettori.numpy_o_spiega()
    comune = numpy.asarray(comune, dtype=numpy.float64)
    fuori: list[list[Modello | None]] = []
    blocco: list[Gruppo] = []
    colonne = 0
    for gruppo in gruppi:
        quante = len(gruppo.maschere)
        if blocco and colonne + quante > COLONNE_INSIEME:
            fuori.extend(_un_blocco(numpy, comune, blocco, forza, passi))
            blocco, colonne = [], 0
        blocco.append(gruppo)
        colonne += quante
    if blocco:
        fuori.extend(_un_blocco(numpy, comune, blocco, forza, passi))
    return fuori


def _un_blocco(numpy, comune, blocco: list[Gruppo], forza: float, passi: int):
    quante_righe, larghezza = comune.shape
    inizi, colonne = [], 0
    for gruppo in blocco:
        inizi.append(colonne)
        colonne += len(gruppo.maschere)
    dentro = numpy.zeros((quante_righe, colonne))
    vere = numpy.zeros((quante_righe, colonne))
    aggiunte = []
    for gruppo, inizio in zip(blocco, inizi, strict=True):
        maschere = numpy.asarray(gruppo.maschere, dtype=bool)
        righe = numpy.asarray(gruppo.righe, dtype=numpy.int64)
        risposte = numpy.asarray(gruppo.risposte, dtype=numpy.float64)
        for k in range(len(maschere)):
            dentro[righe, inizio + k] = maschere[k, :len(righe)]
            vere[righe, inizio + k] = risposte
        if gruppo.aggiunte is not None and len(gruppo.risposte_aggiunte):
            tabella = numpy.asarray(gruppo.aggiunte, dtype=numpy.float64)
            sue = numpy.asarray(gruppo.risposte_aggiunte, dtype=numpy.float64)
            sue_dentro = maschere[:, len(righe):].T.astype(numpy.float64)
            aggiunte.append((inizio, len(maschere), tabella, sue, sue_dentro))

    quanti = dentro.sum(axis=0)
    quanti_si = (dentro * vere).sum(axis=0)
    for inizio, quante, _, sue, sue_dentro in aggiunte:
        quanti[inizio:inizio + quante] += sue_dentro.sum(axis=0)
        quanti_si[inizio:inizio + quante] += (sue_dentro * sue[:, None]).sum(axis=0)
    quanti_no = quanti - quanti_si
    buone = (quanti_si > 0) & (quanti_no > 0)
    per_si = quanti / (2.0 * numpy.maximum(quanti_si, 1))
    per_no = quanti / (2.0 * numpy.maximum(quanti_no, 1))

    peso = numpy.where(vere > 0.5, per_si, per_no) * dentro
    pesi_aggiunte = []
    somma = peso.sum(axis=0)
    for inizio, quante, _, sue, sue_dentro in aggiunte:
        parte = slice(inizio, inizio + quante)
        suo = numpy.where(sue[:, None] > 0.5, per_si[parte], per_no[parte]) * sue_dentro
        somma[parte] += suo.sum(axis=0)
        pesi_aggiunte.append(suo)
    diviso = numpy.where(somma > 0, somma, 1.0)
    peso = peso / diviso
    pesi_aggiunte = [suo / diviso[inizio:inizio + quante]
                     for suo, (inizio, quante, *_) in zip(pesi_aggiunte, aggiunte, strict=True)]
    freno = forza / numpy.maximum(quanti, 1)

    pesi = numpy.zeros((larghezza, colonne))
    scarto = numpy.zeros(colonne)
    spinta_pesi = numpy.zeros((larghezza, colonne))
    spinta_scarto = numpy.zeros(colonne)

    for _ in range(passi):
        previsione = 1.0 / (1.0 + numpy.exp(-(comune @ pesi + scarto)))
        errore = (previsione - vere) * peso
        pendenza_pesi = comune.T @ errore + freno * pesi
        pendenza_scarto = errore.sum(axis=0)
        for (inizio, quante, tabella, sue, _), suo in zip(aggiunte, pesi_aggiunte, strict=True):
            parte = slice(inizio, inizio + quante)
            sua = 1.0 / (1.0 + numpy.exp(-(tabella @ pesi[:, parte] + scarto[parte])))
            suo_errore = (sua - sue[:, None]) * suo
            pendenza_pesi[:, parte] += tabella.T @ suo_errore
            pendenza_scarto[parte] += suo_errore.sum(axis=0)

        spinta_pesi = INERZIA * spinta_pesi - ANDATURA * pendenza_pesi
        spinta_scarto = INERZIA * spinta_scarto - ANDATURA * pendenza_scarto
        pesi = pesi + spinta_pesi
        scarto = scarto + spinta_scarto

    return [[Modello(pesi=pesi[:, k].copy(), scarto=float(scarto[k]),
                     esempi_si=int(quanti_si[k]), esempi_no=int(quanti_no[k]), forza=forza)
             if buone[k] else None
             for k in range(inizio, inizio + len(gruppo.maschere))]
            for gruppo, inizio in zip(blocco, inizi, strict=True)]
