from __future__ import annotations

import contextlib
import hashlib
import json
import sqlite3
import sys
import threading
import time
from pathlib import Path
from typing import Iterator

from officina import registro
from officina import forziere
from officina.archivio import apertura, copie, database, memoria, migrazioni, motore
from officina.errori import ArchivioChiuso, ErroreOfficina
from officina.sicuro import figli
from officina.impostazioni import (PREDEFINITE, REALE, SOLO_QUESTA_MACCHINA,
                                   Posizione, chiave_locale, posizione,
                                   questa_macchina, valore_ammesso)

RICORDI_DELLA_VISTA = ("ultimo_filtro", "ultimo_scatto")
RICORDI_DEGLI_SCATTI = "ultimo_scatto_"
RICORDI_OGNI_SECONDI = 60.0
RIPASSO_OGNI_SECONDI = 4 * 3600.0
RIPASSO_FRESCO_SECONDI = 3600.0
_MANCANTE = object()
VALORI_DI_SERIE_CAMBIATI = {"blocco_dopo_minuti": 0}
POCA_MEMORIA_PER_COMPATTARE = (
    "Non posso compattare adesso: l'archivio è cifrato e il lavoro si fa tutto in memoria, "
    "ma la memoria libera è meno del doppio del database. Chiudi qualche programma e "
    "riprova. Non ho toccato niente.")
CARTELLA_PROVVISORIA_RIFIUTATA = (
    "Non posso compattare: SQLite non accetta la cartella dell'archivio per il suo lavoro "
    "provvisorio, e fuori dall'archivio non scrivo. Non ho toccato niente.")


SOLO_NUMERI_DELLE_PROVE = "sagome_prova_sul_video:fotogrammi:"
_impostazioni_tenute = memoria.Ricordo("le impostazioni")


def _passo(nome: str) -> None:
    cronometro = sys.modules.get("officina.programma.cronometro")
    if cronometro is not None:
        cronometro.passo(nome)


def _chi_e(filo: threading.Thread | None) -> str:
    if filo is None:
        return "lavoro sconosciuto"
    cornice = sys._current_frames().get(filo.ident)
    funzioni = []
    while cornice is not None and len(funzioni) < 6:
        modulo = cornice.f_globals.get("__name__", "")
        if modulo.startswith("officina."):
            funzioni.append(f"{modulo.removeprefix('officina.')}.{cornice.f_code.co_name}")
        cornice = cornice.f_back
    nome = filo.name.split(" ")[0] if filo.name.startswith("Thread-") else filo.name
    return " · ".join([nome, *reversed(funzioni)])


def _metti_se_si_legge(valori: dict, chiave: str, scritto: str) -> None:
    try:
        letto = json.loads(scritto)
    except (TypeError, ValueError):
        return
    if chiave in PREDEFINITE:
        try:
            letto = valore_ammesso(chiave, letto)
        except ValueError:
            return
    valori[chiave] = letto


class Archivio:

    def __init__(self, dove: Posizione):
        self.dove = dove
        self._connessione: sqlite3.Connection | None = None
        self._lucchetto = threading.RLock()
        self._lucchetto_dei_lettori = threading.Lock()
        self._lucchetto_delle_copie = threading.Lock()
        self._registro: registro.Registro | None = None
        self._parola: str | None = None
        self._agganciato = False
        self._modifiche_all_apertura = 0
        self._solo_ricordi = 0
        self._in_sospeso: dict[str, str] = {}
        self._lucchetto_sospesi = threading.Lock()
        self._sospesi_salvati_il = time.monotonic()
        self._salva_sospesi: threading.Thread | None = None
        self._di_servizio = 0
        self._cambiato_all_apertura = False
        self._copia_in_sottofondo: Path | None = None
        self._conteggio_visto = -1
        self._ultimo_ripasso = time.monotonic()
        self._lettori = threading.local()
        self._tutti_i_lettori: list[sqlite3.Connection] = []
        self._chi_legge: dict[int, threading.Thread] = {}
        self._lettori_liberi: list = []
        self._lettori_in_comune = False

    def apri(self, password: str | None = None) -> "Archivio":
        with self._lucchetto_delle_copie, self._lucchetto:
            return self._apri(password)

    def _apri(self, password: str | None) -> "Archivio":
        if self._connessione is not None:
            return self

        cassa = forziere.per(self.dove)
        cassa.sistema()
        if cassa.acceso:
            if not password:
                raise forziere.ForziereChiuso(
                    "Questo archivio è dentro un forziere: serve la password. "
                    "Il programma la chiede all'avvio; se stai chiamando "
                    "qualcosa a mano, passala tu.")
            cassa.apri(password)
            self._parola = password

        self.dove.prepara()
        self._registro = registro.Registro(self.dove.registro)
        registro.imposta(self._registro)

        try:
            copie.pulisci_i_resti(self.dove)
        except Exception:
            registro.errore("copie.resti_non_tolti")
        try:
            copie.rimetti_se_prenotata(self.dove)
        except Exception:
            registro.errore("copie.ripristino_fallito")
        try:
            copie.pota(self.dove)
        except OSError:
            registro.errore("copie.potatura_fallita")

        nuovo = not self.dove.database.exists()
        self._connessione = database.connetti(self.dove.database, principale=True)
        self._dopo_una_chiusura_di_colpo(nuovo)

        apertura.comincia()
        try:
            if not nuovo and migrazioni.da_applicare(self._connessione):
                apertura.passo("Copia di sicurezza prima dell'aggiornamento")
                _, riusata = copie.copia_prima_dell_aggiornamento(
                    self._connessione, self.dove)
                if riusata:
                    apertura.rinomina("Copia di sicurezza: uguale a quella di chiusura, "
                                      "tenuta da parte")

            def al_passo(migrazione, numero, quante):
                apertura.passo(f"Aggiornamento {numero} di {quante}: "
                               f"{migrazione.descrizione}")

            cambiato = bool(migrazioni.aggiorna(self._connessione, al_passo))
            if not nuovo and (cambiato
                              or database.non_ha_mai_guardato(self._connessione)):
                apertura.passo("Statistiche del database")
                database.impara_com_e_fatto(self._connessione)
            self._sistema_i_percorsi_spostati()
        finally:
            apertura.finisci()
        if nuovo:
            self._scrivi_valori_di_partenza()
        else:
            self._aggiorna_i_valori_di_serie_mai_toccati()
        self._cambiato_all_apertura = nuovo or cambiato
        self._modifiche_all_apertura = self._connessione.total_changes
        self._solo_ricordi = 0
        self._di_servizio = 0

        registro.evento("archivio.aperto", nuovo=nuovo)
        self._lettori_in_comune = motore.e_cifrata(self._connessione)
        if self._lettori_in_comune:
            from officina.archivio import in_memoria

            in_memoria.parti(self)
        return self

    def _dopo_una_chiusura_di_colpo(self, nuovo: bool) -> None:
        from officina.archivio import chiusura

        try:
            if not nuovo and chiusura.era_aperto(self.dove):
                chiusura.controlla(self._connessione, self.dove,
                                   chiusura.ultima_fase(self.dove))
            chiusura.segna_aperto(self.dove)
        except Exception:
            registro.errore("chiusura.controllo_fallito")

    def aggancia(self, chiave: bytes | None) -> Archivio:
        if not self.dove.database.is_file():
            raise ArchivioChiuso("L'archivio non è aperto.")
        if chiave is not None:
            forziere.aggancia_la_chiave(self.dove.radice, chiave, forziere.per(self.dove).file)
        elif forziere.chiuso_a_chiave(self.dove):
            raise forziere.ForziereChiuso("L'archivio è chiuso: aprilo e riprova.")
        self._agganciato = True
        self._registro = registro.Registro(self.dove.registro)
        registro.imposta(self._registro)
        with self._lucchetto:
            self._connessione = database.connetti(self.dove.database, principale=True)
            motore.si_legge(self._connessione)
        self._modifiche_all_apertura = self._connessione.total_changes
        self._lettori_in_comune = motore.e_cifrata(self._connessione)
        return self

    def _sgancia(self) -> None:
        self.salva_i_ricordi()
        self._chiudi_i_lettori()
        with self._lucchetto:
            self._connessione.close()
            self._connessione = None
        forziere.dimentica_la_chiave(self.dove.radice)

    def chiudi(self, con_copia: bool = True, prima_del_forziere=None) -> None:
        if self._agganciato:
            if self._connessione is not None:
                self._sgancia()
            return
        a_parte = sys.modules.get("officina.web.in_disparte")
        if a_parte is not None and self._connessione is not None:
            a_parte.chiudi_se_ce_ne_sono()
            _passo("lavori a parte chiusi")
        from officina.archivio import copie_piccole, riserva

        riserva.ferma_e_aspetta()
        _passo("copia di riserva fermata")
        copie_piccole.ferma_e_aspetta()
        _passo("copie da rimpicciolire fermate")
        with self._lucchetto_delle_copie:
            _passo("attesa delle copie in corso")
            self._chiudi(con_copia, prima_del_forziere)

    def _chiudi(self, con_copia: bool, prima_del_forziere=None) -> None:
        if self._connessione is None:
            return
        cercatore = sys.modules.get("officina.ricerca")
        if cercatore is not None:
            cercatore.dimentica_le_impronte()
        _passo("impronte dimenticate")
        self.salva_i_ricordi()
        _passo("ricordi salvati")
        from officina.archivio import in_memoria

        in_memoria.ferma()
        self._chiudi_i_lettori()
        _passo("lettori chiusi")
        self._fase("statistiche", con_copia)
        try:
            if time.monotonic() - self._ultimo_ripasso >= RIPASSO_FRESCO_SECONDI:
                with self._lucchetto:
                    database.ripassa_com_e_fatto(self._connessione)
        except Exception:
            registro.errore("archivio.statistiche_non_aggiornate")
        _passo("statistiche del database")
        try:
            if con_copia and self._serve_la_copia():
                self._fase("copia", con_copia)
                with self._lucchetto:
                    self._connessione.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    copie.fai_copia(self._connessione, self.dove, "chiusura")
                _passo("copia di chiusura")
        except Exception:
            registro.errore("copie.fallita")
        finally:
            self._fase("database", con_copia)
            with self._lucchetto:
                self._connessione.close()
                self._connessione = None
            _passo("database chiuso")
            from officina.archivio import memoria

            memoria.chiudi_le_sentinelle(str(self.dove.database))
            from officina.archivio import chiusura

            try:
                chiusura.segna_chiuso(self.dove)
            except OSError:
                registro.errore("chiusura.segno_non_tolto")
            _passo("segno di chiusura")
            registro.evento("archivio.chiuso")
            if prima_del_forziere is not None:
                prima_del_forziere()
            self._rimetti_nel_forziere()
            _passo("forziere richiuso")

    def _fase(self, fase: str, con_copia: bool) -> None:
        if not con_copia:
            return
        from officina.archivio import chiusura

        chiusura.segna_la_fase(self.dove, fase)

    def _serve_la_copia(self) -> bool:
        if self._cambiato_all_apertura or not copie.elenco(self.dove):
            return True
        fatte = (self._connessione.total_changes - self._modifiche_all_apertura
                 - self._solo_ricordi)
        return fatte > 0

    def ripassa_se_fermo(self) -> bool:
        if time.monotonic() - self._ultimo_ripasso < RIPASSO_OGNI_SECONDI:
            return False
        with self._lucchetto:
            if self._connessione is None:
                return False
            database.ripassa_com_e_fatto(self._connessione)
            self._ultimo_ripasso = time.monotonic()
        return True

    def copia_se_fermo(self) -> bool:
        with self._lucchetto_delle_copie:
            with self._lucchetto:
                if self._connessione is None:
                    return False
                conteggio = self._connessione.total_changes - self._di_servizio
                fermo = conteggio == self._conteggio_visto
                self._conteggio_visto = conteggio
                if not fermo or not self._serve_la_copia():
                    return False
                self._connessione.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                sorgente = self._fotografia()
                modifiche = self._connessione.total_changes
                ricordi = self._solo_ricordi
            try:
                copia = copie.fai_copia(sorgente, self.dove, "in_sottofondo")
            finally:
                sorgente.close()
            with self._lucchetto:
                if self._copia_in_sottofondo is not None:
                    self._copia_in_sottofondo.unlink(missing_ok=True)
                self._copia_in_sottofondo = copia.percorso
                self._cambiato_all_apertura = False
                self._modifiche_all_apertura = modifiche
                self._solo_ricordi -= ricordi
            return True

    def _fotografia(self) -> sqlite3.Connection:
        if not self.e_aperto:
            raise ArchivioChiuso("L'archivio è chiuso: non c'è niente da copiare.")
        sorgente = database.connetti(self.dove.database)
        try:
            sorgente.execute("BEGIN")
            sorgente.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except BaseException:
            sorgente.close()
            raise
        return sorgente

    def _rimetti_nel_forziere(self) -> None:
        cassa = forziere.per(self.dove)
        if not cassa.acceso or not cassa.aperto or not self._parola:
            return
        try:
            cassa.chiudi(self._parola)
        except Exception as guasto:
            registro.errore("forziere.non_richiuso", **registro.dove_si_e_rotto(guasto))

    def __enter__(self) -> "Archivio":
        return self.apri()

    def __exit__(self, *_) -> None:
        self.chiudi()

    @property
    def e_aperto(self) -> bool:
        return self._connessione is not None


    @property
    def connessione(self) -> sqlite3.Connection:
        if self._connessione is None:
            raise ArchivioChiuso(
                "L'archivio non è aperto. Nessuna parte del programma legge i "
                "dati da sola (regola 8)."
            )
        return self._connessione

    @contextlib.contextmanager
    def scrittura(self) -> Iterator[sqlite3.Connection]:
        with self._lucchetto:
            connessione = self.connessione
            connessione.execute("BEGIN IMMEDIATE")
            try:
                yield connessione
            except Exception:
                connessione.execute("ROLLBACK")
                raise
            else:
                connessione.execute("COMMIT")

    @contextlib.contextmanager
    def scrittura_di_servizio(self) -> Iterator[sqlite3.Connection]:
        with self._lucchetto:
            prima = self.connessione.total_changes
            try:
                with self.scrittura() as connessione:
                    yield connessione
            finally:
                if self._connessione is not None:
                    fatte = self._connessione.total_changes - prima
                    self._solo_ricordi += fatte
                    self._di_servizio += fatte

    @contextlib.contextmanager
    def lettura(self) -> Iterator[sqlite3.Connection]:
        lettori = self._lettori
        lettore = self._lettore_a_parte()
        if lettore is not None:
            connessione, suo_lucchetto = lettore
            with suo_lucchetto:
                if lettore in self._tutti_i_lettori:
                    mio = id(suo_lucchetto) not in self._chi_legge
                    if mio:
                        self._chi_legge[id(suo_lucchetto)] = threading.current_thread()
                    try:
                        yield connessione
                    finally:
                        if mio:
                            self._chi_legge.pop(id(suo_lucchetto), None)
                            self._rimetti_il_lettore(lettori, lettore)
                    return
            self._rimetti_il_lettore(lettori, lettore)
        with self._lucchetto:
            yield self.connessione

    def _rimetti_il_lettore(self, lettori, lettore) -> None:
        if not self._lettori_in_comune or getattr(lettori, "coppia", None) is not lettore:
            return
        lettori.coppia = None
        with self._lucchetto_dei_lettori:
            if lettori is self._lettori and lettore in self._tutti_i_lettori:
                self._lettori_liberi.append(lettore)

    def _lettore_a_parte(self) -> tuple[sqlite3.Connection, threading.RLock] | None:
        if self._connessione is None or self._lucchetto._is_owned():
            return None
        lettori = self._lettori
        lettore = getattr(lettori, "coppia", None)
        if lettore is not None:
            return lettore
        if self._lettori_in_comune:
            with self._lucchetto_dei_lettori:
                if lettori is self._lettori and self._lettori_liberi:
                    lettore = self._lettori_liberi.pop()
            if lettore is not None:
                lettori.coppia = lettore
                return lettore
        try:
            connessione = database.connetti(self.dove.database)
        except motore.Error:
            return None
        lettore = (connessione, threading.RLock())
        with self._lucchetto_dei_lettori:
            if self._connessione is None or lettori is not self._lettori:
                connessione.close()
                return None
            self._tutti_i_lettori.append(lettore)
        lettori.coppia = lettore
        return lettore

    @contextlib.contextmanager
    def lettore_da_scaldare(self, gia: set[int], quale: list):
        with self._lucchetto_dei_lettori:
            liberi, tutti = self._lettori_liberi, self._tutti_i_lettori
            lettori = self._lettori
            if quale:
                lettore = quale[0] if quale[0] in liberi else None
                if quale[0] not in tutti:
                    quale.clear()
            else:
                lettore = next((uno for uno in liberi if id(uno) not in gia), None)
            if lettore is not None:
                liberi.remove(lettore)
        if lettore is None and not quale:
            connessione = database.connetti(self.dove.database)
            lettore = (connessione, threading.RLock())
            with self._lucchetto_dei_lettori:
                if self._connessione is None or lettori is not self._lettori:
                    connessione.close()
                    lettore = None
                else:
                    self._tutti_i_lettori.append(lettore)
        if lettore is None:
            yield None
            return
        quale[:] = [lettore]
        with lettore[1]:
            try:
                yield lettore[0] if lettore in self._tutti_i_lettori else None
            finally:
                with self._lucchetto_dei_lettori:
                    if lettori is self._lettori and lettore in self._tutti_i_lettori:
                        self._lettori_liberi.append(lettore)

    @contextlib.contextmanager
    def principale_da_scaldare(self):
        if not self._lucchetto.acquire(blocking=False):
            yield None
            return
        try:
            yield self._connessione
        finally:
            self._lucchetto.release()

    def quanti_lettori(self) -> int:
        return len(self._tutti_i_lettori)

    def _chiudi_i_lettori(self) -> None:
        from officina.archivio import memoria

        memoria.chiudi_le_sentinelle(str(self.dove.database))
        _passo("sentinelle chiuse")
        with self._lucchetto_dei_lettori:
            lettori, self._tutti_i_lettori = self._tutti_i_lettori, []
            self._lettori = threading.local()
            self._lettori_liberi = []
        for connessione, suo_lucchetto in lettori:
            libero = suo_lucchetto.acquire(blocking=False)
            if not libero:
                chi = _chi_e(self._chi_legge.get(id(suo_lucchetto)))
                _passo("lettori liberi")
                suo_lucchetto.acquire()
                _passo(f"lettore aspettato: {chi}")
            try:
                with contextlib.suppress(*motore.Error):
                    connessione.close()
            finally:
                suo_lucchetto.release()


    def _sistema_i_percorsi_spostati(self) -> None:
        from officina.programma import trasloco

        if trasloco.da_sistemare(self.dove.radice):
            apertura.passo("Aggiorno i percorsi nella cartella nuova")
            trasloco.sistema_il_database(self._connessione, self.dove.radice)

    def _scrivi_valori_di_partenza(self) -> None:
        with self._lucchetto:
            for chiave, valore in PREDEFINITE.items():
                database.scrivi_valore_di_partenza(self.connessione, chiave, valore)

    def _aggiorna_i_valori_di_serie_mai_toccati(self) -> None:
        for chiave, vecchio in VALORI_DI_SERIE_CAMBIATI.items():
            with self._lucchetto:
                toccata = database.uno(
                    self._connessione,
                    "SELECT 1 FROM impostazioni WHERE chiave LIKE ? ESCAPE '\\' "
                    "OR (chiave = ? AND (cambiata_il IS NOT NULL OR valore != ?))",
                    chiave.replace("_", "\\_") + "@%", chiave, json.dumps(vecchio))
                if toccata is None:
                    database.scrivi_valore_di_partenza(self._connessione, chiave,
                                                       PREDEFINITE[chiave])
                    registro.evento("impostazioni.valore_di_serie_nuovo",
                                    chiave=registro.Parola(chiave))

    def impostazione(self, chiave: str):
        dove = [chiave_locale(chiave)] if chiave in SOLO_QUESTA_MACCHINA else []
        with self.lettura() as connessione:
            for una in [*dove, chiave]:
                letto = database.leggi_impostazione(connessione, una, _MANCANTE)
                if letto is _MANCANTE:
                    continue
                if chiave not in PREDEFINITE:
                    return letto
                try:
                    return valore_ammesso(chiave, letto)
                except ValueError:
                    continue
        return PREDEFINITE.get(chiave)

    def imposta(self, chiave: str, valore) -> None:
        valore = valore_ammesso(chiave, valore)
        with self._lucchetto:
            dove = chiave_locale(chiave) if chiave in SOLO_QUESTA_MACCHINA else chiave
            database.scrivi_impostazione(self.connessione, dove, valore)

    def tutte_le_impostazioni(self) -> dict:
        valori = dict(PREDEFINITE)
        macchina = f"@{questa_macchina()}"
        with self.lettura() as connessione:
            righe = _impostazioni_tenute.prendi(connessione, lambda: tuple(
                (riga["chiave"], riga["valore"]) for riga in database.tutti(
                    connessione, "SELECT chiave, valore FROM impostazioni "
                    "WHERE substr(chiave, 1, ?) <> ?", len(SOLO_NUMERI_DELLE_PROVE),
                    SOLO_NUMERI_DELLE_PROVE)))
        righe = [{"chiave": chiave, "valore": valore} for chiave, valore in righe]
        for riga in righe:
            if "@" not in riga["chiave"]:
                _metti_se_si_legge(valori, riga["chiave"], riga["valore"])
        for riga in righe:
            if riga["chiave"].endswith(macchina):
                _metti_se_si_legge(valori, riga["chiave"][: -len(macchina)],
                                   riga["valore"])
        return valori

    def stato(self, chiave: str, predefinito=None):
        with self._lucchetto_sospesi:
            sospeso = self._in_sospeso.get(chiave)
        if sospeso is not None:
            return json.loads(sospeso)
        with self.lettura() as connessione:
            return database.leggi_stato(connessione, chiave, predefinito)

    def compatta(self) -> None:
        cartella = str(Path(self.dove.database).parent.resolve())
        with self._lucchetto:
            connessione = self.connessione
            if motore.e_cifrata(connessione):
                libera = database._ram_libera_all_avvio()
                peso = Path(self.dove.database).stat().st_size
                if libera is not None and libera < 2 * peso:
                    raise ErroreOfficina(POCA_MEMORIA_PER_COMPATTARE)
                connessione.execute("VACUUM")
                connessione.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                return
            scritta = cartella.replace("'", "''")
            connessione.execute(f"PRAGMA temp_store_directory = '{scritta}'")
            letta = connessione.execute("PRAGMA temp_store_directory").fetchone()
            if not letta or Path(letta[0]).resolve() != Path(cartella):
                raise ErroreOfficina(CARTELLA_PROVVISORIA_RIFIUTATA)
            connessione.execute("PRAGMA temp_store = FILE")
            try:
                connessione.execute("VACUUM")
                connessione.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                connessione.execute("PRAGMA temp_store = MEMORY")

    def ricorda_presto(self, chiave: str, valore) -> None:
        scritto = json.dumps(valore)
        with self._lucchetto_sospesi:
            self._in_sospeso[chiave] = scritto
            if time.monotonic() - self._sospesi_salvati_il < RICORDI_OGNI_SECONDI:
                return
            if self._salva_sospesi is not None and self._salva_sospesi.is_alive():
                return
            self._sospesi_salvati_il = time.monotonic()
            self._salva_sospesi = threading.Thread(target=self._salva_i_ricordi_in_sottofondo,
                                                   name="ricordi-della-vista", daemon=True)
            self._salva_sospesi.start()

    def _salva_i_ricordi_in_sottofondo(self) -> None:
        try:
            self.salva_i_ricordi()
        except Exception as guasto:
            registro.errore("pagine.ricordo_non_scritto", **registro.dove_si_e_rotto(guasto))

    def salva_i_ricordi(self) -> None:
        with self._lucchetto_sospesi:
            da_scrivere, self._in_sospeso = self._in_sospeso, {}
            self._sospesi_salvati_il = time.monotonic()
        if not da_scrivere or self._connessione is None:
            return
        try:
            with self.scrittura():
                for chiave, scritto in da_scrivere.items():
                    self.salva_stato(chiave, json.loads(scritto))
        except Exception:
            with self._lucchetto_sospesi:
                for chiave, scritto in da_scrivere.items():
                    self._in_sospeso.setdefault(chiave, scritto)
            raise

    def salva_stato(self, chiave: str, valore) -> None:
        with self._lucchetto_sospesi:
            self._in_sospeso.pop(chiave, None)
        with self._lucchetto:
            prima = self.connessione.total_changes
            database.scrivi_stato(self.connessione, chiave, valore)
            if chiave in RICORDI_DELLA_VISTA or chiave.startswith(RICORDI_DEGLI_SCATTI):
                self._solo_ricordi += self.connessione.total_changes - prima

    @property
    def parola_del_forziere(self) -> str | None:
        return self._parola


    def nome_miniatura(self, impronta: str, misura: int, formato: str = "avif") -> str:
        chiave = hashlib.blake2b(
            f"{impronta}:{misura}".encode(), digest_size=16
        ).hexdigest()
        return f"{chiave[:2]}/{chiave}.{formato}"

    def percorso_miniatura(self, nome: str) -> Path:
        return self.dove.miniature / nome

    def nome_copia_video(self, impronta: str) -> str:
        chiave = hashlib.blake2b(
            f"{impronta}:video:dritta:colori:finestra:luce".encode(), digest_size=16).hexdigest()
        return f"{chiave[:2]}/{chiave}.mp4"

    def percorso_copia_video(self, nome: str) -> Path:
        return self.dove.miniature / nome

    def cache_delle_miniature(self) -> tuple[str, bytes | None]:
        from officina.sicuro import cache_cifrata

        return cache_cifrata.stato(self.dove)

    def scrivi_miniatura(self, nome: str, dati: bytes) -> Path | None:
        from officina.sicuro import cache_cifrata

        percorso = self.percorso_miniatura(nome)
        stato, chiave = cache_cifrata.stato(self.dove)
        if stato == cache_cifrata.CHIUSA:
            return None
        if stato == cache_cifrata.APERTA:
            return cache_cifrata.scrivi(percorso, nome, dati, chiave)
        percorso.parent.mkdir(parents=True, exist_ok=True)
        temporaneo = percorso.with_suffix(percorso.suffix + ".parziale")
        temporaneo.write_bytes(dati)
        temporaneo.replace(percorso)
        cache_cifrata.cifrato(percorso).unlink(missing_ok=True)
        return percorso

    def leggi_miniatura(self, nome: str, gia_visto: tuple | None = None) -> bytes | None:
        from officina.sicuro import cache_cifrata

        percorso = self.percorso_miniatura(nome)
        stato, chiave = gia_visto or cache_cifrata.stato(self.dove)
        if stato == cache_cifrata.CHIUSA:
            return None
        if stato == cache_cifrata.APERTA:
            return cache_cifrata.leggi(percorso, nome, chiave)
        try:
            return percorso.read_bytes()
        except OSError:
            return None

    def c_e_miniatura(self, nome: str) -> bool:
        from officina.sicuro import cache_cifrata

        percorso = self.percorso_miniatura(nome)
        if cache_cifrata.stato(self.dove)[0] == cache_cifrata.SPENTA:
            return percorso.exists()
        return cache_cifrata.c_e(percorso)

    def butta_miniatura(self, nome: str) -> None:
        from officina.sicuro import cache_cifrata

        cache_cifrata.butta(self.percorso_miniatura(nome))

    def peso_miniature(self) -> tuple[int, int]:
        quante = 0
        byte = 0
        for percorso in self.dove.miniature.rglob("*"):
            try:
                if percorso.is_file():
                    byte += percorso.stat().st_size
                    quante += 1
            except OSError:
                continue
        return quante, byte

    def svuota_miniature(self) -> int:
        quante = 0
        for percorso in sorted(self.dove.miniature.rglob("*"), reverse=True):
            if percorso.is_file():
                percorso.unlink(missing_ok=True)
                quante += 1
            elif percorso.is_dir():
                with contextlib.suppress(OSError):
                    percorso.rmdir()
        with self._lucchetto:
            self.connessione.execute("UPDATE file_media SET miniatura = NULL")
        registro.evento("miniature.svuotate", quante=quante)
        return quante


    def copia_adesso(self, motivo: str = "manuale") -> copie.Copia:
        with self._lucchetto_delle_copie:
            with self._lucchetto:
                sorgente = self._fotografia()
            try:
                return copie.fai_copia(sorgente, self.dove, motivo)
            finally:
                sorgente.close()

    def mentre_nessuno_copia(self):
        return self._lucchetto_delle_copie

    def copie_esistenti(self) -> list[copie.Copia]:
        return copie.elenco(self.dove)


_aperto: Archivio | None = None


def vero() -> Archivio:
    if _aperto is None or not _aperto.e_aperto:
        raise ArchivioChiuso("L'archivio non è aperto.")
    return _aperto


def apri(nome: str = REALE, password: str | None = None) -> Archivio:
    global _aperto
    if _aperto is not None and _aperto.dove.nome != nome:
        _aperto.chiudi()
        _aperto = None
    if _aperto is None:
        _aperto = Archivio(posizione(nome))
    return _aperto.apri(password)


def legame(nome: str) -> figli.Legame:
    if _aperto is None or not _aperto.e_aperto or _aperto.dove.nome != nome:
        return figli.Legame(nome, str(posizione(nome).radice), False)
    radice = _aperto.dove.radice
    return figli.Legame(nome, str(radice), True, forziere.chiave_aperta(radice))


def aggancia(legame: figli.Legame) -> Archivio:
    global _aperto
    if not legame.aperto:
        return apri(legame.nome)
    _aperto = Archivio(posizione(legame.nome))
    try:
        return _aperto.aggancia(legame.chiave)
    except BaseException:
        _aperto = None
        raise


def aperto() -> Archivio:
    return vero()


def chiudi(con_copia: bool = True, prima_del_forziere=None) -> None:
    global _aperto
    if _aperto is not None:
        _aperto.chiudi(con_copia, prima_del_forziere)
        _aperto = None
