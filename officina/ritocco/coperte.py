from __future__ import annotations

import bisect
import json
from dataclasses import dataclass, field
from itertools import pairwise

from officina.archivio.database import tutti
from officina.importazione import quicktime
from officina.ritocco import (
    coda,
    copia,
    elenco,
    filmato,
    maschere,
    segui,
    seguiti,
    taglio,
)

ANCORA_SEGUE = ("L'IA non ha ancora finito di seguire una parte da coprire: aspetta che finisca, "
                "poi salva. Non ho salvato niente.")
NON_TORNA = ("Non riesco a riportare con certezza le parti coperte sul video tagliato: per non "
             "lasciare scoperto qualcosa non ho salvato niente.")
NON_COMBACIA = ("Non riesco più a trovare in {nome} gli stessi momenti dell'originale, quindi non "
                "posso coprire le parti che hai scelto. Non ho salvato niente.")
SENZA_TOGLI = ("Questo video c'è solo nell'Archivio sicuro: da lì le parti si possono solo "
               "pixelare, non togliere. Scegli «Pixela» e riprova. Non ho salvato niente.")
DA_SEGUITO = "da_seguito"

PRECISO_MS = 2.0
QUARTO = 0.25
PASSI_DI_SCARTO = 1.5
FORMA = 0.03


class NonTorna(taglio.TaglioFermato):
    codice = "coperte_non_tornano"


@dataclass
class Parte:

    seguito: int
    cosa: str
    genere: str
    quadretto: int | None
    larghezza: int
    altezza: int
    istanti: list[int]
    scelte: list[int]
    versione: int
    quadri: dict[int, tuple[bytes, float]]


@dataclass
class Portata:

    parte: Parte
    larghezza: int
    altezza: int
    istanti: list[int]
    scelte: dict[int, bytes]
    quadri: list[tuple[bytes, float]]


@dataclass
class Messe:

    lavori: list[int] = field(default_factory=list)
    ritocchi: list[int] = field(default_factory=list)
    buttare: list = field(default_factory=list)
    toppe: list = field(default_factory=list)


def leggi(connessione, richieste: list[dict]) -> list[Parte]:
    fuori = []
    for richiesta in richieste:
        riga = seguiti.per_id(connessione, richiesta["seguito"])
        if riga is None:
            raise taglio.TaglioFermato(coda.NON_SEGUITO)
        scelte = seguiti.scelte(connessione, riga["id"])
        if (not scelte or riga["stato"] != seguiti.SEGUITO
                or seguiti.tratti_da_fare(connessione, riga["id"])):
            raise taglio.TaglioFermato(ANCORA_SEGUE)
        quadri = {voce["fotogramma"]: (bytes(voce["maschera"] or b""), voce["sicurezza"])
                  for voce in tutti(
                      connessione, "SELECT fotogramma, maschera, sicurezza FROM "
                      "seguiti_fotogrammi WHERE seguito_id = ?", riga["id"])}
        for fotogramma, (_, maschera) in scelte.items():
            quadri[fotogramma] = (bytes(maschera), 1.0)
        fuori.append(Parte(riga["id"], richiesta.get("cosa") or riga["cosa"],
                           richiesta.get("genere") or elenco.PIXELA, richiesta.get("quadretto"),
                           riga["larghezza"], riga["altezza"], seguiti.istanti(riga),
                           sorted(scelte), max(versione for versione, _ in scelte.values()),
                           quadri))
    return fuori


def posti_netti(pezzi, mappa: taglio.Chiavi) -> list[tuple[float, float, float]]:
    fuori, fatto = [], 0.0
    for da, a in taglio.con_le_chiavi_aperte(pezzi, mappa):
        fuori.append((fatto, da, a))
        fatto += a - da
    return fuori


def primo_istante(percorso) -> float:
    with taglio.apri(percorso) as contenitore:
        traccia = taglio._immagini(contenitore)
        for quadro in contenitore.decode(traccia):
            return float(((quadro.pts or 0) - taglio._inizio(traccia)) * traccia.time_base)
    raise taglio.TaglioFermato(taglio.SENZA_IMMAGINI)


def _passo(istanti: list[int]) -> float:
    salti = sorted(dopo - prima for prima, dopo in pairwise(istanti)
                   if dopo > prima)
    return float(salti[len(salti) // 2]) if salti else 40.0


def _nel_tratto(istanti: list[int], da: float, a: float) -> tuple[int, int]:
    scarto = _passo(istanti) * QUARTO
    return (bisect.bisect_left(istanti, da - scarto),
            bisect.bisect_left(istanti, a - scarto))


def assenti(parti: list[Parte], pezzi, mappa: taglio.Chiavi, primo: float) -> list[dict]:
    fuori = []
    veri = taglio.con_le_chiavi_aperte(pezzi, mappa)
    for parte in parti:
        for (da, a), (chiesto_da, chiesto_a) in zip(veri, pezzi, strict=True):
            inizio, fine = _nel_tratto(parte.istanti, (da - primo) * 1000, (a - primo) * 1000)
            if not any(parte.quadri.get(numero, (b"", 0))[0] for numero in range(inizio, fine)):
                fuori.append({"seguito": parte.seguito, "da": round(chiesto_da, 3),
                              "a": round(chiesto_a, 3)})
    return fuori


def _vicini(istanti: list[int], quando: float, passo: float) -> tuple[int, ...]:
    posto = bisect.bisect_left(istanti, quando)
    candidati = [numero for numero in (posto - 1, posto) if 0 <= numero < len(istanti)]
    vicino = min(candidati, key=lambda numero: abs(istanti[numero] - quando))
    if abs(istanti[vicino] - quando) <= max(PRECISO_MS, passo * QUARTO):
        return (vicino,)
    return tuple(candidati)


def abbina(vecchi: list[int], nuovi: list[int], posti: list[tuple[float, float, float]],
           primo: float) -> list[tuple[int, ...]]:
    passo, suo = _passo(vecchi), _passo(nuovi)
    in_ms = [(inizio * 1000, (da - primo) * 1000, (a - primo) * 1000)
             for inizio, da, a in posti]
    scarto = min(passo, suo) * QUARTO
    inizia = next((istante for istante in vecchi if istante >= in_ms[0][1] - scarto), None)
    if inizia is None:
        raise NonTorna(NON_TORNA)
    salto = in_ms[0][0] + inizia - in_ms[0][1]
    dove = [istante + salto for istante in nuovi]
    for inizio, da, a in in_ms:
        prima, dopo = _nel_tratto(vecchi, da, a)
        if prima >= dopo:
            raise NonTorna(NON_TORNA)
        for atteso in (inizio + vecchi[prima] - da, inizio + vecchi[dopo - 1] - da):
            if min(abs(quando - atteso) for quando in dove) > max(passo, suo) * PASSI_DI_SCARTO:
                raise NonTorna(NON_TORNA)
    fuori = []
    for quando in dove:
        quali: list[int] = []
        for inizio, da, a in in_ms:
            if inizio - scarto <= quando < inizio + (a - da) - scarto:
                quali += _vicini(vecchi, da + quando - inizio, passo)
        if not quali:
            inizio, da, a = max((posto for posto in in_ms if posto[0] <= quando + scarto),
                                default=in_ms[0])
            if quando - (inizio + (a - da)) > max(passo, suo) * PASSI_DI_SCARTO:
                raise NonTorna(NON_TORNA)
            quali = list(_vicini(vecchi, da + quando - inizio, passo))
        fuori.append(tuple(sorted(set(quali))))
    return fuori


def _misure_dei_pacchetti(percorso) -> list[tuple[float, int]]:
    with taglio.apri(percorso) as contenitore:
        traccia = taglio._immagini(contenitore)
        voci = [(pacchetto.pts, pacchetto.size) for pacchetto in contenitore.demux(traccia)
                if pacchetto.pts is not None and pacchetto.size]
        zero, base = taglio._inizio(traccia), traccia.time_base
    return sorted((float((tempo - zero) * base), misura) for tempo, misura in voci)


def controlla_i_pacchetti(sorgente, prodotto, posti: list[tuple[float, float, float]]) -> None:
    vecchi = _misure_dei_pacchetti(sorgente)
    nuovi = _misure_dei_pacchetti(prodotto)
    attesi = [misura for _, da, a in posti for quando, misura in vecchi
              if da - taglio.SCARTO <= quando < a - taglio.SCARTO]
    if [misura for _, misura in nuovi] != attesi:
        raise NonTorna(NON_TORNA)


def _una(parte: Parte, quali: tuple[int, ...], larga: int, alta: int) -> tuple[bytes, float]:
    voci = [parte.quadri[numero] for numero in quali]
    sicurezza = min(voce[1] for voce in voci)
    piene = [voce[0] for voce in voci if voce[0]]
    if not piene:
        return b"", sicurezza
    if len(piene) == 1 and (parte.larghezza, parte.altezza) == (larga, alta):
        return piene[0], sicurezza
    insieme = maschere.unione([maschere.apri(piena) for piena in piene])
    insieme = maschere.per_misura(insieme, larga, alta)
    return (maschere.comprimi(insieme.maschera, (insieme.x, insieme.y), larga, alta), sicurezza)


def porta(parti: list[Parte], percorso, posti: list[tuple[float, float, float]],
          primo: float) -> list[Portata]:
    tempi = filmato.tempi(percorso)
    fuori = []
    for parte in parti:
        larga, alta = tempi.larghezza, tempi.altezza
        if abs(larga / alta - parte.larghezza / parte.altezza) > FORMA * larga / alta:
            raise NonTorna(NON_TORNA)
        coppie = abbina(parte.istanti, tempi.istanti, posti, primo)
        quadri = [_una(parte, quali, larga, alta) for quali in coppie]
        presenti = [numero for numero, (maschera, _) in enumerate(quadri) if maschera]
        if not presenti:
            continue
        volute = set(parte.scelte)
        scelte = {numero: quadri[numero][0] for numero in presenti
                  if len(coppie[numero]) == 1 and coppie[numero][0] in volute}
        if not scelte:
            vicino = min(presenti, key=lambda numero: (len(coppie[numero]) > 1, min(
                abs(quale - scelta) for quale in coppie[numero] for scelta in parte.scelte)))
            scelte = {vicino: quadri[vicino][0]}
        fuori.append(Portata(parte, larga, alta, tempi.istanti, scelte, quadri))
    return fuori


def _gia_messe(connessione, file_id: int, parte: Parte) -> tuple[bool, list[int]]:
    vecchie = []
    for stato in (elenco.IN_CODA, elenco.FATTO):
        for riga in elenco.di_file(connessione, file_id, stato):
            da = json.loads(riga["scelta"] or "{}")
            if da.get(DA_SEGUITO) != parte.seguito:
                continue
            if (da.get("versione"), riga["genere"], da.get("quadretto")) == (
                    parte.versione, parte.genere, parte.quadretto):
                return True, []
            if stato == elenco.IN_CODA:
                vecchie.append(riga["id"])
    return False, vecchie


def scrivi(connessione, file_id: int, percorso, portate: list[Portata], messe: Messe) -> None:
    nuovi = []
    vecchie: list[int] = []
    _, chiave = copia.base_per_la_coda(connessione, file_id)
    impronta = quicktime.col_verso(percorso, chiave)
    for portata in portate:
        parte = portata.parte
        gia, da_togliere = _gia_messe(connessione, file_id, parte)
        if gia:
            continue
        vecchie += da_togliere
        quanti = len(portata.quadri)
        seguito_id = seguiti.nuovo(
            connessione, file_id, cosa=parte.cosa, impronta=impronta,
            larghezza=portata.larghezza, altezza=portata.altezza, quanti=quanti,
            istanti_ms=portata.istanti)
        versioni = {numero: seguiti.metti_scelta(connessione, seguito_id, numero, maschera)
                    for numero, maschera in sorted(portata.scelte.items())}
        chi = segui.da_chi(portata.scelte, quanti)
        seguiti.scrivi(connessione, seguito_id,
                       [(numero, chi[numero], maschera, sicurezza)
                        for numero, (maschera, sicurezza) in enumerate(portata.quadri)], versioni)
        seguiti.segna(connessione, seguito_id, seguiti.SEGUITO)
        if seguiti.tratti_da_fare(connessione, seguito_id):
            raise NonTorna(NON_TORNA)
        quadretto = parte.quadretto and max(
            1, round(parte.quadretto * portata.larghezza / parte.larghezza))
        nuovi.append({"file_id": file_id, "seguito_id": seguito_id, "cosa": parte.cosa,
                      "quadretto": quadretto, "genere": parte.genere,
                      "scelta": {DA_SEGUITO: parte.seguito, "versione": parte.versione,
                                 "quadretto": parte.quadretto}})
    if vecchie:
        buttare, toppe = coda.disfa(connessione, vecchie)
        messe.buttare += buttare
        messe.toppe += toppe
    if nuovi:
        lavoro_id, buttare, ritocchi = coda.metti_dentro(connessione, nuovi)
        messe.lavori.append(lavoro_id)
        messe.ritocchi += ritocchi
        messe.buttare += buttare


def file_del_taglio(archivio, file_id: int):
    percorso, _ = copia.base_da_guardare(archivio, file_id)
    if percorso is None or not percorso.is_file():
        raise taglio.TaglioFermato(coda.NON_C_E)
    return percorso


def gia_coperte(connessione, file_id: int) -> list[dict]:
    fuori = []
    for riga in tutti(
            connessione,
            "SELECT r.id, r.cosa, r.genere, r.stato, l.stato AS lavoro FROM ritocchi AS r "
            "LEFT JOIN ritocchi_lavori AS l ON l.id = r.lavoro_id WHERE r.file_id = ? "
            "AND r.stato IN (?, ?) ORDER BY r.id", file_id, elenco.FATTO, elenco.IN_CODA):
        stato = riga["lavoro"] if riga["stato"] == elenco.IN_CODA else elenco.FATTO
        fuori.append({"cosa": riga["cosa"], "genere": riga["genere"], "stato": stato})
    return fuori
