from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from officina import anticipo, registro
from officina.corpi import parti as parti_lavoro
from officina.descrittori import torcia
from officina.errori import DaRifare, ErroreOfficina
from officina.modello import oggetti as elenco

MODELLO = parti_lavoro.MODELLO
VERSIONE = "1"
SCATTI_A_TURNO = parti_lavoro.SCATTI_A_TURNO


@dataclass
class Avanzamento:
    fatti: int = 0
    saltati: int = 0
    trovati: int = 0
    totale: int = 0
    motivi: dict[str, int] = field(default_factory=dict)

    def a_parole(self) -> str:
        return (f"oggetti: {self.trovati} in {self.fatti} scatti · "
                f"saltati {self.saltati}")


def cosa_manca(cartella_modelli: Path) -> str:
    if parti_lavoro.cosa_manca(cartella_modelli):
        return "Per gli oggetti serve SAM 3, che arriva con i modelli del corpo."
    return ""


def apri_il_cercatore(cartella_modelli: Path):
    from officina.corpi.sam3 import Separatore

    casa = Path(cartella_modelli) / parti_lavoro.rilevatore_mod.NOME / (
        parti_lavoro.rilevatore_mod.CARTELLA_SAM3)
    return Separatore(casa, elenco.SICUREZZA_SALVATA)


def quadri_di(archivio, scatto_id: int):
    return parti_lavoro.quadri_di(archivio, scatto_id, solo_con_corpi=False)


def unisci(visti: list) -> list:
    tenuti: list = []
    for voce in sorted(visti, key=lambda v: -v[1]):
        if all(elenco.sovrapposti(voce[0], altra[0]) < elenco.STESSO_OGGETTO
               for altra in tenuti):
            tenuti.append(voce)
    return tenuti


class Passata:

    def __init__(self, archivio, cercatore=None,
                 fermato: Callable[[], bool] | None = None, descrittore=None, carta=None):
        self.archivio = archivio
        self._cercatore = cercatore
        self._descrittore = descrittore
        self._carta = carta
        self._descrittore_mio = False
        self._imparati: dict = {}
        self.avanzamento = Avanzamento()
        self._fermati = threading.Event()
        self._fuori = fermato
        self._saltati: set[int] = set()

    @property
    def cercatore(self):
        if self._cercatore is None:
            self._cercatore = apri_il_cercatore(self.archivio.dove.modelli)
        return self._cercatore

    def ferma(self) -> None:
        self._fermati.set()

    @property
    def fermata(self) -> bool:
        return self._fermati.is_set() or bool(self._fuori and self._fuori())

    def quanti_mancano(self) -> int:
        with self.archivio.lettura() as connessione:
            return elenco.quanti_mancano(connessione)

    def esegui(self, al_passo: Callable[[Avanzamento], None] | None = None,
               quanti: int | None = None) -> Avanzamento:
        self.avanzamento.totale = self.quanti_mancano()
        if quanti:
            self.avanzamento.totale = min(self.avanzamento.totale, quanti)
        try:
            self._prova_gli_imparati()
            while not self.fermata:
                resta = SCATTI_A_TURNO
                if quanti:
                    resta = min(resta, quanti - self.avanzamento.fatti
                                - self.avanzamento.saltati)
                if resta <= 0:
                    break
                with self.archivio.lettura() as connessione:
                    gruppo = elenco.da_fare(connessione, resta, tranne=self._saltati)
                    parole = elenco.cercati(connessione)
                if not gruppo:
                    break
                letture = anticipo.Letture(
                    [scatto_id for scatto_id, _ in gruppo],
                    lambda scatto_id: quadri_di(self.archivio, scatto_id),
                    lambda: self.fermata, "oggetti-legge")
                try:
                    for scatto_id, da_cercare in gruppo:
                        if self.fermata:
                            break
                        self._fai(scatto_id, [o for o in da_cercare if o in parole],
                                  parole, letture)
                finally:
                    letture.close()
                if al_passo:
                    al_passo(self.avanzamento)
        finally:
            if self._descrittore_mio and self._descrittore is not None:
                self._descrittore.chiudi()
            if self._cercatore is not None:
                self._cercatore.spegni()
        registro.evento("oggetti.passata", fatti=self.avanzamento.fatti,
                        trovati=self.avanzamento.trovati, saltati=self.avanzamento.saltati)
        return self.avanzamento

    def _prova_gli_imparati(self) -> None:
        try:
            self._prepara_gli_imparati()
        except (ErroreOfficina, RuntimeError, OSError) as guasto:
            if isinstance(guasto, RuntimeError) and torcia.memoria_finita(guasto):
                torcia.libera()
            registro.avviso("oggetti.imparati_non_pronti", motivo=registro.tipo_di(guasto))
            self._imparati = {}

    def _prepara_gli_imparati(self) -> None:
        from officina.corpi import oggetti_imparati as imp
        from officina.corpi import prova_oggetti_imparati as prova_imp

        if self._carta is None:
            with self.archivio.lettura() as connessione:
                if not imp.esistono(connessione):
                    return
            self._descrittore, self._carta = prova_imp.apri_il_descrittore(self.archivio)
            self._descrittore_mio = self._descrittore is not None
        if self._carta is None:
            return
        with self.archivio.scrittura() as connessione:
            vecchi = imp.da_rimisurare(connessione, self._carta.nome, self._carta.versione)
            for oggetto_id in vecchi:
                imp.spegni(connessione, oggetto_id)
        if not vecchi:
            with self.archivio.scrittura() as connessione:
                self._imparati = imp.accesi(connessione, self._carta.nome, self._carta.versione,
                                            getattr(self._carta, "dimensione", None))
        if not vecchi and not self._imparati:
            return
        self._descrittore.apri()
        for oggetto_id in vecchi:
            if self.fermata:
                return
            try:
                prova_imp.Misuratore(self.archivio, self.cercatore, self._descrittore,
                                     self._carta, fermata=lambda: self.fermata
                                     ).misura_oggetto(oggetto_id)
            except prova_imp.Fermata:
                return
        if vecchi:
            with self.archivio.scrittura() as connessione:
                self._imparati = imp.accesi(connessione, self._carta.nome, self._carta.versione,
                                            getattr(self._carta, "dimensione", None))

    def _riquadri(self, immagine, da_cercare: list[int], parole: dict[int, str]) -> dict:
        from officina.corpi import imparate
        from officina.corpi import oggetti_imparati as imp
        from officina.descrittori import griglia

        qui = {o: m for o, m in self._imparati.items() if o in da_cercare}
        if not qui:
            return {}
        try:
            impronte = imparate.impronte_delle_caselle(self._descrittore, self._carta, immagine)
        except RuntimeError as guasto:
            if not torcia.memoria_finita(guasto):
                raise
            torcia.libera()
            return {}
        caselle = griglia.caselle(immagine.size[0], immagine.size[1], imparate.CASELLE)
        if len(caselle) != len(impronte):
            return {}
        return imp.riquadri_per_sam(qui, parole, impronte, caselle)

    def _fai(self, scatto_id: int, da_cercare: list[int], parole: dict[int, str],
             letture: anticipo.Letture) -> None:
        pezzi = letture.di(scatto_id)
        try:
            trovati = self._cerca(da_cercare, parole, pezzi)
            file_id = letture.testa
        except anticipo.Esaurite:
            self._salta(scatto_id, "fermato")
            return
        except DaRifare as errore:
            letture.scarta(scatto_id, pezzi)
            self._salta(scatto_id, errore.codice)
            return
        except ErroreOfficina as errore:
            letture.scarta(scatto_id, pezzi)
            self._salta(scatto_id, errore.codice or "non_letto")
            self._segna_non_letto(scatto_id, da_cercare)
            return
        except Exception as guasto:          # noqa: BLE001
            letture.scarta(scatto_id, pezzi)
            if torcia.memoria_finita(guasto):
                self._salta(scatto_id, "memoria_finita")
                torcia.libera()
                return
            registro.errore("oggetti.non_cercati", scatto=scatto_id,
                            **registro.dove_si_e_rotto(guasto))
            self._salta(scatto_id, "non_letto")
            self._segna_non_letto(scatto_id, da_cercare)
            return
        with self.archivio.scrittura() as connessione:
            for oggetto_id in da_cercare:
                voce = elenco.uno_solo(connessione, oggetto_id)
                if voce is None or voce["parola"] != parole[oggetto_id]:
                    continue
                self.avanzamento.trovati += elenco.salva(
                    connessione, scatto_id, file_id, oggetto_id, trovati[oggetto_id],
                    MODELLO, VERSIONE)
        self.avanzamento.fatti += 1

    def _cerca(self, da_cercare: list[int], parole: dict[int, str], pezzi):
        trovati: dict[int, list] = {oggetto_id: [] for oggetto_id in da_cercare}
        sinonimi = {oggetto_id: elenco.parole_di(parole[oggetto_id])
                    for oggetto_id in da_cercare}
        tutte = list(dict.fromkeys(p for lista in sinonimi.values() for p in lista))
        for _, (numero, immagine) in pezzi:
            if self.fermata:
                raise DaRifare("Fermato a metà.", codice="fermato")
            riquadri = self._riquadri(immagine, da_cercare, parole) if self._imparati else {}
            if riquadri:
                esito = self.cercatore.cerca_con_sagome(immagine, tutte, riquadri=riquadri)
            else:
                esito = self.cercatore.cerca_con_sagome(immagine, tutte)
            for oggetto_id in da_cercare:
                visti = [voce for parola in sinonimi[oggetto_id]
                         for voce in esito.get(parola, [])]
                for riquadro, sicurezza, maschera in unisci(visti):
                    trovati[oggetto_id].append((numero, riquadro, sicurezza, maschera))
        return trovati

    def _salta(self, scatto_id: int, codice: str) -> None:
        self._saltati.add(scatto_id)
        self.avanzamento.saltati += 1
        self.avanzamento.motivi[codice] = self.avanzamento.motivi.get(codice, 0) + 1

    def _segna_non_letto(self, scatto_id: int, da_cercare: list[int]) -> None:
        with self.archivio.scrittura() as connessione:
            for oggetto_id in da_cercare:
                if elenco.uno_solo(connessione, oggetto_id) is None:
                    continue
                elenco.segna_non_letto(connessione, scatto_id, oggetto_id, MODELLO, VERSIONE)


def _da_provare(connessione, quanti: int) -> list[int]:
    from officina.archivio.database import tutti

    return [riga["scatto_id"] for riga in tutti(
        connessione,
        "SELECT DISTINCT i.scatto_id FROM impronte i JOIN scatti s ON s.id = i.scatto_id "
        "WHERE i.inquadratura = 'intera' AND s.genere != 'video' "
        "ORDER BY random() LIMIT ?", quanti)]


def prova(archivio, parola: str, quanti: int = 12, cercatore=None) -> list[dict]:
    _nome, parola = elenco.controlla("prova", parola, False)
    with archivio.lettura() as connessione:
        scatti = _da_provare(connessione, quanti)
    mio = cercatore is None
    cercatore = cercatore if cercatore is not None else apri_il_cercatore(
        archivio.dove.modelli)
    fuori = []
    try:
        for scatto_id in scatti:
            try:
                file_id, quadri = quadri_di(archivio, scatto_id)
                for _numero, immagine in quadri:
                    sinonimi = elenco.parole_di(parola)
                    esito = cercatore.cerca(immagine, sinonimi)
                    visti = [voce for una in sinonimi for voce in esito.get(una, [])]
                    fuori.append({"scatto_id": scatto_id, "file_id": file_id, "trovate": [
                        {"riquadro": list(riquadro), "sicurezza": round(sicurezza, 3)}
                        for riquadro, sicurezza in unisci(visti)]})
                    break
            except ErroreOfficina:
                continue
    finally:
        if mio:
            cercatore.spegni()
    return fuori
