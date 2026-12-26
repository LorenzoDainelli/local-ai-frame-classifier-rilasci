from __future__ import annotations

import contextlib
import json
import os
import stat
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from officina.errori import ErroreOfficina
from officina.programma import carta

NOME_PROVA = "LocBox prova"
NOME_PROVA_DI_PRIMA = "Officina prova"
FILE_DEL_SEGNO = "archivio-di-prova.json"
DA_BUTTARE = "da-buttare"
TIPO_DEL_SEGNO = "archivio-di-prova-di-officina"
VERSIONE_DEL_SEGNO = 1

VARIABILI_DELL_UTENTE = ("OFFICINA_CASA_PROGRAMMA", "OFFICINA_ARCHIVIO")
SEGRETI_NELL_AMBIENTE = ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN", "HUGGINGFACEHUB_API_TOKEN",
                         "OFFICINA_PASSWORD")

COSE_NOSTRE = frozenset({
    FILE_DEL_SEGNO, "dati", "registro", "finestra", "scaricati", "scatti", "da-aggiungere",
    "librerie", "temporanei",
    "autori.txt", "preparazione.json", "scatti.json", "programma.json",
    "programma.copia.json", "una-sola.blocco",
    "avvio.json", "ultimo-avvio.json", "chiusura.json", "ultima-chiusura.json", "schermo",
    DA_BUTTARE, "preparazione.json.parte",
})

NON_SO_DOVE_STA_IL_VERO = (
    "Non riesco a leggere dove sta il tuo archivio vero, quindi non posso essere sicuro "
    "di starne lontano. Apri una volta il programma normale, poi riprova. Non ho toccato "
    "niente.")


class ProvaRifiutata(ErroreOfficina):
    codice = "prova_rifiutata"


class FuoriDalRecinto(PermissionError):
    pass


def casa_di_partenza(ambiente=None) -> Path:
    ambiente = os.environ if ambiente is None else ambiente
    if sys.platform == "win32":
        base = Path(ambiente.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local"))
        return base / NOME_PROVA
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
        return base / NOME_PROVA
    return Path.home() / ".local" / "share" / "locbox-prova"


def casa_di_prima(prova: Path) -> Path | None:
    nome = NOME_PROVA_DI_PRIMA if prova.name == NOME_PROVA else "officina-prova"
    vecchia = prova.with_name(nome)
    if prova.exists() or not (vecchia / FILE_DEL_SEGNO).is_file():
        return None
    return vecchia


@contextlib.contextmanager
def _senza_le_variabili():
    prima = {nome: os.environ.pop(nome, None) for nome in VARIABILI_DELL_UTENTE}
    try:
        yield
    finally:
        for nome, valore in prima.items():
            if valore is not None:
                os.environ[nome] = valore


def _case_vere() -> list[Path]:
    con_l_ambiente = carta.casa()
    with _senza_le_variabili():
        senza = list(carta.case_possibili())
    return list(dict.fromkeys([con_l_ambiente, *senza]))


def _dati_scritti(casa: Path) -> Path | None:
    foglio = casa / "programma.json"
    try:
        testo = foglio.read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, UnicodeDecodeError) as errore:
        raise ProvaRifiutata(NON_SO_DOVE_STA_IL_VERO) from errore
    try:
        dentro = json.loads(testo)
    except ValueError as errore:
        raise ProvaRifiutata(NON_SO_DOVE_STA_IL_VERO) from errore
    if not isinstance(dentro, dict):
        raise ProvaRifiutata(NON_SO_DOVE_STA_IL_VERO)
    scritta = dentro.get("cartella_dati")
    if not scritta:
        return None
    if not isinstance(scritta, str):
        raise ProvaRifiutata(NON_SO_DOVE_STA_IL_VERO)
    return Path(scritta).expanduser()


def cartelle_vere() -> tuple[Path, ...]:
    trovate: list[Path] = []
    for casa in _case_vere():
        trovate.append(casa)
        dati = _dati_scritti(casa)
        if dati is not None:
            trovate.append(dati)
    da_ambiente = os.environ.get("OFFICINA_ARCHIVIO")
    if da_ambiente:
        trovate.append(Path(da_ambiente).expanduser())
    trovate.append(carta.cartella_della_versione_1())
    return tuple(dict.fromkeys(Path(os.path.abspath(cartella)) for cartella in trovate))


def senza_prefisso(testo: str) -> str:
    dritto = testo.replace("/", "\\")
    for prefisso in ("\\\\?\\", "\\??\\", "\\\\.\\"):
        if dritto.startswith(prefisso):
            resto = dritto[len(prefisso):]
            if resto[:4].upper() == "UNC\\":
                return "\\\\" + resto[4:]
            if resto[1:2] == ":":
                return resto
    return testo


def _piatto(percorso) -> str:
    return os.path.normcase(os.path.abspath(senza_prefisso(os.fsdecode(percorso))))


def _dentro(percorso: str, cartella: str) -> bool:
    return percorso == cartella or percorso.startswith(cartella.rstrip("\\/") + os.sep)


def _segno_sul_disco(percorso: Path) -> tuple[int, int] | None:
    try:
        letto = os.stat(percorso)
    except OSError:
        return None
    return (letto.st_dev, letto.st_ino) if letto.st_ino else None


def _e_antenata(sopra: Path, sotto: Path) -> bool:
    for uno in {_piatto(sopra), _piatto(os.path.realpath(sopra))}:
        for altro in {_piatto(sotto), _piatto(os.path.realpath(sotto))}:
            if _dentro(altro, uno):
                return True
    segno = _segno_sul_disco(sopra)
    if segno is None:
        return False
    vero = Path(os.path.realpath(sotto))
    return any(_segno_sul_disco(posto) == segno
               for posto in (sotto, *sotto.parents, vero, *vero.parents))


def e_un_collegamento(percorso) -> bool:
    if os.path.islink(percorso) or os.path.isjunction(percorso):
        return True
    try:
        letto = os.lstat(percorso)
    except OSError:
        return False
    return getattr(letto, "st_reparse_tag", 0) in (
        getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1), getattr(stat, "IO_REPARSE_TAG_SYMLINK", -1))


def collegamenti_dentro(cartella: Path) -> list[Path]:
    trovati: list[Path] = []
    da_vedere = [str(cartella)]
    while da_vedere:
        with os.scandir(da_vedere.pop()) as voci:
            for voce in voci:
                if e_un_collegamento(voce.path):
                    trovati.append(Path(voce.path))
                elif voce.is_dir(follow_symlinks=False):
                    da_vedere.append(voce.path)
    return trovati


def controlla(prova: Path, vere) -> None:
    prova = Path(os.path.abspath(prova))
    if len(prova.parts) < 3 or _e_antenata(prova, Path.home()):
        raise ProvaRifiutata(
            f"«{prova}» non va bene per l'archivio di prova: serve una cartella tutta sua. "
            "Non ho toccato niente.")
    if e_un_collegamento(prova):
        raise ProvaRifiutata(
            f"«{prova}» è un collegamento a un'altra cartella: l'archivio di prova sta solo "
            "in una cartella vera e tutta sua. Non ho toccato niente.")
    for vera in vere:
        if _e_antenata(vera, prova) or _e_antenata(prova, vera):
            raise ProvaRifiutata(
                f"La cartella di prova «{prova}» e quella del tuo archivio vero «{vera}» "
                "si toccano: una è dentro l'altra, o sono la stessa. Mi fermo qui. "
                "Non ho toccato niente.")
    if not prova.exists():
        return
    if not prova.is_dir():
        raise ProvaRifiutata(f"«{prova}» non è una cartella. Non ho toccato niente.")
    collegate = collegamenti_dentro(prova)
    if collegate:
        raise ProvaRifiutata(
            f"Dentro la cartella di prova c'è un collegamento verso un altro posto: "
            f"«{collegate[0]}». Toglilo e riprova. Non ho toccato niente.")
    if any(prova.iterdir()) and leggi_il_segno(prova) is None:
        raise ProvaRifiutata(
            f"«{prova}» contiene già qualcosa e non l'ho fatta io: non la uso come archivio "
            "di prova. Non ho toccato niente.")


def leggi_il_segno(prova: Path) -> dict | None:
    foglio = Path(prova) / FILE_DEL_SEGNO
    if e_un_collegamento(foglio):
        return None
    try:
        dentro = json.loads(foglio.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (not isinstance(dentro, dict) or dentro.get("tipo") != TIPO_DEL_SEGNO
            or dentro.get("versione") != VERSIONE_DEL_SEGNO
            or not isinstance(dentro.get("dove"), str)
            or _piatto(dentro["dove"]) != _piatto(os.path.realpath(prova))):
        return None
    return dentro


def metti_il_segno(prova: Path) -> None:
    prova = Path(prova)
    prova.mkdir(parents=True, exist_ok=True)
    if leggi_il_segno(prova) is not None:
        return
    if any(prova.iterdir()):
        raise ProvaRifiutata(f"«{prova}» non è vuota: non ci metto l'archivio di prova.")
    scrivi_il_segno(prova)


def scrivi_il_segno(prova: Path) -> None:
    (prova / FILE_DEL_SEGNO).write_text(json.dumps(
        {"tipo": TIPO_DEL_SEGNO, "versione": VERSIONE_DEL_SEGNO,
         "dove": os.path.realpath(prova)}, indent=2), encoding="utf-8")


def perche_non_si_butta(prova: Path, vere) -> str:
    try:
        controlla(prova, vere)
    except ProvaRifiutata as errore:
        return errore.messaggio
    if not Path(prova).exists():
        return "L'archivio di prova non c'è: non c'è niente da buttare."
    if leggi_il_segno(prova) is None:
        return (f"In «{prova}» manca il segno che metto io nelle cartelle di prova: nel dubbio "
                "non cancello niente.")
    estranei = sorted(voce.name for voce in Path(prova).iterdir()
                      if voce.name not in COSE_NOSTRE)
    if estranei:
        return (f"In «{prova}» c'è qualcosa che non ho messo io (per esempio «{estranei[0]}»): "
                "nel dubbio non cancello niente. Spostalo da un'altra parte e riprova.")
    return ""


def _togli(voce: Path) -> None:
    if e_un_collegamento(voce):
        raise ProvaRifiutata(f"«{voce}» è un collegamento: mi fermo qui e non lo seguo.")
    if voce.is_dir():
        for dentro in list(voce.iterdir()):
            _togli(dentro)
        voce.rmdir()
        return
    try:
        voce.unlink()
    except PermissionError:
        os.chmod(voce, stat.S_IWRITE | stat.S_IREAD)
        voce.unlink()


def butta(prova: Path, vere) -> str:
    prova = Path(os.path.abspath(prova))
    perche = perche_non_si_butta(prova, vere)
    if perche:
        raise ProvaRifiutata(perche)
    rimaste = []
    for voce in sorted(prova.iterdir()):
        if voce.name == FILE_DEL_SEGNO:
            continue
        try:
            _togli(voce)
        except OSError:
            rimaste.append(voce.name)
    if rimaste:
        return ("Ho cancellato quasi tutto l'archivio di prova, ma Windows tiene ancora "
                f"occupato qualcosa («{rimaste[0]}»). Riprova fra un minuto.")
    (prova / FILE_DEL_SEGNO).unlink()
    prova.rmdir()
    return ""


def prepara_l_ambiente(prova: Path) -> None:
    for nome in SEGRETI_NELL_AMBIENTE:
        os.environ.pop(nome, None)
    os.environ["OFFICINA_CASA_PROGRAMMA"] = str(prova)
    os.environ["OFFICINA_ARCHIVIO"] = str(Path(prova) / "dati")
    passaggio = Path(prova) / "temporanei"
    passaggio.mkdir(parents=True, exist_ok=True)
    for nome in ("TMPDIR", "TEMP", "TMP"):
        os.environ[nome] = str(passaggio)
    tempfile.tempdir = str(passaggio)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"


SCRIVE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
UN_PERCORSO = frozenset({"os.listdir", "os.scandir", "os.chdir", "os.startfile",
                         "sqlite3.connect", "glob.glob", "os.walk", "os.fwalk"})
UN_PERCORSO_CHE_CAMBIA = frozenset({"os.remove", "os.rmdir", "os.mkdir", "os.truncate",
                                    "os.chmod", "os.utime", "os.setxattr", "os.removexattr",
                                    "shutil.rmtree", "os.chflags", "os.chown"})
DUE_PERCORSI = frozenset({"os.rename", "shutil.move", "shutil.copyfile", "shutil.copytree",
                          "shutil.copymode", "shutil.copystat"})
COLLEGA = frozenset({"os.link"})
MAI = frozenset({"os.symlink"})
LANCIA = frozenset({"subprocess.Popen", "os.system", "os.exec", "os.spawn", "os.posix_spawn",
                    "_winapi.CreateProcess"})
SI_LANCIANO = frozenset({"xdg-open"})
IN_CASA = frozenset({"localhost", "127.0.0.1", "::1", "", "0"})


def _dei_file_compilati(codice: Path) -> list[Path]:
    if sys.pycache_prefix:
        return [Path(sys.pycache_prefix)]
    return [codice / "officina"]


class Recinto:

    def __init__(self, prova: Path, vere, siti=(), scrivibili=()):
        self.prova = _piatto(os.path.realpath(prova))
        self.vere = tuple(dict.fromkeys(
            forma for vera in vere for forma in (_piatto(vera), _piatto(os.path.realpath(vera)))))
        codice = Path(__file__).resolve().parents[2]
        self._scrivibili = [_piatto(os.path.realpath(posto)) for posto in (
            prova, *_dei_file_compilati(codice), *scrivibili)]
        self.siti = frozenset(siti)
        self._ponti = frozenset(filter(None, (
            urlsplit(indirizzo if "//" in indirizzo else f"//{indirizzo}").hostname
            for indirizzo in urllib.request.getproxies().values())))
        self._padri: dict[str, str] = {}
        self._filo = threading.local()
        self.acceso = False

    def accendi(self) -> Recinto:
        if not self.acceso:
            self.acceso = True
            sys.addaudithook(self._ascolta)
        return self

    @contextlib.contextmanager
    def rete(self):
        self._filo.rete = True
        try:
            yield
        finally:
            self._filo.rete = False

    def lascia_scrivere(self, cartella) -> None:
        vera = _piatto(os.path.realpath(cartella))
        if not self._e_vera(vera):
            self._scrivibili.append(vera)

    def _e_vera(self, piatto: str) -> bool:
        return any(_dentro(piatto, vera) for vera in self.vere)

    def _reale(self, percorso) -> str | None:
        if isinstance(percorso, int) or percorso is None:
            return None
        testo = senza_prefisso(os.fsdecode(percorso))
        if not testo or testo == ":memory:" or testo.startswith(("\\\\.\\", "//./")):
            return None
        if testo.startswith("file:"):
            testo = urllib.request.url2pathname(urlsplit(testo).path)
        assoluto = os.path.abspath(testo)
        padre, nome = os.path.split(assoluto)
        vero = self._padri.get(padre)
        if vero is None:
            vero = os.path.realpath(padre)
            if len(self._padri) > 8192:
                self._padri.clear()
            self._padri[padre] = vero
        intero = os.path.join(vero, nome) if nome else vero
        if e_un_collegamento(intero):
            intero = os.path.realpath(intero)
        return os.path.normcase(senza_prefisso(intero))

    def _guarda(self, percorso, scrive: bool) -> None:
        vero = self._reale(percorso)
        if vero is None:
            return
        if self._e_vera(vero) or self._e_vera(_piatto(os.fsdecode(percorso))):
            raise FuoriDalRecinto("L'archivio di prova non tocca le cartelle dell'archivio vero.")
        if scrive and "__pycache__" not in vero and vero != _piatto(os.devnull) and not vero.startswith(os.sep + "dev" + os.sep) \
                and not any(_dentro(vero, posto) for posto in self._scrivibili):
            raise FuoriDalRecinto("L'archivio di prova scrive solo nella sua cartella.")

    def _guarda_la_rete(self, evento: str, argomenti) -> None:
        dove = argomenti[0] if evento == "socket.getaddrinfo" else argomenti[1]
        if evento != "socket.getaddrinfo":
            if not isinstance(dove, tuple):
                return
            dove = dove[0]
        nome = os.fsdecode(dove) if dove is not None else ""
        if nome in IN_CASA:
            if evento == "socket.bind" and nome in ("", "0"):
                raise FuoriDalRecinto("L'archivio di prova non apre porte verso la rete.")
            return
        if evento in ("socket.bind", "socket.sendto"):
            raise FuoriDalRecinto("L'archivio di prova non parla con altri computer.")
        if getattr(self._filo, "rete", False) and (
                evento == "socket.connect" or nome in self.siti or nome in self._ponti):
            return
        raise FuoriDalRecinto("L'archivio di prova si collega solo ai siti da cui si prepara.")

    def _ascolta(self, evento: str, argomenti) -> None:
        if not self.acceso:
            return
        if evento == "open":
            percorso, modo, segni = argomenti
            scrive = any(c in modo for c in "wax+") if isinstance(modo, str) else bool(
                (segni or 0) & SCRIVE)
            self._guarda(percorso, scrive)
        elif evento in UN_PERCORSO:
            self._guarda(argomenti[0], False)
        elif evento in UN_PERCORSO_CHE_CAMBIA:
            self._guarda(argomenti[0], True)
        elif evento in DUE_PERCORSI:
            self._guarda(argomenti[0], evento in ("os.rename", "shutil.move"))
            self._guarda(argomenti[1], True)
        elif evento in COLLEGA:
            self._guarda(argomenti[0], True)
            self._guarda(argomenti[1], True)
        elif evento in LANCIA:
            chi = argomenti[0] if isinstance(argomenti[0], (str, bytes)) else ""
            if os.path.basename(os.fsdecode(chi)) not in SI_LANCIANO:
                raise FuoriDalRecinto("L'archivio di prova non fa partire altri programmi.")
        elif evento in MAI:
            raise FuoriDalRecinto("L'archivio di prova non crea collegamenti.")
        elif evento in ("socket.connect", "socket.getaddrinfo", "socket.bind", "socket.sendto"):
            self._guarda_la_rete(evento, argomenti)
