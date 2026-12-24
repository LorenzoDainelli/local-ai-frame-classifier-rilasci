from __future__ import annotations

import argparse
import multiprocessing.process
import os
import sys
import threading
import time
import traceback
from pathlib import Path

from officina import registro
from officina.errori import ErroreOfficina
from officina.programma import (
    ID_APP,
    avvio,
    carta,
    finestre,
    istanza,
    librerie,
    pagine,
    recinto,
    segreti,
    sigillo,
    trasloco,
)
from officina.programma.recinto import NOME_PROVA, ProvaRifiutata
from officina.programma.servitore import Servitore, porta_libera

ID_PROVA = f"{ID_APP}.Prova"
PORTA_DI_PROVA = 8097
MAI_CARICATI = ("torch", "torchvision", "transformers", "diffusers", "onnxruntime",
                "huggingface_hub", "sam3", "pymobiledevice3")
GIA_APERTA = "«LocBox prova» è già aperta: guarda fra le finestre."


def _chiuso(frase: str):
    def rifiuta(*_argomenti, **_nomi):
        raise ErroreOfficina(frase, codice="chiuso_nella_prova")

    return rifiuta


def _niente(*_argomenti, **_nomi):
    return None


def chiudi_le_strade(recinto_acceso, prova: Path) -> None:
    from officina import forziere, modelli_in_casa
    from officina.finto import prova_regole as regole
    from officina.importazione import scansione
    from officina.schermo import collega
    from officina.schermo import porta as porta_dello_schermo
    from officina.telefono import cavo

    for modulo in MAI_CARICATI:
        sys.modules.setdefault(modulo, None)
    multiprocessing.process.BaseProcess.start = _chiuso(regole.MOTORI)

    segreti.si_puo_custodire = lambda: False
    sigillo.modo = sigillo.come_si_puo = sigillo.togli = _niente
    sigillo.c_e = lambda _nome: False
    sigillo.apri = sigillo.sigilla = _chiuso(regole.CHIAVI)
    forziere.Forziere.accendi = _chiuso(regole.CHIAVI)
    porta_dello_schermo.Porta.apri = _chiuso(regole.FISSO)
    collega.fisso_abbinato = _niente
    collega.abbina = collega.entra = collega.cerca = collega.com_e = _chiuso(regole.FISSO)
    collega.ritrova = _chiuso(regole.FISSO)
    cavo.collega = _chiuso(regole.TELEFONO)
    modelli_in_casa.Scaricatore.parti = _chiuso(regole.MOTORI)
    librerie.Installatore.parti = _chiuso(regole.MOTORI)

    dentro = (prova / "da-aggiungere", prova / "scatti")
    aggiungi, elenca = scansione.aggiungi_cartella, scansione.elenca

    def solo_da_qui(cartella) -> None:
        vera = Path(cartella).expanduser().resolve()
        if not any(vera.is_relative_to(posto.resolve()) for posto in dentro):
            raise ErroreOfficina(regole.FUORI.format(dove=dentro[0]), codice="fuori_dalla_prova")

    def aggiungi_da_qui(connessione, percorso, *altri, **nomi):
        solo_da_qui(str(percorso).strip())
        return aggiungi(connessione, percorso, *altri, **nomi)

    def elenca_da_qui(cartelle):
        for cartella in cartelle:
            solo_da_qui(cartella)
        return elenca(cartelle)

    scansione.aggiungi_cartella = aggiungi_da_qui
    scansione.elenca = elenca_da_qui


def _come_se_fosse_tutto_in_casa() -> None:
    from officina import descrittori, lingua, modelli_in_casa, parole
    from officina.corpi import figli_oggetti, oggetti, parti
    from officina.corpi import rilevatore as rilevatore_dei_corpi
    from officina.corpi import scaricamento as scarica_corpi
    from officina.finto import prova_impronte
    from officina.miglioria import kandinsky_pesi, scaricamento
    from officina.volti import rilevatore as rilevatore_dei_volti
    from officina.volti import scaricamento as scarica_volti
    from officina.web import in_disparte

    def si(*_argomenti, **_nomi) -> bool:
        return True

    def no(*_argomenti, **_nomi) -> bool:
        return False

    def niente(*_argomenti, **_nomi) -> str:
        return ""

    lingua.in_casa = no
    in_disparte.A_PARTE = False
    modelli_in_casa.in_casa = descrittori.in_casa = parole.in_casa = si
    scaricamento.e_in_casa = kandinsky_pesi.e_in_casa = si
    scarica_corpi.gia_in_casa = scarica_volti.gia_in_casa = si
    scaricamento.ha_una_versione_vecchia = librerie.manca_la_miglioria = no
    librerie.cosa_manca = lambda *_argomenti, **_nomi: []
    rilevatore_dei_volti.ci_sono_i_modelli = si
    for posto in (rilevatore_dei_volti, rilevatore_dei_corpi, parti, oggetti):
        posto.cosa_manca = niente
    figli_oggetti.Riconoscimento.cosa_manca = staticmethod(niente)
    descrittori.TIPI = tuple(
        prova_impronte.descrittore_finto(tipo)
        if tipo.scheda.nome == prova_impronte.DELLE_PAROLE else tipo
        for tipo in descrittori.TIPI)


class ProgrammaDiProva(avvio.Programma):

    def __init__(self, prova: Path, vere, recinto_acceso, webview=None, porta: int | None = None):
        super().__init__(webview=webview)
        self.prova = Path(prova)
        self.vere = vere
        self.recinto = recinto_acceso
        self.istanza = istanza.Istanza(self.prova)
        self.preparazione = None
        self.porta = PORTA_DI_PROVA if porta is None else porta
        self.uscita = threading.Event()

    def _il_passo(self) -> str:
        return "guasto" if self.guasto else "pronto"

    def _niente_del_programma_vero(self, *_argomenti, **_nomi) -> dict:
        from officina.finto import prova_regole

        raise ErroreOfficina(prova_regole.MOTORI)

    prepara_i_motori = prepara_i_motori_da_dentro = _niente_del_programma_vero
    scarica_i_modelli = _niente_del_programma_vero

    def _niente_chiavi(self, *_argomenti, **_nomi) -> dict:
        from officina.finto import prova_regole

        raise ErroreOfficina(prova_regole.CHIAVI)

    salva_la_chiave = salva_la_chiave_da_dentro = togli_la_chiave = _niente_chiavi
    rientra = rientra_con_windows = apri_il_forziere = apri_con_windows = _niente_chiavi
    spegni_il_forziere = accendi_il_forziere = cambia_la_password = _niente_chiavi
    apri_l_archivio_sicuro = crea_l_archivio_sicuro = _niente_chiavi
    riprova_l_archivio_sicuro = _niente_chiavi

    def _niente_fisso(self, *_argomenti, **_nomi) -> dict:
        from officina.finto import prova_regole

        raise ErroreOfficina(prova_regole.FISSO)

    scegli_lo_schermo = cerca_il_fisso = abbina_il_fisso = entra_nel_fisso = _niente_fisso
    entra_nel_fisso_con_windows = _niente_fisso

    def fa_da_schermo(self) -> bool:
        return False

    def _guarda_gli_aggiornamenti(self) -> None:
        return

    def aggiorna_adesso(self) -> dict:
        raise ErroreOfficina("Gli aggiornamenti si fanno dal programma normale: "
                             "«LocBox prova» si aggiorna insieme a lui.")

    cerca_gli_aggiornamenti_adesso = aggiorna_adesso

    def scegli_cartella(self, da_dove: str | None = None) -> str | None:
        return super().scegli_cartella(da_dove or str(self.prova / "da-aggiungere"))

    def scegli_dove_salvare(self, nome: str) -> str | None:
        scelto = super().scegli_dove_salvare(nome)
        if scelto:
            self.recinto.lascia_scrivere(Path(scelto).parent)
        return scelto

    def accendi(self, password: str | None = None) -> str:
        from officina.archivio import accesso
        from officina.finto import prova_lavoro, prova_web
        from officina.impostazioni import REALE
        from officina.web import origine

        archivio = accesso.apri(REALE)
        _come_se_fosse_tutto_in_casa()
        self.segna_l_apertura(1)
        if self.preparazione is None:
            self.preparazione = prova_lavoro.Preparazione(
                self.prova, archivio, rete=self.recinto.rete)
        from officina.web import server

        self.segna_l_apertura(2)
        prova_web.monta(server.app, self.preparazione, self.vere, self.chiudi_da_dentro)
        if self.servitore is None:
            self.servitore = Servitore(porta=porta_libera(self.porta))
            self.servitore.parti()
        self.segna_l_apertura(3)
        self._parti_la_salute_in_sottofondo()
        self._parti_le_copie_piccole()
        self._parti_all_avvio(self._prepara_i_conti, "preparazione")
        self._parti_all_avvio(self._ripara_i_ritocchi, "ritocchi")
        registro.evento("prova.accesa")
        return origine.indirizzo_per_entrare(self.servitore.indirizzo)

    def _ripara_i_ritocchi(self) -> None:
        from officina.web import miglioramento

        miglioramento.rifai_se_serve = _niente
        super()._ripara_i_ritocchi()

    def spegni(self, avanza=None) -> None:
        if self.preparazione is not None:
            self.preparazione.ferma(aspetta=20.0)
        super().spegni(avanza)

    def chiudi_da_dentro(self) -> None:
        def fra_poco() -> None:
            time.sleep(1.5)
            self.uscita.set()
            if self.principale is not None:
                self.chiudi_comunque()

        threading.Thread(target=fra_poco, name="chiusura-prova", daemon=True).start()

    def avvia(self) -> int:
        istanza.dai_un_nome_al_processo(ID_PROVA)
        if not self.istanza.prendi():
            istanza.porta_avanti(NOME_PROVA)
            return 0
        try:
            self.crea_la_principale()
            try:
                self.webview.start(self._vai_alla_principale_in_sottofondo, private_mode=False,
                                   storage_path=str(carta.casa() / "finestra"),
                                   icon=str(finestre.ICONA),
                                   gui="edgechromium" if sys.platform == "win32" else None)
            finally:
                guasto = sys.exception()
                if guasto is not None:
                    registro.errore("programma.finestra_non_partita",
                                    **registro.dove_si_e_rotto(guasto))
                    avvio.avvisa(NOME_PROVA, avvio.SENZA_FINESTRA)
        finally:
            self.spegni_entro()
            self.istanza.lascia()
        return 0

    def nel_browser(self) -> int:
        if not self.istanza.prendi():
            print(GIA_APERTA)
            return 1
        try:
            print(f"LocBox prova: {self.accendi()}", flush=True)
            print("Per chiudere premi Ctrl+C.", flush=True)
            try:
                self.uscita.wait()
            except KeyboardInterrupt:
                pass
        finally:
            self.spegni_entro()
            self.istanza.lascia()
        return 0


def _col_nome_nuovo(prova: Path, vere) -> Path:
    vecchia = recinto.casa_di_prima(prova)
    if vecchia is None:
        trasloco.finisci_la_prova(prova, recinto.scrivi_il_segno)
        return prova
    recinto.controlla(vecchia, vere)
    recinto.controlla(prova, vere)
    fatto = trasloco.rinomina_la_prova(vecchia, prova, recinto.scrivi_il_segno)
    return prova if fatto else vecchia


def _butta(prova: Path, vere, tentativi: int = 6) -> str:
    registro.imposta(registro.MUTO)
    detto = ""
    for giro in range(tentativi):
        detto = recinto.butta(prova, vere)
        if not detto:
            return ""
        time.sleep(0.5 * (giro + 1))
    return detto


def _di(testo: str, nel_browser: bool) -> None:
    if nel_browser or sys.platform != "win32":
        print(testo, file=sys.stderr)
    else:
        avvio.avvisa(NOME_PROVA, testo)


def principale(argomenti: list[str] | None = None) -> int:
    parti = argparse.ArgumentParser(
        prog="python -m officina.programma.officina_prova",
        description="Apre il programma su un archivio di prova separato da quello vero.")
    parti.add_argument("--cartella", type=Path, help="dove tenere l'archivio di prova")
    parti.add_argument("--nel-browser", action="store_true",
                       help="senza finestra: scrive l'indirizzo da aprire nel browser")
    parti.add_argument("--porta", type=int, help="la porta da usare (solo su questo computer)")
    parti.add_argument("--butta", action="store_true", help="cancella l'archivio di prova")
    scelte = parti.parse_args(argomenti)
    prova = Path(os.path.abspath(scelte.cartella or recinto.casa_di_partenza()))
    parla = scelte.nel_browser or scelte.butta
    try:
        vere = recinto.cartelle_vere()
        if scelte.cartella is None:
            prova = _col_nome_nuovo(prova, vere)
        recinto.controlla(prova, vere)
        if scelte.butta or (prova / recinto.DA_BUTTARE).exists():
            detto = _butta(prova, vere)
            if detto or scelte.butta:
                _di(detto or "Ho buttato l'archivio di prova.", parla)
                return 1 if detto else 0
        recinto.metti_il_segno(prova)
    except ProvaRifiutata as errore:
        _di(errore.messaggio, parla)
        return 2
    except OSError as errore:
        _di(f"Non riesco a usare la cartella di prova «{prova}»: {errore.strerror}.", parla)
        return 2

    recinto.prepara_l_ambiente(prova)
    from officina.finto import prova_scarico

    acceso = recinto.Recinto(prova, vere, siti=prova_scarico.SITI).accendi()
    chiudi_le_strade(acceso, prova)
    finestre.NOME = pagine.NOME = avvio.NOME = NOME_PROVA
    os.environ["OFFICINA_NEL_PROGRAMMA"] = "1"
    if not scelte.nel_browser:
        avvio._senza_terminale()
    registro.imposta(registro.Registro(prova / "registro"))
    programma = ProgrammaDiProva(prova, vere, acceso, porta=scelte.porta)
    codice = programma.nel_browser() if scelte.nel_browser else programma.avvia()
    if (prova / recinto.DA_BUTTARE).exists():
        detto = _butta(prova, vere)
        if detto:
            _di(detto, parla)
            return 1
    return codice


if __name__ == "__main__":
    uscita = 1
    try:
        uscita = principale()
    finally:
        guasto = sys.exception()
        if guasto is not None and sys.stderr and not isinstance(guasto, SystemExit):
            traceback.print_exception(guasto)
        if isinstance(guasto, SystemExit):
            uscita = guasto.code if isinstance(guasto.code, int) else 0
        sys.stdout and sys.stdout.flush()
        sys.stderr and sys.stderr.flush()
        os._exit(uscita)
