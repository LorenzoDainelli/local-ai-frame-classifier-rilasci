from __future__ import annotations

import importlib
import json
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from officina import registro
from officina.archivio import motore
from officina.errori import ErroreOfficina
from officina.programma import (
    ID_APP,
    NOME,
    NOME_DI_PRIMA,
    aggiornamenti,
    carta,
    cronometro,
    finestra_ferma,
    istanza,
    librerie,
    pagine,
    scheda,
    segreti,
)
from officina.programma.aggiornarsi import Aggiornarsi
from officina.programma.finestre import ICONA, Finestre
from officina.programma.ponti import PontePrincipale
from officina.programma.schermo_fisso import ColFisso
from officina.programma.servitore import (
    PORTA_PREFERITA,
    Servitore,
    e_libera,
    porta_libera,
)

ATTESA_DELLO_SPEGNIMENTO = 60.0
ATTESA_DEL_SALUTO = 1.5
LA_PROVA_SUL_VIDEO = "la prova sul video"
RIPRENDONO = {"gara_video": "la gara di «Togli»", "modelli_togli": "lo scaricamento dei modelli per «Togli»"}
ATTESA_DELL_ARCHIVIO = 600.0

OGNI_QUANTO_LA_COPIA = 120.0
OGNI_QUANTO_LA_SALUTE = 60.0
OGNI_QUANTO_LE_COPIE_PICCOLE = 60.0
RESPIRO_SE_NON_VA = 10
BITLOCKER_AVVISATO_IL = "bitlocker_avvisato_il"
OGNI_QUANTO_BITLOCKER = 7 * 24 * 3600.0
FILI_CHE_SCRIVONO = frozenset({"miniature-cifrate", "in-blocco", "ricordi-della-vista",
                               "apertura", "chiusura", "spegnimento"})
ATTESA_DELLA_FINESTRA_VUOTA = 5.0

GB = 2 ** 30


def cartella_dei_download() -> Path:
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders",
            ) as chiave:
                letta = Path(winreg.QueryValueEx(
                    chiave, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
            if letta.is_dir():
                return letta
        except OSError:
            pass
    scaricati = Path.home() / "Downloads"
    return scaricati if scaricati.is_dir() else Path.home()


def permetti_gli_scaricamenti(webview) -> None:
    impostazioni = getattr(webview, "settings", None)
    if isinstance(impostazioni, dict):
        impostazioni["ALLOW_DOWNLOADS"] = True


def numero(quanti: int) -> str:
    return f"{quanti:,}".replace(",", ".")


def peso(quanti: int) -> str:
    if quanti >= GB:
        return f"{quanti / GB:.1f} GB".replace(".", ",")
    return f"{max(1, round(quanti / 2 ** 20))} MB"


def archivio_a_parole(trovato: carta.ArchivioTrovato) -> dict:
    if trovato.scatti is not None:
        scatti = numero(trovato.scatti)
    elif trovato.nel_forziere:
        scatti = "chiusi nel forziere: li conto dopo la password"
    else:
        scatti = "non riesco a contarli adesso"
    return {
        "dove": str(trovato.dove),
        "scatti": scatti,
        "peso": peso(trovato.peso),
        "toccato": datetime.fromtimestamp(trovato.toccato_il).strftime("%d/%m/%Y"),
    }


def la_versione_vecchia_risponde(porta: int = PORTA_PREFERITA) -> bool:
    import urllib.request

    if e_libera(porta):
        return False
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/", timeout=1.5) as risposta:
            testo = risposta.read(64 * 1024).decode("utf-8", "replace")
    except OSError:
        return False
    return any(nome in testo for nome in (NOME, NOME_DI_PRIMA, "Officina"))


def descrivi_la_scheda(esame: scheda.Esame) -> str:
    migliore = esame.la_migliore
    if migliore is None:
        return ("Su questo computer non c'è una scheda video NVIDIA: i modelli "
                "gireranno sul processore. Funziona tutto, solo più lentamente.")
    return (f"Ho trovato una {migliore.nome} ({migliore.memoria_a_parole}): i "
            "modelli gireranno sulla scheda video. Prima di tenerla faccio una "
            "prova vera, e se non va uso il processore.")


def quanto_si_scarica(esame: scheda.Esame, manca: list[str]) -> str:
    totale = 0
    if "torch" in manca:
        totale += int(2.6 * GB) if esame.nvidia else int(0.3 * GB)
    if "modelli" in manca:
        totale += int(0.15 * GB)
    if "miglioria" in manca:
        totale += int(0.06 * GB)
    return f"circa {peso(totale)}" if totale else "niente"


ARCHIVIO_ROVINATO = ("Il file dell'archivio è rovinato e non si legge. Le foto sul disco non "
                    "c'entrano. Puoi rimettere una copia di sicurezza.")
COPIA_NON_RIMESSA = ("Non sono riuscito a rimettere la copia. Le copie sono ancora tutte al loro "
                     "posto. Premi «Copia i dettagli tecnici» e mandameli.")
TORCH_VECCHIO = ("Il motore delle reti neurali che hai in casa (torch {versione}) è "
                 "troppo vecchio: con lui un file di pesi costruito apposta può far "
                 "eseguire codice sul computer. Scarico da solo quello nuovo. ")


def _per_claude(versione: str, guasto: BaseException) -> str:
    righe = [f"Versione {versione}", registro.passi_del_guasto(guasto)]
    giro, visti = guasto, set()
    while giro is not None and id(giro) not in visti:
        visti.add(id(giro))
        if isinstance(giro, motore.Error):
            righe.append(f"Database: {str(giro)[:300]}")
        elif isinstance(giro, OSError):
            righe.append(f"Disco: errno {giro.errno}, "
                         f"winerror {getattr(giro, 'winerror', None)}")
        giro = giro.__cause__ or giro.__context__
    return "\n".join(righe)


class Programma(ColFisso, Finestre, Aggiornarsi):

    def __init__(self, webview=None, esamina=None):
        self._webview = webview
        self.versione = aggiornamenti.versione_attuale()
        self.canale = aggiornamenti.canale_attuale()
        self.installatore = librerie.Installatore(esamina=esamina)
        self.istanza = istanza.Istanza()
        self.servitore: Servitore | None = None
        self.finestrina = None
        self.principale = None
        self.scelto: carta.ArchivioTrovato | None = None
        self.guasto = ""
        self.apertura = {"titolo": "Apro il tuo archivio", "detto": ""}
        self.fase_apertura = 0
        self.aggiornamento_trovato: aggiornamenti.Rilascio | None = None
        self.aggiornamento_stato = {"fase": "fermo", "fatti": 0, "totale": 0, "guasto": ""}
        self.da_installare_dopo: Path | None = None
        self._chiusura_consentita = False
        self._sta_chiudendo = False
        self._guarda_gia = False
        self._spento = False
        self._fili_dell_avvio: list[threading.Thread] = []
        self.guasto_dei_tasti = ""
        self._richieste_libere = False
        self._guardia_accesa = False
        self._icona_degli_avvisi = None
        from officina.programma import barra

        self._barra = barra.BarraDelleApplicazioni()
        self._giro_di_riprova = 0
        self._torch_rifatto_da_solo = False
        self._entra_col_torch_vecchio = False
        self._lucchetto = threading.RLock()
        self._lucchetto_sicuro = threading.Lock()
        self.sicuro = None
        self.ponte = None
        from officina.programma.salvataggi import Salvataggi

        self.salvataggi = Salvataggi(self.scegli_dove_salvare)
        from officina import modelli_in_casa
        from officina.web import lavori

        self.scaricatore = modelli_in_casa.Scaricatore(lavori.Lavoro("i modelli all'avvio", avvisa=True))

    @property
    def webview(self):
        if self._webview is None:
            import webview

            permetti_gli_scaricamenti(webview)
            self._webview = webview
        return self._webview

    def fai(self, azione, *, solo_lettura: bool = False) -> dict:
        try:
            if solo_lettura:
                risposta = azione()
            else:
                with self._lucchetto:
                    risposta = azione()
        except ErroreOfficina as errore:
            return {"errore": errore.messaggio}
        except Exception as guasto:
            registro.errore("programma.azione_rotta", **registro.dove_si_e_rotto(guasto))
            return {"errore": "Qualcosa è andato storto. Riprova."}
        if isinstance(risposta, dict):
            return risposta
        return {"stato": self.stato_per_la_finestrina()}

    def _forziere_chiuso(self) -> bool:
        from officina import forziere
        from officina.impostazioni import REALE, posizione

        cassa = forziere.per(posizione(REALE))
        return cassa.acceso and not self._c_e_un_archivio_aperto()

    def _obblighi_sospesi(self) -> bool:
        return bool(carta.leggi().get("obblighi_sospesi"))

    def _servono_i_motori(self) -> bool:
        manca = librerie.cosa_manca()
        if not manca:
            return False
        if not self._obblighi_sospesi():
            return True
        scritto = carta.leggi()
        mai_installati = not librerie.stato_scritto()
        return not (scritto.get("motori_rimandati") and mai_installati)

    def _scheda_da_rivedere(self) -> bool:
        if self.servitore is not None:
            return False
        esame = self.installatore.esamina_la_scheda()
        if not librerie.scheda_cambiata(esame):
            return False
        rimandata = carta.leggi().get("motori_rimandati_per_la_scheda")
        return rimandata != esame.la_migliore.nome

    def _parti_da_preparare(self) -> list[str]:
        manca = librerie.cosa_manca()
        if not manca and librerie.scheda_cambiata(self.installatore.esamina_la_scheda()):
            return ["torch"]
        return manca

    def _serve_la_chiave(self) -> bool:
        if self._obblighi_sospesi() and carta.leggi().get("chiave_chiesta"):
            return False
        return not segreti.c_e_la_chiave_hf()

    def _servono_i_modelli(self) -> bool:
        from officina import modelli_in_casa

        if carta.leggi().get("corpi_dopo") and modelli_in_casa.mancano_gli_obbligatori() == ["corpi"]:
            self._riprova_i_corpi()
            return False
        if self.scaricatore.lavoro.sta_lavorando:
            return True
        if self._obblighi_sospesi():
            return False
        if self.scaricatore.lavoro.guasto:
            return True
        return bool(modelli_in_casa.mancano_gli_obbligatori())

    def si_entra_senza_i_corpi(self) -> bool:
        from officina import modelli_in_casa

        return (not self.scaricatore.lavoro.sta_lavorando
                and modelli_in_casa.mancano_gli_obbligatori() == ["corpi"]
                and bool(modelli_in_casa.permessi_in_attesa()))

    def entra_senza_i_corpi(self) -> None:
        if not self.si_entra_senza_i_corpi():
            raise ErroreOfficina("Mancano altri modelli oltre ai corpi: scaricali prima di entrare.")
        carta.aggiorna(corpi_dopo=True)
        self._corpi_riprovati = True
        self.scaricatore.lavoro.guasto = ""
        registro.evento("programma.entra_senza_i_corpi")

    def _riprova_i_corpi(self) -> None:
        if getattr(self, "_corpi_riprovati", False):
            return
        self._corpi_riprovati = True
        try:
            self.scaricatore.parti(["corpi"])
        except Exception as guasto:
            registro.errore("programma.corpi_non_riprovati", **registro.dove_si_e_rotto(guasto))

    def _trasloca_una_volta(self) -> None:
        if getattr(self, "_trasloco_provato", False) or self.servitore is not None:
            return
        self._trasloco_provato = True
        from officina.programma import trasloco

        try:
            trasloco.sposta_se_serve(la_versione_vecchia_risponde)
        except Exception as guasto:
            registro.errore("trasloco.guasto", **registro.dove_si_e_rotto(guasto))
            try:
                trasloco.sposta_se_serve(la_versione_vecchia_risponde)
            except Exception as ancora:
                registro.errore("trasloco.guasto_ancora", **registro.dove_si_e_rotto(ancora))

    def _usa_l_archivio_della_versione_1(self) -> bool:
        dati = carta.cartella_dati()
        return dati is not None and dati == carta.cartella_della_versione_1().resolve()

    def fa_da_schermo(self) -> bool:
        return carta.leggi().get("modo") == "schermo"

    def _scrivi_la_prima_scelta(self, passo: str) -> None:
        if getattr(self, "_prima_scelta_scritta", False):
            return
        self._prima_scelta_scritta = True
        scritta = carta.leggi()
        registro.evento("programma.prima_scelta", passo=registro.Parola(passo),
                        modo=registro.Parola(str(scritta.get("modo") or "nessuno")),
                        con_archivio=scritta.get("cartella_dati") is not None,
                        campi=len(scritta), argomenti=len(sys.argv) - 1)

    def passo(self) -> str:
        risposta = self._il_passo()
        self._scrivi_la_prima_scelta(risposta)
        return risposta

    def _il_passo(self) -> str:
        if self.guasto:
            return "guasto"
        if self.fa_da_schermo():
            from officina.schermo import collega

            return "schermo-entra" if collega.fisso_abbinato() else "schermo-cerca"
        self._trasloca_una_volta()
        if carta.cartella_dati() is None:
            return "scelto" if self.scelto is not None else "archivio"
        if not carta.cartella_dati().is_dir():
            return "scelto" if self.scelto is not None else "sparito"
        if (self.servitore is None and self._usa_l_archivio_della_versione_1()
                and la_versione_vecchia_risponde()):
            return "vecchia-aperta"
        if not self._entra_col_torch_vecchio and (
                self.installatore.sta_lavorando or self._servono_i_motori()
                or self._scheda_da_rivedere()):
            return "motori"
        if self._serve_la_chiave():
            return "chiave"
        if self._servono_i_modelli():
            return "modelli"
        if self._forziere_chiuso():
            return "password"
        return "pronto"

    def stato_per_la_finestrina(self) -> dict:
        passo = self.passo()
        dati: dict = {"passo": passo, "versione": self.versione}
        if passo == "pronto":
            self._vai_alla_principale_in_sottofondo()
            dati["passo"] = "apertura"
            dati.update(self.apertura)
        elif passo == "archivio":
            vecchio = carta.archivio_della_versione_1()
            dati["versione_1"] = archivio_a_parole(vecchio) if vecchio else None
        elif passo == "scelto":
            dati["scelto"] = archivio_a_parole(self.scelto)
        elif passo == "motori":
            esame = self.installatore.esamina_la_scheda()
            parti = self._parti_da_preparare()
            cambiata = not librerie.cosa_manca() and librerie.scheda_cambiata(esame)
            vecchio = librerie.torch_vecchio()
            if vecchio and not self._torch_rifatto_da_solo and not self.installatore.sta_lavorando:
                self._torch_rifatto_da_solo = True
                registro.evento("programma.torch_vecchio_rifatto", versione=vecchio)
                self.installatore.parti(parti)
            prima = (TORCH_VECCHIO.format(versione=vecchio) if vecchio else
                     "La scheda video è cambiata dall'ultima volta. " if cambiata else "")
            dati["scheda"] = prima + descrivi_la_scheda(esame)
            dati["vecchio"] = bool(vecchio)
            dati["quanto"] = quanto_si_scarica(esame, parti)
            dati["motori"] = self.installatore.stato.come_dati()
        elif passo == "modelli":
            scelti = carta.leggi().get("miglioria_scelti_all_avvio")
            lavoro = self.scaricatore.lavoro
            if scelti is not None and not lavoro.sta_lavorando and not lavoro.finito:
                self.scarica_i_modelli(scelti)
            dati["modelli"] = self.i_modelli_per_la_finestrina()
        elif passo == "password":
            from officina.impostazioni import REALE
            from officina.programma import archivio_sicuro, sigillo

            del_mese = self._password_del_mese()
            dati["sigillo"] = None if del_mese else sigillo.modo(REALE)
            dati["password_del_mese"] = del_mese
            dati["cambio_lasciato"] = archivio_sicuro.cambio_lasciato()
        elif passo == "guasto":
            dati["guasto"] = self.guasto
        elif passo == "sparito":
            dati["dove"] = str(carta.cartella_dati())
        return dati

    def usa_la_versione_1(self) -> None:
        vecchio = carta.archivio_della_versione_1()
        if vecchio is None:
            raise ErroreOfficina("Non trovo più l'archivio della versione di prima.")
        carta.usa_questo_archivio(vecchio.dove)
        carta.aggiorna(migrato_dalla_versione_1=True)
        registro.evento("programma.archivio_ripreso")

    def comincia_da_zero(self) -> None:
        carta.comincia_da_zero()
        self.scelto = None
        registro.evento("programma.archivio_nuovo")

    def sfoglia_archivio(self) -> dict | None:
        scelta = self.scegli_cartella(str(carta.cartella_della_versione_1().parent))
        if not scelta:
            return {"stato": self.stato_per_la_finestrina()}
        self.scelto = carta.dalla_scelta(scelta)
        return None

    def usa_lo_scelto(self) -> None:
        if self.scelto is None:
            raise ErroreOfficina("Non hai ancora scelto una cartella.")
        carta.usa_questo_archivio(self.scelto.dove)
        self.scelto = None

    def torna_all_archivio(self) -> None:
        self.scelto = None

    def prepara_i_motori(self) -> dict:
        self.installatore.parti(self._parti_da_preparare())
        return {"stato": self.stato_per_la_finestrina()}

    def ferma_i_motori(self) -> None:
        self.installatore.ferma()

    def entra_col_torch_vecchio(self) -> None:
        if not librerie.torch_vecchio():
            raise ErroreOfficina("Il motore delle reti neurali è già a posto.")
        self.installatore.ferma()
        self._entra_col_torch_vecchio = True
        registro.evento("programma.torch_vecchio_tenuto")

    def motori_piu_tardi(self) -> None:
        self.installatore.ferma()
        migliore = self.installatore.esamina_la_scheda().la_migliore
        carta.aggiorna(motori_rimandati=True,
                       motori_rimandati_per_la_scheda=migliore.nome if migliore else None)

    def salva_la_chiave(self, valore: str) -> None:
        from officina import modelli_in_casa

        pulita = (valore or "").strip()
        if not segreti.sembra_una_chiave_hf(pulita):
            raise ErroreOfficina(
                "Questa non sembra una chiave di Hugging Face: comincia con "
                "«hf_» ed è lunga. Copiala di nuovo dalla pagina delle chiavi.")
        mancano = modelli_in_casa.permessi_mancanti(pulita)
        segreti.custodisci(segreti.CHIAVE_HF, pulita)
        modelli_in_casa.ricorda_i_permessi(mancano)
        carta.aggiorna(chiave_chiesta=True)

    def apri_il_sito(self, dove: str) -> None:
        import webbrowser

        if not str(dove).startswith("https://huggingface.co/"):
            raise ErroreOfficina("Questo indirizzo non si apre da qui.")
        webbrowser.open(dove)

    def i_modelli_per_la_finestrina(self) -> dict:
        import shutil

        from officina import modelli_in_casa

        dove = modelli_in_casa.cartella()
        esistente = dove
        while not esistente.exists() and esistente.parent != esistente:
            esistente = esistente.parent
        try:
            libero = shutil.disk_usage(esistente).free
        except OSError:
            libero = 0
        obbligatori = [{"quale": q, "nome": modelli_in_casa.nome(q),
                        "peso": modelli_in_casa.peso(q),
                        "in_casa": modelli_in_casa.in_casa(q, dove)}
                       for q in modelli_in_casa.OBBLIGATORI]
        facoltativi = [{"quale": q, "nome": modelli_in_casa.nome(q),
                        "peso": modelli_in_casa.peso(q),
                        "in_casa": modelli_in_casa.in_casa(q, dove),
                        "consigliato": q in modelli_in_casa.CONSIGLIATI}
                       for q in modelli_in_casa.FACOLTATIVI]
        return {"obbligatori": obbligatori, "facoltativi": facoltativi,
                "libero": libero, "disco": str(esistente.anchor or esistente),
                "lavoro": self.scaricatore.come_va(),
                "senza_corpi": self.si_entra_senza_i_corpi()}

    def scarica_i_modelli(self, facoltativi) -> None:
        from officina import modelli_in_casa

        voluti = [q for q in modelli_in_casa.FACOLTATIVI if q in (facoltativi or [])]
        quali = modelli_in_casa.mancano(list(modelli_in_casa.OBBLIGATORI) + voluti)
        carta.aggiorna(miglioria_scelti_all_avvio=voluti)
        if not quali:
            return
        self.scaricatore.lavoro.guasto = ""
        self.scaricatore.parti(quali)

    def come_vanno_i_modelli(self) -> dict:
        lavoro = self.scaricatore.come_va()
        if not lavoro["sta_lavorando"] and not lavoro["guasto"] and lavoro["finito"]:
            lavoro["pronto"] = not self._servono_i_modelli()
        return lavoro

    def ferma_i_modelli(self) -> None:
        self.scaricatore.ferma()
        self.scaricatore.lavoro.aspetta_che_finisca(2.0)

    def salta_la_chiave(self) -> None:
        carta.aggiorna(chiave_chiesta=True)

    def apri_il_forziere(self, password: str) -> dict:
        return self._apri_il_forziere(password, scritta=True)

    def _apri_il_forziere(self, password: str, scritta: bool) -> dict:
        from officina import forziere
        from officina.impostazioni import REALE, posizione
        from officina.programma import sigillo

        cassa = forziere.per(posizione(REALE))
        if not password:
            raise ErroreOfficina("Scrivi la password.")
        if not cassa.la_password_e_giusta(password):
            if not scritta:
                registro.avviso("programma.sigillo_vecchio")
                self._sigillo_da_rifare = True
                raise ErroreOfficina(sigillo.ROTTO, codice="sigillo_rotto")
            registro.avviso("programma.password_sbagliata")
            raise ErroreOfficina("La password non è giusta.")
        self._ricorda_la_password(scritta)
        self._lega_a_windows(password)
        self.apertura = {"titolo": "Apro il forziere",
                         "detto": "Con un archivio grande ci vuole qualche secondo."}
        self.fase_apertura = 0
        self._apertura_comincia()
        self._apri_subito_la_principale()
        threading.Thread(target=self._apri_e_mostra, args=(password,), name="apertura",
                         daemon=True).start()
        return {"stato": {"passo": "apertura", "versione": self.versione, **self.apertura}}

    def apri_con_windows(self) -> dict:
        from officina.impostazioni import REALE
        from officina.programma import archivio_sicuro, sigillo

        if self._password_del_mese():
            raise ErroreOfficina(archivio_sicuro.OGGI_NIENTE_HELLO,
                                 codice="password_del_mese")
        try:
            password = sigillo.apri(REALE)
        except sigillo.SigilloRotto as errore:
            self._sigillo_da_rifare = True
            raise ErroreOfficina(errore.messaggio, codice=errore.codice) from errore
        return self._apri_il_forziere(password, scritta=False)

    def _ricorda_la_password(self, scritta: bool) -> None:
        from officina.programma import archivio_sicuro

        try:
            if scritta:
                archivio_sicuro.password_scritta()
            archivio_sicuro.dimentica_il_cambio()
        except Exception as guasto:
            registro.avviso("programma.password_non_ricordata",
                            **registro.dove_si_e_rotto(guasto))

    def _password_del_mese(self) -> bool:
        from officina.impostazioni import REALE, posizione
        from officina.programma import archivio_sicuro

        try:
            return archivio_sicuro.serve_la_password_scritta(posizione(REALE))
        except Exception as guasto:
            registro.avviso("programma.mese_non_contato", **registro.dove_si_e_rotto(guasto))
            return True

    def _lega_a_windows(self, password: str) -> None:
        from officina.impostazioni import REALE
        from officina.programma import sigillo

        if sigillo.c_e(REALE) and not getattr(self, "_sigillo_da_rifare", False):
            return
        try:
            if sigillo.come_si_puo() is None:
                return
            sigillo.sigilla(REALE, password)
            self._sigillo_da_rifare = False
        except ErroreOfficina as errore:
            registro.avviso("programma.sigillo_non_fatto",
                            motivo=registro.Parola(errore.codice))
        except Exception as guasto:
            registro.errore("programma.sigillo_rotto", **registro.dove_si_e_rotto(guasto))

    def _apri_subito_la_principale(self) -> None:
        if self.principale is not None:
            return
        self.crea_la_principale()
        self.principale.events.loaded.wait(ATTESA_DELLA_FINESTRA_VUOTA)
        if self.finestrina is not None:
            vecchia, self.finestrina = self.finestrina, None
            vecchia.destroy()

    def riprova(self) -> None:
        self.guasto = ""

    def _vai_alla_principale_in_sottofondo(self) -> None:
        if getattr(self, "_partenza", None) is not None:
            return
        self._apertura_comincia()
        self._partenza = threading.Thread(target=self._apri_e_mostra, args=(None,),
                                          name="apertura", daemon=True)
        self._partenza.start()

    _apertura_finita: threading.Event | None = None

    def _apertura_comincia(self) -> None:
        if self._apertura_finita is None:
            self._apertura_finita = threading.Event()
        self._apertura_finita.clear()

    def _accendi_e_segna(self, password: str | None) -> str:
        try:
            return self.accendi(password)
        finally:
            if self._apertura_finita is not None:
                self._apertura_finita.set()

    def _apri_e_mostra(self, password: str | None) -> None:
        try:
            indirizzo = self._accendi_e_segna(password)
        except ErroreOfficina as errore:
            self._mostra_il_guasto(errore.messaggio, rimetti=self._copia_da_rimettere(
                errore, password))
            return
        except Exception as guasto:
            registro.errore("programma.apertura_rotta", **registro.dove_si_e_rotto(guasto))
            rimetti = self._copia_da_rimettere(guasto, password)
            if rimetti:
                self._mostra_il_guasto(ARCHIVIO_ROVINATO, rimetti=rimetti)
                return
            self._mostra_il_guasto(
                "L'archivio non si è aperto per un guasto che non avevo "
                "previsto. Chiudi il programma e riaprilo. Se torna, premi "
                "«Copia i dettagli tecnici» e mandameli.",
                tecnico=_per_claude(self.versione, guasto))
            return
        self._mostra_la_principale(indirizzo)

    _parola_per_rimettere: tuple | None = None

    def _copia_da_rimettere(self, errore: Exception, password: str | None) -> str:
        from officina.archivio import copie
        from officina.impostazioni import REALE, posizione
        from officina.sicuro import sempre

        self._parola_per_rimettere = None
        if (getattr(errore, "codice", None) != sempre.DATABASE_ROTTO
                and not copie.database_rovinato(errore)):
            return ""
        trovate = copie.elenco(posizione(REALE))
        if not trovate:
            return ""
        self._parola_per_rimettere = (password,)
        return trovate[0].quando

    def rimetti_una_copia(self) -> dict:
        tenuta, self._parola_per_rimettere = self._parola_per_rimettere, None
        if tenuta is None:
            raise ErroreOfficina("Chiudi il programma e riaprilo.")
        self.apertura = {"titolo": "Rimetto la copia di sicurezza",
                         "detto": "Prima la controllo tutta: può volerci qualche minuto."}
        self.guasto = ""
        self._apertura_comincia()
        self.principale.load_html(pagine.attesa(
            self.apertura["titolo"], self.apertura["detto"], versione=self.versione))
        threading.Thread(target=self._rimetti_e_apri, args=tenuta, name="rimetti_copia",
                         daemon=True).start()
        return {"parte": True}

    def _rimetti_e_apri(self, password: str | None) -> None:
        from officina import forziere
        from officina.archivio import motore
        from officina.impostazioni import REALE, posizione
        from officina.sicuro import sempre

        try:
            sempre.rimetti_una_copia(forziere.per(posizione(REALE)), password)
        except ErroreOfficina as errore:
            self._mostra_il_guasto(errore.messaggio)
        except (*motore.DatabaseError, OSError, ValueError) as guasto:
            registro.errore("programma.copia_non_rimessa", **registro.dove_si_e_rotto(guasto))
            self._mostra_il_guasto(COPIA_NON_RIMESSA, tecnico=_per_claude(self.versione, guasto))
        else:
            self._apri_e_mostra(password)
            return
        if self._apertura_finita is not None:
            self._apertura_finita.set()

    def accendi(self, password: str | None = None) -> str:
        from officina.archivio import accesso
        from officina.impostazioni import REALE

        partenza = time.monotonic()
        from officina.programma import partenza as misura_dell_avvio

        misura_dell_avvio.una_volta(self.versione)
        librerie.metti_nel_percorso()
        caricamento = threading.Thread(target=_carica_il_server, name="caricamento",
                                       daemon=True)
        caricamento.start()
        archivio = accesso.apri(REALE, password=password)
        self._togli_pe_core(archivio)
        self._parti_all_avvio(self._miglioria_in_grande, "miglioria_in_grande", archivio)
        self.segna_l_apertura(1)
        aperto_in = time.monotonic() - partenza
        caricamento.join()
        self.segna_l_apertura(2)
        if self.servitore is None:
            self.servitore = self._servitore_acceso()
        from officina.web.strade import schermo

        schermo.imposta_il_programma(PontePrincipale(self))
        if archivio.impostazione("porta_del_portatile"):
            try:
                schermo.apri_la_porta_del_portatile()
            except Exception as guasto:
                registro.errore("schermo.porta_non_riaperta", **registro.dove_si_e_rotto(guasto))
        self.segna_l_apertura(3)
        self._apri_l_archivio_sicuro_in_sottofondo(password)
        self._parti_la_sosta()
        self._parti_il_rifacimento()
        self._parti_le_copie_in_sottofondo()
        self._parti_la_salute_in_sottofondo()
        self._parti_le_copie_piccole()
        self._parti_il_sonno()
        threading.Thread(target=self._guarda_la_cifratura_del_disco, args=(archivio.dove,),
                         name="bitlocker", daemon=True).start()
        self._parti_all_avvio(self._prepara_i_conti, "preparazione")
        self._parti_all_avvio(self._ripara_i_ritocchi, "ritocchi")
        registro.evento("programma.acceso",
                        archivio_ms=round(aperto_in * 1000),
                        tutto_ms=round((time.monotonic() - partenza) * 1000))
        from officina.web import origine
        from officina.web.strade import impostazioni

        dove = "/forziere/creata" if archivio.impostazione(impostazioni.DA_SCRIVERE) else "/"
        return origine.indirizzo_per_entrare(self.servitore.indirizzo, dove)

    def _il_sicuro(self):
        with self._lucchetto_sicuro:
            if self.sicuro is None:
                from officina.impostazioni import REALE, posizione
                from officina.programma import archivio_sicuro

                self.sicuro = archivio_sicuro.Collegamento(posizione(REALE))
                self.sicuro.quando_si_apre(self._ripassi_dopo_l_apertura)
                self.sicuro.quando_si_apre(self._cifra_le_miniature)
            return self.sicuro

    def _cifra_le_miniature(self) -> None:
        from officina.archivio import accesso
        from officina.sicuro import cache_cifrata

        try:
            archivio = accesso.aperto()
        except ErroreOfficina:
            return
        cache_cifrata.in_sottofondo(archivio)

    def _ripassi_dopo_l_apertura(self) -> None:
        from officina.archivio import accesso
        from officina.web.strade import comune, importazione

        if not comune.gia_ripreso:
            return
        try:
            archivio = accesso.aperto()
        except ErroreOfficina:
            return
        for riparti in (importazione.raddrizza_i_video_in_sottofondo,
                        importazione.rileggi_le_date_in_sottofondo,
                        importazione.rileggi_le_macchine_in_sottofondo,
                        importazione.rileggi_gli_fps_in_sottofondo):
            try:
                riparti(archivio)
            except Exception as guasto:
                registro.errore("programma.ripassi_non_ripartiti",
                                **registro.dove_si_e_rotto(guasto))

    def _apri_l_archivio_sicuro_in_sottofondo(self, password: str | None) -> None:
        from officina.programma import archivio_sicuro

        try:
            sicuro = self._il_sicuro()
            archivio_sicuro.butta_le_copie_di_passaggio(sicuro.posizione)
            sicuro.apri_in_sottofondo(password)
        except Exception as guasto:
            registro.errore("programma.sicuro_non_aperto",
                            **registro.dove_si_e_rotto(guasto))

    def _parti_la_sosta(self) -> None:
        from officina.programma import archivio_sicuro
        from officina.web import sosta

        try:
            sosta.per_la_copia.guarda(self._serve_la_sosta,
                                      attiva=archivio_sicuro.prima_copia_segnata())
        except Exception as guasto:
            registro.errore("programma.sosta_non_partita",
                            **registro.dove_si_e_rotto(guasto))

    def _parti_il_rifacimento(self) -> None:
        from officina.impronte import rifacimento

        try:
            rifacimento.del_programma.guarda()
        except Exception as guasto:
            registro.errore("programma.rifacimento_non_partito",
                            **registro.dove_si_e_rotto(guasto))

    def _serve_la_sosta(self) -> bool | None:
        sicuro = self.sicuro
        if sicuro is None or self._sta_chiudendo or self._spento:
            return None
        return sicuro.serve_la_sosta()

    def _parola_del_forziere(self) -> str | None:
        from officina.archivio import accesso
        from officina.impostazioni import REALE

        try:
            archivio = accesso.vero()
        except ErroreOfficina:
            return None
        return archivio.parola_del_forziere if archivio.dove.nome == REALE else None

    def _nell_archivio_vero(self) -> None:
        from officina.archivio import accesso
        from officina.impostazioni import REALE
        from officina.programma import archivio_sicuro

        try:
            nome = accesso.vero().dove.nome
        except ErroreOfficina:
            nome = None
        if nome != REALE:
            raise ErroreOfficina(archivio_sicuro.SOLO_NEL_VERO, codice="non_nel_vero")

    def _parti_all_avvio(self, lavoro, nome: str, *argomenti) -> None:
        filo = threading.Thread(target=lavoro, args=argomenti, name=nome, daemon=True)
        self._fili_dell_avvio = [f for f in self._fili_dell_avvio if f.is_alive()] + [filo]
        filo.start()

    def sistema_ancora_l_avvio(self) -> bool:
        return any(filo.is_alive() for filo in self._fili_dell_avvio)

    def aspetta_l_avvio(self, entro: float) -> bool:
        fine = time.monotonic() + entro
        for filo in list(self._fili_dell_avvio):
            filo.join(max(0.0, fine - time.monotonic()))
        return not self.sistema_ancora_l_avvio()

    @staticmethod
    def _lavori_lunghi() -> list[str]:
        lavori = sys.modules.get("officina.web.lavori")
        if lavori is None:
            return []
        lunghi = lavori.lunghi_in_corso()
        seguire = sys.modules.get("officina.web.seguire_sagome")
        if seguire is not None and seguire.seguitore.sta_girando():
            lunghi.append("le sagome da seguire nel video")
        return lunghi

    def _niente_in_corso(self) -> None:
        in_corso = self.lavori_in_corso() + self._lavori_dell_archivio()
        in_corso += [nome for nome in self._lavori_lunghi() if nome not in in_corso]
        if self.sistema_ancora_l_avvio():
            in_corso.append("le sistemazioni dell'archivio dopo l'avvio")
        if in_corso or self._disco_occupato():
            altro = f": {', '.join(in_corso)}" if in_corso else ""
            raise ErroreOfficina(
                f"Il programma sta ancora lavorando{altro}. Aspetta che finisca, poi "
                "riprova: non ho toccato niente.", codice="occupato")

    def apri_l_archivio_sicuro(self, password: str) -> dict:
        from officina import schermo
        from officina.errori import PasswordSbagliata
        from officina.programma import archivio_sicuro
        from officina.web.strade import tentativi

        sicuro = self._il_sicuro()
        if sicuro.guarda() == archivio_sicuro.APERTO:
            return {"aperto": True, "problemi": list(sicuro.servizio.problemi)}
        scritta = password if isinstance(password, str) else ""
        problemi: list[str] = []
        sbagliata: list[PasswordSbagliata] = []

        def controlla() -> bool:
            try:
                problemi.extend(sicuro.apri_con_la_password(scritta,
                                                            self._parola_del_forziere()))
            except PasswordSbagliata as errore:
                sbagliata.append(errore)
                return False
            return True

        chi = "portatile" if schermo.dal_portatile() else "qui"
        giusta, attesa, occupato = tentativi.freno.prova(chi, controlla)
        if giusta:
            return {"aperto": True, "problemi": problemi}
        if sbagliata:
            raise sbagliata[0]
        if occupato:
            raise ErroreOfficina(tentativi.MESSAGGIO_OCCUPATO, codice="occupato")
        raise ErroreOfficina(tentativi.messaggio_di_attesa(attesa),
                             codice="troppi_tentativi")

    def riprova_l_archivio_sicuro(self) -> dict:
        return {"stato": self._il_sicuro().riprova(self._parola_del_forziere())}

    def crea_l_archivio_sicuro(self, password: str, ancora: str, ho_capito: bool) -> dict:
        from officina import forziere
        from officina.impostazioni import REALE, posizione

        self._nell_archivio_vero()
        if not forziere.per(posizione(REALE)).acceso:
            self._niente_in_corso()
        self._il_sicuro().crea(password or "", ancora or "", bool(ho_capito),
                               accendi_il_forziere=self._accendi_per_l_archivio)
        return {"creato": True}

    def _accendi_per_l_archivio(self, password: str) -> None:
        self.accendi_il_forziere(password, password, True)

    def cambia_la_password(self, vecchia: str, nuova: str, ancora: str) -> dict:
        self._nell_archivio_vero()
        self._niente_in_corso()
        avvisi = self._il_sicuro().cambia_la_password(
            vecchia or "", nuova or "", ancora or "", richiudi=self._richiudi_il_forziere,
            rimetti=self._rimetti_la_vecchia, sigilla=self._rilega_windows)
        return {"cambiata": True, "avvisi": avvisi, "chiavetta": self._c_e_l_archivio()}

    def _c_e_l_archivio(self) -> bool:
        from officina.impostazioni import REALE, posizione
        from officina.programma import archivio_sicuro

        return archivio_sicuro.c_e(posizione(REALE))

    def _richiudi_il_forziere(self, nuova: str) -> None:
        from officina.archivio import accesso
        from officina.impostazioni import REALE
        from officina.web import telefono

        accesso.vero()._parola = nuova
        accesso.chiudi(con_copia=False)
        accesso.apri(REALE, nuova)
        telefono.dimentica_le_cartelle()

    def _rimetti_la_vecchia(self, vecchia: str) -> None:
        from officina.archivio import accesso
        from officina.impostazioni import REALE

        try:
            archivio = accesso.vero()
        except ErroreOfficina:
            archivio = None
        if archivio is not None and archivio.dove.nome == REALE:
            archivio._parola = vecchia
        else:
            accesso.apri(REALE, vecchia)

    def _rilega_windows(self, nuova: str) -> None:
        from officina.impostazioni import REALE
        from officina.programma import sigillo

        if not sigillo.c_e(REALE):
            self._lega_a_windows(nuova)
            return
        self._sigillo_da_rifare = True
        sigillo.sigilla(REALE, nuova)
        self._sigillo_da_rifare = False

    def _lavori_dell_archivio(self) -> list[str]:
        sicuro = self.sicuro
        if sicuro is None:
            return []
        try:
            return sicuro.lavori_tuoi()
        except Exception as guasto:
            registro.avviso("programma.lavori_dell_archivio_non_contati",
                            **registro.dove_si_e_rotto(guasto))
            return []

    def _servitore_acceso(self) -> Servitore:
        servitore = Servitore(porta=porta_libera(PORTA_PREFERITA))
        try:
            servitore.parti()
            return servitore
        except ErroreOfficina as guasto:
            if servitore.gira or not PORTA_PREFERITA:
                raise
            registro.avviso("programma.porta_presa", porta=servitore.porta,
                            **registro.dove_si_e_rotto(guasto))
        servitore = Servitore(porta=porta_libera(0))
        servitore.parti()
        return servitore

    def _togli_pe_core(self, archivio) -> None:
        from officina.descrittori import sgombero

        try:
            sgombero.sgombra(archivio.dove.modelli, archivio)
        except Exception as guasto:
            registro.errore("programma.pe_core_non_tolto",
                            **registro.dove_si_e_rotto(guasto))
        self._parti_all_avvio(_togli_le_superate, "impronte_superate", archivio)

    def _miglioria_in_grande(self, archivio) -> None:
        from officina.miglioria import rifai

        try:
            rifai.in_grande(archivio, prima_volta=True)
        except Exception as guasto:
            registro.errore("programma.miglioria_in_grande",
                            **registro.dove_si_e_rotto(guasto))
        try:
            rifai.a_centoventi(archivio)
        except Exception as guasto:
            registro.errore("programma.miglioria_a_120", **registro.dove_si_e_rotto(guasto))

    def _prepara_i_conti(self) -> None:
        from officina.web.strade import comune

        partenza = time.monotonic()
        try:
            comune.prepara_i_conti()
        except ErroreOfficina:
            return
        except Exception as guasto:
            registro.errore("programma.conti_non_preparati", **registro.dove_si_e_rotto(guasto))
            return
        registro.evento("programma.conti_pronti",
                        ms=round((time.monotonic() - partenza) * 1000))

    def _ripara_i_ritocchi(self) -> None:
        from officina.archivio import accesso
        from officina.miglioria import scambio, sopra
        from officina.ritocco import copia, in_chiaro, tolti
        from officina.web import coda_ritocco, miglioramento, scelte_rivedi

        try:
            archivio = accesso.aperto()
        except ErroreOfficina:
            return
        try:
            copia.ripara(archivio)
            tolti.ripara(archivio)
            sopra.rifai_i_lasciati(archivio)
            coda_ritocco.ripara(archivio)
            scambio.butta_le_copie_rimaste(archivio)
            in_chiaro.butta_tutte(archivio)
            scelte_rivedi.all_avvio(archivio, aspetta=True)
        except ErroreOfficina:
            pass
        except Exception as guasto:
            registro.errore("programma.ritocchi_non_riparati", **registro.dove_si_e_rotto(guasto))
        miglioramento.rifai_se_serve(archivio)

    def _parti_le_copie_in_sottofondo(self) -> None:
        if getattr(self, "_copie", None) is not None:
            return
        self._copie = threading.Thread(target=self._copie_in_sottofondo, name="copie",
                                       daemon=True)
        self._copie.start()

    def _copie_in_sottofondo(self) -> None:
        from officina.archivio import accesso

        while not self._sta_chiudendo and not self._spento:
            time.sleep(OGNI_QUANTO_LA_COPIA)
            if self._sta_chiudendo or self._spento or self.lavori_in_corso():
                continue
            try:
                aperto = accesso.aperto()
                aperto.copia_se_fermo()
                aperto.ripassa_se_fermo()
            except ErroreOfficina:
                continue
            except Exception as guasto:
                registro.errore("copie.in_sottofondo_fallita", **registro.dove_si_e_rotto(guasto))

    def _mostra_il_guasto(self, messaggio: str, tecnico: str = "", rimetti: str = "") -> None:
        self.guasto = messaggio
        if self.principale is not None:
            self.principale.load_html(pagine.attesa(
                "Non sono riuscito ad aprire l'archivio", messaggio, gira=False,
                versione=self.versione, tecnico=tecnico, rimetti=rimetti))
        elif self.finestrina is not None:
            self.finestrina.evaluate_js("window.location.reload()")

    def scegli_cartella(self, da_dove: str | None = None) -> str | None:
        finestra = self.principale or self.finestrina
        if finestra is None:
            return None
        cartella_iniziale = da_dove if da_dove and os.path.isdir(da_dove) else str(Path.home())
        scelta = finestra.create_file_dialog(self.webview.FileDialog.FOLDER,
                                             directory=cartella_iniziale)
        if not scelta:
            return None
        return scelta[0] if isinstance(scelta, (list, tuple)) else str(scelta)

    def scegli_dove_salvare(self, nome: str) -> str | None:
        finestra = self.principale
        if finestra is None:
            return None
        scaricati = cartella_dei_download()
        scelta = finestra.create_file_dialog(
            self.webview.FileDialog.SAVE, directory=str(scaricati), save_filename=nome,
            file_types=(f"{Path(nome).suffix.lstrip('.').upper() or 'File'} "
                        f"(*{Path(nome).suffix or '.*'})",))
        if not scelta:
            return None
        return scelta[0] if isinstance(scelta, (list, tuple)) else str(scelta)

    def _parti_la_salute_in_sottofondo(self) -> None:
        if getattr(self, "_salute", None) is not None:
            return
        self._salute = threading.Thread(target=self._salute_in_sottofondo, name="salute", daemon=True)
        self._salute.start()

    def _disco_occupato(self) -> bool:
        if self._sta_chiudendo or self._spento:
            return True
        generale = sys.modules.get("officina.web.strade.generale")
        if generale is None:
            return True
        try:
            return generale.disco_occupato()
        except Exception:
            return True

    def _salute_in_sottofondo(self) -> None:
        from officina.archivio import accesso
        from officina.modello import heif_tagliati, salute_file
        while not self._sta_chiudendo and not self._spento:
            time.sleep(OGNI_QUANTO_LA_SALUTE)
            if self._disco_occupato():
                continue
            try:
                heif_tagliati.un_giro(accesso.aperto(), freno=self._disco_occupato)
                salute_file.un_giro(accesso.aperto(), freno=self._disco_occupato)
            except ErroreOfficina:
                continue
            except Exception as guasto:
                registro.errore("salute.in_sottofondo_fallita", **registro.dove_si_e_rotto(guasto))

    def _parti_le_copie_piccole(self) -> None:
        if getattr(self, "_copie_piccole", None) is not None:
            return
        self._copie_piccole = threading.Thread(target=self._copie_piccole_in_sottofondo,
                                               name="copie_galleria", daemon=True)
        self._copie_piccole.start()

    def _copie_piccole_ferme(self) -> bool:
        if self._sta_chiudendo or self._spento:
            return True
        generale = sys.modules.get("officina.web.strade.generale")
        if generale is None or generale.si_spostano_i_file():
            return True
        prova = sys.modules.get("officina.web.prova_sul_video")
        return prova is not None and prova.sta_girando()

    def _copie_piccole_in_sottofondo(self) -> None:
        attesa = OGNI_QUANTO_LE_COPIE_PICCOLE
        while not self._aspetta_o_chiudi(attesa):
            attesa = OGNI_QUANTO_LE_COPIE_PICCOLE
            if self._copie_piccole_ferme():
                continue
            try:
                if self._un_giro_di_copie_piccole() == 0:
                    attesa *= RESPIRO_SE_NON_VA
            except ErroreOfficina:
                continue
            except (OSError, ValueError, *motore.Error) as guasto:
                registro.errore("copie_galleria.fallite", **registro.dove_si_e_rotto(guasto))

    def _aspetta_o_chiudi(self, secondi: float) -> bool:
        fine = time.monotonic() + secondi
        while time.monotonic() < fine and not (self._sta_chiudendo or self._spento):
            time.sleep(min(0.5, secondi))
        return self._sta_chiudendo or self._spento

    def _un_giro_di_copie_piccole(self) -> int | None:
        from officina.archivio import accesso
        from officina.immagini import copie_galleria
        from officina.web import copie_piccole
        from officina.web.strade import comune

        archivio = accesso.aperto()
        prima = copie_galleria.come_va(archivio)["pronte"]
        partito = time.monotonic()
        if not copie_piccole.parti(archivio):
            return None
        fermate = False
        while comune.lavoro_copie_piccole.sta_lavorando:
            if self._copie_piccole_ferme() and not fermate:
                fermate = True
                copie_piccole.ferma()
            time.sleep(0.25)
        if fermate or self._copie_piccole_ferme():
            copie_piccole.segna_il_giro(
                partito, copie_galleria.come_va(archivio)["pronte"] - prima, "messo in pausa")
            return None
        caduto = bool(comune.lavoro_copie_piccole.guasto)
        copie_piccole.dopo(archivio, prima)
        fatte = copie_galleria.come_va(archivio)["pronte"] - prima
        copie_piccole.segna_il_giro(partito, fatte, "caduto" if caduto else "finito")
        return fatte

    def _guarda_la_cifratura_del_disco(self, dove) -> None:
        from officina import forziere
        from officina.sicuro import bitlocker

        if not forziere.per(dove).protetto:
            return
        if bitlocker.stato(dove.radice) != bitlocker.SPENTO:
            return
        registro.avviso("bitlocker.spento")
        ultimo = carta.leggi().get(BITLOCKER_AVVISATO_IL)
        if isinstance(ultimo, (int, float)) and 0 <= time.time() - ultimo < OGNI_QUANTO_BITLOCKER:
            return
        if self.avvisa(bitlocker.TITOLO, bitlocker.AVVISO):
            carta.aggiorna(**{BITLOCKER_AVVISATO_IL: time.time()})

    def _parti_il_sonno(self) -> None:
        from officina.programma import sonno

        sonno.imposta_la_sveglia(self._sveglia)
        if getattr(self, "_sonno", None) is not None:
            return
        self._sonno = threading.Thread(target=self._sonno_in_sottofondo, name="sonno",
                                       daemon=True)
        self._sonno.start()

    def _sonno_in_sottofondo(self) -> None:
        from officina.programma import sonno

        while not self._sta_chiudendo and not self._spento:
            time.sleep(sonno.OGNI_QUANTO)
            try:
                self.addormenta_se_serve()
            except (ErroreOfficina, OSError, *motore.Error) as guasto:
                registro.errore("sonno.guasto", **registro.dove_si_e_rotto(guasto))

    def addormenta_se_serve(self) -> bool:
        from officina import forziere
        from officina.archivio import accesso
        from officina.impostazioni import REALE
        from officina.programma import sonno
        from officina.web import blocco

        if sonno.dorme() or self._sta_chiudendo or self._spento:
            return False
        try:
            archivio = accesso.vero()
        except ErroreOfficina:
            return False
        if archivio.dove.nome != REALE or not forziere.per(archivio.dove).protetto:
            return False
        minuti_blocco = int(archivio.impostazione("blocco_dopo_minuti") or 0)
        minuti_chiusura = sonno.minuti_di_chiusura(
            archivio.impostazione("chiusura_dopo_minuti"))
        if not sonno.e_ora(blocco.guardia.fermi_da(minuti_blocco), minuti_blocco,
                           minuti_chiusura):
            sonno.non_piu_rimandato()
            return False
        perche = self._cosa_tiene_sveglio()
        if perche is not None:
            sonno.rimanda(*perche)
            return False
        if not self._lucchetto.acquire(blocking=False):
            sonno.rimanda("azione", 1)
            return False
        try:
            return self._addormenta()
        finally:
            self._lucchetto.release()

    def _cosa_tiene_sveglio(self) -> tuple[str, int] | None:
        in_corso = self.lavori_in_corso()
        if in_corso:
            return "lavori", len(in_corso)
        dell_archivio = self._lavori_dell_archivio()
        if dell_archivio:
            return "archivio_sicuro", len(dell_archivio)
        if self.sistema_ancora_l_avvio():
            return "avvio", 1
        if self._disco_occupato():
            return "disco", 1
        vivi = [filo for filo in threading.enumerate()
                if filo.name in FILI_CHE_SCRIVONO and filo.is_alive()]
        if vivi:
            return "sottofondo", len(vivi)
        return None

    def _addormenta(self) -> bool:
        from officina import forziere
        from officina.archivio import accesso
        from officina.programma import sonno
        from officina.web import blocco, telefono

        dove = accesso.vero().dove
        sonno.comincia()
        blocco.guardia.blocca_tutti()
        registro.evento("sonno.comincia")
        if self.sicuro is not None:
            try:
                self.sicuro.chiudi()
            except (ErroreOfficina, OSError, *motore.Error) as guasto:
                registro.errore("sonno.sicuro_non_chiuso", **registro.dove_si_e_rotto(guasto))
        try:
            accesso.chiudi()
        except (ErroreOfficina, OSError, *motore.Error) as guasto:
            registro.errore("sonno.archivio_non_chiuso", **registro.dove_si_e_rotto(guasto))
        if self._c_e_un_archivio_aperto():
            sonno.finisce()
            sonno.rimanda("chiusura", 1)
            return False
        registro.imposta(registro.Registro(carta.casa() / "registro"))
        telefono.dimentica_le_cartelle()
        if forziere.per(dove).aperto:
            registro.errore("sonno.forziere_resta_aperto")
        registro.evento("sonno.archivio_chiuso")
        return True

    def _sveglia(self, password: str) -> None:
        from officina.archivio import accesso
        from officina.impostazioni import REALE
        from officina.programma import sonno
        from officina.web import telefono

        with self._lucchetto:
            if not sonno.dorme():
                return
            accesso.apri(REALE, password=password)
            sonno.finisce()
            telefono.dimentica_le_cartelle()
            registro.evento("sonno.finito")
        self._apri_l_archivio_sicuro_in_sottofondo(password)

    def lavori_in_corso(self) -> list[str]:
        generale = sys.modules.get("officina.web.strade.generale")
        if generale is None:
            return []
        try:
            return generale.lavori_in_corso()
        except Exception as guasto:
            registro.avviso("programma.lavori_non_contati", **registro.dove_si_e_rotto(guasto))
            return []

    def _quando_chiude(self) -> bool:
        if self._chiusura_consentita:
            return True
        if not self._sta_chiudendo:
            self._sta_chiudendo = True
            threading.Thread(target=self._chiudi_con_calma, name="chiusura",
                             daemon=True).start()
        return False

    def _chiede_la_pagina(self, domanda: str) -> bool:
        testo = domanda.replace("\n\nChiudo?", "").strip()
        try:
            return self.principale.evaluate_js(
                f"window.chiediDiChiudere ? window.chiediDiChiudere({json.dumps(testo)}) : false") is True
        except Exception as guasto:
            registro.avviso("programma.domanda_non_fatta", **registro.dove_si_e_rotto(guasto))
            return False

    def chiudi_comunque(self) -> dict:
        if not self._sta_chiudendo:
            self._sta_chiudendo = True
            threading.Thread(target=self._chiudi_con_calma, kwargs={"senza_chiedere": True},
                             name="chiusura", daemon=True).start()
        return {}

    def domanda_prima_di_chiudere(self) -> str | None:
        in_corso = self.lavori_in_corso()
        lunghi = self._lavori_lunghi()
        in_corso += [detto for nome, detto in RIPRENDONO.items() if nome in lunghi]
        dell_archivio = self._lavori_dell_archivio()
        prova = LA_PROVA_SUL_VIDEO in lunghi
        if not in_corso and not dell_archivio and not prova:
            return None
        frasi = []
        if in_corso:
            frasi.append(f"Sta ancora lavorando: {', '.join(in_corso)}. Se chiudi adesso "
                         "si ferma, e la prossima volta riprende da dove era.")
        if prova:
            frasi.append("C'è una prova sul video in corso. Se chiudi adesso si ferma, ma la "
                         "fila resta salvata: alla riapertura premi «Riprendi».")
        if dell_archivio:
            frasi.append("Nell'Archivio sicuro è ancora in corso: "
                         f"{', '.join(dell_archivio)}. Se chiudi adesso si ferma senza "
                         "rovinare niente: la prima copia riprende da sola, il resto lo "
                         "rifai quando vuoi.")
        return "\n\n".join(frasi) + "\n\nChiudo?"

    def _chiudi_con_calma(self, senza_chiedere: bool = False) -> None:
        if self.ponte is not None:
            cronometro.parti("portatile")
            self._ricorda_la_geometria()
            cronometro.passo("misura della finestra")
            try:
                saluto = threading.Thread(target=self._esci_dal_fisso, name="saluto-al-fisso",
                                          daemon=True)
                saluto.start()
                self.principale.hide()
                saluto.join(ATTESA_DEL_SALUTO)
                cronometro.passo("uscita dal fisso")
            finally:
                self._chiusura_consentita = True
                self.togli_l_icona_degli_avvisi()
                cronometro.passo("icona degli avvisi")
                cronometro.finisci()
                self.principale.destroy()
            return
        cronometro.parti("fisso")
        domanda = None if senza_chiedere else self.domanda_prima_di_chiudere()
        cronometro.passo("domanda sui lavori")
        if domanda and self._chiede_la_pagina(domanda):
            self._sta_chiudendo = False
            cronometro.lascia()
            return
        if domanda and not self.principale.create_confirmation_dialog(NOME, domanda):
            self._sta_chiudendo = False
            cronometro.lascia()
            return
        cronometro.passo("risposta alla domanda")
        self._ricorda_la_geometria()
        cronometro.passo("misura della finestra")
        from officina import forziere
        from officina.archivio import accesso

        aperto = accesso.aperto() if self._c_e_un_archivio_aperto() else None
        con_forziere = aperto is not None and forziere.per(aperto.dove).protetto
        passi = ["Fermo i lavori in corso"]
        if aperto is not None:
            passi.append("Faccio la copia, perché oggi è cambiato qualcosa"
                         if aperto._serve_la_copia() else "Salvo le ultime cose")
        if con_forziere:
            passi.append("Richiudo il forziere")
        porta = self._porta_per_l_aggiornamento()
        if porta is not None:
            porta.chiusura = {"passi": [*passi, "Installo l'aggiornamento", "Riparto"],
                              "fatti": 0}
        self.principale.load_html(pagine.attesa(
            "Metto al sicuro l'archivio",
            "Non spegnere il computer: si chiude da solo tra un momento."
            if con_forziere else "Si chiude da solo tra un momento.",
            versione=self.versione, passi=passi, fotina="addormenta"))
        cronometro.passo("pagina d'attesa")

        def avanza(quanti: int) -> None:
            if porta is not None and porta.chiusura is not None:
                porta.chiusura["fatti"] = min(quanti, len(passi))
            try:
                self.principale.evaluate_js(f"window.segna && window.segna({quanti})")
            except Exception:
                pass

        try:
            self.spegni_entro(avanza)
            self.fai_uscire(self.principale)
            cronometro.passo("saluto di Fotina")
        finally:
            self._chiusura_consentita = True
            self.togli_l_icona_degli_avvisi()
            cronometro.passo("icona degli avvisi")
            cronometro.finisci()
            self.principale.destroy()

    def _porta_per_l_aggiornamento(self):
        modulo = sys.modules.get("officina.schermo.porta")
        if self.da_installare_dopo is None or modulo is None:
            return None
        porta = modulo.porta
        return porta if porta.aperta and porta.collegato() is not None else None

    def _c_e_un_archivio_aperto(self) -> bool:
        from officina.archivio import accesso

        try:
            accesso.aperto()
        except ErroreOfficina:
            return False
        return True

    def _ricorda_la_geometria(self) -> None:
        finestra = self.principale
        if finestra is None:
            return
        try:
            massimizzata = bool(getattr(self, "_massimizzata", False))
            geometria = self._geometria()
            if massimizzata:
                geometria["massimizzata"] = True
            elif int(finestra.x) <= -10000 or int(finestra.y) <= -10000:
                return
            else:
                geometria = {"larga": int(finestra.width), "alta": int(finestra.height),
                             "x": int(finestra.x), "y": int(finestra.y),
                             "massimizzata": False}
            carta.aggiorna(finestra=geometria)
        except Exception as guasto:
            registro.avviso("programma.misura_non_ricordata", **registro.dove_si_e_rotto(guasto))

    _chiude_l_archivio = False

    def _fase_dello_spegnimento(self, fase: str) -> None:
        from officina.archivio import accesso, chiusura

        try:
            aperto = accesso.aperto()
        except ErroreOfficina:
            return
        chiusura.segna_la_fase(aperto.dove, fase)

    def spegni_entro(self, avanza=None, secondi: float = ATTESA_DELLO_SPEGNIMENTO) -> bool:
        lavoro = threading.Thread(target=self.spegni, args=(avanza,),
                                  name="spegnimento", daemon=True)
        lavoro.start()
        lavoro.join(secondi)
        if lavoro.is_alive() and self._chiude_l_archivio:
            registro.avviso("programma.archivio_lento_a_chiudersi", secondi=secondi)
            lavoro.join(ATTESA_DELL_ARCHIVIO)
        if lavoro.is_alive():
            registro.errore("programma.spegnimento_bloccato", secondi=secondi)
            return False
        return True

    def spegni(self, avanza=None) -> None:
        if self._spento:
            return
        self._spento = True
        avanza = avanza or (lambda quanti: None)
        partenza = time.monotonic()
        if self._apertura_finita is not None and not self._apertura_finita.is_set():
            self._chiude_l_archivio = True
            self._apertura_finita.wait(ATTESA_DELL_ARCHIVIO)
            cronometro.passo("apertura finita")
        self._fase_dello_spegnimento("lavori")
        cronometro.passo("segno della fase")
        self.installatore.ferma(aspetta=10.0)
        cronometro.passo("installatore")
        self._esci_dal_fisso()
        cronometro.passo("portatile staccato")
        sfoglia = sys.modules.get("officina.web.sfoglia")
        if sfoglia is not None:
            sfoglia.imposta_chi_sceglie(None)
        generale = sys.modules.get("officina.web.strade.generale")
        if generale is not None:
            try:
                generale.ferma_tutto()
            except Exception as guasto:
                registro.errore("programma.lavori_non_fermati", **registro.dove_si_e_rotto(guasto))
        cronometro.passo("lavori fermati")
        if self.servitore is not None:
            self.servitore.ferma()
        cronometro.passo("server delle pagine")
        avanza(1)
        if self.sicuro is not None:
            self._fase_dello_spegnimento("sicuro")
            try:
                self.sicuro.chiudi()
            except Exception as guasto:
                registro.errore("programma.sicuro_non_chiuso",
                                **registro.dove_si_e_rotto(guasto))
            cronometro.passo("Archivio sicuro")
        try:
            from officina.archivio import accesso

            self._chiude_l_archivio = True
            accesso.chiudi(prima_del_forziere=lambda: avanza(2))
            avanza(3)
        except Exception as guasto:
            registro.errore("programma.archivio_non_chiuso", **registro.dove_si_e_rotto(guasto))
        modulo = sys.modules.get("officina.schermo.porta")
        if modulo is not None and modulo.porta.chiusura is not None:
            modulo.porta.chiudi()
        cronometro.passo("porta del portatile")
        registro.evento("programma.spento",
                        tutto_ms=round((time.monotonic() - partenza) * 1000))

    def stato_del_programma(self) -> dict:
        scritto = librerie.stato_scritto()
        torcia = scritto.get("torch") or {}
        manca = librerie.cosa_manca()
        return {
            "versione": self.versione,
            "canale": self.canale,
            "aggiornamento": self.come_va_l_aggiornamento(),
            "motori": {
                "mancano": manca,
                "variante": torcia.get("variante"),
                "scheda": torcia.get("scheda"),
                "perche": torcia.get("perche"),
                "quanto": quanto_si_scarica(self.installatore.esamina_la_scheda(), manca)
                if manca else "",
                "lavora": self.installatore.sta_lavorando,
                "riavvio": bool(manca) and bool(scritto) and self._torch_gia_caricato(),
                "vecchio": librerie.torch_vecchio(),
            },
            "chiave": segreti.c_e_la_chiave_hf(),
            "chiave_dall_ambiente": bool((os.environ.get("HF_TOKEN") or "").strip()),
        }

    def _torch_gia_caricato(self) -> bool:
        return "torch" in sys.modules

    def prepara_i_motori_da_dentro(self) -> dict:
        if self._torch_gia_caricato():
            raise ErroreOfficina(
                "I motori sono già in uso: chiudi il programma e riaprilo, e "
                "li preparo prima di aprire l'archivio.")
        self.installatore.parti()
        carta.aggiorna(motori_rimandati=None)
        return self.installatore.stato.come_dati()

    def salva_la_chiave_da_dentro(self, valore: str) -> dict:
        self.salva_la_chiave(valore)
        return {"chiave": True}

    def togli_la_chiave(self) -> dict:
        segreti.togli(segreti.CHIAVE_HF)
        return {"chiave": segreti.c_e_la_chiave_hf()}

    def rientra(self, password: str) -> dict:
        from officina.impostazioni import REALE
        from officina.web import blocco

        dove = self._dove_si_rientra()
        if not blocco.guardia.sblocca("qui", dove, password or ""):
            raise ErroreOfficina("La password non è giusta.")
        self._sveglia(password or "")
        if dove.nome == REALE:
            self._ricorda_la_password(True)
            self._lega_a_windows(password or "")
        return {"vai": "/"}

    def _dove_si_rientra(self):
        from officina.archivio import accesso
        from officina.impostazioni import REALE, posizione
        from officina.programma import sonno

        return posizione(REALE) if sonno.dorme() else accesso.aperto().dove

    def rientra_con_windows(self) -> dict:
        from officina.impostazioni import REALE
        from officina.programma import archivio_sicuro, sigillo
        from officina.web import blocco

        if self._password_del_mese():
            raise ErroreOfficina(archivio_sicuro.OGGI_NIENTE_HELLO,
                                 codice="password_del_mese")
        try:
            password = sigillo.apri(REALE)
        except sigillo.SigilloRotto as errore:
            self._sigillo_da_rifare = True
            raise ErroreOfficina(errore.messaggio, codice=errore.codice) from errore
        if not blocco.guardia.sblocca("qui", self._dove_si_rientra(), password):
            registro.avviso("programma.sigillo_vecchio")
            self._sigillo_da_rifare = True
            raise ErroreOfficina(sigillo.ROTTO, codice="sigillo_rotto")
        self._sveglia(password)
        return {"vai": "/"}

    def spegni_il_forziere(self, password: str) -> dict:
        from officina import forziere
        from officina.archivio import accesso
        from officina.programma import archivio_sicuro

        archivio = accesso.aperto()
        cassa = forziere.per(archivio.dove)
        if not cassa.acceso:
            raise ErroreOfficina("Su questo archivio non c'è un forziere da spegnere.")
        if archivio_sicuro.c_e(archivio.dove):
            raise ErroreOfficina(archivio_sicuro.SERVE_IL_FORZIERE, codice="forziere_serve")
        if not cassa.la_password_e_giusta(password or ""):
            raise ErroreOfficina("La password non è giusta.")
        if cassa.sempre_cifrato:
            nome = archivio.dove.nome
            self._niente_in_corso()
            accesso.chiudi(con_copia=False)
            spento = False
            try:
                cassa.spegni(password)
                spento = True
            finally:
                if not spento:
                    accesso.apri(nome, password)
            archivio = accesso.apri(nome)
        else:
            cassa.spegni(password)
        archivio._parola = None
        from officina.programma import sigillo

        sigillo.togli(archivio.dove.nome)
        registro.evento("programma.forziere_spento")
        return {"vai": "/impostazioni#c6"}

    def accendi_il_forziere(self, password: str, ancora: str, su_carta: bool,
                            dove_torno: str = "") -> dict:
        from officina.web.strade import impostazioni

        self._niente_in_corso()
        risposta = impostazioni.accendi_il_forziere(
            password=password or "", ancora=ancora or "",
            su_carta="1" if su_carta else "", dove_torno=dove_torno or "")
        return {"vai": risposta.headers.get("location", "/")}

    def rifiuta_aggiornamento(self) -> dict:
        if self.aggiornamento_trovato is not None:
            aggiornamenti.rifiuta(self.aggiornamento_trovato)
        self.aggiornamento_stato["fase"] = "rifiutato"
        return self.come_va_l_aggiornamento()

    def avvia(self) -> int:
        istanza.dai_un_nome_al_processo(ID_APP)
        if not self.istanza.prendi():
            istanza.porta_avanti(NOME)
            return 0
        try:
            if self.canale == aggiornamenti.BETA:
                pronto = aggiornamenti.pronto_da_installare()
                if pronto is not None:
                    self.istanza.lascia()
                    aggiornamenti.installa(pronto[1])
                    return 0
            aggiornamenti.pulisci_gli_scaricati()
            librerie.metti_nel_percorso()
            if self.passo() == "pronto":
                self.crea_la_principale()
                partenza = self._vai_alla_principale_in_sottofondo
            else:
                self.crea_la_finestrina()
                partenza = None
            guardia = finestra_ferma.Guardia(self.tocca_la_finestra)
            guardia.parti()
            try:
                self.webview.start(partenza, private_mode=False,
                                   storage_path=str(carta.casa() / "finestra"),
                                   icon=str(ICONA),
                                   gui="edgechromium" if sys.platform == "win32" else None)
            except Exception as guasto:
                registro.errore("programma.finestra_non_partita",
                                **registro.dove_si_e_rotto(guasto))
                avvisa(NOME, SENZA_FINESTRA)
                return 1
            finally:
                guardia.ferma()
        finally:
            self.spegni_entro()
            self.istanza.lascia()
        if self.da_installare_dopo is not None:
            aggiornamenti.installa(self.da_installare_dopo)
        elif self.canale == aggiornamenti.BETA:
            pronto = aggiornamenti.pronto_da_installare()
            if pronto is not None:
                aggiornamenti.installa(pronto[1], riapri=False)
        return 0



SENZA_FINESTRA = (
    "La finestra del programma non si è aperta. Di solito vuol dire che su "
    "questo computer manca Microsoft Edge WebView2, che l'installazione "
    "mette da sola quando c'è internet.\n\n"
    "Riapri l'installazione del programma con internet acceso: rimette "
    "quello che manca, e il tuo archivio non si tocca.")


def _togli_le_superate(archivio) -> None:
    from officina.descrittori import sgombero
    from officina.immagini import ritagli

    try:
        sgombero.togli_le_superate(archivio, archivio.dove.modelli)
        sgombero.togli_i_riquadri(archivio, archivio.dove.modelli,
                                  lambda: not archivio.e_aperto)
        ritagli.butta_gli_orfani(archivio)
    except Exception as guasto:
        registro.errore("programma.impronte_superate_non_tolte",
                        **registro.dove_si_e_rotto(guasto))


def _carica_il_server() -> None:
    try:
        importlib.import_module("officina.web.server")
    except Exception as guasto:
        registro.errore("programma.server_non_caricato", **registro.dove_si_e_rotto(guasto))


def avvisa(titolo: str, testo: str) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.WinDLL("user32").MessageBoxW(None, testo, titolo, 0x40 | 0x10000)
    except (OSError, AttributeError):
        pass


def _senza_terminale() -> None:
    nulla = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = nulla
    if sys.stderr is None:
        sys.stderr = nulla

    def racconta(tipo, errore, traccia) -> None:
        registro.errore("programma.rotto", **registro.dove_si_e_rotto(errore))

    def racconta_filo(argomenti) -> None:
        if argomenti.exc_value is not None:
            registro.errore("programma.filo_rotto",
                            **registro.dove_si_e_rotto(argomenti.exc_value))

    sys.excepthook = racconta
    threading.excepthook = racconta_filo


def _rinomina_la_casa() -> str:
    from officina.programma import trasloco

    unica = istanza.Istanza() if sys.platform == "win32" else None
    if unica is not None and not unica.prendi():
        return "programma_aperto"
    try:
        return trasloco.rinomina_la_casa()
    except (OSError, ValueError, LookupError):
        return "guasto"
    finally:
        if unica is not None:
            unica.lascia()


def principale(argomenti: list[str] | None = None) -> int:
    scelte = list(sys.argv[1:] if argomenti is None else argomenti)
    if scelte and scelte[0] == "--collaudo":
        from officina.programma import collaudo

        return collaudo.principale(scelte[1:])
    _senza_terminale()
    os.environ.setdefault("OFFICINA_NEL_PROGRAMMA", "1")
    com_e_andata = _rinomina_la_casa()
    registro.imposta(registro.Registro(carta.casa() / "registro"))
    if com_e_andata != "niente_da_rinominare":
        registro.evento("programma.casa_rinominata", esito=registro.Parola(com_e_andata))
    return Programma().avvia()
