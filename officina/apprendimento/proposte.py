from __future__ import annotations

import json
import math
import sqlite3
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from officina import registro
from officina.archivio import memoria
from officina.apprendimento import classificatore, esempi as esempi_mod
from officina.apprendimento import gruppi as divisione
from officina.apprendimento import oggetti_aiutano
from officina.apprendimento import pezzi as pezzi_mod
from officina.archivio.database import leggi_impostazione, tutti, uno
from officina.descrittori import vettori
from officina.descrittori import griglia
from officina.modello import fiducia, impronte as impronte_mod, nodi

PREFERENZA = ("dinov3", "radio4", "siglip2", "disegnato")

MINIMO_ESEMPI = 4
SCELTI_ALMENO = 10

VICINO = 0.55

MASSIMA_SPINTA = 1.0

MINIMO_NEL_LUOGO = 3

ATTRITO = 4.0

DISTACCO = 0.15

PEZZI_PER_SCATTO = 2

COPERTURA = 0.9

FETTE_DELLA_PROVA = 5


TABELLE_DEI_SIMILI = 256

QUIETE_PRIMA_DI_RIADDESTRARE = 2.0
ATTESA_MASSIMA = 15.0


@dataclass
class Taratura:

    soglia: float | None
    giuste: int = 0
    dette: int = 0
    provati: int = 0


@dataclass
class Proposta:

    nodo_id: int
    nome: str
    percorso: str
    punteggio: float
    soglia: float
    esempi: int
    simili: list[int] = field(default_factory=list)
    spinta: float = 0.0
    luogo: str = ""
    esempi_nel_luogo: int = 0
    si_nel_luogo: int = 0
    taratura: Taratura | None = None
    punteggio_base: float | None = None
    dall_oggetto: oggetti_aiutano.Spinta | None = None
    senza_modello: bool = False

    @property
    def ci_crede(self) -> bool:
        if self.taratura is None or self.taratura.soglia is None:
            return False
        base = self.punteggio if self.punteggio_base is None else self.punteggio_base
        return base >= max(self.soglia, self.taratura.soglia)

    @property
    def per_l_oggetto(self) -> bool:
        return (not self.ci_crede and self.dall_oggetto is not None
                and self.dall_oggetto.spinta > 0 and self.punteggio >= self.soglia)

    @property
    def perche_l_oggetto(self) -> str:
        return oggetti_aiutano.perche(self.dall_oggetto)

    @property
    def perche(self) -> str:
        if self.senza_modello:
            return "Non ho ancora abbastanza esempi per questo nodo: lo propongo per l'oggetto."
        if self.simili:
            quanti = len(self.simili)
            uno_solo = quanti == 1
            frase = (f"Assomiglia a {quanti} scatt{'o' if uno_solo else 'i'} "
                     f"che hai confermato.")
        else:
            frase = (f"Nessuno scatto confermato gli assomiglia da vicino: "
                     f"è un'ipotesi presa da {self.esempi} esempi.")
        return frase

    @property
    def perche_il_luogo(self) -> str:
        if not self.spinta or not self.esempi_nel_luogo:
            return ""
        dove = f"«{self.luogo}»" if self.luogo else "questo luogo"
        quante = self.esempi_nel_luogo
        verso = "Tira dentro" if self.spinta > 0 else "Tira fuori"
        return (f"{verso}: di {quante} scatti decisi presi in {dove}, "
                f"{self.si_nel_luogo} {'sta' if self.si_nel_luogo == 1 else 'stanno'} "
                f"qui.")


STATO_DELLA_BOTTEGA = (
    "descrittore", "versione", "impronte", "il_luogo_aiuta", "griglia", "caselle", "esempi_di",
    "luoghi_di", "modelli", "tarature", "pezzi", "pezzi_di", "_usati_di", "quante", "quando",
    "pronta")


class Bottega:

    def __init__(self, descrittore: str | None = None, versione: str | None = None,
                 sottofondo: Callable | None = None,
                 a_parte: Callable[[Bottega], bool] | None = None):
        self.descrittore = descrittore
        self.versione = versione
        self.modelli: dict[int, classificatore.Modello] = {}
        self.tarature: dict[int, Taratura] = {}
        self._sottofondo = sottofondo
        self._a_parte = a_parte
        self._filo: threading.Thread | None = None
        self._ancora = False
        self._ultima_richiesta = 0.0
        self.quiete = QUIETE_PRIMA_DI_RIADDESTRARE
        self._lucchetto_del_filo = threading.Lock()
        self.esempi_di: dict[int, esempi_mod.Esempi] = {}
        self.luoghi_di: dict[int, dict[int, tuple[int, int]]] = {}
        self.il_luogo_aiuta = True
        self.griglia: tuple = (griglia.MASSIMO, False)
        self.caselle: tuple | None = None
        self.quando: str | None = None
        self.quante: int = 0
        self.pronta = False
        self.impronte: tuple | None = None
        self.pezzi: tuple | None = None
        self.pezzi_di: dict[int, tuple[int, ...]] = {}
        self._usati_di: dict[int, tuple] = {}
        self._tenuta = memoria.Ricordo("la firma delle etichette")
        self.oggetti = oggetti_aiutano.Tenute()
        self._lucchetto = threading.Lock()
        self._tabelle_dei_simili: OrderedDict = OrderedDict()
        self._lucchetto_dei_simili = threading.Lock()


    def _firma(self, connessione: sqlite3.Connection) -> tuple[int, str | None]:
        return self._tenuta.prendi(connessione,
                                   lambda: self._conta_le_etichette(connessione))

    def _conta_le_etichette(self, connessione: sqlite3.Connection):
        riga = uno(connessione,
                   "SELECT count(*) AS quante, max(creata_il) AS quando "
                   "FROM etichette WHERE origine = 'utente'")
        return (riga["quante"] if riga else 0, riga["quando"] if riga else None)

    def scaduta(self, connessione: sqlite3.Connection) -> bool:
        if not self.pronta:
            return True
        if self.il_luogo_aiuta != bool(
                leggi_impostazione(connessione, "luogo_aiuta", True)):
            return True
        if _come_si_guarda(connessione) != self.griglia:
            return True
        if self._firma(connessione) != (self.quante, self.quando):
            return True
        return pezzi_mod.firma(connessione, self.descrittore, self.versione) != self.pezzi

    def assicura(self, connessione: sqlite3.Connection) -> None:
        if not self.scaduta(connessione):
            return
        if self._sottofondo is not None:
            self._rifai_in_sottofondo()
            return
        with self._lucchetto:
            if self.scaduta(connessione):
                self._riaddestra(connessione)

    def _rifai_in_sottofondo(self) -> None:
        with self._lucchetto_del_filo:
            self._ultima_richiesta = time.monotonic()
            if self._filo is not None and self._filo.is_alive():
                self._ancora = True
                return
            self._ancora = False
            self._filo = threading.Thread(target=self._in_sottofondo,
                                          name="proposte-tipologia", daemon=True)
            self._filo.start()

    def _aspetta_la_quiete(self) -> None:
        inizio = time.monotonic()
        while True:
            with self._lucchetto_del_filo:
                ultima = self._ultima_richiesta
            adesso = time.monotonic()
            resta = min(ultima + self.quiete, inizio + ATTESA_MASSIMA) - adesso
            if resta <= 0:
                return
            time.sleep(resta)

    def _in_sottofondo(self) -> None:
        while True:
            self._aspetta_la_quiete()
            try:
                with self._sottofondo() as connessione:
                    scaduta = self.scaduta(connessione)
                if scaduta and not (self._a_parte is not None and self._a_parte(self)):
                    with self._sottofondo() as connessione, self._lucchetto:
                        if self.scaduta(connessione):
                            self._riaddestra(connessione)
            except Exception as errore:                     # noqa: BLE001
                registro.errore("proposte.riaddestra_in_sottofondo",
                                **registro.dove_si_e_rotto(errore))
                with self._lucchetto_del_filo:
                    self._filo = None
                return
            with self._lucchetto_del_filo:
                if not self._ancora:
                    self._filo = None
                    return
                self._ancora = False


    def stato(self) -> dict:
        with self._lucchetto:
            return {nome: getattr(self, nome) for nome in STATO_DELLA_BOTTEGA}

    def prendi_lo_stato(self, stato: dict) -> None:
        with self._lucchetto:
            for nome in STATO_DELLA_BOTTEGA:
                setattr(self, nome, stato[nome])

    def riaddestra(self, connessione: sqlite3.Connection) -> dict:
        with self._lucchetto:
            return self._riaddestra(connessione)

    def _riaddestra(self, connessione: sqlite3.Connection) -> dict:
        firma = self._firma(connessione)
        descrittore, versione = scegli_descrittore(connessione, self.descrittore)
        impronte = _firma_delle_impronte(connessione, descrittore, versione) if descrittore else None
        firma_dei_pezzi = pezzi_mod.firma(connessione, descrittore, versione)
        come, a_griglia = guardata = _come_si_guarda(connessione)
        caselle_firma = (_firma_delle_impronte(connessione, descrittore, versione, "griglia")
                         if descrittore and a_griglia else None)
        if (self.pronta and (descrittore, versione, impronte, guardata, caselle_firma)
                == (self.descrittore, self.versione, self.impronte, self.griglia,
                    self.caselle)):
            prima_modelli, prima_esempi = self.modelli, self.esempi_di
            prima_pezzi, prima_tarature = self._usati_di, self.tarature
        else:
            prima_modelli, prima_esempi, prima_pezzi, prima_tarature = {}, {}, {}, {}
        tarature: dict[int, Taratura] = {}
        pezzi_di: dict[int, tuple[int, ...]] = {}
        usati_di: dict[int, tuple] = {}
        il_luogo_aiuta = bool(leggi_impostazione(connessione, "luogo_aiuta", True))
        modelli: dict[int, classificatore.Modello] = {}
        esempi_di: dict[int, esempi_mod.Esempi] = {}
        luoghi_di: dict[int, dict[int, tuple[int, int]]] = {}
        saltati = 0
        pronti: dict[int, tuple[classificatore.Modello | None, Taratura]] = {}
        da_fare: list[tuple[int, esempi_mod.Esempi, list, list]] = []

        if descrittore:
            for nodo_id, gli_esempi in esempi_mod.nodi_con_esempi(
                    connessione, minimo=MINIMO_ESEMPI):
                if len(gli_esempi.si) < MINIMO_ESEMPI or gli_esempi.scelti_qui < SCELTI_ALMENO:
                    continue
                esempi_di[nodo_id] = gli_esempi
                luoghi_di[nodo_id] = _dove_stanno(connessione, gli_esempi)
                pezzi, contrari = _pezzi_di(connessione, nodo_id, gli_esempi, descrittore,
                                            versione)
                pezzi_di[nodo_id] = tuple(sagoma_id for sagoma_id, _ in pezzi)
                usati = (pezzi_di[nodo_id], tuple(sagoma_id for sagoma_id, _ in contrari))
                usati_di[nodo_id] = usati
                if (prima_esempi.get(nodo_id) == gli_esempi
                        and prima_pezzi.get(nodo_id) == usati
                        and nodo_id in prima_tarature):
                    pronti[nodo_id] = (prima_modelli.get(nodo_id), prima_tarature[nodo_id])
                else:
                    da_fare.append((nodo_id, gli_esempi, pezzi, contrari))
            pronti.update(_addestra_e_tara(connessione, da_fare, descrittore, versione,
                                           come, a_griglia))
            for nodo_id in esempi_di:
                modello, taratura = pronti[nodo_id]
                tarature[nodo_id] = taratura
                if modello is None:
                    saltati += 1
                else:
                    modelli[nodo_id] = modello

        self.descrittore, self.versione, self.impronte = descrittore, versione, impronte
        self.il_luogo_aiuta = il_luogo_aiuta
        self.griglia, self.caselle = guardata, caselle_firma
        self.esempi_di, self.luoghi_di, self.modelli = esempi_di, luoghi_di, modelli
        self.tarature = tarature
        self.pezzi, self.pezzi_di, self._usati_di = firma_dei_pezzi, pezzi_di, usati_di
        self.quante, self.quando = firma
        self.pronta = True
        sicuri = sum(1 for t in tarature.values() if t.soglia is not None)
        registro.evento("proposte.riaddestrate", nodi=len(modelli), sicuri=sicuri,
                        saltati=saltati)
        return {"descrittore": descrittore, "nodi": len(modelli), "saltati": saltati,
                "sicuri": sicuri}

    def qualcuno_e_sicuro(self) -> bool:
        return any(t.soglia is not None for t in self.tarature.values())


    def lettura_dello_scatto(self, connessione: sqlite3.Connection, scatto_id: int
                             ) -> dict:
        self.assicura(connessione)
        descrittore, versione = self.descrittore, self.versione
        impronta = _impronta_di(connessione, scatto_id, descrittore, versione)
        return {
            "scatto_id": scatto_id,
            "descrittore": descrittore,
            "versione": versione,
            "impronta": impronta,
            "caselle": (_caselle_di(connessione, scatto_id, descrittore, versione)
                        if impronta is not None else []),
            "come": str(leggi_impostazione(connessione, "griglia_come_si_somma",
                                           griglia.MASSIMO)),
            "nodi": {r["id"]: r for r in tutti(
                connessione, "SELECT id, nome, stato, soglia, genitore_id FROM nodi")},
        }

    def _letto(self, connessione: sqlite3.Connection, scatto_id: int,
               letto: dict | None) -> dict:
        if (letto is not None and letto.get("scatto_id") == scatto_id
                and letto.get("descrittore") == self.descrittore
                and letto.get("versione") == self.versione):
            return letto
        return self.lettura_dello_scatto(connessione, scatto_id)

    def per_scatto(self, connessione: sqlite3.Connection, scatto_id: int,
                   quante: int = 5, escludi: set[int] | None = None,
                   letto: dict | None = None,
                   tempi: dict[str, float] | None = None) -> list[Proposta]:
        orologio = [time.perf_counter()]

        def segna(nome: str) -> None:
            adesso = time.perf_counter()
            if tempi is not None:
                tempi[nome] = tempi.get(nome, 0.0) + adesso - orologio[0]
            orologio[0] = adesso

        letto = self._letto(connessione, scatto_id, letto)
        modelli, descrittore = self.modelli, self.descrittore
        esempi_di, luoghi_di, tarature = self.esempi_di, self.luoghi_di, self.tarature
        impronta = letto["impronta"]
        caselle, come, righe_dei_nodi = letto["caselle"], letto["come"], letto["nodi"]
        segna("lettura")
        presenze = self.oggetti.prendi(connessione)
        presenti = presenze.nello_scatto(scatto_id)
        gia = escludi or set()
        if not modelli or not descrittore or impronta is None:
            modelli = {}
        segna("oggetti")

        luogo_id, nome_del_luogo = _dove_e_stato_preso(connessione, scatto_id)
        segna("luogo")

        fuori: list[Proposta] = []
        validi = {nodo_id: modello for nodo_id, modello in modelli.items()
                  if nodo_id not in gia and righe_dei_nodi.get(nodo_id) is not None
                  and righe_dei_nodi[nodo_id]["stato"] == "attivo"}
        punteggi = _punteggi(validi, impronta, caselle, come)
        for nodo_id in validi:
            riga = righe_dei_nodi[nodo_id]
            punteggio = punteggi[nodo_id]
            gli_esempi = esempi_di.get(nodo_id)
            proposta = Proposta(
                nodo_id=nodo_id,
                nome=riga["nome"],
                percorso="",
                punteggio=punteggio,
                soglia=float(riga["soglia"]),
                esempi=gli_esempi.quanti if gli_esempi else 0,
                taratura=tarature.get(nodo_id),
                punteggio_base=punteggio,
            )
            if self.il_luogo_aiuta and luogo_id is not None and gli_esempi:
                _aggiungi_il_luogo(proposta, gli_esempi,
                                   luoghi_di.get(nodo_id, {}), luogo_id,
                                   nome_del_luogo)
            if gli_esempi:
                _aggiungi_l_oggetto(proposta, presenze, presenti, gli_esempi)
            fuori.append(proposta)
        fuori.extend(_solo_per_l_oggetto(presenze, presenti, righe_dei_nodi,
                                         gia | set(modelli), esempi_di))

        fuori.sort(key=lambda p: (not p.ci_crede, not p.per_l_oggetto, -p.punteggio))
        fuori = fuori[:quante]
        segna("punteggi")

        for proposta in fuori:
            proposta.percorso = _percorso_del_genitore(
                connessione, righe_dei_nodi[proposta.nodo_id])
            segna("percorsi")
            if impronta is not None and not proposta.senza_modello:
                proposta.simili = self.simili_confermati(
                    connessione, scatto_id, proposta.nodo_id, impronta)
            segna("simili")
        return fuori

    def piu_probabile(self, connessione: sqlite3.Connection, scatto_id: int,
                      candidati: list[dict], letto: dict | None = None) -> int | None:
        if len(candidati) < 2:
            return None
        letto = self._letto(connessione, scatto_id, letto)
        modelli, descrittore = self.modelli, self.descrittore
        tarature = self.tarature
        if not modelli or not descrittore:
            return None
        con_modello = [voce for voce in candidati if voce["nodo_id"] in modelli
                       and tarature.get(voce["nodo_id"]) is not None
                       and tarature[voce["nodo_id"]].soglia is not None]
        if not con_modello:
            return None
        impronta = letto["impronta"]
        if impronta is None:
            return None
        caselle, come, righe_dei_nodi = letto["caselle"], letto["come"], letto["nodi"]
        margini: dict[int, float] = {}
        attivi = [voce for voce in con_modello
                  if righe_dei_nodi.get(voce["nodo_id"]) is not None
                  and righe_dei_nodi[voce["nodo_id"]]["stato"] == "attivo"]
        punteggi = _punteggi({voce["nodo_id"]: modelli[voce["nodo_id"]] for voce in attivi},
                             impronta, caselle, come)
        for voce in attivi:
            riga = righe_dei_nodi[voce["nodo_id"]]
            punteggio = punteggi[voce["nodo_id"]]
            margini[voce["nodo_id"]] = punteggio - max(
                float(riga["soglia"]), tarature[voce["nodo_id"]].soglia)
        creduti = {nodo_id for nodo_id, margine in margini.items() if margine >= 0}
        if not creduti:
            return None
        genitore = {voce["nodo_id"]: voce.get("genitore_id") for voce in candidati}
        sopra = set()
        for nodo_id in creduti:
            su = genitore.get(nodo_id)
            while su is not None and su not in sopra:
                sopra.add(su)
                su = genitore.get(su)
        piu_precisi = sorted(creduti - sopra, key=lambda nodo_id: -margini[nodo_id])
        if len(piu_precisi) == 1:
            return piu_precisi[0]
        primo, secondo = piu_precisi[0], piu_precisi[1]
        if margini[primo] - margini[secondo] >= DISTACCO:
            return primo
        return None

    def simili_confermati(self, connessione: sqlite3.Connection, scatto_id: int,
                          nodo_id: int, impronta: bytes | None = None,
                          quanti: int = 5) -> list[int]:
        if impronta is None:
            impronta = _impronta_di(connessione, scatto_id, self.descrittore,
                                    self.versione)
        gli_esempi = self.esempi_di.get(nodo_id)
        if impronta is None or gli_esempi is None or not gli_esempi.si:
            return []

        if not any(x != scatto_id for x in gli_esempi.si):
            return []
        elenco, tabella = self._tabella_dei_simili(connessione, nodo_id, gli_esempi)
        if not elenco:
            return []
        vicini = vettori.piu_simili(tabella, impronta, quante=quanti + 1)
        return [elenco[indice] for indice, punteggio in vicini
                if punteggio >= VICINO and elenco[indice] != scatto_id][:quanti]

    def _tabella_dei_simili(self, connessione: sqlite3.Connection, nodo_id: int,
                            gli_esempi: esempi_mod.Esempi) -> tuple[list[int], object]:
        chiave = (nodo_id, self.descrittore, self.versione, self.impronte,
                  tuple(gli_esempi.si))
        with self._lucchetto_dei_simili:
            pronta = self._tabelle_dei_simili.get(nodo_id)
            if pronta is not None and pronta[0] == chiave:
                self._tabelle_dei_simili.move_to_end(nodo_id)
                return pronta[1], pronta[2]
        elenco, dati = impronte_mod.passata(
            connessione, self.descrittore, self.versione, "intera",
            solo_scatti=list(gli_esempi.si))
        tabella = vettori.matrice(dati) if elenco else None
        with self._lucchetto_dei_simili:
            self._tabelle_dei_simili[nodo_id] = (chiave, elenco, tabella)
            self._tabelle_dei_simili.move_to_end(nodo_id)
            while len(self._tabelle_dei_simili) > TABELLE_DEI_SIMILI:
                self._tabelle_dei_simili.popitem(last=False)
        return elenco, tabella


def _punteggio(modello: classificatore.Modello, impronta: bytes, caselle: list[bytes],
               come: str) -> float:
    punteggio = modello.punteggio_di(impronta)
    if caselle:
        punteggio = griglia.combina(
            [punteggio] + [modello.punteggio_di(c) for c in caselle], come)
    return punteggio


def _punteggi(modelli: dict[int, classificatore.Modello], impronta: bytes,
              caselle: list[bytes], come: str) -> dict[int, float]:
    if not modelli:
        return {}
    numpy = vettori.numpy_o_spiega()
    quali = list(modelli)
    pesi = numpy.stack([numpy.asarray(modelli[n].pesi) for n in quali], axis=1)
    scarti = numpy.asarray([modelli[n].scarto for n in quali], dtype=numpy.float64)

    def calcola(righe: list[bytes]):
        tabella = numpy.frombuffer(b"".join(righe), dtype="<f4").reshape(len(righe), -1)
        return 1.0 / (1.0 + numpy.exp(-(tabella @ pesi + scarti)))

    valori = calcola([impronta])[0]
    if caselle:
        tutti_i_punteggi = numpy.vstack([valori, calcola(caselle)])
        if come == griglia.MEDIA:
            valori = tutti_i_punteggi.mean(axis=0)
        else:
            valori = tutti_i_punteggi.max(axis=0)
    return {n: float(v) for n, v in zip(quali, valori.tolist(), strict=True)}


def scegli_descrittore(connessione: sqlite3.Connection,
                       voluto: str | None = None) -> tuple[str | None, str | None]:
    quante = {(nome, versione): int(uno(
        connessione,
        "SELECT count(DISTINCT scatto_id) AS quante FROM impronte "
        "WHERE descrittore = ? AND versione = ? AND inquadratura = 'intera'",
        nome, versione)["quante"]) for nome, versione in impronte_mod.modelli_presenti(connessione)}
    quante = {chiave: numero for chiave, numero in quante.items() if numero}
    if not quante:
        return None, None
    piene = max(quante.values()) * COPERTURA
    pronti: dict[str, tuple[int, str]] = {}
    for (nome, versione), numero in quante.items():
        if numero >= piene and numero > pronti.get(nome, (-1, ""))[0]:
            pronti[nome] = (numero, versione)
    for nome in ([voluto] if voluto else []) + list(PREFERENZA) + sorted(pronti):
        if nome in pronti:
            return nome, pronti[nome][1]
    return None, None


def _caselle_di(connessione: sqlite3.Connection, scatto_id: int,
                descrittore: str | None, versione: str | None) -> list[bytes]:
    if not descrittore or not versione:
        return []
    if not leggi_impostazione(connessione, "impronte_a_griglia", False):
        return []
    _, valori = impronte_mod.della_griglia(connessione, descrittore, versione,
                                           solo_scatti=[scatto_id])
    return valori


def _impronta_di(connessione: sqlite3.Connection, scatto_id: int,
                 descrittore: str | None, versione: str | None) -> bytes | None:
    if not descrittore or not versione:
        return None
    riga = impronte_mod.una(connessione, scatto_id, descrittore, versione,
                            "intera", 0)
    return riga["valori"] if riga else None


def _firma_delle_impronte(connessione: sqlite3.Connection, descrittore: str,
                          versione: str | None, quali: str = "intera") -> tuple:
    dove = ("inquadratura = 'intera'" if quali == "intera"
            else "inquadratura GLOB 'griglia_r[0-9][0-9]c[0-9][0-9]'")
    riga = uno(connessione,
               "SELECT count(*) AS quante, max(calcolata_il) AS quando FROM impronte "
               f"WHERE descrittore = ? AND versione = ? AND {dove}",
               descrittore, versione)
    return (riga["quante"], riga["quando"]) if riga else (0, None)


def _come_si_guarda(connessione: sqlite3.Connection) -> tuple[str, bool]:
    return (str(leggi_impostazione(connessione, "griglia_come_si_somma", griglia.MASSIMO)),
            bool(leggi_impostazione(connessione, "impronte_a_griglia", False)))


def _a_passo(trovati: list, al_massimo: int) -> list:
    if len(trovati) <= al_massimo:
        return trovati
    passo = len(trovati) / al_massimo
    return [trovati[int(i * passo)] for i in range(al_massimo)]


def _pezzi_di(connessione: sqlite3.Connection, nodo_id: int, gli_esempi: esempi_mod.Esempi,
              descrittore: str, versione: str
              ) -> tuple[list[tuple[int, bytes]], list[tuple[int, bytes]]]:
    ramo = nodi.discendenti(connessione, nodo_id)
    trovati = pezzi_mod.del_nodo(connessione, ramo, set(gli_esempi.si), descrittore, versione)
    if len(trovati) < MINIMO_ESEMPI:
        return [], []
    trovati = _a_passo(trovati, max(MINIMO_ESEMPI, PEZZI_PER_SCATTO * len(gli_esempi.si)))
    vicini = set(ramo) | set(nodi.antenati(connessione, nodo_id))
    contrari = pezzi_mod.contrari(connessione, vicini, set(gli_esempi.si), descrittore,
                                  versione)
    return trovati, _a_passo(contrari, len(trovati))


def _scatto_delle_sagome(connessione: sqlite3.Connection, quali: list[int]) -> dict[int, int]:
    fuori: dict[int, int] = {}
    for riga in tutti(connessione,
                      "SELECT id, scatto_id FROM sagome WHERE id IN (SELECT value FROM json_each(?))",
                      json.dumps(list(dict.fromkeys(int(q) for q in quali)))):
        fuori[riga["id"]] = riga["scatto_id"]
    return fuori


def soglia_sicura(punteggi, veri) -> Taratura:
    coppie = sorted(zip((float(p) for p in punteggi), (bool(v) for v in veri),
                        strict=True), key=lambda c: -c[0])
    giuste = dette = 0
    scelta = Taratura(None, provati=len(coppie))
    posto = 0
    while posto < len(coppie):
        livello = coppie[posto][0]
        while posto < len(coppie) and coppie[posto][0] == livello:
            dette += 1
            giuste += coppie[posto][1]
            posto += 1
        if fiducia.giuste_almeno(giuste, dette) >= fiducia.GIUSTE_ALMENO:
            scelta = Taratura(livello, giuste, dette, len(coppie))
    return scelta


def _addestra_e_tara(connessione: sqlite3.Connection, da_fare: list, descrittore: str,
                     versione: str, come: str, a_griglia: bool
                     ) -> dict[int, tuple[classificatore.Modello | None, Taratura]]:
    numpy = vettori.numpy_o_spiega()
    fuori: dict[int, tuple[classificatore.Modello | None, Taratura]] = {}
    if not da_fare:
        return fuori
    elenco, dati = impronte_mod.passata(
        connessione, descrittore, versione, "intera",
        solo_scatti=list(dict.fromkeys(s for _, e, _, _ in da_fare for s in e.scatti)))
    riga_di = {scatto_id: indice for indice, scatto_id in enumerate(elenco)}
    raffica_di = {**divisione.raffiche_di_tutti(connessione),
                  **divisione.per_divisione(connessione, elenco)}
    caselle: dict[int, list[bytes]] = {}
    if a_griglia and elenco:
        chi, valori = impronte_mod.della_griglia(connessione, descrittore, versione,
                                                 solo_scatti=elenco)
        for scatto_id, casella in zip(chi, valori, strict=True):
            caselle.setdefault(scatto_id, []).append(casella)
    di_chi = _scatto_delle_sagome(connessione, [sagoma for _, _, pezzi, contrari in da_fare
                                                for sagoma, _ in pezzi + contrari])

    gruppi: list[classificatore.Gruppo] = []
    lavori = []
    for nodo_id, gli_esempi, pezzi, contrari in da_fare:
        quali, risposte = [], []
        for scatto_id, risposta in dict(zip(gli_esempi.scatti, gli_esempi.risposte,
                                            strict=True)).items():
            if scatto_id in riga_di:
                quali.append(scatto_id)
                risposte.append(risposta)
        if len(quali) < MINIMO_ESEMPI or not any(risposte) or all(risposte):
            fuori[nodo_id] = (None, Taratura(None, provati=len(quali)))
            continue
        aggiunti = pezzi + contrari
        fette = divisione.a_fette([raffica_di[scatto_id] for scatto_id in quali],
                                  FETTE_DELLA_PROVA)
        padroni = [di_chi.get(sagoma) for sagoma, _ in aggiunti]
        maschere = _maschere(quali, fette, padroni, raffica_di)
        gruppi.append(classificatore.Gruppo(
            righe=[riga_di[scatto_id] for scatto_id in quali], risposte=risposte,
            maschere=maschere,
            aggiunte=vettori.matrice([valori for _, valori in aggiunti]) if aggiunti else None,
            risposte_aggiunte=[1.0] * len(pezzi) + [0.0] * len(contrari)))
        lavori.append((nodo_id, quali, risposte, fette))

    if gruppi:
        allenati = classificatore.addestra_a_gruppi(vettori.matrice(dati), gruppi)
    else:
        allenati = []
    for (nodo_id, quali, risposte, fette), modelli in zip(lavori, allenati, strict=True):
        veri = numpy.asarray(risposte, dtype=numpy.float64)
        punteggi = numpy.full(len(quali), numpy.nan)
        for fetta, modello in zip(fette, modelli[1:], strict=True):
            if modello is None:
                continue
            for indice in fetta:
                punteggi[indice] = _punteggio(modello, dati[riga_di[quali[indice]]],
                                              caselle.get(quali[indice], []), come)
        provati = ~numpy.isnan(punteggi)
        fuori[nodo_id] = (modelli[0], soglia_sicura(punteggi[provati], veri[provati] > 0.5))
    return fuori


def _maschere(quali: list[int], fette: list[list[int]], padroni: list, raffica_di: dict):
    numpy = vettori.numpy_o_spiega()
    maschere = numpy.ones((1 + len(fette), len(quali) + len(padroni)), dtype=bool)
    for numero, fetta in enumerate(fette, start=1):
        maschere[numero, fetta] = False
        lasciati = {quali[i] for i in fetta}
        raffiche = {raffica_di.get(scatto_id) for scatto_id in lasciati} - {None}
        for posto, padrone in enumerate(padroni):
            if padrone in lasciati or raffica_di.get(padrone) in raffiche:
                maschere[numero, len(quali) + posto] = False
    return maschere


def _dove_e_stato_preso(connessione: sqlite3.Connection, scatto_id: int
                        ) -> tuple[int | None, str]:
    riga = uno(connessione,
               "SELECT s.luogo_id, l.nome FROM scatti s "
               "LEFT JOIN luoghi l ON l.id = s.luogo_id WHERE s.id = ?",
               scatto_id)
    if riga is None or riga["luogo_id"] is None:
        return None, ""
    return int(riga["luogo_id"]), riga["nome"] or ""


def _dove_stanno(connessione: sqlite3.Connection, gli_esempi: esempi_mod.Esempi
                 ) -> dict[int, tuple[int, int]]:
    conto: dict[int, list[int]] = {}
    if not gli_esempi.scatti:
        return {}
    segni = dict(zip(gli_esempi.scatti, gli_esempi.risposte, strict=True))
    righe = tutti(connessione,
                  "SELECT id, luogo_id FROM scatti WHERE id IN (SELECT value FROM json_each(?)) "
                  "AND luogo_id IS NOT NULL",
                  json.dumps(list(dict.fromkeys(int(q) for q in gli_esempi.scatti))))
    for riga in righe:
        casella = conto.setdefault(int(riga["luogo_id"]), [0, 0])
        casella[1] += 1
        if segni.get(riga["id"]):
            casella[0] += 1
    return {luogo: (si, quanti) for luogo, (si, quanti) in conto.items()}


def _aggiungi_il_luogo(proposta: Proposta, gli_esempi: esempi_mod.Esempi,
                       nei_luoghi: dict[int, tuple[int, int]],
                       luogo_id: int, nome_del_luogo: str) -> None:
    si_qui, decisi_qui = nei_luoghi.get(luogo_id, (0, 0))
    proposta.luogo = nome_del_luogo
    proposta.esempi_nel_luogo = decisi_qui
    proposta.si_nel_luogo = si_qui
    if decisi_qui < MINIMO_NEL_LUOGO or not gli_esempi.quanti:
        return

    base = len(gli_esempi.si) / gli_esempi.quanti
    if base <= 0 or base >= 1:
        return
    quota = (si_qui + ATTRITO * base) / (decisi_qui + ATTRITO)
    quota = min(max(quota, 1e-6), 1 - 1e-6)

    spinta = _logit(quota) - _logit(base)
    spinta = max(-MASSIMA_SPINTA, min(MASSIMA_SPINTA, spinta))
    if not spinta:
        return

    prima = min(max(proposta.punteggio, 1e-6), 1 - 1e-6)
    dopo = 1.0 / (1.0 + math.exp(-(_logit(prima) + spinta)))
    proposta.spinta = dopo - proposta.punteggio
    proposta.punteggio = dopo


def _logit(p: float) -> float:
    return math.log(p / (1.0 - p))


def _aggiungi_l_oggetto(proposta: Proposta, presenze: oggetti_aiutano.Presenze,
                        presenti: set[int], gli_esempi: esempi_mod.Esempi) -> None:
    voce = oggetti_aiutano.migliore(presenze, presenti, proposta.nodo_id,
                                    gli_esempi.si, gli_esempi.no)
    if voce is None or not voce.spinta:
        return
    proposta.dall_oggetto = voce
    proposta.punteggio = oggetti_aiutano.spingi(proposta.punteggio, voce.spinta)


def _solo_per_l_oggetto(presenze: oggetti_aiutano.Presenze, presenti: set[int],
                        righe_dei_nodi: dict, tranne: set[int],
                        esempi_di: dict[int, esempi_mod.Esempi]) -> list[Proposta]:
    fuori = []
    for nodo_id, collegati in presenze.collegati.items():
        if nodo_id in tranne or not collegati & presenti:
            continue
        riga = righe_dei_nodi.get(nodo_id)
        if riga is None or riga["stato"] != "attivo":
            continue
        gli_esempi = esempi_di.get(nodo_id)
        voce = oggetti_aiutano.migliore(
            presenze, collegati & presenti, nodo_id,
            gli_esempi.si if gli_esempi else [], gli_esempi.no if gli_esempi else [])
        if voce is None or voce.spinta <= 0:
            continue
        fuori.append(Proposta(nodo_id=nodo_id, nome=riga["nome"], percorso="",
                              punteggio=voce.quota, soglia=float(riga["soglia"]),
                              esempi=gli_esempi.quanti if gli_esempi else 0,
                              dall_oggetto=voce, senza_modello=True))
    return fuori


def _percorso_del_genitore(connessione: sqlite3.Connection,
                           riga: sqlite3.Row) -> str:
    if riga["genitore_id"] is None:
        return ""
    return nodi.percorso(connessione, riga["genitore_id"])
