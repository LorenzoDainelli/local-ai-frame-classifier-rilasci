from __future__ import annotations

import functools
import http.client
import json
import re
import secrets
import socket
import ssl
import threading
import time
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from officina import registro
from officina.errori import ErroreOfficina
from officina.programma import NOME, carta, segreti
from officina.schermo import (AGGIORNA, CAVO, CHIUSO, DOMANDA, INTESTAZIONE, PORTA_TCP,
                              PORTA_UDP, STRADA, certificato, patto)
from officina.schermo import rete as rete_di_casa

GETTONE = f"{NOME}/portatile"
ATTESA_RETE = 8.0
ATTESA_BUSSATA = 0.6
ATTESA_RICHIESTE = 120.0
PEZZO = 256 * 1024
AVVISO_DOPO = 120.0
SCELTA_DOPO = 210.0
ATTESA_TRA_I_TENTATIVI = 2.0
BUSSATE_PRIMA = 8.0
BUSSATE_AL_MASSIMO = 60.0
OGNI_QUANTO_GUARDO = 1.0
RIPOSO_MASSIMO = 90.0
TENUTE_AL_MASSIMO = 8
APRIRE_UNA_LINEA = "aprire una linea nuova verso il fisso"
GUARDO_AL_MASSIMO = 3600.0
MINIATURA = re.compile(r"/miniatura/\d+|/(?:volto|corpo)/\d+(?:\?lato=\d+)?"
                       r"|/immagine/\d+(?:\?lato=\d+(?:&luce=1)?)?", re.ASCII)
NON_CAMBIANO_NIENTE = frozenset({"/api/sei-qui"})
MINIATURE_AL_MASSIMO = 64 * 1024 * 1024
MINIATURE_AL_MASSIMO_GRANDE = 2 * 1024 * 1024 * 1024
PARTE_DELLA_RAM = 16
MINIATURA_AL_MASSIMO = 16 * 1024 * 1024
MINIATURA_DURA = 600.0
FISSO_SENTITO_DA = 30.0
SI_POSSONO_RIMANDARE = ("GET", "HEAD", "OPTIONS")
BLOCCO = "/blocco"

NON_RAGGIUNGO = ("Non riesco a raggiungere il fisso. Controlla che sia acceso, "
                 "che il programma sia aperto con la porta aperta, e che i due "
                 "computer siano nella stessa rete di casa.")
NON_E_LUI = ("Il fisso che risponde non è quello abbinato: per sicurezza non mi "
             "collego. Se hai reinstallato il programma sul fisso, abbinalo di nuovo.")
SPIATO = ("Il codice non torna, oppure qualcuno nella rete si è messo in mezzo. "
          "Controlla le sei cifre sul fisso e riprova.")

FISSO_ZITTO = ("Il fisso non ha risposto in tempo: il lavoro sul fisso va avanti, "
               "riprovo da solo fra poco.")
FISSO_CHIUSO = "Il collegamento con il fisso è chiuso. Ricollegati dalla finestra."

BISCOTTO = "officina_ponte"
INGRESSO = "/__schermo/chiave/"
NON_DALLA_FINESTRA = ("Questa pagina si apre solo dalla finestra del programma "
                      "su questo portatile.")

INTESTAZIONI_DI_PASSAGGIO = {"connection", "keep-alive", "proxy-authenticate",
                             "proxy-authorization", "te", "trailers",
                             "transfer-encoding", "upgrade", "host",
                             "content-length"}


def tetto_della_memoria() -> int:
    from officina.miglioria import ram

    libera = ram.libera()
    if not libera:
        return MINIATURE_AL_MASSIMO
    return min(max(libera // PARTE_DELLA_RAM, MINIATURE_AL_MASSIMO), MINIATURE_AL_MASSIMO_GRANDE)


def misura_del_consumo() -> tuple[float, float, int, int, int] | None:
    try:
        import psutil
    except ImportError:
        return None
    try:
        processo = psutil.Process()
        tutti = [processo, *processo.children(recursive=True)]
    except (psutil.Error, OSError):
        return None
    processore = 0.0
    letti = scritti = 0
    for uno in tutti:
        try:
            tempi = uno.cpu_times()
            processore += tempi.user + tempi.system
        except (psutil.Error, OSError):
            continue
        try:
            conti = uno.io_counters()
            letti += int(conti.read_bytes)
            scritti += int(conti.write_bytes)
        except (psutil.Error, OSError, AttributeError):
            pass
    return time.monotonic(), processore, letti, scritti, len(tutti)


def consumo_a_parole(prima: tuple | None, dopo: tuple | None, nuclei: int) -> str | None:
    if prima is None or dopo is None or dopo[0] - prima[0] < 1.0:
        return None
    secondi = dopo[0] - prima[0]
    di_un_nucleo = 100 * max(0.0, dopo[1] - prima[1]) / secondi
    al_minuto = 60 / secondi / 2 ** 20
    letti = max(0, dopo[2] - prima[2]) * al_minuto
    scritti = max(0, dopo[3] - prima[3]) * al_minuto
    return (f"processore {di_un_nucleo / max(1, nuclei):.1f}% di tutto "
            f"({di_un_nucleo:.1f}% di un nucleo) · letti {letti:.1f} MB al minuto · "
            f"scritti {scritti:.1f} MB al minuto")


def _segno_di(tenuta: tuple) -> str | None:
    return next((valore for chiave, valore in tenuta[3] if chiave.lower() == "etag"), None)


class NoDalFisso(ErroreOfficina):
    codice = "fisso_rifiuta"


@dataclass
class Fisso:
    nome: str
    indirizzo: str
    porta: int
    impronta: str
    pem: str


def _chiedi_in_giro(secondi: float) -> dict[str, dict]:
    trovati: dict[str, dict] = {}
    destinazioni = ["255.255.255.255", "127.0.0.1"]
    destinazioni += [str(rete.broadcast_address) for rete in rete_di_casa.reti_di_casa()]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as bocca:
        bocca.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        bocca.settimeout(0.3)
        for indirizzo in destinazioni:
            try:
                bocca.sendto(DOMANDA, (indirizzo, PORTA_UDP))
            except OSError:
                continue
        scade = time.monotonic() + secondi
        while time.monotonic() < scade:
            try:
                arrivato, (da_chi, _) = bocca.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                dati = json.loads(arrivato)
                voce = {"nome": str(dati["nome"])[:80], "indirizzo": da_chi,
                        "porta": int(dati["porta"]), "impronta": str(dati["impronta"])}
            except (ValueError, KeyError, TypeError):
                continue
            if da_chi == "127.0.0.1" and voce["impronta"] in trovati:
                continue
            trovati[voce["impronta"]] = voce
    return trovati


def _bussa(indirizzo: str, porta: int) -> dict | None:
    try:
        with socket.create_connection((indirizzo, porta), timeout=ATTESA_BUSSATA):
            pass
    except OSError:
        return None
    try:
        connessione = _connessione(indirizzo, porta, None, None, attesa=3.0)
    except NoDalFisso:
        return None
    try:
        impronta = certificato.impronta_di(connessione.sock.getpeercert(binary_form=True))
        chi = _chiedi(connessione, "GET", "/schermo/chi-sei")
    except NoDalFisso:
        return None
    finally:
        connessione.close()
    return {"nome": str(chi.get("nome") or "Il fisso")[:80], "indirizzo": indirizzo,
            "porta": porta, "impronta": impronta}


def _bussa_a_tutti(mio: set[str]) -> dict[str, dict]:
    candidati = [str(ip) for rete in rete_di_casa.reti_di_casa() for ip in rete.hosts()
                 if str(ip) not in mio]
    trovati: dict[str, dict] = {}
    if not candidati:
        return trovati
    with ThreadPoolExecutor(max_workers=64) as squadra:
        for voce in squadra.map(lambda ip: _bussa(ip, PORTA_TCP), candidati):
            if voce is not None:
                trovati[voce["impronta"]] = voce
    return trovati


def cerca(secondi: float = 1.5, bussa=True) -> list[dict]:
    trovati = _chiedi_in_giro(secondi)
    if (not any(voce["indirizzo"] != "127.0.0.1" for voce in trovati.values())
            and (bussa() if callable(bussa) else bussa)):
        for impronta, voce in _bussa_a_tutti(set(rete_di_casa.indirizzi_di_casa())).items():
            trovati.setdefault(impronta, voce)
    return list(trovati.values())


def leggi_l_indirizzo(scritto: str) -> tuple[str, int]:
    scritto = str(scritto or "").strip()
    for togli in ("https://", "http://"):
        if scritto.lower().startswith(togli):
            scritto = scritto[len(togli):]
    scritto = scritto.strip("/ ")
    porta = PORTA_TCP
    if scritto.count(":") == 1:
        scritto, numero = scritto.split(":")
        try:
            porta = int(numero)
        except ValueError:
            raise NoDalFisso("Dopo i due punti ci va il numero della porta, "
                             "come lo vedi sul fisso.") from None
    if not scritto:
        raise NoDalFisso("Scrivi l'indirizzo che vedi sul fisso.")
    return scritto, porta


@functools.lru_cache(maxsize=4)
def _contesto(pem: str | None) -> ssl.SSLContext:
    contesto = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    contesto.minimum_version = ssl.TLSVersion.TLSv1_2
    contesto.check_hostname = False
    if pem:
        contesto.load_verify_locations(cadata=pem)
        contesto.verify_mode = ssl.CERT_REQUIRED
    else:
        contesto.verify_mode = ssl.CERT_NONE
    return contesto


def _connessione(indirizzo: str, porta: int, pem: str | None, impronta: str | None,
                 attesa: float = ATTESA_RETE) -> http.client.HTTPSConnection:
    connessione = http.client.HTTPSConnection(indirizzo, porta, timeout=attesa,
                                              context=_contesto(pem))
    try:
        connessione.connect()
    except (OSError, ssl.SSLError) as guasto:
        raise NoDalFisso(NON_RAGGIUNGO) from guasto
    visto = certificato.impronta_di(connessione.sock.getpeercert(binary_form=True))
    if impronta is not None and visto != impronta:
        connessione.close()
        raise NoDalFisso(NON_E_LUI)
    return connessione


def _chiedi(connessione: http.client.HTTPSConnection, metodo: str, percorso: str,
            dati: dict | None = None) -> dict:
    corpo = json.dumps(dati).encode() if dati is not None else None
    try:
        connessione.request(metodo, percorso, body=corpo,
                            headers={"content-type": "application/json"})
        risposta = connessione.getresponse()
        letto = json.loads(risposta.read() or b"{}")
    except (OSError, ValueError, http.client.HTTPException) as guasto:
        raise NoDalFisso(NON_RAGGIUNGO) from guasto
    if risposta.status != 200:
        raise NoDalFisso(letto.get("messaggio") or NON_RAGGIUNGO)
    return letto


def com_e(indirizzo: str, porta: int, impronta: str | None = None) -> dict:
    connessione = _connessione(indirizzo, porta, None, impronta)
    try:
        return _chiedi(connessione, "GET", "/schermo/chi-sei")
    finally:
        connessione.close()


def id_di_questo_portatile() -> str:
    scritto = carta.leggi().get("id_portatile")
    if isinstance(scritto, str) and scritto:
        return scritto
    nuovo = secrets.token_hex(12)
    carta.aggiorna(id_portatile=nuovo)
    return nuovo


def abbina(indirizzo: str, porta: int, codice: str) -> Fisso:
    from spake2 import SPAKE2_A

    codice = "".join(cifra for cifra in str(codice) if cifra.isdecimal())
    if len(codice) != 6:
        raise NoDalFisso("Il codice è fatto di sei cifre.")
    connessione = _connessione(indirizzo, porta, None, None)
    try:
        der = connessione.sock.getpeercert(binary_form=True)
        impronta = certificato.impronta_di(der)
        pem = ssl.DER_cert_to_PEM_cert(der)
        chi = _chiedi(connessione, "GET", "/schermo/chi-sei")
        mio = id_di_questo_portatile()
        spake = SPAKE2_A(codice.encode(), idA=b"portatile", idB=b"fisso")
        mio_messaggio = spake.start()
        primo = _chiedi(connessione, "POST", "/schermo/abbina/uno",
                        {"id": mio, "nome": socket.gethostname()})
        try:
            chiave = spake.finish(patto.da_base64(primo["messaggio"]))
        except Exception as guasto:
            raise NoDalFisso(SPIATO) from guasto
        secondo = _chiedi(connessione, "POST", "/schermo/abbina/due", {
            "abbinamento": primo["abbinamento"],
            "messaggio": patto.in_base64(mio_messaggio),
            "prova": patto.prova(chiave, patto.CHI_PORTATILE, impronta)})
        if not patto.uguali(secondo.get("prova") or "",
                            patto.prova(chiave, patto.CHI_FISSO, impronta)):
            raise NoDalFisso(SPIATO)
        gettone = patto.apri_il_gettone(chiave, secondo["gettone"])
    finally:
        connessione.close()
    fisso = Fisso(nome=str(chi.get("nome") or "Il fisso")[:80], indirizzo=indirizzo,
                  porta=int(porta), impronta=impronta, pem=pem)
    segreti.custodisci(GETTONE, gettone)
    carta.aggiorna(fisso=asdict(fisso))
    registro.evento("schermo.abbinato_al_fisso")
    return fisso


def fisso_abbinato() -> Fisso | None:
    scritto = carta.leggi().get("fisso")
    if not isinstance(scritto, dict) or not segreti.leggi(GETTONE):
        return None
    try:
        return Fisso(**{chiave: scritto[chiave] for chiave in
                        ("nome", "indirizzo", "porta", "impronta", "pem")})
    except (KeyError, TypeError):
        return None


def dimentica_il_fisso() -> None:
    segreti.togli(GETTONE)
    carta.aggiorna(fisso=None)


class Diradatore:

    def __init__(self, prima: float = BUSSATE_PRIMA, al_massimo: float = BUSSATE_AL_MASSIMO,
                 orologio=time.monotonic):
        self.prima, self.al_massimo, self._orologio = prima, al_massimo, orologio
        self._pausa = 0.0
        self._dal = 0.0
        self.fatte = 0
        self._lucchetto = threading.Lock()

    def si_puo(self) -> bool:
        adesso = self._orologio()
        with self._lucchetto:
            if adesso < self._dal:
                return False
            self._pausa = min(self.al_massimo, max(self.prima, self._pausa * 2))
            self._dal = adesso + self._pausa
            self.fatte += 1
            return True

    def ritrovato(self) -> None:
        with self._lucchetto:
            self._pausa = 0.0
            self._dal = 0.0


bussate = Diradatore()


def ritrova(fisso: Fisso) -> Fisso:
    try:
        com_e(fisso.indirizzo, fisso.porta, fisso.impronta)
        bussate.ritrovato()
        return fisso
    except NoDalFisso:
        pass
    for voce in cerca(bussa=bussate.si_puo):
        if voce["impronta"] == fisso.impronta:
            spostato = Fisso(fisso.nome, voce["indirizzo"], voce["porta"],
                             fisso.impronta, fisso.pem)
            carta.aggiorna(fisso=asdict(spostato))
            bussate.ritrovato()
            return spostato
    raise NoDalFisso(NON_RAGGIUNGO)


def serve_la_password(fisso: Fisso) -> bool:
    return bool(com_e(fisso.indirizzo, fisso.porta, fisso.impronta).get("password"))


def entra(fisso: Fisso, password: str) -> str:
    gettone = segreti.leggi(GETTONE)
    if not gettone:
        raise NoDalFisso("Questo portatile non è ancora abbinato al fisso.")
    connessione = _connessione(fisso.indirizzo, fisso.porta, fisso.pem, fisso.impronta)
    try:
        risposta = _chiedi(connessione, "POST", "/schermo/entra", {
            "id": id_di_questo_portatile(), "gettone": gettone, "password": password})
    finally:
        connessione.close()
    return str(risposta["sessione"])


def esci(ponte: "Ponte") -> None:
    fisso = ponte.fisso
    connessione = _connessione(fisso.indirizzo, fisso.porta, fisso.pem, fisso.impronta,
                               attesa=3.0)
    try:
        connessione.request("POST", "/schermo/esci", body=b"{}",
                            headers={"content-type": "application/json",
                                     INTESTAZIONE: ponte.sessione})
        connessione.getresponse().read()
    except (OSError, http.client.HTTPException, ssl.SSLError):
        pass
    finally:
        connessione.close()


PAGINA_CHIUSA = """<!doctype html><html lang="it"><head><meta charset="utf-8">
<title>Collegamento chiuso</title><style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#262624;
color:#F5F4EE;font:15px/1.5 system-ui,sans-serif}
@media (prefers-color-scheme: light){body{background:#FAF9F5;color:#141413}}
main{display:grid;gap:14px;justify-items:center;text-align:center;max-width:420px;padding:24px}
h1{font:400 26px/1.2 Georgia,serif;margin:0}p{margin:0;opacity:.75}
button{height:36px;padding:0 16px;border-radius:10px;border:0;background:#D97757;
color:#1F1E1D;font:inherit;cursor:pointer}</style></head><body><main>
<h1>Il collegamento con il fisso è chiuso</h1>
<p>Il fisso l'ha chiuso, oppure non risponde più. Sul portatile non è rimasto niente.</p>
<button type="button" onclick="window.pywebview && window.pywebview.api.ricollegati()">Ricollegati</button>
</main></body></html>"""


PAGINA_AGGIORNA = """<!doctype html><html lang="it"><head><meta charset="utf-8">
<title>Il fisso si aggiorna</title><style>
:root{--fondo:#262624;--testo:#F5F4EE;--tenue:rgba(245,244,238,.6);--riga:rgba(245,244,238,.14);--accento:#D97757}
@media (prefers-color-scheme: light){:root{--fondo:#FAF9F5;--testo:#141413;--tenue:rgba(20,20,19,.6);--riga:rgba(20,20,19,.12)}}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--fondo);
color:var(--testo);font:15px/1.5 system-ui,sans-serif}
main{display:grid;gap:16px;width:min(440px,calc(100% - 48px))}
h1{font:400 26px/1.2 Georgia,serif;margin:0;text-align:center}
p{margin:0;color:var(--tenue);text-align:center}
ol{list-style:none;margin:0;padding:0;display:grid;gap:10px}
li{display:flex;gap:10px;align-items:center;color:var(--tenue)}
li::before{content:"";width:14px;height:14px;border-radius:50%;border:2px solid var(--riga);flex:none;box-sizing:border-box}
li.fatto{color:var(--testo)}li.fatto::before{background:var(--accento);border-color:var(--accento)}
li.ora{color:var(--testo)}li.ora::before{border-color:var(--accento);border-top-color:transparent;animation:gira 1s linear infinite}
@keyframes gira{to{transform:rotate(360deg)}}
.barra{height:6px;border-radius:3px;background:var(--riga);overflow:hidden}
.barra i{display:block;height:100%;width:0;background:var(--accento);transition:width .4s}
#avviso{display:grid;gap:10px;justify-items:center}
button{height:36px;padding:0 16px;border-radius:10px;border:0;background:var(--accento);
color:#1F1E1D;font:inherit;cursor:pointer}</style></head><body><main>
<h1>Il fisso si sta aggiornando</h1>
<p id="detto">Resto qui: quando il fisso riparte mi ricollego da solo.</p>
<div class="barra"><i id="barra"></i></div>
<ol id="passi"></ol>
<div id="avviso" hidden><p>L'aggiornamento sta durando più del solito: con un archivio grande il fisso può metterci qualche minuto a ripartire. Continuo a provare da solo.</p>
<button type="button" id="riprova">Riprova</button></div>
</main><script>
const passi=document.getElementById("passi"),barra=document.getElementById("barra"),avviso=document.getElementById("avviso");
let finito=false;
async function guarda(subito){
if(finito)return;
try{
const r=await fetch("/__schermo/aggiorna/stato"+(subito?"?subito=1":""),{cache:"no-store"});
const d=await r.json();
passi.replaceChildren(...d.passi.map((nome,i)=>{const li=document.createElement("li");li.textContent=nome;
if(i<d.fatti)li.className="fatto";else if(i===d.fatti)li.className="ora";return li}));
barra.style.width=Math.round(100*d.fatti/Math.max(1,d.passi.length))+"%";
avviso.hidden=!d.avviso;
if(d.vai){finito=true;location.replace(d.vai);return}
if(d.scelta){finito=true;if(window.pywebview)window.pywebview.api.ricollegati();return}
}catch(e){}
setTimeout(guarda,1000)}
document.getElementById("riprova").onclick=()=>guarda(true);
guarda();
</script></body></html>"""


class Ponte:

    def __init__(self, fisso: Fisso, sessione: str, quando_chiuso=None,
                 password: str = "", quando_aggiorna=None):
        self.fisso = fisso
        self.sessione = sessione
        self.quando_chiuso = quando_chiuso or (lambda: None)
        self.password = password
        self.quando_aggiorna = quando_aggiorna or (lambda: None)
        self.aggiornamento: dict | None = None
        self.ultima_pagina = "/"
        self._lucchetto = threading.Lock()
        self._lucchetto_ritrova = threading.Lock()
        self._locale = threading.local()
        self._tenute: list[tuple[http.client.HTTPSConnection, float]] = []
        self._lucchetto_tenute = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._filo: threading.Thread | None = None
        self.chiuso = False
        self._fermo = threading.Event()
        self._guardo = False
        self._chiave = secrets.token_urlsafe(32)
        self._mani: threading.Thread | None = None
        self._miniature: OrderedDict[str, tuple[float, int, str, list, bytes]] = OrderedDict()
        self._peso_miniature = 0
        self._lucchetto_miniature = threading.Lock()
        self._sentito = 0.0
        self._ricontrolla_dal = 0.0
        self._tetto_miniature = tetto_della_memoria()
        self._nato = time.monotonic()
        self._lucchetto_conti = threading.Lock()
        self._conti: dict[str, int] = {}
        self._attese: dict[str, list] = {}
        self._fatti: deque = deque(maxlen=40)
        self._consumo_al_via = misura_del_consumo()
        self._consumo_visto = self._consumo_al_via
        self._richieste_viste = (time.monotonic(), 0)

    ricerca: tuple[int, float] | None = None

    def _conta(self, cosa: str, fatto: str | None = None) -> None:
        with self._lucchetto_conti:
            self._conti[cosa] = self._conti.get(cosa, 0) + 1
            if fatto is not None:
                self._fatti.append((time.monotonic(), fatto))

    def _segna_l_attesa(self, strada: str, secondi: float) -> None:
        with self._lucchetto_conti:
            voce = self._attese.setdefault(strada, [0, 0.0, 0.0])
            voce[0] += 1
            voce[1] += secondi
            voce[2] = max(voce[2], secondi)

    def tempi(self) -> str:
        adesso = time.monotonic()
        with self._lucchetto_conti:
            conti = dict(self._conti)
            tutte_le_attese = [(strada, list(voce)) for strada, voce in self._attese.items()]
            attese = sorted(tutte_le_attese, key=lambda v: v[1][1], reverse=True)[:30]
            fatti = list(self._fatti)
        fuori = [f"Collegamento col portatile · acceso da {(adesso - self._nato) / 60:.0f} minuti"]
        if self.ricerca is not None:
            tentativi, secondi = self.ricerca
            fuori.append(f"Ricerca del fisso all'apertura: tentativi {tentativi}, "
                         f"entrato dopo {secondi:.0f} s")
        fuori += self._consumo(adesso, tutte_le_attese)
        fuori += [f"{cosa}: {quante}" for cosa, quante in sorted(conti.items())]
        fuori.append("")
        fuori.append("Attesa del fisso vista dal portatile · volte · media ms · la più lenta ms")
        fuori += [f"{strada} · {n} · {tot / n * 1000:.0f} · {mass * 1000:.0f}"
                  for strada, (n, tot, mass) in attese]
        if fatti:
            fuori.append("")
            fuori.append("Le ultime cose successe (da quanti secondi fa):")
            fuori += [f"{adesso - quando:.0f} s fa · {fatto}" for quando, fatto in reversed(fatti)]
        from officina.programma import cronometro, finestra_ferma

        fuori += ["", cronometro.resoconto(), "", finestra_ferma.resoconto()]
        return "\n".join(fuori)

    def _consumo(self, adesso: float, attese: list) -> list[str]:
        import os

        from officina.programma import aggiornarsi

        misura = misura_del_consumo()
        nuclei = os.cpu_count() or 1
        visto, self._consumo_visto = self._consumo_visto, misura
        testa = (f"Consumo del portatile (il programma e la sua finestra, "
                 f"{misura[4] if misura else '?'} processi, {nuclei} nuclei; "
                 f"letti e scritti contano dischi e rete insieme)")
        fuori = ["", testa]
        dall_inizio = consumo_a_parole(self._consumo_al_via, misura, nuclei)
        dall_ultima = consumo_a_parole(visto, misura, nuclei)
        if dall_inizio is None and dall_ultima is None:
            fuori.append("consumo: non misurabile qui")
        if dall_inizio is not None:
            fuori.append(f"dall'inizio: {dall_inizio}")
        if dall_ultima is not None and visto is not self._consumo_al_via:
            fuori.append(f"dall'ultima copia ({misura[0] - visto[0]:.0f} s): {dall_ultima}")
        minuti = max(1 / 60, (adesso - self._nato) / 60)
        tutte = sum(n for _strada, (n, _tot, _mass) in attese)
        quando, contate = self._richieste_viste
        self._richieste_viste = (adesso, tutte)
        fuori.append(f"richieste al fisso al minuto: {tutte / minuti:.1f} dall'inizio"
                     + (f", {(tutte - contate) / ((adesso - quando) / 60):.1f} dall'ultima copia"
                        if contate and adesso - quando >= 1.0 else ""))
        fuori.append(f"controlli degli aggiornamenti al minuto: "
                     f"{60 / aggiornarsi.OGNI_QUANTO_CONTROLLO:.1f}")
        fuori.append(f"ricerche del fisso bussando a ogni computer di casa: {bussate.fatte}")
        piu_chieste = sorted(attese, key=lambda voce: voce[1][0], reverse=True)[:8]
        fuori += [f"{strada}: {n / minuti:.1f} al minuto"
                  for strada, (n, _tot, _mass) in piu_chieste]
        fuori.append("")
        return fuori

    @property
    def porta_locale(self) -> int:
        return self._server.server_address[1]

    @property
    def indirizzo(self) -> str:
        return f"http://127.0.0.1:{self.porta_locale}{INGRESSO}{self._chiave}/"

    def _biscotti(self, gestore: BaseHTTPRequestHandler) -> list[tuple[str, str]]:
        letti = []
        for riga in gestore.headers.get_all("cookie") or []:
            for pezzo in riga.split(";"):
                nome, uguale, valore = pezzo.strip().partition("=")
                if uguale and nome:
                    letti.append((nome, valore))
        return letti

    def _e_la_finestra(self, gestore: BaseHTTPRequestHandler) -> bool:
        return any(nome == BISCOTTO and patto.uguali(valore, self._chiave)
                   for nome, valore in self._biscotti(gestore))

    def _entrata(self, gestore: BaseHTTPRequestHandler) -> bool:
        if not gestore.path.startswith(INGRESSO):
            return False
        chiave, _, resto = gestore.path[len(INGRESSO):].partition("/")
        if not patto.uguali(chiave, self._chiave):
            gestore.send_error(403, NON_DALLA_FINESTRA)
            return True
        gestore.send_response(303)
        gestore.send_header("location", "/" + resto.lstrip("/\\"))
        gestore.send_header("set-cookie", f"{BISCOTTO}={self._chiave}; Path=/; HttpOnly; "
                                          "SameSite=Strict")
        gestore.send_header("cache-control", "no-store")
        gestore.send_header("content-length", "0")
        gestore.end_headers()
        return True

    def _verso_il_fisso(self) -> http.client.HTTPSConnection:
        adesso = time.monotonic()
        connessione = getattr(self._locale, "connessione", None)
        if connessione is not None and adesso - self._locale.usata > RIPOSO_MASSIMO:
            self._butta_la_connessione()
            connessione = None
        if connessione is None:
            connessione = self._una_tenuta(adesso)
        self._locale.riusata = connessione is not None
        if connessione is None:
            self._conta("linee nuove aperte verso il fisso")
            aperta = time.monotonic()
            connessione = _connessione(self.fisso.indirizzo, self.fisso.porta,
                                       self.fisso.pem, self.fisso.impronta,
                                       attesa=ATTESA_RICHIESTE)
            self._segna_l_attesa(APRIRE_UNA_LINEA, time.monotonic() - aperta)
        self._locale.connessione = connessione
        self._locale.usata = adesso
        return connessione

    def _una_tenuta(self, adesso: float) -> http.client.HTTPSConnection | None:
        vecchie = []
        trovata = None
        with self._lucchetto_tenute:
            while self._tenute:
                connessione, usata = self._tenute.pop()
                if adesso - usata <= RIPOSO_MASSIMO:
                    trovata = connessione
                    break
                vecchie.append(connessione)
        for connessione in vecchie:
            connessione.close()
        return trovata

    def _si_puo_rimandare(self, metodo: str, guasto: BaseException) -> bool:
        if metodo.upper() in SI_POSSONO_RIMANDARE:
            return True
        return (getattr(self._locale, "riusata", False)
                and not isinstance(guasto, TimeoutError))

    def _riponi_la_connessione(self) -> None:
        connessione = getattr(self._locale, "connessione", None)
        self._locale.connessione = None
        if connessione is None:
            return
        with self._lucchetto_tenute:
            if not self.chiuso and len(self._tenute) < TENUTE_AL_MASSIMO:
                self._tenute.append((connessione, self._locale.usata))
                return
        connessione.close()

    def _svuota_le_tenute(self) -> None:
        with self._lucchetto_tenute:
            tenute, self._tenute = self._tenute, []
        for connessione, _ in tenute:
            connessione.close()

    def _butta_la_connessione(self) -> None:
        connessione = getattr(self._locale, "connessione", None)
        self._locale.connessione = None
        if connessione is not None:
            connessione.close()

    def parti(self) -> None:
        ponte = self

        class Gestore(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True

            def log_message(self, *argomenti):
                return

            def _tutto(self):
                ponte.passa(self)

            def finish(self):
                try:
                    super().finish()
                finally:
                    ponte._riponi_la_connessione()

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = _tutto

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Gestore)
        self._server.daemon_threads = True
        self._filo = threading.Thread(target=self._server.serve_forever,
                                      name="schermo-ponte", daemon=True)
        self._filo.start()

    def ferma(self) -> None:
        self._fermo.set()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        self._svuota_le_tenute()
        self._dimentica_le_miniature()

    def _dimentica_le_miniature(self) -> None:
        with self._lucchetto_miniature:
            self._miniature.clear()
            self._peso_miniature = 0
            self._sentito = 0.0

    def _da_ricontrollare(self) -> None:
        with self._lucchetto_miniature:
            self._ricontrolla_dal = time.monotonic()

    def _cerca_la_tenuta(self, percorso: str) -> tuple[tuple | None, bool]:
        adesso = time.monotonic()
        with self._lucchetto_miniature:
            if self.chiuso or adesso - self._sentito > FISSO_SENTITO_DA:
                return None, False
            tenuta = self._miniature.get(percorso)
            if tenuta is None:
                return None, False
            fresca = adesso - tenuta[0] <= MINIATURA_DURA and tenuta[0] > self._ricontrolla_dal
            if not fresca and _segno_di(tenuta) is None:
                del self._miniature[percorso]
                self._peso_miniature -= len(tenuta[4])
                return None, False
            self._miniature.move_to_end(percorso)
            return tenuta, fresca

    def _miniatura_tenuta(self, percorso: str) -> tuple | None:
        tenuta, fresca = self._cerca_la_tenuta(percorso)
        return tenuta if fresca else None

    def _rinfresca(self, percorso: str, tenuta: tuple) -> tuple:
        nuova = (time.monotonic(), *tenuta[1:])
        with self._lucchetto_miniature:
            if not self.chiuso and self._miniature.get(percorso) is tenuta:
                self._miniature[percorso] = nuova
        return nuova

    def _tieni_la_miniatura(self, percorso: str, stato: int, ragione: str,
                            intestazioni: list, corpo: bytes) -> None:
        with self._lucchetto_miniature:
            if self.chiuso:
                return
            vecchia = self._miniature.pop(percorso, None)
            if vecchia is not None:
                self._peso_miniature -= len(vecchia[4])
            self._miniature[percorso] = (time.monotonic(), stato, ragione, intestazioni, corpo)
            self._peso_miniature += len(corpo)
            while self._peso_miniature > self._tetto_miniature and self._miniature:
                _, uscita = self._miniature.popitem(last=False)
                self._peso_miniature -= len(uscita[4])

    def _manda_la_miniatura(self, gestore: BaseHTTPRequestHandler, tenuta: tuple) -> None:
        _, stato, ragione, intestazioni, corpo = tenuta
        gestore.send_response_only(stato, ragione)
        for chiave, valore in intestazioni:
            gestore.send_header(chiave, valore)
        gestore.send_header("content-length", str(len(corpo)))
        gestore.end_headers()
        if gestore.command != "HEAD":
            gestore.wfile.write(corpo)

    def _chiuso(self, gestore: BaseHTTPRequestHandler) -> None:
        self._segna_chiuso()
        corpo = PAGINA_CHIUSA.encode()
        gestore.send_response(200)
        gestore.send_header("content-type", "text/html; charset=utf-8")
        gestore.send_header("cache-control", "no-store")
        gestore.send_header("content-length", str(len(corpo)))
        gestore.end_headers()
        if gestore.command != "HEAD":
            gestore.wfile.write(corpo)

    def _segna_chiuso(self) -> None:
        self._dimentica_le_miniature()
        if not self.chiuso:
            self._conta("collegamenti chiusi", "collegamento chiuso")
            self.chiuso = True
            self.quando_chiuso()

    def _in_json(self, gestore: BaseHTTPRequestHandler, stato: int, messaggio: str) -> None:
        corpo = json.dumps({"messaggio": messaggio, "codice": "fisso_lontano"}).encode()
        gestore.send_response(stato)
        gestore.send_header("content-type", "application/json")
        gestore.send_header("cache-control", "no-store")
        gestore.send_header("content-length", str(len(corpo)))
        gestore.end_headers()
        if gestore.command != "HEAD":
            gestore.wfile.write(corpo)

    def _manda(self, gestore: BaseHTTPRequestHandler, corpo: bytes, tipo: str) -> None:
        gestore.send_response(200)
        gestore.send_header("content-type", tipo)
        gestore.send_header("cache-control", "no-store")
        gestore.send_header("content-length", str(len(corpo)))
        gestore.end_headers()
        if gestore.command != "HEAD":
            gestore.wfile.write(corpo)

    def _comincia_l_aggiornamento(self) -> bool:
        with self._lucchetto:
            if self.aggiornamento is not None:
                return False
            self.aggiornamento = {"passi": ["Il fisso si prepara", "Installo l'aggiornamento",
                                            "Riparto"],
                                  "fatti": 0, "partito": time.monotonic(), "provato": 0.0,
                                  "spento": False}
        return True

    def _chiedi_la_chiusura(self) -> dict | None:
        connessione = _connessione(self.fisso.indirizzo, self.fisso.porta, self.fisso.pem,
                                   self.fisso.impronta, attesa=3.0)
        try:
            connessione.request("GET", "/schermo/chiusura",
                                headers={INTESTAZIONE: self.sessione})
            risposta = connessione.getresponse()
            dati = json.loads(risposta.read() or b"{}")
            return dati.get("chiusura") if risposta.status == 200 else None
        finally:
            connessione.close()

    def _parte_l_aggiornamento(self) -> None:
        if self._comincia_l_aggiornamento():
            self.quando_aggiorna()

    def guarda_l_aggiornamento(self) -> None:
        with self._lucchetto:
            if self._guardo:
                return
            self._guardo = True
        threading.Thread(target=self._guarda, name="schermo-aggiornamento", daemon=True).start()

    def _guarda(self) -> None:
        fine = time.monotonic() + GUARDO_AL_MASSIMO
        try:
            while self.aggiornamento is None and time.monotonic() < fine:
                if self._fermo.wait(OGNI_QUANTO_GUARDO):
                    return
                try:
                    chiusura = self._chiedi_la_chiusura()
                except (ErroreOfficina, OSError, http.client.HTTPException, ssl.SSLError):
                    chiusura = {}
                if chiusura is not None:
                    self._parte_l_aggiornamento()
                    return
        finally:
            with self._lucchetto:
                self._guardo = False

    def accendi_le_mani(self) -> None:
        with self._lucchetto:
            if self._mani is not None and self._mani.is_alive():
                return
            self._mani = threading.Thread(target=self._col_cavo, name="schermo-cavo",
                                          daemon=True)
            self._mani.start()

    def _col_cavo(self) -> None:
        from officina.telefono import cavo_lontano

        try:
            cavo_lontano.Mani(self.al_fisso).lavora(self._fermo)
        except Exception as guasto:
            registro.errore("schermo.cavo_rotto", **registro.dove_si_e_rotto(guasto))

    def al_fisso(self, metodo: str, percorso: str, corpo: bytes | None = None,
                 tipo: str | None = None, in_file=None) -> tuple[int, bytes]:
        intestazioni = {"host": "127.0.0.1", INTESTAZIONE: self.sessione}
        if tipo:
            intestazioni["content-type"] = tipo
        for prova in range(2):
            try:
                connessione = self._verso_il_fisso()
                connessione.request(metodo, percorso, body=corpo, headers=intestazioni)
                risposta = connessione.getresponse()
                if in_file is None or risposta.status != 200:
                    return risposta.status, risposta.read()
                with open(in_file, "wb") as uscita:
                    while pezzo := risposta.read(PEZZO):
                        uscita.write(pezzo)
                return risposta.status, b""
            except NoDalFisso:
                raise
            except (OSError, http.client.HTTPException, ssl.SSLError):
                self._butta_la_connessione()
                if prova:
                    raise
        return 0, b""

    def _rientra(self) -> bool:
        try:
            fisso = ritrova(self.fisso)
            sessione = entra(fisso, self.password)
        except (ErroreOfficina, OSError, http.client.HTTPException, ssl.SSLError):
            return False
        self.fisso, self.sessione = fisso, sessione
        self._butta_la_connessione()
        self._svuota_le_tenute()
        return True

    def stato_dell_aggiornamento(self, subito: bool = False) -> dict:
        stato = self.aggiornamento
        if stato is None:
            return {"passi": [], "fatti": 0, "vai": self.ultima_pagina}
        adesso = time.monotonic()
        passati = adesso - stato["partito"]
        if not stato["spento"]:
            try:
                chiusura = self._chiedi_la_chiusura()
            except (ErroreOfficina, OSError, http.client.HTTPException, ssl.SSLError):
                chiusura = None
            if chiusura:
                stato["passi"] = list(chiusura.get("passi") or stato["passi"])
                stato["fatti"] = int(chiusura.get("fatti") or 0)
            else:
                stato["spento"] = True
                stato["fatti"] = max(len(stato["passi"]) - 2, stato["fatti"])
        if stato["spento"] and (subito or adesso - stato["provato"] >= ATTESA_TRA_I_TENTATIVI):
            stato["provato"] = adesso
            if self._rientra():
                self.aggiornamento = None
                return {"passi": stato["passi"], "fatti": len(stato["passi"]),
                        "vai": self.ultima_pagina}
        return {"passi": stato["passi"], "fatti": stato["fatti"],
                "avviso": passati >= AVVISO_DOPO, "scelta": passati >= SCELTA_DOPO}

    def _del_ponte(self, gestore: BaseHTTPRequestHandler) -> bool:
        percorso, _, domanda = gestore.path.partition("?")
        if percorso == "/__schermo/aggiorna":
            self._manda(gestore, PAGINA_AGGIORNA.encode(), "text/html; charset=utf-8")
            return True
        if percorso == "/__schermo/tempi":
            self._manda(gestore, json.dumps({"testo": self.tempi()}).encode(), "application/json")
            return True
        if percorso == "/__schermo/aggiorna/stato":
            dati = self.stato_dell_aggiornamento(subito="subito=1" in domanda)
            self._manda(gestore, json.dumps(dati).encode(), "application/json")
            return True
        return False

    def passa(self, gestore: BaseHTTPRequestHandler) -> None:
        from officina.web import origine

        no = origine.perche_no(gestore.command, gestore.headers)
        if no is not None:
            gestore.send_error(403, no)
            return
        if self._entrata(gestore):
            return
        if not self._e_la_finestra(gestore):
            gestore.send_error(403, NON_DALLA_FINESTRA)
            return
        if self._del_ponte(gestore):
            return
        pagina = gestore.command == "GET" and "text/html" in (gestore.headers.get("accept") or "")
        if self.aggiornamento is not None:
            if pagina:
                self.ultima_pagina = gestore.path
                self._manda(gestore, PAGINA_AGGIORNA.encode(), "text/html; charset=utf-8")
            else:
                gestore.send_error(503, "Il fisso si sta aggiornando.")
            return
        if (gestore.command not in ("GET", "HEAD")
                and gestore.path not in NON_CAMBIANO_NIENTE):
            self._da_ricontrollare()
        miniatura = gestore.command == "GET" and MINIATURA.fullmatch(gestore.path) is not None
        tenuta, segno_tenuto = None, None
        if miniatura:
            tenuta, fresca = self._cerca_la_tenuta(gestore.path)
            if tenuta is not None and fresca:
                self._conta("miniature date dalla memoria del portatile")
                self._manda_la_miniatura(gestore, tenuta)
                return
            segno_tenuto = _segno_di(tenuta) if tenuta is not None else None
        lunghezza = int(gestore.headers.get("content-length") or 0)
        corpo = gestore.rfile.read(lunghezza) if lunghezza else None
        intestazioni = {chiave: valore for chiave, valore in gestore.headers.items()
                        if chiave.lower() not in INTESTAZIONI_DI_PASSAGGIO
                        and chiave.lower() != "cookie"}
        altri = "; ".join(f"{nome}={valore}" for nome, valore in self._biscotti(gestore)
                          if nome != BISCOTTO)
        if altri:
            intestazioni["cookie"] = altri
        intestazioni["host"] = gestore.headers.get("host") or "127.0.0.1"
        intestazioni[INTESTAZIONE] = self.sessione
        if corpo is not None:
            intestazioni["content-length"] = str(len(corpo))
        if segno_tenuto is not None:
            intestazioni["if-none-match"] = segno_tenuto
        partita = time.monotonic()
        risposta, raggiunto = self._al_fisso_per(gestore, corpo, intestazioni)
        if risposta is not None:
            self._conta("richieste arrivate al fisso")
            self._segna_l_attesa(f"{gestore.command} {risposta.getheader(STRADA) or 'altro'}",
                                 time.monotonic() - partita)
        if risposta is None and pagina and not raggiunto and self._ritrova_il_fisso():
            risposta, _ = self._al_fisso_per(gestore, corpo, intestazioni)
        if risposta is not None and risposta.getheader(CAVO):
            self.accendi_le_mani()
        if risposta is not None and risposta.status == 503 and risposta.getheader(AGGIORNA):
            risposta.read()
            self._parte_l_aggiornamento()
            if pagina:
                self._manda(gestore, PAGINA_AGGIORNA.encode(), "text/html; charset=utf-8")
            else:
                gestore.send_error(503, "Il fisso si sta aggiornando.")
            return
        if (gestore.path == "/api/programma/aggiorna_adesso" and risposta is not None
                and risposta.status == 200):
            self.guarda_l_aggiornamento()
        if pagina and risposta is not None and risposta.status < 400:
            self.ultima_pagina = gestore.path
        if risposta is None and not pagina:
            registro.avviso("schermo.fisso_non_risponde")
            self._conta("richieste senza risposta dal fisso", "il fisso non ha risposto")
            self._in_json(gestore, 504, FISSO_ZITTO)
            return
        if risposta is None or (risposta.status == 401 and risposta.getheader(CHIUSO)):
            if risposta is not None:
                risposta.read()
            if pagina:
                self._chiuso(gestore)
            else:
                self._segna_chiuso()
                self._in_json(gestore, 503, FISSO_CHIUSO)
            return
        if risposta.status in (401, 403) or self._verso_il_blocco(risposta):
            self._dimentica_le_miniature()
        elif risposta.status < 400:
            with self._lucchetto_miniature:
                self._sentito = time.monotonic()
        try:
            if tenuta is not None and segno_tenuto is not None and risposta.status == 304:
                risposta.read()
                tenuta = self._rinfresca(gestore.path, tenuta)
                self._conta("miniature ricontrollate col fisso, non cambiate")
                self._manda_la_miniatura(gestore, tenuta)
                return
            if miniatura and risposta.status == 200 and self._da_tenere(risposta):
                corpo_letto = risposta.read()
                intestazioni_tenute = [(chiave, valore) for chiave, valore in risposta.getheaders()
                                       if chiave.lower() not in INTESTAZIONI_DI_PASSAGGIO
                                       and chiave.lower() not in ("content-length", "set-cookie")]
                tenuta = (time.monotonic(), risposta.status, risposta.reason,
                          intestazioni_tenute, corpo_letto)
                self._tieni_la_miniatura(gestore.path, *tenuta[1:])
                self._manda_la_miniatura(gestore, tenuta)
                return
            self._rimanda(gestore, risposta)
        except (OSError, http.client.HTTPException, ssl.SSLError):
            self._butta_la_connessione()

    def _al_fisso_per(self, gestore: BaseHTTPRequestHandler, corpo: bytes | None,
                      intestazioni: dict) -> tuple:
        for _prova in range(2):
            raggiunto = False
            try:
                connessione = self._verso_il_fisso()
                raggiunto = True
                connessione.request(gestore.command, gestore.path, body=corpo,
                                    headers=intestazioni)
                return connessione.getresponse(), True
            except NoDalFisso:
                break
            except (OSError, http.client.HTTPException, ssl.SSLError) as guasto:
                nome = type(guasto).__name__
                self._conta(f"cadute della linea ({nome})",
                            f"linea caduta: {nome}, {'riusata' if getattr(self._locale, 'riusata', False) else 'nuova'}")
                rimando = self._si_puo_rimandare(gestore.command, guasto)
                self._butta_la_connessione()
                if not rimando:
                    break
        return None, raggiunto

    def _ritrova_il_fisso(self) -> bool:
        if not self._lucchetto_ritrova.acquire(blocking=False):
            return False
        try:
            if self.chiuso or self._fermo.is_set():
                return False
            try:
                fisso = ritrova(self.fisso)
            except (ErroreOfficina, OSError, http.client.HTTPException, ssl.SSLError):
                return False
            stesso = ((fisso.indirizzo, fisso.porta, fisso.impronta)
                      == (self.fisso.indirizzo, self.fisso.porta, self.fisso.impronta))
            self.fisso = fisso
            self._butta_la_connessione()
            if not stesso:
                self._svuota_le_tenute()
            registro.evento("schermo.fisso_ritrovato")
            self._conta("volte che ha ritrovato il fisso", "fisso ritrovato")
            return True
        finally:
            self._lucchetto_ritrova.release()

    @staticmethod
    def _verso_il_blocco(risposta) -> bool:
        if not 300 <= risposta.status < 400:
            return False
        dove = (risposta.getheader("location") or "").split("?", 1)[0].split("#", 1)[0]
        return dove.rstrip("/") == BLOCCO

    @staticmethod
    def _da_tenere(risposta) -> bool:
        lunghezza = risposta.getheader("content-length")
        if lunghezza is None or not lunghezza.isdigit():
            return False
        if int(lunghezza) > MINIATURA_AL_MASSIMO:
            return False
        if risposta.getheader("content-encoding") or risposta.getheader("set-cookie"):
            return False
        return (risposta.getheader("content-type") or "").startswith("image/")

    def _rimanda(self, gestore: BaseHTTPRequestHandler, risposta) -> None:
        gestore.send_response_only(risposta.status, risposta.reason)
        lunghezza = risposta.getheader("content-length")
        for chiave, valore in risposta.getheaders():
            if chiave.lower() in INTESTAZIONI_DI_PASSAGGIO:
                continue
            gestore.send_header(chiave, valore)
        a_pezzi = lunghezza is None and gestore.command != "HEAD" and risposta.status not in (204, 304)
        if lunghezza is not None:
            gestore.send_header("content-length", lunghezza)
        elif a_pezzi:
            gestore.send_header("transfer-encoding", "chunked")
        else:
            gestore.send_header("content-length", "0")
        gestore.end_headers()
        if gestore.command == "HEAD":
            risposta.read()
            return
        while True:
            pezzo = risposta.read1(PEZZO) if hasattr(risposta, "read1") else risposta.read(PEZZO)
            if not pezzo:
                break
            if a_pezzi:
                gestore.wfile.write(f"{len(pezzo):x}\r\n".encode() + pezzo + b"\r\n")
            else:
                gestore.wfile.write(pezzo)
        if a_pezzi:
            gestore.wfile.write(b"0\r\n\r\n")
