from __future__ import annotations

import bisect
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from officina.errori import ErroreOfficina
from officina.ritocco import maschere

TENUTI = 32
BLOCCO = 100
RIPRESE = 4
OGGETTO = 1
SOGLIA = 0.0
SCHEDA = "scheda"
PROCESSORE = "processore"


@dataclass(frozen=True)
class Tratto:

    da: int
    inizio: int
    fine: int


def regioni(scelte: Iterable[int], quanti: int) -> list[Tratto]:
    ordinate = sorted({int(scelta) for scelta in scelte if 0 <= int(scelta) < quanti})
    fuori = []
    for posto, scelta in enumerate(ordinate):
        inizio = 0 if posto == 0 else (ordinate[posto - 1] + scelta) // 2 + 1
        fine = quanti - 1 if posto == len(ordinate) - 1 else (scelta + ordinate[posto + 1]) // 2
        fuori.append(Tratto(scelta, inizio, fine))
    return fuori


def da_chi(scelte: Iterable[int], quanti: int) -> list[int]:
    fuori = [-1] * quanti
    for tratto in regioni(scelte, quanti):
        for indice in range(tratto.inizio, tratto.fine + 1):
            fuori[indice] = tratto.da
    return fuori


def da_rifare(scelte: dict[int, int], fatti: dict[int, tuple[int, int]],
              quanti: int) -> list[Tratto]:
    servono: dict[int, list[int]] = {}
    for indice, chi in enumerate(da_chi(scelte, quanti)):
        if chi < 0:
            continue
        if fatti.get(indice) != (chi, scelte[chi]):
            servono.setdefault(chi, []).append(indice)
    fuori = []
    for tratto in regioni(scelte, quanti):
        quali = servono.get(tratto.da)
        if not quali:
            continue
        fuori.append(Tratto(tratto.da, min(min(quali), tratto.da), max(max(quali), tratto.da)))
    return fuori


@dataclass(frozen=True)
class Passaggio:

    da: int
    inizio: int
    fine: int
    tratti: dict


@dataclass(frozen=True)
class Piano:

    tratti: tuple
    da_scrivere: frozenset
    da_togliere: tuple
    mancano: int
    prossimo: int | None


def _indietro(tratto: Tratto) -> bool:
    return tratto.fine < tratto.da


def _vicine(fissi: list[int], indice: int) -> tuple[int | None, int | None]:
    posto = bisect.bisect_left(fissi, indice)
    prima = fissi[posto - 1] if posto > 0 else None
    dopo = fissi[posto] if posto < len(fissi) else None
    return prima, dopo


def _fra(manuali: list[int], una: int, altra: int) -> bool:
    basso, alto = min(una, altra), max(una, altra)
    return bisect.bisect_right(manuali, basso) < bisect.bisect_left(manuali, alto)


def _ancora_buona(ancora: dict, riga: dict) -> bool:
    if ancora.get("cambiata_il") is None or riga.get("cambiata_il") is None:
        return True
    return ancora["cambiata_il"] <= riga["cambiata_il"]


def _da_dove(riga: dict, indice: int, per_id: dict, ancore: dict, manuali: list[int],
             prima: int | None, dopo: int | None) -> tuple[tuple[int, bool] | None, bool]:
    origine = per_id.get(riga.get("origine_id"))
    valida = (origine is not None and _ancora_buona(ancore[origine], riga)
              and not _fra(manuali, origine, indice))
    if not valida:
        return ((prima, False) if prima is not None else (dopo, True)), True
    if riga.get("controllata") and not riga.get("buona") and origine < indice \
            and dopo is not None:
        return (dopo, True), False
    return None, False


def piano(ancore: dict[int, dict], fatte: dict[int, dict], quanti: int, dove: int = 0,
          blocco: int | None = BLOCCO) -> Piano:
    fissi = sorted(f for f in ancore if 0 <= f < quanti)
    if not fissi:
        return Piano((), frozenset(), (), 0, None)
    per_id = {ancore[f]["id"]: f for f in fissi}
    manuali = [f for f in fissi if ancore[f].get("manuale")]
    togliere: dict[int, int] = {}
    sbagliate: set[int] = set()
    gruppi: dict[tuple[int, bool], list[int]] = {}
    for indice in range(quanti):
        if indice in ancore:
            continue
        prima, dopo = _vicine(fissi, indice)
        riga = fatte.get(indice)
        if riga is None:
            chi = (prima, False) if prima is not None else (dopo, True)
        else:
            chi, sbagliata = _da_dove(riga, indice, per_id, ancore, manuali, prima, dopo)
            if chi is None:
                continue
            if riga.get("id") is not None:
                togliere[indice] = riga["id"]
                if sbagliata:
                    sbagliate.add(indice)
        gruppi.setdefault(chi, []).append(indice)

    def vicinanza(chiave):
        quali = gruppi[chiave]
        return (0 if quali[-1] >= dove else 1, min(abs(f - dove) for f in quali), chiave)

    resta = blocco
    presi: list[Tratto] = []
    scelti: set[int] = set()
    for da, indietro in sorted(gruppi, key=vicinanza):
        if resta is not None and resta <= 0:
            break
        quali = gruppi[(da, indietro)]
        if indietro:
            presa = list(reversed(quali))[:resta] if resta is not None else list(quali)
            contati = len(presa)
        else:
            contano = [f for f in quali if f >= dove] or quali
            tenuti = contano[:resta] if resta is not None else contano
            presa = [f for f in quali if f <= tenuti[-1]]
            contati = len(tenuti)
        if resta is not None:
            resta -= contati
        scelti.update(presa)
        presi.append(Tratto(da, min(presa), max(presa)))
    rimasti = sorted(f for quali in gruppi.values() for f in quali if f not in scelti)
    avanti = [f for f in rimasti if f >= dove]
    prossimo = avanti[0] if avanti else (rimasti[-1] if rimasti else None)
    return Piano(tuple(presi), frozenset(scelti),
                 tuple(togliere[f] for f in sorted(togliere) if f in scelti or f in sbagliate),
                 len(rimasti), prossimo)


def _si_toccano(una, altra) -> bool:
    import numpy

    return bool(numpy.logical_and(numpy.asarray(una, dtype=bool),
                                  numpy.asarray(altra, dtype=bool)).any())


def passaggi(scelte_per: dict, quanti: int) -> list[Passaggio]:
    return passaggi_dei_tratti({chi: regioni(scelte, quanti)
                                for chi, scelte in scelte_per.items()}, scelte_per)


def passaggi_dei_tratti(tratti_per: dict, scelte_per: dict) -> list[Passaggio]:
    per_da: dict[tuple[int, bool], list] = {}
    for chi, tratti in tratti_per.items():
        for tratto in tratti:
            per_da.setdefault((tratto.da, _indietro(tratto)), []).append((chi, tratto))
    fuori = []
    for chiave in sorted(per_da):
        da = chiave[0]
        gruppi: list[list] = []
        for chi, tratto in per_da[chiave]:
            maschera = scelte_per[chi][da]
            posto = next((gruppo for gruppo in gruppi
                          if not any(_si_toccano(maschera, scelte_per[altro][da])
                                     for altro, _ in gruppo)), None)
            if posto is None:
                gruppi.append([(chi, tratto)])
            else:
                posto.append((chi, tratto))
        for gruppo in gruppi:
            fuori.append(Passaggio(da, min(tratto.inizio for _, tratto in gruppo),
                                   max(tratto.fine for _, tratto in gruppo), dict(gruppo)))
    return fuori


def _mai() -> bool:
    return False


SENZA_SCHEDA = ("Per seguire la parte scelta nel video serve la scheda video, che adesso "
                "non c'è. Il video non è stato toccato.")


class SenzaScheda(ErroreOfficina):
    codice = "ritocco_senza_scheda"


class Seguitore:

    def __init__(self, cartella: Path):
        self.cartella = Path(cartella)
        self.cartella_modelli = self.cartella.parent.parent
        self._modello = None
        self._dispositivo: str | None = None
        self._riprese: dict[str, dict] = {}

    @property
    def dispositivo(self) -> str | None:
        return self._dispositivo

    def dove(self) -> str:
        return PROCESSORE if self._dispositivo in (None, "cpu") else SCHEDA

    def accendi(self, sulla_scheda: bool) -> str:
        from officina.descrittori import torcia
        from officina.ritocco import sam31

        macchina = torcia.macchina()
        if not sulla_scheda or not macchina.e_scheda_video:
            raise SenzaScheda(SENZA_SCHEDA)
        voluto = macchina.dispositivo
        if self._modello is not None and voluto == self._dispositivo:
            return voluto
        self.spegni()
        self._modello = sam31.carica(self.cartella_modelli, voluto)
        self._dispositivo = voluto
        return voluto

    def spegni(self) -> None:
        self._riprese.clear()
        if self._modello is None:
            return
        from officina.descrittori import torcia

        self._modello = None
        self._dispositivo = None
        torcia.libera()

    def segui(self, filmato, scelte: dict, tratti: list[Tratto],
              al_fotogramma: Callable[[int, int, bytes, float], None],
              fermati: Callable[[], bool] = _mai, chiave: str | None = None) -> int:
        fatti = 0
        for tratto in tratti:
            if fermati():
                break

            def emetti(indice, visti, piena, punteggi, da=tratto.da) -> int:
                maschera_qui, sicurezza = _leggi(piena, punteggi, filmato)
                al_fotogramma(int(indice), da, maschera_qui, sicurezza)
                return 1

            fatti += self._propaga(filmato, chiave, tratto.da, [(OGGETTO, scelte[tratto.da])],
                                   tratto.inizio, tratto.fine, emetti, fermati)
        return fatti

    def segui_insieme(self, filmato, scelte_per: dict, piani: list[Passaggio],
                      al_fotogramma: Callable[[object, int, int, bytes, float], None],
                      fermati: Callable[[], bool] = _mai,
                      al_conto: Callable[[int, int], None] | None = None,
                      chiave: str | None = None) -> int:
        attesi = sum(_da_scrivere(piano) for piano in piani)
        conto = [0]
        fatti = 0
        for piano in piani:
            if fermati():
                break
            chi = list(piano.tratti)
            oggetti = {OGGETTO + posto: quale for posto, quale in enumerate(chi)}

            def emetti(indice, visti, piena, punteggi, piano=piano, oggetti=oggetti) -> int:
                scritti = 0
                for posto, oggetto in enumerate(visti):
                    quale = oggetti.get(int(oggetto))
                    if quale is None:
                        continue
                    tratto = piano.tratti[quale]
                    if not tratto.inizio <= int(indice) <= tratto.fine:
                        continue
                    maschera_qui, sicurezza = _leggi(piena, punteggi, filmato, posto)
                    al_fotogramma(quale, int(indice), piano.da, maschera_qui, sicurezza)
                    scritti += 1
                conto[0] += 1
                if al_conto is not None:
                    al_conto(conto[0], attesi)
                return scritti

            fatti += self._propaga(
                filmato, chiave, piano.da,
                [(oggetto, scelte_per[quale][piano.da]) for oggetto, quale in oggetti.items()],
                piano.inizio, piano.fine, emetti, fermati, chi)
        return fatti

    def _nuovo_stato(self, filmato, da: int, scelte: list, dispositivo) -> dict:
        import numpy
        import torch

        from officina.ritocco import sam31

        modello = self._modello
        stato = modello.init_state(video_height=filmato.altezza, video_width=filmato.larghezza,
                                   num_frames=filmato.quanti)
        stato["device"] = dispositivo
        stato["storage_device"] = dispositivo
        stato["images"] = sam31.Quadri(filmato)
        maschere_qui = torch.from_numpy(numpy.stack(
            [numpy.asarray(maschera, dtype=bool) for _, maschera in scelte]))
        modello.add_new_masks(inference_state=stato, frame_idx=da,
                              obj_ids=[oggetto for oggetto, _ in scelte], masks=maschere_qui)
        return {"stato": stato, "avanti": None, "indietro": None}

    def _propaga(self, filmato, chiave: str | None, da: int, scelte: list, inizio: int,
                 fine: int, emetti, fermati, chi: list | None = None) -> int:
        import torch

        modello = self._modello
        dispositivo = torch.device(self._dispositivo)
        impronta = _impronta(chiave, filmato, da, scelte, chi)
        ripresa = self._riprese.pop(impronta, None) if impronta is not None else None
        fatti = 0
        intera = False
        with torch.inference_mode(), torch.autocast(dispositivo.type, dtype=torch.bfloat16):
            for indietro in (False, True):
                if (inizio >= da) if indietro else (fine <= da):
                    continue
                verso = "indietro" if indietro else "avanti"
                serve = min(fine, da - 1) if indietro else max(inizio, da + 1)
                fatto = ripresa[verso] if ripresa is not None else None
                if fatto is not None and (fatto > serve if indietro else fatto < serve):
                    partenza = fatto - 1 if indietro else fatto + 1
                elif ripresa is not None and fatto is None:
                    partenza = da
                else:
                    ripresa = self._nuovo_stato(filmato, da, scelte, dispositivo)
                    partenza = da
                quanti = partenza - inizio if indietro else fine - partenza
                stato = ripresa["stato"]
                modello.propagate_in_video_preflight(stato, run_mem_encoder=True)
                giro = modello.propagate_in_video(
                    stato, start_frame_idx=partenza, max_frame_num_to_track=quanti,
                    reverse=indietro, tqdm_disable=True)
                try:
                    for indice, visti, _, piena, punteggi in giro:
                        indice = int(indice)
                        if indice == da and (indietro or not inizio <= da <= fine):
                            continue
                        if fermati():
                            self._ricorda(impronta, ripresa)
                            return fatti
                        if inizio <= indice <= fine:
                            fatti += emetti(indice, visti, piena, punteggi)
                        if indice != da:
                            ripresa[verso] = indice
                        _sfoltisci(stato, indice, da)
                finally:
                    giro.close()
            intera = True
        if intera and ripresa is not None:
            self._ricorda(impronta, ripresa)
        return fatti

    def _ricorda(self, impronta, ripresa: dict) -> None:
        if impronta is None:
            return
        self._riprese[impronta] = ripresa
        while len(self._riprese) > RIPRESE:
            del self._riprese[next(iter(self._riprese))]


def _da_scrivere(piano) -> int:
    return piano.fine - piano.inizio + 1


def _impronta(chiave: str | None, filmato, da: int, scelte: list, chi: list | None):
    import numpy

    if chiave is None:
        return None
    somma = hashlib.sha256()
    somma.update(repr((chiave, int(filmato.quanti), int(filmato.larghezza),
                       int(filmato.altezza), int(da), chi)).encode("utf-8"))
    for oggetto, maschera in scelte:
        pezzo = numpy.ascontiguousarray(numpy.asarray(maschera, dtype=bool))
        somma.update(repr((int(oggetto), pezzo.shape)).encode("utf-8"))
        somma.update(numpy.packbits(pezzo).tobytes())
    return somma.hexdigest()


def _leggi(piena, punteggi, filmato, posto: int = 0) -> tuple[bytes, float]:
    import torch

    punteggio = float(torch.sigmoid(punteggi.float().reshape(-1)[posto]))
    maschera = (piena[posto, 0].float() > SOGLIA).cpu().numpy()
    if punteggio < 0.5 or not maschera.any():
        return b"", punteggio
    return maschere.comprimi(maschera, (0, 0), filmato.larghezza, filmato.altezza), punteggio


def _lontano(numero: int, indice: int, da: int) -> bool:
    return abs(numero - indice) > TENUTI and abs(numero - da) > TENUTI


def _sfoltisci(stato: dict, indice: int, da: int) -> None:
    contenitori = [stato["output_dict"], *stato["output_dict_per_obj"].values()]
    for uscite in contenitori:
        per_fotogramma = uscite["non_cond_frame_outputs"]
        for numero in [n for n in per_fotogramma if _lontano(n, indice, da)]:
            del per_fotogramma[numero]
