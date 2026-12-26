from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from officina import registro
from officina.archivio.database import adesso
from officina.errori import ErroreOfficina
from officina.importazione import impronta
from officina.miglioria import (attesa, catena, centoventi, coda, da_guardare, fedelta,
                                fluido, motori, ordine, pezzi, previsione, scambio, video)
from officina.miglioria import diario
from officina.miglioria import dietro as dietro_mod
from officina.modello import file_media
from officina.sicuro import ricevuti
from officina.sicuro.dall_archivio import CHIUSO, CHIUSO_ADESSO, DIVERSA, PERSA, SI_APRE
from officina.web.lavori import Lavoro
from officina.archivio import motore

MARGINE_DI_SPAZIO = 512 * 1024 * 1024
QUANTO_PUO_CRESCERE = 12
BYTE_PER_PIXEL_DEI_PEZZI = 2
DA_RIFARE_DOPO = {CHIUSO_ADESSO, PERSA}
RAM_POCA = "ram_poca"
RAM_POCA_COL_DISCO = "ram_poca_anche_col_disco"
RAM_POCHE = {RAM_POCA, RAM_POCA_COL_DISCO}
RISPOSTE_PER_LA_RAM = ("aspetto", "disco")
OGNI_QUANTO_LA_RAM = 10.0
DA_RIPRENDERE = ({"memoria_scheda_finita", "memoria_finita", "stanza_caduta"} | DA_RIFARE_DOPO
                 | RAM_POCHE)
SCHEDA_FINITA = "memoria_scheda_finita"
DI_FILA_SENZA_MEMORIA = 3
ATTESA_DI_CHIUSURA = 60.0
SCHEDA_OCCUPATA = ("La scheda video ha finito la memoria su tre file di fila: di solito vuol dire "
                   "che la sta usando qualcos'altro, per esempio l'intelligenza artificiale. "
                   "Il miglioramento si è fermato e quei file sono tornati in coda: fallo "
                   "ripartire quando la scheda è libera.")

MESSAGGI = {
    "originale_assente": "l'originale non è più dov'era",
    "originale_cambiato": "l'originale è cambiato da quando è entrato in coda",
    "spazio": "sul disco delle foto non c'è abbastanza spazio",
    "gia_grande": "è già grande quanto la misura di arrivo o più",
    "memoria_finita": "è finita la memoria del computer",
    "memoria_scheda_finita": "è finita la memoria della scheda video",
    RAM_POCA: "per migliorare la RAM libera non basta",
    RAM_POCA_COL_DISCO: ("per migliorare la RAM libera non basta, anche tenendo una parte del "
                         "modello sul disco"),
    "motore_mancante": "il modello che serve non è ancora stato preparato",
    "spazio_modelli": ("LDF-VFI non sta nella scheda video e sul disco dei modelli non c'è "
                       "spazio per appoggiare i calcoli"),
    "stanza_caduta": "il modello si è fermato di colpo",
    "stanza_muta": "il modello non ha detto com'è andata",
    "solo_foto": "questo modello migliora solo le foto",
    "lavoro_illeggibile": "difetto del programma nel preparare il lavoro",
    "rotto": "difetto imprevisto: il dettaglio tecnico è nel registro",
    "scheda_caduta": ("la scheda video ha dato un errore e il lavoro si è fermato. "
                      "Riavvia il programma e riprova: riparte da dove era"),
    "pezzi_rotti": "un pezzo già migliorato non si legge più: si rifà da capo",
    "torch_troppo_vecchio": ("il motore delle reti neurali è troppo vecchio per aprire "
                             "i pesi in sicurezza: aggiorna i motori"),
    DIVERSA: "nell'Archivio sicuro c'è solo una versione diversa dell'originale",
    CHIUSO_ADESSO: ("l'originale è solo nell'Archivio sicuro, che è chiuso: resta in coda "
                    "finché lo apri"),
    PERSA: ("nell'Archivio sicuro l'originale è rovinato: resta in coda finché "
            "l'archivio l'ha riparato"),
}
def a_parole(codice: str | None) -> str:
    if not codice:
        return ""
    return MESSAGGI.get(codice, codice)


GIGA = 2 ** 30


def _byte(valore) -> int:
    if isinstance(valore, bool) or not isinstance(valore, (int, float)):
        return 0
    return max(int(valore), 0)


def ram_a_parole(esito: dict) -> str:
    def giga(chiave: str) -> str:
        return f"{in_giga(_byte(esito.get(chiave))):.1f}".replace(".", ",") + " GB"

    return (f"RAM al momento del controllo: {giga('ram_totale')} in tutto, "
            f"{giga('ram_in_uso')} in uso (di cui {giga('ram_della_stanza')} per "
            f"il miglioramento), {giga('libera')} libera, ne servono {giga('serve')}")


def in_giga(quanti: int) -> float:
    return round(quanti / GIGA, 1)


def giga_in_su(quanti: int) -> int:
    return -(-quanti // GIGA)


def tempo_a_parole(secondi: float) -> str:
    tondi = max(0, round(secondi))
    ore, resto = divmod(tondi, 3600)
    minuti, secondi = divmod(resto, 60)
    if ore:
        return f"{ore} h {minuti} min"
    if minuti:
        return f"{minuti} min {secondi} s"
    return f"{secondi} s"


def _giga_a_parole(giga: float) -> str:
    return f"{giga:.1f}".removesuffix(".0").replace(".", ",") + " GB"


def misura_di_seedvr2(fatto: dict) -> str:
    stanno = fatto.get("dove_stanno")
    if not isinstance(stanno, dict):
        return ""
    giga = {dove: float(stanno.get(dove) or 0) for dove in ("scheda", "ram", "disco")}
    registro.evento("miglioria.seedvr2_pesi", **giga)
    return (f" (SeedVR2: scheda {_giga_a_parole(giga['scheda'])} · RAM "
            f"{_giga_a_parole(giga['ram'])} · disco {_giga_a_parole(giga['disco'])})")


def misura_del_motore(fatto: dict) -> str:
    piu = centoventi.con_chi(fatto.get("motori"))
    return misura_dei_motori(fatto) + (f" · {piu}" if piu else "")


def misura_dei_motori(fatto: dict) -> str:
    nomi = [motore.get("nome") for motore in fatto.get("motori") or []
            if isinstance(motore, dict) and motore.get("nome") != centoventi.NOME]
    if nomi[:1] == ["seedvr2"]:
        return misura_di_seedvr2(fatto)
    return ""


def percorsi_della_stanza() -> list[str]:
    from officina.programma import librerie

    fuori = []
    for parte in librerie.PARTI:
        dove = librerie.cartella(parte)
        if dove.is_dir():
            fuori.append(str(dove))
    return fuori


def motore_delle_foto(cartella_modelli: Path) -> str:
    from officina.miglioria import kandinsky_pesi

    try:
        if kandinsky_pesi.e_in_casa(Path(cartella_modelli)):
            return motori.KANDINSKY
    except OSError:
        pass
    return motori.SEEDVR2


def quanto_puo_crescere(tetto: str | None = None) -> float:
    from officina.miglioria import misura

    return QUANTO_PUO_CRESCERE * max(1.0, misura.pixel_del_tetto(tetto) / misura.PIXEL_FHD)


def spazio_dei_pezzi(originale: Path, tetto: str | None = None) -> int:
    from officina.miglioria import misura

    try:
        piano = video.guarda(originale)
    except Exception:                                    # noqa: BLE001
        return 0
    larghezza, altezza = misura.di_arrivo(piano.larghezza, piano.altezza, pari=True,
                                          tetto=tetto)
    return larghezza * altezza * BYTE_PER_PIXEL_DEI_PEZZI * max(piano.fotogrammi, 0)


def spazio_dei_120(originale: Path, tetto: str | None, motore: str | None) -> int:
    from officina.miglioria import centoventi, misura

    if motore is None:
        return 0
    try:
        piano = video.guarda(originale)
    except Exception:                                    # noqa: BLE001
        return 0
    verso = centoventi.arrivo(piano.fps)
    if verso is None:
        return 0
    if misura.e_gia_grande(piano.larghezza, piano.altezza, tetto):
        larghezza, altezza = piano.larghezza, piano.altezza
    else:
        larghezza, altezza = misura.di_arrivo(piano.larghezza, piano.altezza, pari=True,
                                              tetto=tetto)
    serve = int(originale.stat().st_size * quanto_puo_crescere(tetto)
                * float(verso / centoventi.ritmo(piano.fps)))
    if motore == "fusione":
        dentro = max(piano.fotogrammi, 0) * centoventi.volte(piano.fps, verso)
        serve += larghezza * altezza * 3 * dentro
    return serve


def _sportello(processo: subprocess.Popen):
    from officina.archivio import accesso
    from officina.sicuro import sportello, tubo

    try:
        nome = accesso.aperto().dove.nome
    except ErroreOfficina:
        nome = None
    verso = tubo.Verso(processo.stdin, processo.kill)
    return sportello.Sportello(nome, verso, verso)


def _allo_sportello(allo_sportello, domanda) -> None:
    from officina.sicuro import tubo

    try:
        domanda = tubo.da_testo(domanda)
    except ValueError:
        return
    allo_sportello.ricevi(domanda)


def _tubo_rotto(dove: dict) -> dict:
    tipo, posto, riga = (str(dove.get(chiave, "")) for chiave in ("guasto", "dove", "riga"))
    registro.errore("sicuro.tubo_rotto", tipo=registro.Parola(tipo),
                    dove=registro.Parola(posto), riga=riga)
    return {"guasto": "rotto", "tipo": tipo, "dove": posto, "riga": riga}


def _chiudi(entrata) -> None:
    try:
        entrata.close()
    except (OSError, ValueError):
        pass


def apri_la_stanza(modulo: str) -> subprocess.Popen:
    from officina.programma import librerie, riguardo, scheda
    from officina.sicuro import figli, sportello

    comando = [librerie.python_per_i_comandi(), "-m", modulo]
    processo = subprocess.Popen(
        comando, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, cwd=str(librerie.RADICE), text=True,
        encoding="utf-8", env=figli.per_la_stanza(), creationflags=scheda.SENZA_FINESTRA | riguardo.bandiere())
    esito = riguardo.con_riguardo(processo)
    if esito and not all(esito.values()):
        registro.avviso("miglioria.stanza_senza_riguardo",
                        **{k: int(v) for k, v in esito.items()})
    lontano = sportello.qui()
    if lontano is not None:
        lontano.nato(processo.pid)
    return processo


def ascolta_la_stanza(processo: subprocess.Popen, allo_sportello,
                      al_passo: Callable[[int, int], None],
                      fine_al_fatto: bool = False, al_dentro=None) -> tuple:
    esito: dict | None = None
    rotto = None
    for riga in processo.stdout:
        try:
            messaggio = json.loads(riga)
        except ValueError:
            continue
        if not isinstance(messaggio, dict):
            continue
        if allo_sportello is not None:
            allo_sportello.controlla()
            if "archivio" in messaggio:
                _allo_sportello(allo_sportello, messaggio["archivio"])
                continue
            if isinstance(messaggio.get("tubo_rotto"), dict):
                rotto = _tubo_rotto(messaggio["tubo_rotto"])
                continue
        if isinstance(messaggio.get("tempi"), dict):
            registro.evento("miglioria.tempi", **{
                chiave: valore for chiave, valore in messaggio["tempi"].items()
                if isinstance(valore, (int, float))})
        if isinstance(messaggio.get("dentro"), dict):
            if al_dentro is not None:
                al_dentro(messaggio["dentro"])
            continue
        if "fatti" in messaggio:
            al_passo(int(messaggio["fatti"]), int(messaggio.get("totale") or 0))
        elif "fatto" in messaggio or "guasto" in messaggio:
            esito = messaggio
            if "guasto" in messaggio or fine_al_fatto:
                return esito, rotto, None
        elif messaggio.get("accesa") is True and esito is not None and "fatto" in esito:
            return esito, rotto, messaggio
    return esito, rotto, None


def codice_a_parole(codice: int | None) -> str:
    if codice is None:
        return "nessuno"
    if codice < 0 or codice >= 0x80000000:
        return f"0x{codice & 0xFFFFFFFF:08X}"
    return str(codice)


def esito_della_stanza(esito: dict | None, rotto: dict | None,
                       codice_di_uscita: int) -> dict:
    if esito is None:
        esito = ({"guasto": "stanza_muta"} if codice_di_uscita == 0 else
                 {"guasto": "stanza_caduta", "uscita": codice_a_parole(codice_di_uscita)})
    if rotto is not None and "guasto" in esito:
        esito = rotto
    return esito


def lancia_la_stanza(lavoro: dict, al_passo: Callable[[int, int], None],
                     ricorda: Callable[[subprocess.Popen], None],
                     modulo: str = "officina.miglioria.stanza", al_dentro=None) -> dict:
    processo = apri_la_stanza(modulo)
    ricorda(processo)
    esito: dict | None = None
    allo_sportello = None
    rotto = None
    try:
        processo.stdin.write(json.dumps(lavoro) + "\n")
        processo.stdin.flush()
        if lavoro.get("dall_archivio"):
            allo_sportello = _sportello(processo)
        else:
            processo.stdin.close()
        esito, rotto, _accesa = ascolta_la_stanza(processo, allo_sportello, al_passo,
                                                  fine_al_fatto=True, al_dentro=al_dentro)
    finally:
        if allo_sportello is not None:
            allo_sportello.chiudi()
        _chiudi(processo.stdin)
        codice_di_uscita = aspetta_che_si_chiuda(processo)
    return esito_della_stanza(esito, rotto, codice_di_uscita)


def aspetta_che_si_chiuda(processo: subprocess.Popen,
                          secondi: float = ATTESA_DI_CHIUSURA) -> int:
    try:
        return processo.wait(timeout=secondi)
    except subprocess.TimeoutExpired:
        registro.avviso("miglioria.stanza_non_si_chiude", secondi=int(secondi))
        processo.kill()
        return processo.wait()


def _versione_di_seedvr2() -> str:
    from officina.miglioria.rifai import versione_di_adesso

    return versione_di_adesso()


def _numero(valore):
    if isinstance(valore, bool) or not isinstance(valore, (int, float)):
        return None
    return valore


def _voce_del_diario(voce: dict, riga) -> dict:
    esito = voce.get("esito") if isinstance(voce.get("esito"), dict) else {}
    fatto = esito.get("fatto") if isinstance(esito.get("fatto"), dict) else {}
    fasi = fatto.get("fasi") if isinstance(fatto.get("fasi"), dict) else {}
    if riga is None:
        stato = "tolta"
    elif riga["stato"] == coda.IN_LAVORO:
        stato = "dietro"
    else:
        stato = riga["stato"]
    if voce.get("esito", {}) is None:
        stato = "fermata"
    nomi = [str(m.get("nome")) for m in fatto.get("motori") or [] if isinstance(m, dict)]
    dati = {
        "ora": time.strftime("%d/%m %H:%M"),
        "cosa": voce.get("genere") or "-",
        "esito": stato,
        "guasto": (riga["guasto"] if riga is not None else None) or esito.get("guasto"),
        "tipo": esito.get("tipo") or None,
        "larghezza_prima": _numero(voce.get("larghezza_prima")),
        "altezza_prima": _numero(voce.get("altezza_prima")),
        "larghezza_dopo": _numero(fatto.get("larghezza")),
        "altezza_dopo": _numero(fatto.get("altezza")),
        "motori": "+".join(nomi) or None,
        "secondi": round(time.perf_counter() - voce["partito"], 1),
        "secondi_motore": _numero(fatto.get("secondi")),
        "carica_modello": _numero(fatto.get("carica")),
        **{f"fase_{chiave}": _numero(valore) for chiave, valore in fasi.items()},
        "scheda_libera_mb": _numero(voce.get("scheda_libera_mb")),
        "scheda_totale_mb": _numero(voce.get("scheda_totale_mb")),
        "scheda_nostra_mb": _numero(voce.get("scheda_nostra_mb")),
        "ultima_fase": voce.get("ultima_fase") if isinstance(voce.get("ultima_fase"), str)
        else None,
        "secondi_in_fase": _numero(voce.get("secondi_in_fase")),
        "a_freddo": bool(voce.get("a_freddo")),
        "dall_archivio": bool(voce.get("dall_archivio")),
    }
    return {chiave: valore for chiave, valore in dati.items() if valore is not None}


class Miglioratore:

    def __init__(self, archivio, lancia: Callable[..., dict] | None = None,
                 motori_scelti: dict | None = None):
        from officina.miglioria import accesa

        self.archivio = archivio
        self._accesa = accesa.StanzaAccesa()
        self._accesa.al_dentro = self._al_dentro
        self._lancia = lancia or self._accesa.lancia
        self.fase: dict = {}
        self.fase_di_la: dict = {}
        self.motori_scelti = motori_scelti
        self.lavoro = Lavoro("miglioramento", scheda=True, avvisa=True)
        self._fermati = threading.Event()
        self._processo: subprocess.Popen | None = None
        self.adesso: dict = {}
        self._salta: set[int] = set()
        self._disco = False
        self._misura: dict | None = None
        self._scelta: str | None = None
        self._risposta = threading.Event()
        self._ordine = ordine.Ordine()
        self._dietro = dietro_mod.Dietro()
        self._volti_della_fedelta = None
        self._voce: dict = {}

    @property
    def sta_lavorando(self) -> bool:
        return self.lavoro.sta_lavorando

    def parti(self) -> bool:
        self._fermati.clear()
        return self.lavoro.parti(self._gira, nome="miglioramento")

    def ferma(self, aspetta: float = 0.0) -> None:
        self._fermati.set()
        self._risposta.set()
        processo = self._processo
        if processo is not None and processo.poll() is None:
            try:
                processo.terminate()
            except OSError:
                pass
        if aspetta:
            self.lavoro.aspetta_che_finisca(aspetta)

    def come_va(self) -> dict:
        stato = self.lavoro.come_va()
        stato["adesso"] = dict(self.adesso)
        return stato

    def _ricorda(self, processo: subprocess.Popen) -> None:
        self._processo = processo
        if self._fermati.is_set():
            try:
                processo.terminate()
            except OSError:
                pass

    def motori_in_uso(self) -> dict:
        return self._scelti()

    def _scelti(self) -> dict:
        if self.motori_scelti is not None:
            return dict(self.motori_scelti)
        return {"foto": motore_delle_foto(self.archivio.dove.modelli),
                "video": motori.SEEDVR2, "volti": None}

    def _segna_la_fase(self, nome: str, **numeri) -> None:
        self.fase = {"nome": nome, "dal": time.perf_counter(),
                     "numeri": {chiave: valore for chiave, valore in numeri.items()
                                if isinstance(valore, (int, float))
                                and not isinstance(valore, bool)}}

    def _al_dentro(self, dentro: dict) -> None:
        numeri = {chiave: valore for chiave, valore in dentro.items() if chiave != "fase"}
        self._segna_la_fase(str(dentro.get("fase") or ""), **numeri)
        if dentro.get("fase") == "motore":
            for chiave in ("scheda_libera_mb", "scheda_totale_mb", "scheda_nostra_mb"):
                valore = numeri.get(chiave)
                if isinstance(valore, int):
                    self._voce[chiave] = valore

    def come_sta(self) -> dict:
        fase = dict(self.fase)
        if fase:
            fase["secondi"] = round(time.perf_counter() - fase.pop("dal"), 1)
            return fase
        if self.lavoro.riflesso is not None:
            return dict(self.fase_di_la)
        return {}

    def _gira(self) -> None:
        self._segna_la_fase("ripara")
        riparato = scambio.ripara(self.archivio)
        self._segna_la_fase("rimetto_gli_originali")
        self._rifai_con_la_nuova()
        with self.archivio.lettura() as connessione:
            tenute = {riga["id"] for riga in coda.in_stato(connessione, coda.DA_RIVEDERE)}
        da_guardare.pulisci(self.archivio.dove, tenute)
        if riparato["riprese"]:
            self.lavoro.di(f"riprendo {riparato['riprese']} file lasciati a metà")
        fatti = 0
        senza_memoria: list[int] = []
        self._salta = set()
        self._disco = False
        try:
            self._confronti()
            while not self._fermati.is_set():
                with self.archivio.scrittura() as connessione:
                    riga = self._prossima(connessione)
                    if riga is None:
                        break
                    coda.segna(connessione, riga["id"], coda.IN_LAVORO, guasto=None)
                self._ordine.ultimo = self._modello_di(riga, self._scelti())
                self._voce = {}
                self._uno(riga)
                self._annota(riga["id"])
                fatti += 1
                senza_memoria = self._conta_la_memoria(riga["id"], senza_memoria)
        finally:
            self._segna_la_fase("spengo")
            self._accesa.spegni()
            self._spegni_i_volti_della_fedelta()
            if self._dietro.quanti:
                self.lavoro.di("finisco dietro i file già fatti sulla scheda")
            self._dietro.aspetta()
            self.adesso = {}
            self.fase = {}
            registro.evento("miglioria.giro", fatti=fatti,
                            fermato=self._fermati.is_set())

    def _confronti(self) -> None:
        from officina.miglioria import confronto_pezzi

        confronto = confronto_pezzi.ConfrontoPezzi(self.archivio)
        coppie = confronto.da_fare()
        if not coppie:
            return
        if self._scelti().get("foto") != motori.KANDINSKY:
            for uno, modo in coppie:
                confronto.guasto(uno, modo, "non_kandinsky")
            return
        with confronto.al_lavoro():
            self._i_confronti(confronto, confronto_pezzi.MODI, coppie)
        self.adesso = {}

    def _i_confronti(self, confronto, modi: dict, coppie: list) -> None:
        for posto, (uno, modo) in enumerate(coppie, start=1):
            if self._fermati.is_set():
                return
            originale = confronto.originale_per_il_lavoro(uno)
            self.adesso = {"nome": f"confronto pezzi {posto} di {len(coppie)}",
                           "fatti": 0, "totale": 0, "partito_il": time.time()}
            self.lavoro.di(f"confronto pezzi {posto} di {len(coppie)}")
            if not originale.is_file():
                confronto.guasto(uno, modo, "originale_assente")
                continue
            parziale = confronto.parziale_di(uno, modo)
            parziale.parent.mkdir(parents=True, exist_ok=True)
            lavoro = self._il_lavoro("immagine", originale, 0,
                                     {"sovrapposto": modi[modo]})
            self._segna_la_fase("confronto_pezzi")
            esito = self._una_versione(lavoro, parziale, self._al_passo)
            if esito is None:
                return
            if "guasto" in esito:
                confronto.guasto(uno, modo, esito["guasto"])
                continue
            try:
                confronto.salva(uno, modo, parziale, esito.get("fatto") or {})
            except (OSError, ValueError) as guasto:
                parziale.unlink(missing_ok=True)
                confronto.guasto(uno, modo, type(guasto).__name__)

    def _annota(self, miglioria_id: int) -> None:
        voce, self._voce = self._voce, {}
        if "partito" not in voce:
            return
        try:
            with self.archivio.lettura() as connessione:
                riga = coda.per_id(connessione, miglioria_id)
            diario.annota(self.archivio.dove.radice, _voce_del_diario(voce, riga))
        except (OSError, ValueError, TypeError, KeyError, *motore.Error,
                ErroreOfficina) as guasto:
            registro.avviso("miglioria.diario", **registro.dove_si_e_rotto(guasto))

    @staticmethod
    def _modello_di(riga, scelti: dict) -> str:
        return str(scelti.get("foto" if riga["genere_del_file"] == "immagine" else "video"))

    def _in_fila(self, connessione) -> list:
        righe = ordine.in_coda(connessione, self._salta)
        scelti = self._scelti()
        if len(righe) > 1:
            self._guarda_il_120()
        stima_di = ordine.stimatore(
            connessione, _versione_di_seedvr2(), tetto=self._tetti(),
            intensita=int(self.archivio.impostazione("intensita_scheda") or 100))

        def stima(riga):
            immagine = riga["genere_del_file"] == "immagine"
            return stima_di(riga, dall_archivio=bool(riga["nell_archivio"]),
                            fluido=None if immagine else self._fps120())

        return self._ordine.in_fila(righe, lambda riga: self._modello_di(riga, scelti),
                                    stima)

    def _prossima(self, connessione):
        fila = self._in_fila(connessione)
        return fila[0] if fila else None

    def _rifai_in_grande(self) -> None:
        from officina.miglioria import rifai

        esito = rifai.in_grande(self.archivio)
        if esito is not None and esito.rimesse:
            self.lavoro.di(f"rimetto in coda {esito.rimesse} file fatti in FHD, per "
                           "rifarli nella misura nuova")
        self._rifai_a_120()

    def _rifai_a_120(self) -> None:
        from officina.miglioria import rifai

        esito = rifai.a_centoventi(self.archivio)
        if esito is not None and esito.rimesse:
            quanti = esito.rimesse
            self.lavoro.di(f"rimetto in coda {quanti} video "
                           "sotto i 120 FPS, per rifarli a 120 FPS")

    def _rifai_con_la_nuova(self) -> None:
        from officina.miglioria import preparazione, rifai

        self._rifai_in_grande()
        if not preparazione.e_pronto(self.archivio.dove.modelli):
            return
        def al_via(quanti: int) -> None:
            self.lavoro.di(f"prima di cominciare rimetto gli originali di {quanti} file fatti "
                           "con la versione vecchia del motore, per rifarli: succede una "
                           "volta sola e non usa la scheda video")

        def al_passo(fatte: int, quante: int) -> None:
            self.lavoro.a_che_punto(fatte, quante, "pezzi")

        inizio = time.monotonic()
        esito = rifai.tutto(self.archivio, al_via=al_via, al_passo=al_passo)
        self.lavoro.senza_numeri()
        if esito.rimesse or esito.saltate:
            registro.evento("miglioria.rifacimento_finito", rimesse=esito.rimesse,
                            saltate=len(esito.saltate),
                            secondi=round(time.monotonic() - inizio, 1))
        if esito.rimesse:
            self.lavoro.di(f"rimetto in coda {esito.rimesse} file fatti con la versione "
                           "vecchia del motore, per rifarli con quella nuova")
        if esito.saltate:
            quanti = len(esito.saltate)
            self.lavoro.di(f"{quanti} file fatti con la versione vecchia restano come sono: "
                           "l'elenco è nella pagina")

    def _conta_la_memoria(self, miglioria_id: int, senza_memoria: list[int]) -> list[int]:
        with self.archivio.lettura() as connessione:
            dopo = coda.per_id(connessione, miglioria_id)
        if dopo is None:
            return senza_memoria
        if dopo["stato"] != coda.FALLITA:
            return []
        if dopo["guasto"] != SCHEDA_FINITA:
            return senza_memoria
        senza_memoria = [*senza_memoria, miglioria_id]
        if len(senza_memoria) < DI_FILA_SENZA_MEMORIA:
            return senza_memoria
        with self.archivio.scrittura() as connessione:
            for chi in senza_memoria:
                coda.segna(connessione, chi, coda.IN_CODA, guasto=None, finita_il=None)
        self.lavoro.di(f"rimessi in coda {len(senza_memoria)} file: la scheda video era piena")
        raise ErroreOfficina(SCHEDA_OCCUPATA, codice=SCHEDA_FINITA)

    def _uno(self, riga) -> None:
        with self._prestato(riga["id"]):
            self._uno_prestato(riga)

    def _prestato(self, miglioria_id: int):
        return ricevuti.presta(self.archivio, ricevuti.percorsi_della_miglioria(
            self.archivio, miglioria_id))

    def _uno_prestato(self, riga) -> None:
        miglioria_id = riga["id"]
        originale = Path(riga["percorso_originale"])
        with self.archivio.lettura() as connessione:
            file = file_media.per_id(connessione, riga["file_id"])
            dove = attesa.cartella(connessione, originale, self.archivio.dove.radice)
        partito = time.monotonic()
        self._voce = {"partito": time.perf_counter(), "a_freddo": not self._accesa.accesa}
        if file is not None:
            self._voce.update(genere=file["genere"], larghezza_prima=file["larghezza"],
                              altezza_prima=file["altezza"])
        self.adesso = {"id": miglioria_id, "nome": originale.name,
                       "fatti": 0, "totale": 0, "partito_il": time.time(),
                       "disco": self._disco}
        self.lavoro.di(f"lavoro «{originale.name}»")
        self._segna_la_fase("prendo_l_originale")

        if file is None:
            self._fallita(miglioria_id, "originale_assente")
            return
        letto, piu, codice = self._originale(riga, originale)
        if codice in DA_RIFARE_DOPO:
            self._aspetta_l_archivio(miglioria_id, originale, codice)
            return
        if codice is not None:
            self._fallita(miglioria_id, codice)
            return
        if piu is not None:
            self.adesso["dall_archivio"] = True
        self._voce["dall_archivio"] = piu is not None

        self._segna_la_fase("preparo")
        attesa.prepara(dove)
        genere = file["genere"]
        if genere == "video":
            self._guarda_il_120()
        tetto = self._tetto(genere)
        serve = int(letto.stat().st_size * quanto_puo_crescere(tetto)) + MARGINE_DI_SPAZIO
        if genere == "video":
            serve += spazio_dei_pezzi(letto, tetto)
            serve += spazio_dei_120(letto, tetto, self._fps120())
        if shutil.disk_usage(dove).free < serve:
            self._fallita(miglioria_id, "spazio")
            return

        suffisso = (originale.suffix if genere == "immagine"
                    else video.suffisso_di_arrivo(originale))
        finale = dove / attesa.nome_in_attesa(miglioria_id, originale, suffisso)
        parziale = finale.with_name(finale.name + attesa.PARZIALE)

        lavoro = self._il_lavoro(genere, originale, riga["file_id"], piu)
        al_passo = self._al_passo
        self._prevedi(partito, file, lavoro)

        self._segna_la_fase("apro_la_stanza" if not self._accesa.accesa else "mando_alla_stanza")
        esito = self._una_versione(lavoro, parziale, al_passo)
        ultima = self.come_sta()
        self._voce.update(ultima_fase=ultima.get("nome"), secondi_in_fase=ultima.get("secondi"))
        self._segna_la_fase("dopo_il_motore")
        self._voce["esito"] = esito
        if esito is None:
            self._rimetti_in_coda(miglioria_id)
            return
        if esito.get("guasto") in RAM_POCHE:
            self._ram_poca(miglioria_id, originale, esito)
            return
        if esito.get("guasto") in DA_RIFARE_DOPO:
            self._aspetta_l_archivio(miglioria_id, originale, esito["guasto"])
            return
        if "guasto" in esito:
            self._non_riuscita(miglioria_id, esito)
            return

        os.replace(parziale, finale)
        fatto = esito["fatto"]
        fedele = self._fedelta(genere, letto, finale)
        misura, self._misura = self._misura, None
        dal_disco = piu is None
        dopo = (miglioria_id, originale, genere, finale, fatto, fedele, dal_disco, misura)
        if self._va_dietro(finale):
            fine = time.monotonic()
            self.lavoro.di(f"«{originale.name}» finisce dietro, "
                           "la scheda passa al file dopo")
            self._dietro.metti(lambda: self._finisci_dietro(*dopo, fine=fine),
                               finale.stat().st_size)
            return
        self._finisci(*dopo)

    def _va_dietro(self, finale: Path) -> bool:
        from officina.miglioria import veloce

        if veloce.LAVORI_DIETRO not in self._veloce():
            return False
        try:
            byte = finale.stat().st_size
        except OSError:
            return False
        return self._dietro.ci_sta(finale.parent, byte)

    def _finisci_dietro(self, miglioria_id: int, *dopo, fine: float) -> None:
        try:
            with self._prestato(miglioria_id):
                self._finisci(miglioria_id, *dopo, fine=fine, dietro=True)
        except Exception as guasto:
            registro.errore("miglioria.dietro_rotto", **registro.dove_si_e_rotto(guasto))
            try:
                self._fallita(miglioria_id, "rotto")
            except Exception as ancora:
                registro.errore("miglioria.dietro_non_segnato",
                                **registro.dove_si_e_rotto(ancora))

    def _finisci(self, miglioria_id: int, originale: Path, genere: str, finale: Path,
                 fatto: dict, fedele: dict, dal_disco: bool, misura: dict | None,
                 fine: float | None = None, dietro: bool = False) -> None:
        if genere == "video":
            self._copie_da_guardare(miglioria_id, originale, finale, dal_disco=dal_disco,
                                    dietro=dietro)
        sua_impronta = impronta.del_file(finale)
        with self.archivio.scrittura() as connessione:
            coda.segna(connessione, miglioria_id, coda.DA_RIVEDERE,
                       in_revisione=str(finale), fedelta=json.dumps(fedele),
                       impronta_migliorata=sua_impronta,
                       larghezza_dopo=int(fatto.get("larghezza") or 0) or None,
                       altezza_dopo=int(fatto.get("altezza") or 0) or None,
                       motori=json.dumps(fatto.get("motori") or []),
                       finita_il=adesso())
            self._misurato(connessione, miglioria_id, fatto, misura, fine)
        self.lavoro.di(f"pronto da rivedere: «{originale.name}»{misura_del_motore(fatto)}")

    def _originale(self, riga, originale: Path):
        if originale.is_file():
            if impronta.del_file(originale) != riga["impronta_originale"]:
                return None, None, "originale_cambiato"
            return originale, None, None
        file_id = riga["file_id"]
        try:
            with self.archivio.lettura() as connessione:
                file = file_media.per_id(connessione, file_id)
                if file is None:
                    return None, None, "originale_assente"
                if file["impronta"] != riga["impronta_originale"]:
                    return None, None, "originale_cambiato"
                ricerca = file_media.cerca_nell_archivio(connessione, file_id)
                percorsi = [r["percorso"] for r in file_media.percorsi_di(connessione,
                                                                          file_id)]
                date = (None if ricerca.trovata is None else
                        file_media.date_nell_archivio(connessione, file_id, originale))
        except ErroreOfficina as errore:
            registro.avviso("miglioria.archivio_non_risponde",
                            motivo=registro.Parola(errore.codice))
            return None, None, CHIUSO_ADESSO
        trovata = ricerca.trovata
        if ricerca.perche in (CHIUSO, SI_APRE):
            return None, None, CHIUSO_ADESSO
        if trovata is None:
            return None, None, "originale_assente"
        if trovata.diversa or trovata.blake2b != riga["impronta_originale"]:
            return None, None, DIVERSA
        if date is None:
            return None, None, CHIUSO_ADESSO
        cercata = {"impronta": riga["impronta_originale"], "dimensione": file["dimensione"],
                   "percorsi": percorsi, "nome": originale.name}
        return trovata, {"dall_archivio": cercata, "date": date}, None

    def rispondi_per_la_ram(self, scelta: str) -> bool:
        if scelta not in RISPOSTE_PER_LA_RAM:
            return False
        self._scelta = scelta
        self._risposta.set()
        return True

    def _ram_poca(self, miglioria_id: int, originale: Path, esito: dict) -> None:
        codice = esito["guasto"]
        serve, libera = _byte(esito.get("serve")), _byte(esito.get("libera"))
        with self.archivio.scrittura() as connessione:
            coda.segna(connessione, miglioria_id, coda.IN_CODA, guasto=codice)
        registro.avviso("miglioria.ram_poca", motivo=registro.Parola(codice),
                        serve_gb=in_giga(serve), libera_gb=in_giga(libera))
        anche = codice == RAM_POCA_COL_DISCO
        self._scelta = None
        self._risposta.clear()
        self.adesso = {"id": miglioria_id, "nome": originale.name, "fatti": 0, "totale": 0,
                       "ram": {"serve": giga_in_su(serve), "libera": libera // GIGA,
                               "anche_col_disco": anche, "disco": self._disco,
                               "aspetto": False}}
        self.lavoro.di(f"«{originale.name}»: {a_parole(codice)}. Aspetto che si liberi"
                       + ("" if anche else ", o che tu scelga di usare il disco"))
        self.lavoro.di(ram_a_parole(esito))
        self._aspetta_la_ram(serve, anche)
        self.adesso = {}

    def _aspetta_la_ram(self, serve: int, anche: bool) -> None:
        from officina.miglioria import ram

        while not self._fermati.is_set():
            self._risposta.wait(OGNI_QUANTO_LA_RAM)
            self._risposta.clear()
            if self._fermati.is_set():
                return
            if self._scelta == "disco" and not anche:
                self._disco = True
                registro.evento("miglioria.ram_col_disco")
                self.lavoro.di("una parte dei pesi di SeedVR2 resta sul disco, fino alla "
                               "fine del giro")
                return
            if self._scelta == "aspetto" and not self.adesso["ram"]["aspetto"]:
                self.adesso = {**self.adesso, "ram": {**self.adesso["ram"], "aspetto": True}}
            libera = ram.libera()
            if serve and libera is not None and libera >= serve:
                self.lavoro.di("la RAM si è liberata: riprendo")
                return

    def _aspetta_l_archivio(self, miglioria_id: int, originale: Path, codice: str) -> None:
        with self.archivio.scrittura() as connessione:
            coda.segna(connessione, miglioria_id, coda.IN_CODA, guasto=codice)
        self._salta.add(miglioria_id)
        registro.avviso("miglioria.aspetta_l_archivio", motivo=registro.Parola(codice))
        self.lavoro.di(f"«{originale.name}»: {a_parole(codice)}")

    def _il_lavoro(self, genere: str, originale: Path, file_id: int,
                   piu: dict | None = None) -> dict:
        return {
            "genere": genere,
            "originale": str(originale),
            "motori": self._scelti(),
            "intensita": int(self.archivio.impostazione("intensita_scheda") or 100),
            "misura": self._tetto(genere),
            **({"fps120": self._fps120()} if genere == "video" and self._fps120() else {}),
            **({"veloce": accese} if (accese := self._veloce()) else {}),
            "percorsi": percorsi_della_stanza(),
            "opzioni": {"cartella_modelli": str(self.archivio.dove.modelli),
                        **({"disco": True} if self._disco else {})},
            **(piu or {}),
        }

    def _veloce(self) -> list[str]:
        from officina.miglioria import veloce

        return veloce.accese(self.archivio.impostazione(veloce.CHIAVE))

    def _fps120(self) -> str | None:
        return getattr(self, "_motore_120", None)

    def _guarda_il_120(self) -> None:
        from officina.miglioria import centoventi

        self._motore_120 = centoventi.motore_da_usare(self.archivio)

    def _tetto(self, genere: str | None = None) -> str:
        from officina.miglioria import misura

        return misura.dall_archivio(self.archivio, genere)

    def _tetti(self) -> dict[str, str]:
        from officina.miglioria import misura

        return {misura.IMMAGINE: self._tetto(), misura.VIDEO: self._tetto(misura.VIDEO)}

    def _prevedi(self, partito: float, file, lavoro: dict) -> None:
        dati = previsione.fattori(
            file, dall_archivio="dall_archivio" in lavoro,
            disco=bool(lavoro["opzioni"].get("disco")),
            a_freddo=not self._accesa.accesa, intensita=lavoro["intensita"],
            tetto=lavoro.get("misura"), fluido=lavoro.get("fps120"))
        versione = _versione_di_seedvr2()
        try:
            with self.archivio.lettura() as connessione:
                prevista = previsione.prevedi(connessione, versione, dati)
        except Exception as guasto:
            registro.avviso("miglioria.previsione", **registro.dove_si_e_rotto(guasto))
            prevista = None
        self._misura = {"partito": partito, "fattori": dati, "prevista": prevista,
                        "versione": versione}
        if prevista is not None:
            self.adesso["prevista"] = prevista

    def _misurato(self, connessione, miglioria_id: int, fatto: dict,
                  misura: dict | None = None, fine: float | None = None) -> None:
        if misura is None:
            misura, self._misura = self._misura, None
        if misura is None or not any(
                isinstance(motore, dict) and (
                    motore.get("nome") == centoventi.NOME
                    or (motore.get("nome") == motori.SEEDVR2
                        and motore.get("versione") == misura["versione"]))
                for motore in fatto.get("motori") or []):
            return
        secondi = (time.monotonic() if fine is None else fine) - misura["partito"]
        previsione.registra(connessione, miglioria_id, misura["versione"], secondi,
                            misura["prevista"], misura["fattori"])
        registro.evento("miglioria.secondi", secondi=round(secondi, 1),
                        prevista=round(misura["prevista"] or 0, 1))

    def _al_passo(self, fatti: int, totale: int) -> None:
        self.adesso.update(fatti=fatti, totale=totale)
        self.lavoro.a_che_punto(fatti, totale)

    def _una_versione(self, lavoro: dict, parziale: Path, al_passo) -> dict | None:
        parziale.unlink(missing_ok=True)
        try:
            esito = self._lancia(dict(lavoro, uscita=str(parziale)), al_passo,
                                 self._ricorda)
        finally:
            self._processo = None
        if self._fermati.is_set():
            parziale.unlink(missing_ok=True)
            return None
        if "guasto" in esito and esito["guasto"] not in DA_RIPRENDERE:
            pezzi.butta(pezzi.cartella(parziale))
            pezzi.butta(fluido.cartella(parziale))
        if "guasto" in esito or not parziale.is_file():
            parziale.unlink(missing_ok=True)
            return {"guasto": str(esito.get("guasto") or "stanza_muta"),
                    "dove": esito.get("dove", ""), "riga": esito.get("riga", ""),
                    "tipo": esito.get("tipo", ""),
                    "spiegazione": esito.get("spiegazione", ""),
                    **{chiave: esito[chiave] for chiave in ("serve", "libera")
                       if chiave in esito}}
        return esito

    def _fedelta(self, genere: str, originale: Path, finale: Path) -> dict:
        self.lavoro.di(f"controllo di fedeltà «{originale.name}»")
        if self._volti_della_fedelta is None:
            try:
                from officina import volti as volti_mod
                self._volti_della_fedelta = volti_mod.apri(self.archivio, solo_processore=True)
            except Exception as errore:                  # noqa: BLE001
                registro.avviso("miglioria.fedelta_senza_volti",
                                motivo=registro.tipo_di(errore))
        return fedelta.controlla(genere, originale, finale, self._volti_della_fedelta)

    def _spegni_i_volti_della_fedelta(self) -> None:
        rilevatore, self._volti_della_fedelta = self._volti_della_fedelta, None
        if rilevatore is not None:
            try:
                rilevatore.spegni()
            except Exception:                            # noqa: BLE001
                pass

    def _rimetti_in_coda(self, miglioria_id: int) -> None:
        with self.archivio.scrittura() as connessione:
            coda.segna(connessione, miglioria_id, coda.IN_CODA, guasto=None)

    def _non_riuscita(self, miglioria_id: int, esito: dict) -> None:
        codice = esito["guasto"]
        if codice != catena.GIA_GRANDE:
            registro.errore("miglioria.fallita", motivo=registro.Parola(codice),
                            tipo=registro.Parola(str(esito.get("tipo", ""))),
                            dove=registro.Parola(str(esito.get("dove", ""))),
                            riga=str(esito.get("riga", "")))
        self._fallita(miglioria_id, codice)

    def _copie_da_guardare(self, miglioria_id: int, originale: Path,
                           finale: Path, dal_disco: bool = True,
                           dietro: bool = False) -> None:
        lati = {da_guardare.DOPO: finale}
        if dal_disco:
            lati[da_guardare.PRIMA] = originale
        if not da_guardare.mancano(self.archivio.dove, miglioria_id, lati):
            return
        self.lavoro.di(f"preparo la copia da guardare di «{originale.name}»")
        try:
            da_guardare.fai(self.archivio.dove, miglioria_id, lati,
                            fermati=None if dietro else self._fermati,
                            al_passo=None if dietro else self.lavoro.a_che_punto)
        except da_guardare.Fermato:
            return
        except Exception as errore:
            registro.avviso("miglioria.copia_da_guardare",
                            **registro.dove_si_e_rotto(errore))

    def _fallita(self, miglioria_id: int, codice: str) -> None:
        with self.archivio.scrittura() as connessione:
            riga = coda.per_id(connessione, miglioria_id)
            if riga is not None and codice not in DA_RIPRENDERE:
                for dove in attesa.cantieri(connessione, Path(riga["percorso_originale"]),
                                            self.archivio.dove.radice):
                    pezzi.butta_quelli_di(dove, miglioria_id)
            coda.segna(connessione, miglioria_id, coda.FALLITA, guasto=codice,
                       finita_il=adesso())
        self.lavoro.di(f"non riuscito: {a_parole(codice)}")

