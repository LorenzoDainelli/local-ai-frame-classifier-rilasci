from __future__ import annotations

import math
import sqlite3
import threading
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import combinations

from officina import registro
from officina.apprendimento import gruppi as divisione
from officina.archivio.database import tutti, uno
from officina.modello import fiducia, luoghi

GIUSTE_ALMENO = 0.67

VICINI_DELL_ASPETTO = 7

SEGNALI = ("gps", "vicini", "aspetto")

LIVELLI = {
    "gps": (1.0, 0.9, 0.8, 0.75, 0.7, 0.6),
    "vicini": tuple(-m for m in (1, 2, 5, 10, 15, 30, 60, 120)),
    "aspetto": (7, 6, 5, 4, 3, 2),
}

TENUTE_AL_MASSIMO = 4


giuste_almeno = fiducia.giuste_almeno


def _momento(testo: str | None) -> float | None:
    if not testo:
        return None
    try:
        istante = datetime.fromisoformat(testo.replace("Z", "+00:00"))
    except ValueError:
        return None
    if istante.tzinfo is None:
        istante = istante.replace(tzinfo=timezone.utc)
    return istante.timestamp()


@dataclass
class Etichette:
    genitore: dict[int, int | None]
    posti_di: dict[int, frozenset[int]]
    dove: dict[int, tuple[float, float]]
    quando: dict[int, tuple[str | None, float | None]]
    per_giorno: dict[str, tuple[list[float], list[int]]]
    righe: object = None
    impronte: dict[int, int] = field(default_factory=dict)
    matrice: object = None
    raffica: dict[int, int] = field(default_factory=dict)


def _raffica(etichette: Etichette, scatto: int) -> int:
    return etichette.raffica.get(scatto, -scatto)


def catena(etichette: Etichette, posto_id: int) -> list[int]:
    fuori, visti = [posto_id], {posto_id}
    padre = etichette.genitore.get(posto_id)
    while padre is not None and padre not in visti:
        fuori.append(padre)
        visti.add(padre)
        padre = etichette.genitore.get(padre)
    return fuori


def antenato_comune(etichette: Etichette, candidati) -> int | None:
    candidati = list(candidati)
    if not candidati:
        return None
    catene = [catena(etichette, c) for c in candidati]
    insieme = set(catene[0]).intersection(*map(set, catene[1:]))
    return next((x for x in catene[0] if x in insieme), None)


def non_sbaglia(etichette: Etichette, posto_id: int, verita) -> bool:
    return any(posto_id in catena(etichette, vero) for vero in verita)


def _carica(connessione: sqlite3.Connection, descrittore, versione) -> Etichette:
    from officina.descrittori import vettori
    from officina.modello import impronte as impronte_mod

    numpy = vettori.numpy_o_spiega()
    genitore = {r["id"]: r["genitore_id"] for r in tutti(
        connessione, "SELECT id, genitore_id FROM posti")}
    posti_di: dict[int, set[int]] = {}
    dove: dict[int, tuple[float, float]] = {}
    quando: dict[int, tuple[str | None, float | None]] = {}
    for riga in tutti(
            connessione,
            "SELECT n.scatto_id, n.posto_id, s.latitudine, s.longitudine, s.giorno, "
            "s.istante_utc FROM posti_negli_scatti n JOIN scatti s ON s.id = n.scatto_id "
            "JOIN posti p ON p.id = n.posto_id WHERE p.stato = 'attivo' ORDER BY n.id"):
        scatto = riga["scatto_id"]
        posti_di.setdefault(scatto, set()).add(riga["posto_id"])
        if riga["latitudine"] is not None and riga["longitudine"] is not None:
            dove[scatto] = (float(riga["latitudine"]), float(riga["longitudine"]))
        quando[scatto] = (riga["giorno"], _momento(riga["istante_utc"]))
    del_giorno: dict[str, list[tuple[float, int]]] = {}
    for scatto, (giorno, istante) in quando.items():
        if giorno and istante is not None:
            del_giorno.setdefault(giorno, []).append((istante, scatto))
    per_giorno = {giorno: ([c[0] for c in sorted(coppie)], [c[1] for c in sorted(coppie)])
                  for giorno, coppie in del_giorno.items()}
    di_tutti = divisione.raffiche_di_tutti(connessione)
    raffica = {s: di_tutti[s] for s in posti_di if s in di_tutti}
    coppie = [(dove[s][0], dove[s][1], s, p) for s, ps in posti_di.items() if s in dove
              for p in sorted(ps)]
    coppie.sort(key=lambda c: c[0])
    righe = (numpy.array([c[0] for c in coppie], dtype=numpy.float64),
             numpy.array([c[1] for c in coppie], dtype=numpy.float64),
             numpy.array([c[2] for c in coppie], dtype=numpy.int64),
             numpy.array([c[3] for c in coppie], dtype=numpy.int64),
             numpy.array([raffica.get(c[2], -c[2]) for c in coppie], dtype=numpy.int64))
    etichette = Etichette(genitore=genitore,
                          posti_di={s: frozenset(p) for s, p in posti_di.items()},
                          dove=dove, quando=quando, per_giorno=per_giorno, righe=righe,
                          raffica=raffica)
    if descrittore and versione and posti_di:
        elenco, dati = impronte_mod.passata(connessione, descrittore, versione, "intera",
                                            solo_scatti=sorted(posti_di))
        if elenco:
            etichette.matrice = vettori.matrice(dati)
            etichette.impronte = {scatto: i for i, scatto in enumerate(elenco)}
    return etichette


def voti_di_tanti(etichette: Etichette, chi: list[int]) -> dict[int, Counter]:
    from officina.modello.posti import VICINO_METRI

    numpy = __import__("numpy")
    lati, loni, scatti, posti_, raffiche = etichette.righe
    chi = sorted(chi, key=lambda s: etichette.dove[s][0])
    fuori: dict[int, Counter] = {}
    for inizio in range(0, len(chi), 256):
        pezzo = chi[inizio:inizio + 256]
        lat = numpy.array([etichette.dove[s][0] for s in pezzo])[:, None]
        lon = numpy.array([etichette.dove[s][1] for s in pezzo])[:, None]
        da = int(numpy.searchsorted(lati, lat.min() - 0.01, side="left"))
        a = int(numpy.searchsorted(lati, lat.max() + 0.01, side="right"))
        if a <= da:
            fuori.update({s: Counter() for s in pezzo})
            continue
        la, lo, ra = lati[None, da:a], loni[None, da:a], raffiche[None, da:a]
        passo = luoghi.METRI_PER_GRADO
        dy = ((la - lat) * passo).astype(numpy.float32)
        dx = ((lo - lon) * (passo * numpy.cos(numpy.radians(lat)))).astype(numpy.float32)
        dentro = ((dx * dx + dy * dy <= numpy.float32(VICINO_METRI * VICINO_METRI))
                  & (numpy.abs(dy) <= numpy.float32(0.01 * passo))
                  & (ra != numpy.array([_raffica(etichette, s) for s in pezzo])[:, None]))
        nomi, quale = numpy.unique(posti_[da:a], return_inverse=True)
        uno_per_posto = numpy.zeros((a - da, len(nomi)), dtype=numpy.float32)
        uno_per_posto[numpy.arange(a - da), quale] = 1.0
        conti = dentro.astype(numpy.float32) @ uno_per_posto
        for riga, scatto in enumerate(pezzo):
            fuori[scatto] = Counter({int(nomi[j]): round(float(conti[riga, j]))
                                     for j in numpy.flatnonzero(conti[riga])})
    return fuori


def dal_gps(voti: Counter) -> tuple[int, float] | None:
    if not voti:
        return None
    primi = voti.most_common(2)
    if len(primi) > 1 and primi[1][1] == primi[0][1]:
        return None
    return primi[0][0], primi[0][1] / sum(voti.values())


def dai_vicini(etichette: Etichette, giorno: str | None, istante: float | None,
               escluso: int, candidati, raffica: int | None = None
               ) -> tuple[int, float] | None:
    from officina.modello.posti import ORE_VICINE

    if not giorno or istante is None or giorno not in etichette.per_giorno:
        return None
    tempi, scatti = etichette.per_giorno[giorno]
    destra = bisect_left(tempi, istante)
    sinistra = destra - 1
    while sinistra >= 0 or destra < len(tempi):
        prima = istante - tempi[sinistra] if sinistra >= 0 else math.inf
        dopo = tempi[destra] - istante if destra < len(tempi) else math.inf
        if prima <= dopo:
            secondi, scatto = prima, scatti[sinistra]
            sinistra -= 1
        else:
            secondi, scatto = dopo, scatti[destra]
            destra += 1
        if secondi > ORE_VICINE * 3600:
            return None
        if scatto == escluso or (raffica is not None
                                 and _raffica(etichette, scatto) == raffica):
            continue
        dentro = etichette.posti_di.get(scatto, frozenset()) & candidati
        if dentro:
            return (next(iter(dentro)), -secondi / 60) if len(dentro) == 1 else None
    return None


def _voto_dell_aspetto(etichette: Etichette, vicini, candidati) -> tuple[int, float] | None:
    from officina.modello.posti import SIMILE

    voti: Counter = Counter()
    for scatto, punti in vicini:
        if punti >= SIMILE:
            for posto in etichette.posti_di[scatto] & candidati:
                voti[posto] += 1
    if not voti:
        return None
    primi = voti.most_common(2)
    if len(primi) > 1 and primi[1][1] == primi[0][1]:
        return None
    return primi[0][0], float(primi[0][1])


def _membri(etichette: Etichette, candidati) -> list[int]:
    return [s for s, ps in etichette.posti_di.items()
            if ps & candidati and s in etichette.impronte]


def _piu_vicini(numpy, punti, membri, quante):
    quante = min(quante, punti.shape[0])
    if quante <= 0:
        return []
    scelti = numpy.argpartition(-punti, quante - 1)[:quante]
    scelti = scelti[numpy.argsort(-punti[scelti], kind="stable")]
    return [(membri[int(i)], float(punti[i])) for i in scelti if math.isfinite(punti[i])]


def dall_aspetto(etichette: Etichette, impronta: bytes | None, escluso: int,
                 candidati) -> tuple[int, float] | None:
    if impronta is None or etichette.matrice is None:
        return None
    numpy = __import__("numpy")
    membri = [s for s in _membri(etichette, candidati) if s != escluso]
    if not membri:
        return None
    righe = [etichette.impronte[s] for s in membri]
    punti = etichette.matrice[righe] @ numpy.frombuffer(impronta, dtype="<f4")
    return _voto_dell_aspetto(etichette, _piu_vicini(numpy, punti, membri,
                                                     VICINI_DELL_ASPETTO), candidati)


def _aspetto_di_tanti(etichette: Etichette, chi: list[int], candidati) -> dict:
    if etichette.matrice is None:
        return {}
    numpy = __import__("numpy")
    domande = [s for s in chi if s in etichette.impronte]
    membri = _membri(etichette, candidati)
    if not domande or not membri:
        return {}
    tabella = etichette.matrice[[etichette.impronte[s] for s in membri]]
    sorelle: dict[int, list[int]] = {}
    for i, s in enumerate(membri):
        sorelle.setdefault(_raffica(etichette, s), []).append(i)
    fuori = {}
    for inizio in range(0, len(domande), 256):
        pezzo = domande[inizio:inizio + 256]
        punti = etichette.matrice[[etichette.impronte[s] for s in pezzo]] @ tabella.T
        for riga, scatto in enumerate(pezzo):
            suoi = punti[riga].astype(numpy.float64)
            for compagno in sorelle.get(_raffica(etichette, scatto), ()):
                suoi[compagno] = -numpy.inf
            vicini = _piu_vicini(numpy, suoi, membri, VICINI_DELL_ASPETTO)
            fuori[scatto] = _voto_dell_aspetto(etichette, vicini, candidati)
    return fuori


def decidi(risposte: dict, soglie: dict, accesi) -> tuple[int | None, list[str]]:
    sicuri = {nome: risposte[nome][0] for nome in accesi
              if risposte.get(nome) is not None and risposte[nome][1] >= soglie[nome]}
    stanze = set(sicuri.values())
    if len(stanze) == 1:
        return stanze.pop(), [n for n in SEGNALI if n in sicuri]
    return None, []


@dataclass
class Prova:
    scatto: int
    verita: frozenset[int]
    casa: int
    prima: int
    risposte: dict


@dataclass
class Taratura:
    soglie: dict
    accesi: tuple
    prove: int = 0
    stanze: int = 0
    giuste: int = 0
    sbagli_ora: int = 0
    sbagli_prima: int = 0
    giuste_prima: int = 0


def _prove(etichette: Etichette) -> list[Prova]:
    prove, per_gruppo = [], {}
    tutti_i_voti = voti_di_tanti(etichette, list(etichette.dove))
    for scatto in etichette.dove:
        voti = tutti_i_voti[scatto]
        candidati = frozenset(voti)
        if len(candidati) < 2:
            continue
        casa = antenato_comune(etichette, candidati)
        if casa is None:
            continue
        giorno, istante = etichette.quando.get(scatto, (None, None))
        risposte = {"gps": dal_gps(voti),
                    "vicini": dai_vicini(etichette, giorno, istante, scatto, candidati,
                                         _raffica(etichette, scatto)),
                    "aspetto": None}
        prove.append(Prova(scatto, etichette.posti_di[scatto], casa,
                           voti.most_common(1)[0][0], risposte))
        per_gruppo.setdefault(candidati, []).append(prove[-1])
    for candidati, gruppo in per_gruppo.items():
        risposte = _aspetto_di_tanti(etichette, [p.scatto for p in gruppo], candidati)
        for prova in gruppo:
            prova.risposte["aspetto"] = risposte.get(prova.scatto)
    return prove


def _soglia(prove: list[Prova], nome: str) -> float | None:
    scelta = None
    for livello in LIVELLI[nome]:
        dentro = [p for p in prove
                  if p.risposte[nome] is not None and p.risposte[nome][1] >= livello]
        giuste = sum(p.risposte[nome][0] in p.verita for p in dentro)
        if dentro and giuste_almeno(giuste, len(dentro)) >= GIUSTE_ALMENO:
            scelta = livello
    return scelta


def _conta(etichette: Etichette, prove: list[Prova], soglie: dict, accesi) -> Taratura:
    conto = Taratura(soglie=soglie, accesi=tuple(accesi), prove=len(prove))
    for prova in prove:
        stanza, _ = decidi(prova.risposte, soglie, accesi)
        if stanza is not None:
            conto.stanze += 1
            conto.giuste += stanza in prova.verita
            conto.sbagli_ora += stanza not in prova.verita
        conto.sbagli_prima += not non_sbaglia(etichette, prova.prima, prova.verita)
        conto.giuste_prima += prova.prima in prova.verita
    return conto


def tara(etichette: Etichette) -> Taratura:
    prove = _prove(etichette)
    soglie = {nome: _soglia(prove, nome) for nome in SEGNALI}
    possibili = [nome for nome in SEGNALI if soglie[nome] is not None]
    migliore = _conta(etichette, prove, soglie, ())
    for quanti in range(1, len(possibili) + 1):
        for accesi in combinations(possibili, quanti):
            conto = _conta(etichette, prove, soglie, accesi)
            if conto.sbagli_ora > conto.sbagli_prima:
                continue
            if conto.stanze and giuste_almeno(conto.giuste, conto.stanze) < GIUSTE_ALMENO:
                continue
            if (conto.giuste, -conto.sbagli_ora, -len(accesi)) > (
                    migliore.giuste, -migliore.sbagli_ora, -len(migliore.accesi)):
                migliore = conto
    return migliore


def _firma(connessione: sqlite3.Connection, descrittore, versione) -> tuple:
    riga = uno(
        connessione,
        "SELECT (SELECT count(*) FROM posti_negli_scatti) AS a, "
        "(SELECT ifnull(max(id), 0) FROM posti_negli_scatti) AS b, "
        "(SELECT total(scatto_id * 1000003 + posto_id) FROM posti_negli_scatti) AS c, "
        "(SELECT count(*) FROM posti WHERE stato = 'attivo') AS d, "
        "(SELECT total(id * 1000003 + ifnull(genitore_id, 0)) FROM posti "
        " WHERE stato = 'attivo') AS e, "
        "(SELECT total(s.latitudine) + total(s.longitudine) "
        "  + total(julianday(s.istante_utc)) + total(length(ifnull(s.giorno, ''))) "
        "  FROM scatti s WHERE s.id IN (SELECT scatto_id FROM posti_negli_scatti)) AS f")
    impronte = 0
    if descrittore and versione:
        impronte = uno(
            connessione,
            "SELECT count(*) AS q FROM impronte WHERE descrittore = ? AND versione = ? "
            "AND inquadratura = 'intera' AND fotogramma = 0 "
            "AND scatto_id IN (SELECT scatto_id FROM posti_negli_scatti)",
            descrittore, versione)["q"]
    return (*tuple(riga), impronte)


_tenute: dict = {}
_lucchetto = threading.Lock()


def _dove_sta(connessione: sqlite3.Connection):
    riga = connessione.execute("PRAGMA database_list").fetchone()
    return riga[2] if riga is not None and riga[2] else id(connessione)


def preparate(connessione: sqlite3.Connection, descrittore=None,
              versione=None) -> tuple[Etichette, Taratura]:
    chiave = (_dove_sta(connessione), descrittore, versione)
    firma = _firma(connessione, descrittore, versione)
    with _lucchetto:
        tenuta = _tenute.get(chiave)
    if tenuta is not None and tenuta[0] == firma:
        return tenuta[1], tenuta[2]
    etichette = _carica(connessione, descrittore, versione)
    taratura = tara(etichette)
    registro.evento("posti.stanze_tarate", prove=taratura.prove,
                    accesi=registro.Parola("+".join(taratura.accesi) or "nessuno"),
                    stanze=taratura.stanze, giuste=taratura.giuste,
                    sbagli_ora=taratura.sbagli_ora, sbagli_prima=taratura.sbagli_prima,
                    giuste_prima=taratura.giuste_prima)
    with _lucchetto:
        _tenute.pop(chiave, None)
        _tenute[chiave] = (firma, etichette, taratura)
        while len(_tenute) > TENUTE_AL_MASSIMO:
            _tenute.pop(next(iter(_tenute)))
    return etichette, taratura


def scorda() -> None:
    with _lucchetto:
        _tenute.clear()


def scegli(connessione: sqlite3.Connection, scatto, voti: Counter,
           bottega=None) -> dict | None:
    candidati = frozenset(voti)
    descrittore = getattr(bottega, "descrittore", None) if bottega is not None else None
    versione = getattr(bottega, "versione", None) if bottega is not None else None
    etichette, taratura = preparate(connessione, descrittore, versione)
    casa = antenato_comune(etichette, candidati)
    if casa is None:
        return None
    impronta = None
    if descrittore and "aspetto" in taratura.accesi:
        from officina.apprendimento import proposte as proposte_mod

        impronta = proposte_mod._impronta_di(connessione, scatto["id"], descrittore,
                                             versione)
    risposte = {
        "gps": dal_gps(voti),
        "vicini": dai_vicini(etichette, scatto["giorno"], _momento(scatto["istante_utc"]),
                             scatto["id"], candidati),
        "aspetto": dall_aspetto(etichette, impronta, scatto["id"], candidati),
    }
    stanza, chi = decidi(risposte, taratura.soglie, taratura.accesi)
    if stanza is None:
        return {"niente": True}
    parole = {"gps": "quasi tutti gli scatti vicini col GPS",
              "vicini": "lo scatto fatto poco prima o dopo",
              "aspetto": "l'aspetto della foto"}
    return {"posto_id": stanza, "da": "gps",
            "perche": f"il GPS porta qui intorno e {' e '.join(parole[n] for n in chi)} "
                      "indica questa stanza"}
