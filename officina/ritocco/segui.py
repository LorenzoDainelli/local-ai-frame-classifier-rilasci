from __future__ import annotations

import bisect
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from officina.errori import ErroreOfficina
from officina.ritocco import (
    correttore,
    gia_seguiti,
    maschere,
    memoria_lunga,
    memoria_pulita,
    visti,
)

TENUTI = 32
BLOCCO = 100
RIPRESE = 4
GUIDE = 3
DISTANZA_GUIDE = 6
FINESTRA_GUIDE = BLOCCO // 2
PUNTINI = 16
OGGETTO = 1
SOGLIA = 0.0
SOGLIE_IN_PIU = "soglie_in_piu"
GUIDA_DAVANTI = "guida_davanti"
MEMORIA_PULITA = "memoria_pulita"
DA_CAPO = "da_capo"
SOLO_DEL_SEGUITO = (SOGLIE_IN_PIU, GUIDA_DAVANTI, MEMORIA_PULITA, DA_CAPO, visti.VISTI,
                    correttore.CORRETTORE, correttore.PRUDENTE, correttore.DENTRO)
SCHEDA = "scheda"
PROCESSORE = "processore"


@dataclass(frozen=True)
class Tratto:

    da: int
    inizio: int
    fine: int
    guide: tuple[int, ...] = ()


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


def _verso(indice: int, prima: int | None, dopo: int | None,
           tagli: list[int]) -> tuple[int, bool]:
    if prima is None:
        return dopo, True
    if dopo is not None and _fra(tagli, prima, indice) and not _fra(tagli, indice, dopo):
        return dopo, True
    return prima, False


def _da_dove(riga: dict, indice: int, per_id: dict, ancore: dict, manuali: list[int],
             prima: int | None, dopo: int | None,
             tagli: list[int] = ()) -> tuple[tuple[int, bool] | None, bool]:
    origine = per_id.get(riga.get("origine_id"))
    verso = _verso(indice, prima, dopo, list(tagli))
    valida = (origine is not None and _ancora_buona(ancore[origine], riga)
              and not _fra(manuali, origine, indice)
              and not (origine != verso[0] and _fra(list(tagli), origine, indice)))
    if not valida:
        return verso, True
    if riga.get("controllata") and not riga.get("buona") and origine < indice \
            and dopo is not None:
        return (dopo, True), False
    return None, False


def scegli_guide(ancore: dict[int, dict], da: int, indietro: bool,
                 quante: int = GUIDE) -> tuple[int, ...]:
    candidate = [f for f, riga in ancore.items()
                 if (f > da if indietro else f < da) and abs(f - da) <= FINESTRA_GUIDE
                 and not riga.get("assente") and riga.get("maschera") != b""]
    ordine = sorted(candidate, key=lambda f: (not ancore[f].get("manuale"), abs(f - da), f))
    prese: list[int] = []
    for f in ordine:
        if len(prese) == quante:
            break
        if all(abs(f - altra) >= DISTANZA_GUIDE for altra in (da, *prese)):
            prese.append(f)
    return tuple(sorted(prese))


def piano(ancore: dict[int, dict], fatte: dict[int, dict], quanti: int, dove: int = 0,
          blocco: int | None = BLOCCO) -> Piano:
    fissi = sorted(f for f in ancore if 0 <= f < quanti and not ancore[f].get("assente"))
    if not fissi:
        return Piano((), frozenset(), (), 0, None)
    per_id = {ancore[f]["id"]: f for f in fissi}
    manuali = [f for f in fissi if ancore[f].get("manuale")]
    tagli = sorted(f for f, riga in ancore.items()
                   if 0 <= f < quanti and riga.get("assente") and not riga.get("conferma"))
    togliere: dict[int, int] = {}
    sbagliate: set[int] = set()
    gruppi: dict[tuple[int, bool], list[int]] = {}
    for indice in range(quanti):
        if indice in ancore:
            continue
        prima, dopo = _vicine(fissi, indice)
        riga = fatte.get(indice)
        if riga is None:
            chi = _verso(indice, prima, dopo, tagli)
        else:
            chi, sbagliata = _da_dove(riga, indice, per_id, ancore, manuali, prima, dopo, tagli)
            if chi is None:
                continue
            if riga.get("id") is not None:
                togliere[indice] = riga["id"]
                if sbagliata:
                    sbagliate.add(indice)
        gruppi.setdefault(chi, []).append(indice)

    if blocco is None:
        presi_per = {chiave: list(quali) for chiave, quali in gruppi.items()}
    else:
        vicini = sorted((abs(f - dove), 0 if f >= dove else 1, f, chiave)
                        for chiave, quali in gruppi.items() for f in quali)[:blocco]
        presi_per = {}
        for _, _, f, chiave in vicini:
            presi_per.setdefault(chiave, []).append(f)
    presi: list[Tratto] = []
    scelti: set[int] = set()
    for (da, indietro), vicine in sorted(presi_per.items()):
        quali = gruppi[(da, indietro)]
        if indietro:
            presa = [f for f in quali if f >= min(vicine)]
        else:
            presa = [f for f in quali if f <= max(vicine)]
        scelti.update(presa)
        presi.append(Tratto(da, min(presa), max(presa), scegli_guide(ancore, da, indietro)))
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
    return passaggi_dei_tratti(
        {chi: regioni([f for f, maschera in scelte.items() if maschera is not None], quanti)
         for chi, scelte in scelte_per.items()}, scelte_per)


def vuoti_nel_tratto(scelte: dict, da: int, inizio: int, fine: int) -> list[int]:
    basso, alto = min(da, inizio), max(da, fine)
    return sorted(int(f) for f, maschera in scelte.items()
                  if maschera is None and basso <= int(f) <= alto and int(f) != da)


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
        self._ricordi: dict[str, dict] = {}
        self._visti = visti.Visti()
        self._ricorda_i_visti = False
        self._gia = gia_seguiti.GiaSeguiti()
        self._oltre: tuple = ()
        self._corregge: str | None = None
        self._prudente = None
        self._correttori: dict[tuple, object] = {}
        self.apri_descrittore: Callable[[str], tuple] | None = None
        self.libera: Callable[[], int | None] | None = None
        self.max_guide: int | None = None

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
        self.max_guide = None
        return voluto

    def spegni(self) -> None:
        self._riprese.clear()
        self._ricordi.clear()
        self._visti.svuota()
        self._gia.svuota()
        self._correttori.clear()
        self._ricorda_i_visti = False
        if self._modello is None:
            return
        from officina.descrittori import torcia

        self._modello = None
        self._dispositivo = None
        torcia.libera()

    def _apri_il_descrittore(self, nome: str) -> tuple:
        if self.apri_descrittore is not None:
            return self.apri_descrittore(nome)
        from officina.descrittori import apri, scheda

        return apri(nome, self.cartella_modelli), scheda(nome)

    def _memoria_libera(self) -> int | None:
        if self.libera is not None:
            return self.libera()
        import torch

        cuda = getattr(torch, "cuda", None)
        if cuda is None or not cuda.is_available() or self._dispositivo in (None, "cpu"):
            return None
        libera, _ = cuda.mem_get_info()
        return int(libera) + int(cuda.memory_reserved()) - int(cuda.memory_allocated())

    def _aiuto(self, filmato, chiave: str | None, opzioni: dict | None):
        opzioni = {nome: voce for nome, voce in (opzioni or {}).items()
                   if nome not in SOLO_DEL_SEGUITO}
        if not opzioni:
            return None
        ricordo = self._ricordi.setdefault(str(chiave), {})
        while len(self._ricordi) > RIPRESE:
            del self._ricordi[next(iter(self._ricordi))]
        aiuto = memoria_lunga.Aiuto(filmato, opzioni, self._apri_il_descrittore,
                                    self._memoria_libera, ricordo)
        return aiuto if aiuto.acceso() else None

    def segui(self, filmato, scelte: dict, tratti: list[Tratto],
              al_fotogramma: Callable[[int, int, bytes, float], None],
              fermati: Callable[[], bool] = _mai, chiave: str | None = None,
              opzioni: dict | None = None) -> int:
        if (opzioni or {}).get(DA_CAPO):
            self._riprese.clear()
        self._tieni_i_visti(chiave, (opzioni or {}).get(visti.VISTI))
        aiuto = self._aiuto(filmato, chiave, opzioni)
        try:
            dentro = (opzioni or {}).get(correttore.DENTRO)
            prudenze = ((float(dentro),) if dentro is not None
                        else tuple((opzioni or {}).get(correttore.PRUDENTE) or ()))
            if (prudenze or (opzioni or {}).get(correttore.CORRETTORE)) \
                    and not self._impara_a_correggere(filmato, scelte, fermati, chiave,
                                                      prudenze, dentro is not None):
                return 0
            return self._segui(filmato, scelte, tratti, al_fotogramma, fermati, chiave, aiuto,
                               soglie_in_piu(opzioni), bool((opzioni or {}).get(GUIDA_DAVANTI)),
                               (opzioni or {}).get(MEMORIA_PULITA))
        finally:
            if self._corregge is not None:
                self._corregge = self._prudente = None
                correttore.aggancia(self._modello, None)
            if aiuto is not None:
                aiuto.chiudi()

    def _impara_a_correggere(self, filmato, scelte: dict, fermati, chiave: str | None,
                             prudenze: tuple = (), dentro: bool = False) -> bool:
        import torch

        segno = correttore.segno(scelte)
        if prudenze:
            segno = repr((correttore.DENTRO if dentro else correttore.PRUDENTE, prudenze, segno))
        chi = (chiave, segno)
        if chiave is None or chi not in self._correttori:
            self._correttori.clear()
            stato = self._stato_vuoto(filmato, torch.device(self._dispositivo))
            fatto = (correttore.impara_prudente(self._modello, stato, scelte, fermati, prudenze)
                     if prudenze else correttore.impara(self._modello, stato, scelte, fermati))
            if fermati():
                return False
            self._correttori[chi] = fatto
        self._corregge = segno
        if prudenze and not dentro:
            self._prudente = self._correttori[chi]
            correttore.aggancia_prudente(self._modello, self._prudente)
        else:
            correttore.aggancia(self._modello, self._correttori[chi])
        return True

    def _tieni_i_visti(self, chiave: str | None, quali: dict | None) -> None:
        self._ricorda_i_visti = bool(quali)
        self._oltre = tuple((quali or {}).get(gia_seguiti.OLTRE) or ())
        if quali:
            self._visti.comincia(chiave, self._dispositivo, quali)
            self._gia.comincia((chiave, self._dispositivo))
        else:
            self._visti.svuota()
            self._gia.svuota()
            self._riprese = {chi: ripresa for chi, ripresa in self._riprese.items()
                             if not ripresa.get("finta")}

    def _segui(self, filmato, scelte: dict, tratti: list[Tratto], al_fotogramma,
               fermati, chiave: str | None, aiuto, soglie: tuple = (),
               davanti: bool = False, pulita: dict | None = None) -> int:
        fatti = 0
        prudente = self._prudente
        for tratto in tratti:
            if fermati():
                break

            def leggi(indice, visti, piena, punteggi) -> tuple:
                maschera_qui, sicurezza = _leggi(piena, punteggi, filmato)
                if prudente is not None:
                    altre = _ritagliate(prudente, maschera_qui, piena, filmato)
                    return altre[len(altre) // 2], sicurezza, altre
                return (maschera_qui, sicurezza,
                        _alle_soglie(piena, sicurezza, filmato, soglie) if soglie else ())

            def dai(indice: int, letto: tuple, da=tratto.da) -> None:
                maschera_qui, sicurezza, altre = letto
                if soglie or prudente is not None:
                    al_fotogramma(int(indice), da, maschera_qui, sicurezza, altre)
                else:
                    al_fotogramma(int(indice), da, maschera_qui, sicurezza)

            def emetti(indice, visti, piena, punteggi, leggi=leggi, dai=dai) -> int:
                dai(indice, leggi(indice, visti, piena, punteggi))
                return 1

            vuoti = [(OGGETTO, f) for f in vuoti_nel_tratto(scelte, tratto.da, tratto.inizio,
                                                             tratto.fine)]
            guide = [(OGGETTO, f, scelte[f]) for f in tratto.guide
                     if scelte.get(f) is not None]
            lontane = self._lontane(aiuto, {OGGETTO: scelte}, tratto)
            if davanti:
                lontane = lontane + [voce for voce in guida_davanti(scelte, tratto)
                                     if voce[1] not in {f for _, f, _ in lontane}]
            if self._si_ricorda(chiave, tratto, aiuto, pulita):
                fatti += self._con_i_gia_seguiti(filmato, chiave, scelte, tratto, vuoti, guide,
                                                 lontane, aiuto, davanti, soglie, leggi, dai,
                                                 fermati)
                continue
            fatti += self._propaga(filmato, chiave, tratto.da, [(OGGETTO, scelte[tratto.da])],
                                   tratto.inizio, tratto.fine, emetti, fermati, vuoti=vuoti,
                                   guide=guide, lontane=lontane, aiuto=aiuto, pulita=pulita,
                                   davanti=davanti)
        return fatti

    def _si_ricorda(self, chiave, tratto: Tratto, aiuto, pulita) -> bool:
        return (self._ricorda_i_visti and chiave is not None and pulita is None
                and self._corregge is None and gia_seguiti.in_un_verso(tratto)
                and not (aiuto is not None and aiuto.con_imparati))

    def _guide_oltre_il_limite(self, quante: int, allarga: bool) -> bool:
        limite = getattr(self._modello, "max_cond_frames_in_attn", None)
        return allarga and limite is not None and quante > int(limite)

    def _con_i_gia_seguiti(self, filmato, chiave: str, scelte: dict, tratto: Tratto, vuoti: list,
                           guide: list, lontane: list, aiuto, davanti: bool, soglie: tuple,
                           leggi, dai, fermati) -> int:
        da, inizio, fine = tratto.da, tratto.inizio, tratto.fine
        indietro = _indietro(tratto)
        verso = gia_seguiti.verso(indietro)
        mia = [(OGGETTO, scelte[da])]
        impronta = _impronta(chiave, filmato, da, mia, None, vuoti, [*guide, *lontane],
                             _segno(aiuto, None))
        ripresa = self._riprese.get(impronta)
        nuovo = gia_seguiti.riparte(ripresa, da, inizio, fine, indietro)
        storia = () if nuovo else tuple(ripresa.get("storia") or (("ignota",),))
        nata = (guide, lontane) if nuovo else ripresa.get("nata") or (guide, lontane)
        larga = self._guide_oltre_il_limite(1 + len(guide) + len(lontane) + len(vuoti),
                                            aiuto is not None or davanti)
        fermi = [f for _, f in vuoti]
        strada = None
        chiara = not larga and all(len(voce) == 3 for voce in storia)
        if chiara:
            via = (_impronta(chiave, filmato, da, mia, None, None, nata[0]),
                   _impronta(chiave, filmato, da, mia, None, None, nata[1]),
                   indietro, storia, tuple(fermi) if storia else ())
            pronta = self._gia.cerca(via, fermi, inizio, fine, soglie, indietro)
            if pronta is not None:
                fatti = self._gia.ridai(pronta, inizio, fine, indietro, dai, fermati)
                if fatti is None:
                    return 0
                base = ({"avanti": None, "indietro": None} if nuovo
                        else self._riprese.pop(impronta))
                self._riprese.pop(impronta, None)
                self._ricorda(impronta, {**base, verso: inizio if indietro else fine,
                                         "finta": True, "nata": nata,
                                         "storia": (*storia, (verso, inizio, fine))})
                return fatti
            strada = self._gia.nuova(via, fermi, inizio, fine, soglie)
        if ripresa is not None and ripresa.get("finta"):
            if nuovo:
                del self._riprese[impronta]
            else:
                self._rifai(impronta, ripresa, filmato, chiave, da, mia, fermati, vuoti, aiuto,
                            davanti)
                if fermati():
                    return 0

        def emetti(indice, visti, piena, punteggi) -> int:
            letto = leggi(indice, visti, piena, punteggi)
            dai(indice, letto)
            if strada is not None:
                strada.quadri[int(indice)] = letto
            return 1

        fatti = self._propaga(filmato, chiave, da, mia, inizio, fine, emetti, fermati,
                              vuoti=vuoti, guide=guide, lontane=lontane, aiuto=aiuto,
                              davanti=davanti)
        ripresa = self._riprese.get(impronta)
        arrivo = inizio if indietro else fine
        if ripresa is None:
            return fatti
        ripresa["nata"] = nata
        if ripresa[verso] != arrivo:
            ripresa["storia"] = (("ignota",),)
            return fatti
        ripresa["storia"] = (*storia, (verso, inizio, fine, *(("larga",) if larga else ())))
        if strada is None:
            return fatti
        strada.fino = arrivo
        if aiuto is None and not davanti and not storia:
            self._piu_avanti(filmato, chiave, scelte, tratto, vuoti, guide, ripresa, strada,
                             leggi, fermati)
        return fatti

    def _rifai(self, impronta: str, ripresa: dict, filmato, chiave: str, da: int, mia: list,
               fermati, vuoti: list, aiuto, davanti: bool) -> None:
        guide, lontane = ripresa["nata"]
        del self._riprese[impronta]
        for _, inizio, fine, *_ in ripresa["storia"]:
            self._propaga(filmato, chiave, da, mia, inizio, fine, lambda *_: 0, fermati,
                          vuoti=vuoti, guide=guide, lontane=lontane, aiuto=aiuto,
                          davanti=davanti)
        if impronta in self._riprese:
            self._riprese[impronta].update(storia=ripresa["storia"], nata=ripresa["nata"])

    def _piu_avanti(self, filmato, chiave: str, scelte: dict, tratto: Tratto, vuoti: list,
                    guide: list, ripresa: dict, strada, leggi, fermati) -> None:
        arrivo = gia_seguiti.fin_dove(self._oltre, tratto)
        if arrivo is None:
            return
        indietro = _indietro(tratto)
        inizio, fine = (arrivo, tratto.inizio - 1) if indietro else (tratto.fine + 1, arrivo)
        if any(f not in {v for _, v in vuoti}
               for f in vuoti_nel_tratto(scelte, tratto.da, inizio, fine)):
            return
        mia = [(OGGETTO, scelte[tratto.da])]
        impronta = _impronta(chiave, filmato, tratto.da, mia, None, vuoti, guide)

        def emetti(indice, visti, piena, punteggi) -> int:
            strada.quadri[int(indice)] = leggi(indice, visti, piena, punteggi)
            strada.fino = int(indice)
            return 1

        vere = self._riprese
        self._riprese = {impronta: gia_seguiti.copia_lo_stato(ripresa)}
        try:
            self._propaga(filmato, chiave, tratto.da, mia, inizio, fine, emetti, fermati,
                          vuoti=vuoti, guide=guide)
        finally:
            self._riprese = vere
        if strada.fino == arrivo:
            strada.inizio, strada.fine = min(strada.inizio, inizio), max(strada.fine, fine)

    @staticmethod
    def _lontane(aiuto, scelte_per: dict, tratto: Tratto) -> list:
        if aiuto is None:
            return []
        return aiuto.lontane(scelte_per, tratto.da, tratto.inizio, tratto.fine,
                             _indietro(tratto), tratto.guide)

    def segui_insieme(self, filmato, scelte_per: dict, piani: list[Passaggio],
                      al_fotogramma: Callable[[object, int, int, bytes, float], None],
                      fermati: Callable[[], bool] = _mai,
                      al_conto: Callable[[int, int], None] | None = None,
                      chiave: str | None = None, opzioni: dict | None = None) -> int:
        self._tieni_i_visti(chiave, None)
        aiuto = self._aiuto(filmato, chiave, opzioni)
        try:
            return self._segui_insieme(filmato, scelte_per, piani, al_fotogramma, fermati,
                                       al_conto, chiave, aiuto)
        finally:
            if aiuto is not None:
                aiuto.chiudi()

    def _segui_insieme(self, filmato, scelte_per: dict, piani: list[Passaggio], al_fotogramma,
                       fermati, al_conto, chiave: str | None, aiuto) -> int:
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

            vuoti = [(oggetto, f) for oggetto, quale in oggetti.items()
                     for f in vuoti_nel_tratto(scelte_per[quale], piano.da, piano.inizio,
                                               piano.fine)]
            guide = [(oggetto, f, scelte_per[quale][f]) for oggetto, quale in oggetti.items()
                     for f in piano.tratti[quale].guide
                     if scelte_per[quale].get(f) is not None]
            vicine = {f for tratto in piano.tratti.values() for f in tratto.guide}
            lontane = self._lontane(
                aiuto, {oggetto: scelte_per[quale] for oggetto, quale in oggetti.items()},
                Tratto(piano.da, piano.inizio, piano.fine, tuple(sorted(vicine))))
            fatti += self._propaga(
                filmato, chiave, piano.da,
                [(oggetto, scelte_per[quale][piano.da]) for oggetto, quale in oggetti.items()],
                piano.inizio, piano.fine, emetti, fermati, chi, vuoti, guide, lontane,
                self._per_oggetto(aiuto, oggetti))
        return fatti

    @staticmethod
    def _per_oggetto(aiuto, oggetti: dict):
        if aiuto is None:
            return None
        return aiuto.per_oggetti({oggetto: quale for oggetto, quale in oggetti.items()})

    def _aggiungi(self, stato, fotogramma: int, pezzi: list, riaggancia: bool) -> None:
        import numpy
        import torch

        if not pezzi:
            return
        maschere_qui = torch.from_numpy(numpy.stack(
            [numpy.asarray(maschera, dtype=bool) for _, maschera in pezzi]))
        opzioni = {"reconditioning": True} if riaggancia else {}
        self._modello.add_new_masks(inference_state=stato, frame_idx=int(fotogramma),
                                    obj_ids=[int(oggetto) for oggetto, _ in pezzi],
                                    masks=maschere_qui, **opzioni)

    def _metti(self, stato, fotogramma: int, pezzi: list, dentro: set) -> None:
        vecchi = [(o, m) for o, m in pezzi if int(o) in dentro]
        nuovi = [(o, m) for o, m in pezzi if int(o) not in dentro]
        self._aggiungi(stato, fotogramma, vecchi, riaggancia=True)
        self._aggiungi(stato, fotogramma, nuovi, riaggancia=False)
        dentro.update(int(o) for o, _ in nuovi)

    def _cammina(self, stato, da: int, arrivo: int, indietro: bool) -> None:
        if arrivo == da:
            return
        self._modello.propagate_in_video_preflight(stato, run_mem_encoder=True)
        giro = self._modello.propagate_in_video(
            stato, start_frame_idx=da, max_frame_num_to_track=abs(arrivo - da),
            reverse=indietro, tqdm_disable=True)
        try:
            for _ in giro:
                pass
        finally:
            giro.close()

    def _un_passo(self, stato, fotogramma: int, indietro: bool) -> None:
        self._modello.propagate_in_video_preflight(stato, run_mem_encoder=True)
        giro = self._modello.propagate_in_video(
            stato, start_frame_idx=int(fotogramma), max_frame_num_to_track=0,
            reverse=indietro, tqdm_disable=True)
        try:
            for _ in giro:
                pass
        finally:
            giro.close()

    def _stato_vuoto(self, filmato, dispositivo) -> dict:
        from officina.ritocco import sam31

        stato = self._modello.init_state(video_height=filmato.altezza,
                                         video_width=filmato.larghezza,
                                         num_frames=filmato.quanti)
        stato["device"] = dispositivo
        stato["storage_device"] = dispositivo
        stato["images"] = sam31.Quadri(filmato)
        if self._ricorda_i_visti:
            stato["images"] = visti.InAnticipo(stato["images"], self._visti.__contains__)
            stato[visti.NELLO_STATO] = self._visti
        return stato

    def _nuovo_stato(self, filmato, da: int, scelte: list, dispositivo,
                     guide: list | None = None, indietro: bool = False,
                     lontane: list | None = None) -> dict:
        stato = self._stato_vuoto(filmato, dispositivo)
        punti: dict[int, list] = {}
        for oggetto, fotogramma, maschera in guide or ():
            if (int(fotogramma) > da) if indietro else (int(fotogramma) < da):
                punti.setdefault(int(fotogramma), []).append((int(oggetto), maschera))
        punti[da] = [(int(oggetto), maschera) for oggetto, maschera in scelte]
        ordine = sorted(punti, reverse=indietro)
        dentro: set[int] = set()
        for posto, fotogramma in enumerate(ordine):
            if posto:
                self._cammina(stato, ordine[posto - 1], fotogramma, indietro)
            self._metti(stato, fotogramma, punti[fotogramma], dentro)
        lontani: dict[int, list] = {}
        for oggetto, fotogramma, maschera in lontane or ():
            if int(fotogramma) not in punti:
                lontani.setdefault(int(fotogramma), []).append((int(oggetto), maschera))
        for fotogramma in sorted(lontani, reverse=indietro):
            self._un_passo(stato, fotogramma, indietro)
            self._metti(stato, fotogramma, lontani[fotogramma], dentro)
        return {"stato": stato, "avanti": None, "indietro": None, "vuoti_messi": set(),
                "fissi": {*punti, *lontani}}

    def _guide_in_attenzione(self, stato, aiuto) -> None:
        modello = self._modello
        if not aiuto or not hasattr(modello, "max_cond_frames_in_attn"):
            return
        if self.max_guide is None:
            self.max_guide = int(modello.max_cond_frames_in_attn)
        condizionati = len(((stato.get("output_dict") or {}).get("cond_frame_outputs")) or {})
        modello.max_cond_frames_in_attn = max(self.max_guide, condizionati)

    def _rimetti_le_guide(self) -> None:
        if self.max_guide is not None and self._modello is not None \
                and hasattr(self._modello, "max_cond_frames_in_attn"):
            self._modello.max_cond_frames_in_attn = self.max_guide

    def _da_riagganciare(self, aiuto, ripresa: dict, indice: int, visti, piena,
                         punteggi) -> list:
        import torch

        if aiuto is None or not aiuto.con_imparati:
            return []
        fissi = ripresa.setdefault("fissi", set())
        provati = ripresa.setdefault("provati", set())
        if not memoria_lunga.lontano_da(indice, fissi):
            return []
        if any(abs(indice - f) < memoria_lunga.DISTANZA for f in provati):
            return []
        fuori = []
        valori = punteggi.float().reshape(-1)
        for posto, oggetto in enumerate(visti):
            sicurezza = float(torch.sigmoid(valori[posto]))
            maschera = (piena[posto, 0].float() > SOGLIA).cpu().numpy()
            if not aiuto.serve(int(oggetto), maschera, sicurezza):
                continue
            provati.add(indice)
            riquadro = aiuto.riquadro(int(oggetto), indice)
            if riquadro is not None:
                fuori.append((int(oggetto), riquadro))
        return fuori

    def _riaggancia(self, stato, indice: int, riquadri: list, ripresa: dict, aiuto) -> None:
        import torch

        for oggetto, (x1, y1, x2, y2) in riquadri:
            self._modello.add_new_points(
                inference_state=stato, frame_idx=int(indice), obj_id=int(oggetto),
                points=torch.tensor([[x1, y1], [x2, y2]], dtype=torch.float32),
                labels=torch.tensor([2, 3], dtype=torch.int32), clear_old_points=True,
                rel_coordinates=True)
        ripresa.setdefault("fissi", set()).add(int(indice))
        aiuto.riagganci += len(riquadri)

    def _propaga(self, filmato, chiave: str | None, da: int, scelte: list, inizio: int,
                 fine: int, emetti, fermati, chi: list | None = None,
                 vuoti: list | None = None, guide: list | None = None,
                 lontane: list | None = None, aiuto=None, pulita: dict | None = None,
                 davanti: bool = False) -> int:
        try:
            return self._propaga_dentro(filmato, chiave, da, scelte, inizio, fine, emetti,
                                        fermati, chi, vuoti, guide, lontane, aiuto, pulita,
                                        davanti)
        finally:
            if aiuto is not None or davanti:
                self._rimetti_le_guide()

    def _propaga_dentro(self, filmato, chiave: str | None, da: int, scelte: list, inizio: int,
                        fine: int, emetti, fermati, chi, vuoti, guide, lontane, aiuto,
                        pulita: dict | None = None, davanti: bool = False) -> int:
        import numpy
        import torch

        modello = self._modello
        dispositivo = torch.device(self._dispositivo)
        impronta = _impronta(chiave, filmato, da, scelte, chi, vuoti,
                             [*(guide or ()), *(lontane or ())],
                             _segno(aiuto, pulita, self._corregge))
        ripresa = self._riprese.pop(impronta, None) if impronta is not None else None
        forma = tuple(numpy.asarray(scelte[0][1]).shape)
        fatti = 0
        intera = False
        with torch.inference_mode(), torch.autocast(dispositivo.type, dtype=torch.bfloat16):
            for indietro in (False, True):
                if (inizio >= da) if indietro else (fine <= da):
                    continue
                verso = "indietro" if indietro else "avanti"
                passo = -1 if indietro else 1
                serve = min(fine, da - 1) if indietro else max(inizio, da + 1)
                ultimo = inizio if indietro else fine
                fatto = ripresa[verso] if ripresa is not None else None
                salta = None
                if fatto is not None and (fatto > serve if indietro else fatto < serve):
                    prossimo = fatto + passo
                else:
                    if ripresa is None or fatto is not None:
                        ripresa = self._nuovo_stato(filmato, da, scelte, dispositivo, guide,
                                                    indietro, lontane)
                    prossimo, salta = da, da
                stato = ripresa["stato"]
                filtro = _filtro(ripresa, verso, pulita, da, scelte[0][1])
                messi = ripresa.setdefault("vuoti_messi", set())
                fermate: dict[int, list[int]] = {}
                for oggetto, fotogramma in vuoti or ():
                    fotogramma = int(fotogramma)
                    if fotogramma in messi or fotogramma == da:
                        continue
                    if min(prossimo, ultimo) <= fotogramma <= max(prossimo, ultimo):
                        fermate.setdefault(fotogramma, []).append(int(oggetto))
                for tappa in [*sorted(fermate, reverse=indietro), ultimo]:
                    if (prossimo - tappa) * passo > 0:
                        continue
                    while True:
                        self._guide_in_attenzione(stato, aiuto or davanti)
                        modello.propagate_in_video_preflight(stato, run_mem_encoder=True)
                        giro = modello.propagate_in_video(
                            stato, start_frame_idx=prossimo,
                            max_frame_num_to_track=abs(tappa - prossimo),
                            reverse=indietro, tqdm_disable=True)
                        riquadri: list = []
                        try:
                            for indice, visti, bassa, _, punteggi in giro:
                                indice = int(indice)
                                if indice == salta and (indietro or not inizio <= salta <= fine):
                                    continue
                                if fermati():
                                    self._ricorda(impronta, ripresa)
                                    return fatti
                                if inizio <= indice <= fine and indice not in fermate:
                                    piena = modello._get_orig_video_res_output(
                                        stato, senza_puntini(bassa))[1]
                                    riquadri = self._da_riagganciare(aiuto, ripresa, indice,
                                                                     visti, piena, punteggi)
                                    if riquadri:
                                        break
                                    fatti += emetti(indice, visti, piena, punteggi)
                                    if filtro is not None and not filtro.entra(
                                            indice, (piena[0, 0].float() > SOGLIA).cpu().numpy()):
                                        _togli_dalla_memoria(stato, indice)
                                ripresa[verso] = indice
                                _sfoltisci(stato, indice, da)
                        finally:
                            giro.close()
                        if not riquadri:
                            break
                        self._riaggancia(stato, indice, riquadri, ripresa, aiuto)
                        prossimo, salta = indice, None
                    if tappa in fermate:
                        self._aggiungi(stato, tappa,
                                       [(o, numpy.zeros(forma, dtype=bool))
                                        for o in fermate[tappa]], riaggancia=True)
                        messi.add(tappa)
                        ripresa.setdefault("fissi", set()).add(tappa)
                    prossimo, salta = tappa + passo, None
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


def _impronta(chiave: str | None, filmato, da: int, scelte: list, chi: list | None,
              vuoti: list | None = None, guide: list | None = None, segno: str | None = None):
    import numpy

    if chiave is None:
        return None
    somma = hashlib.sha256()
    somma.update(repr((chiave, int(filmato.quanti), int(filmato.larghezza),
                       int(filmato.altezza), int(da), chi,
                       sorted((int(o), int(f)) for o, f in vuoti or ()),
                       segno)).encode("utf-8"))
    for oggetto, fotogramma, maschera in [(o, da, m) for o, m in scelte] + list(guide or ()):
        pezzo = numpy.ascontiguousarray(numpy.asarray(maschera, dtype=bool))
        somma.update(repr((int(oggetto), int(fotogramma), pezzo.shape)).encode("utf-8"))
        somma.update(numpy.packbits(pezzo).tobytes())
    return somma.hexdigest()


def _isole(chi, area: int):
    import cv2
    import numpy

    quanti, etichette, misure, _ = cv2.connectedComponentsWithStats(
        chi.astype(numpy.uint8), connectivity=8)
    piccole = numpy.zeros(quanti, dtype=bool)
    piccole[1:] = misure[1:, cv2.CC_STAT_AREA] <= area
    return piccole[etichette]


def senza_puntini(bassa, area: int = PUNTINI):
    import torch

    valori = bassa.float().cpu().numpy()
    for posto in range(valori.shape[0]):
        piano = valori[posto, 0]
        piano[_isole(piano <= 0, area)] = 0.1
        sopra = piano > 0
        limite = min(area, int(sopra.sum()) // 2)
        piano[_isole(sopra, limite)] = -0.1
    return torch.from_numpy(valori).to(bassa.device, bassa.dtype)


def _leggi(piena, punteggi, filmato, posto: int = 0) -> tuple[bytes, float]:
    import torch

    punteggio = float(torch.sigmoid(punteggi.float().reshape(-1)[posto]))
    maschera = (piena[posto, 0].float() > SOGLIA).cpu().numpy()
    if punteggio < 0.5 or not maschera.any():
        return b"", punteggio
    return maschere.comprimi(maschera, (0, 0), filmato.larghezza, filmato.altezza), punteggio


def soglie_in_piu(opzioni: dict | None) -> tuple[float, ...]:
    return tuple(float(soglia) for soglia in (opzioni or {}).get(SOGLIE_IN_PIU) or ())


def _alle_soglie(piena, sicurezza: float, filmato, soglie: tuple,
                 posto: int = 0) -> tuple[bytes, ...]:
    fuori = []
    for soglia in soglie:
        maschera = (piena[posto, 0].float() > soglia).cpu().numpy()
        if sicurezza < 0.5 or not maschera.any():
            fuori.append(b"")
        else:
            fuori.append(maschere.comprimi(maschera, (0, 0), filmato.larghezza, filmato.altezza))
    return tuple(fuori)


def _ritagliate(prudente, maschera: bytes, piena, filmato) -> tuple[bytes, ...]:
    from torch.nn import functional

    basse = prudente.prendi()
    if not maschera or basse is None:
        return (maschera,) * len(prudente.prudenze)
    fuori = []
    for bassa in basse:
        grande = functional.interpolate(senza_puntini(bassa).float(), size=piena.shape[-2:],
                                        mode="bilinear", align_corners=False)
        tagliata = (grande[0, 0] > SOGLIA).cpu().numpy() & (piena[0, 0].float()
                                                           > SOGLIA).cpu().numpy()
        fuori.append(maschere.comprimi(tagliata, (0, 0), filmato.larghezza, filmato.altezza)
                     if tagliata.any() else maschera)
    return tuple(fuori)


def guida_davanti(scelte: dict, tratto: Tratto) -> list[tuple]:
    if _indietro(tratto):
        oltre = [f for f, m in scelte.items() if m is not None and int(f) < tratto.inizio]
        presa = max(oltre) if oltre else None
    else:
        oltre = [f for f, m in scelte.items() if m is not None and int(f) > tratto.fine]
        presa = min(oltre) if oltre else None
    if presa is None or not _c_e(scelte[presa]):
        return []
    return [(OGGETTO, int(presa), scelte[presa])]


def _c_e(maschera) -> bool:
    import numpy

    return bool(numpy.asarray(maschera, dtype=bool).any())


def _segno(aiuto, pulita: dict | None, corregge: str | None = None):
    segno = None if aiuto is None else aiuto.segno()
    if corregge is not None:
        segno = repr((segno, correttore.CORRETTORE, corregge))
    if pulita is None:
        return segno
    return repr((segno, MEMORIA_PULITA, tuple(pulita[memoria_pulita.TROPPO]),
                 tuple(pulita[memoria_pulita.MANCA])))


def _filtro(ripresa: dict, verso: str, pulita: dict | None, da: int, ancora):
    if pulita is None:
        return None
    filtri = ripresa.setdefault("filtri", {})
    if verso not in filtri:
        filtri[verso] = memoria_pulita.Filtro(pulita, da, ancora)
    return filtri[verso]


def _togli_dalla_memoria(stato: dict, indice: int) -> None:
    for uscite in [stato["output_dict"], *stato["output_dict_per_obj"].values()]:
        uscite["non_cond_frame_outputs"].pop(int(indice), None)


def _lontano(numero: int, indice: int, da: int) -> bool:
    return abs(numero - indice) > TENUTI and abs(numero - da) > TENUTI


def _sfoltisci(stato: dict, indice: int, da: int) -> None:
    contenitori = [stato["output_dict"], *stato["output_dict_per_obj"].values()]
    for uscite in contenitori:
        per_fotogramma = uscite["non_cond_frame_outputs"]
        for numero in [n for n in per_fotogramma if _lontano(n, indice, da)]:
            del per_fotogramma[numero]
