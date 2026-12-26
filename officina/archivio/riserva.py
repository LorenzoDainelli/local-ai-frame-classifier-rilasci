from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from officina import registro
from officina.archivio.database import adesso, tutti
from officina.errori import ErroreOfficina
from officina.sicuro import disco
from officina.sicuro.dall_archivio import in_lettura
from officina.sicuro.ricevuti import sul_disco

CARTELLA = "LocBox"
CARTELLA_DI_PRIMA = "Local AI Frame Classifier"
ELENCO = "elenco.json"
ULTIMA = "ultima.json"
IDENTITA = "identita_archivio"
DI_CHI = "di-chi.json"
IN_ARRIVO = ".in-arrivo"
PEZZO = 1024 * 1024
SALVA_OGNI = 200
QUANTI_ERRORI = 20

NON_C_E = ("Il disco della copia non si trova. Collegalo, oppure scegli di nuovo "
           "la cartella.")
NON_C_E_LA_COPIA = ("Qui non trovo una copia esterna di questo archivio. Scegli la cartella "
                    "dove l'avevi fatta. Non ho toccato niente.")
SENZA_LA_TESTA = ("Manca il file della cassaforte: così la copia non si potrebbe riaprire. Blocca il "
                  "programma, rimetti la password (il file torna da solo) e rifai la copia.")
GIA_IN_CORSO = "Una copia è già in corso: aspetta che finisca."
DENTRO_GLI_ORIGINALI = ("Questa cartella è dentro una cartella degli originali. Scegline una su "
                        "un altro disco: dentro gli originali il programma non scrive mai.")
DENTRO_L_ARCHIVIO = "Questa cartella è dentro l'archivio stesso: scegline una su un altro disco."


@dataclass
class Lavoro:
    fase: str = "inizio"
    fatti: int = 0
    totale: int = 0
    copiati: int = 0
    uguali: int = 0
    mancanti: int = 0
    diversi: int = 0
    rovinati_nella_copia: int = 0
    errori: list[str] = field(default_factory=list)
    finito: bool = False
    fermato: bool = False
    iniziato: float = field(default_factory=time.time)

    def a_parole(self) -> dict:
        return {chiave: valore for chiave, valore in self.__dict__.items()}

    def sbaglio(self, testo: str) -> None:
        if len(self.errori) < QUANTI_ERRORI:
            self.errori.append(testo)


_lavoro: Lavoro | None = None
_filo: threading.Thread | None = None
_ferma = threading.Event()
_lucchetto = threading.Lock()


def a_che_punto() -> dict | None:
    return _lavoro.a_parole() if _lavoro is not None else None


def ferma() -> None:
    _ferma.set()


def ferma_e_aspetta(secondi: float = 120) -> None:
    filo = _filo
    if filo is None or not filo.is_alive() or filo is threading.current_thread():
        return
    _ferma.set()
    filo.join(secondi)


def _contenitore(destinazione: Path) -> Path:
    nuovo, vecchio = destinazione / CARTELLA, destinazione / CARTELLA_DI_PRIMA
    if nuovo.exists() or not vecchio.is_dir():
        return nuovo
    try:
        os.rename(vecchio, nuovo)
    except OSError:
        return vecchio
    return nuovo


def dove_va(destinazione: Path, nome_archivio: str) -> Path:
    return _contenitore(destinazione) / re.sub(r"[^\w.-]", "_", nome_archivio)


def ultima(destinazione: Path, nome_archivio: str) -> dict | None:
    try:
        return json.loads((dove_va(destinazione, nome_archivio) / ULTIMA).read_text("utf-8"))
    except (OSError, ValueError):
        return None


def controlla_la_cartella(scritta: str, originali: list[str], radice: Path) -> Path:
    if not (scritta or "").strip():
        raise ErroreOfficina("Scegli la cartella dove fare la copia.")
    destinazione = Path(scritta.strip()).expanduser()
    if not destinazione.is_absolute():
        raise ErroreOfficina("Serve il percorso intero della cartella, per esempio E:\\Copie.")
    if not destinazione.is_dir():
        raise ErroreOfficina(NON_C_E)
    vera = destinazione.resolve()
    for cartella in originali:
        try:
            originale = Path(cartella).resolve()
        except OSError:
            continue
        if vera == originale or originale in vera.parents:
            raise ErroreOfficina(DENTRO_GLI_ORIGINALI)
    radice = Path(radice).resolve()
    if vera == radice or radice in vera.parents:
        raise ErroreOfficina(DENTRO_L_ARCHIVIO)
    return destinazione


def relativo(percorso: str) -> Path:
    assoluto = Path(percorso)
    pezzi = [parte for parte in assoluto.parts[1:] if parte not in ("", ".", "..")]
    disco = assoluto.drive.rstrip(":\\/").replace(":", "") or "radice"
    return Path(re.sub(r"[^\w.-]", "_", disco), *pezzi)


def _impronta(percorso: Path) -> str:
    calcolo = hashlib.blake2b(digest_size=32)
    with open(percorso, "rb") as dentro:
        while pezzo := dentro.read(PEZZO):
            if _ferma.is_set():
                raise _Fermato()
            calcolo.update(pezzo)
    return calcolo.hexdigest()


class _Fermato(Exception):
    pass


def _copia_controllata(da: Path, verso: Path) -> str:
    verso.parent.mkdir(parents=True, exist_ok=True)
    provvisorio = verso.with_name(verso.name + IN_ARRIVO)
    calcolo = hashlib.blake2b(digest_size=32)
    try:
        with in_lettura(da) as dentro, open(provvisorio, "wb") as fuori:
            while pezzo := dentro.read(PEZZO):
                if _ferma.is_set():
                    raise _Fermato()
                calcolo.update(pezzo)
                fuori.write(pezzo)
            fuori.flush()
            os.fsync(fuori.fileno())
        letto = calcolo.hexdigest()
        if _impronta(provvisorio) != letto:
            raise ErroreOfficina(f"La copia di «{da.name}» non è uguale all'originale: "
                                 "il disco della copia potrebbe avere un problema.")
        return letto
    except BaseException:
        provvisorio.unlink(missing_ok=True)
        raise


def _metti_al_posto(verso: Path) -> None:
    os.replace(verso.with_name(verso.name + IN_ARRIVO), verso)


def _scarta(verso: Path) -> None:
    verso.with_name(verso.name + IN_ARRIVO).unlink(missing_ok=True)


def _leggi_l_elenco(casa: Path) -> dict:
    try:
        letto = json.loads((casa / ELENCO).read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return letto if isinstance(letto, dict) else {}


def _scrivi_json(file: Path, contenuto) -> None:
    provvisorio = file.with_name(file.name + IN_ARRIVO)
    provvisorio.write_text(json.dumps(contenuto, ensure_ascii=False), "utf-8")
    disco.fissa(provvisorio)
    os.replace(provvisorio, file)


DATABASE_CIFRATO = "-database"


def _copia_intera(archivio, cassa, verso: Path) -> None:
    from officina.sicuro import copia_intera

    def passo() -> None:
        if _ferma.is_set():
            raise _Fermato()

    fatta = archivio.copia_adesso("esterna")
    verso.parent.mkdir(parents=True, exist_ok=True)
    try:
        copia_intera.scrivi(cassa, fatta.percorso, verso.with_name(verso.name + IN_ARRIVO), passo)
    except BaseException:
        _scarta(verso)
        raise


def la_copia_dell_archivio(destinazione: Path, nome_archivio: str) -> Path | None:
    destinazione = Path(destinazione)
    nome = f"{nome_archivio}.forziere"
    for posto in (destinazione, destinazione / nome,
                  dove_va(destinazione, nome_archivio) / "archivio" / nome):
        if posto.is_file():
            return posto
    return None


def rimetti(posizione, destinazione: Path, password: str) -> list[Path]:
    from officina import forziere
    from officina.sicuro import copia_intera, sempre

    copia = la_copia_dell_archivio(destinazione, posizione.nome)
    if copia is None:
        raise ErroreOfficina(NON_C_E_LA_COPIA)
    cassa = forziere.per(posizione)
    if forziere.versione_del_file(copia) == forziere.VERSIONE:
        return copia_intera.rimetti_quella_di_prima(cassa, copia, password)
    if not copia_intera.dove_comincia(copia):
        dati = copia.with_name(copia.name + DATABASE_CIFRATO)
        if not dati.is_file():
            raise ErroreOfficina(sempre.ROVINATO)
        return copia_intera.rimetti_solo_il_database(cassa, copia, dati, password)
    return copia_intera.rimetti(cassa, copia, password)


def _identita(archivio) -> str:
    letta = archivio.impostazione(IDENTITA)
    if not isinstance(letta, str) or not letta:
        letta = secrets.token_hex(16)
        archivio.imposta(IDENTITA, letta)
    return letta


def _libero(posto: Path) -> Path:
    base = posto.with_name(f"{posto.name}-di-prima-{time.strftime('%Y%m%d-%H%M%S')}")
    scelto, contatore = base, 1
    while scelto.exists():
        scelto = base.with_name(f"{base.name}-{contatore}")
        contatore += 1
    return scelto


def _lascia_stare_la_copia_di_un_altro(archivio, casa: Path, lavoro: Lavoro) -> bool:
    mia = _identita(archivio)
    segno = casa / DI_CHI
    try:
        sua = json.loads(segno.read_text("utf-8")).get("archivio")
    except FileNotFoundError:
        sua = None
    except (ValueError, AttributeError):
        sua = ""
    if sua == mia:
        return False
    if sua is not None:
        vecchia = _libero(casa)
        os.rename(casa, vecchia)
        lavoro.sbaglio("Su questo disco c'era la copia di un altro archivio con lo stesso nome. "
                       f"Non l'ho toccata: adesso si chiama «{vecchia.name}».")
        registro.avviso("riserva.di_un_altro_archivio")
        casa.mkdir(parents=True, exist_ok=True)
    return sua is None


def _tieni_l_archivio_di_prima(casa: Path) -> None:
    cartella = casa / "archivio"
    vecchi = [file for file in cartella.iterdir() if not file.name.endswith(IN_ARRIVO)]
    if not vecchi:
        return
    tenuti = _libero(cartella)
    tenuti.mkdir()
    for file in vecchi:
        os.rename(file, tenuti / file.name)
    registro.evento("riserva.archivio_di_prima_tenuto")


def _copia_l_archivio(archivio, casa: Path, lavoro: Lavoro, senza_nome: bool = False) -> None:
    from officina import forziere

    lavoro.fase = "archivio"
    cassa = forziere.per(archivio.dove)
    if cassa.acceso:
        verso = casa / "archivio" / cassa.file.name
        if cassa.sempre_cifrato:
            _copia_intera(archivio, cassa, verso)
        else:
            _copia_controllata(cassa.file, verso)
        if senza_nome:
            _tieni_l_archivio_di_prima(casa)
        _metti_al_posto(verso)
        for vecchia in (cassa.file.name + DATABASE_CIFRATO, f"{archivio.dove.nome}.sqlite"):
            (casa / "archivio" / vecchia).unlink(missing_ok=True)
        return
    if cassa.protetto:
        raise ErroreOfficina(SENZA_LA_TESTA)
    fatta = archivio.copia_adesso("esterna")
    verso = casa / "archivio" / f"{archivio.dove.nome}.sqlite"
    _copia_controllata(fatta.percorso, verso)
    if senza_nome:
        _tieni_l_archivio_di_prima(casa)
    _metti_al_posto(verso)


def _i_file(archivio) -> list[tuple[str, str]]:
    with archivio.lettura() as connessione:
        righe = tutti(connessione, """
            SELECT p.percorso, f.impronta
              FROM percorsi AS p JOIN file_media AS f ON f.id = p.file_id
             WHERE p.presente = 1
             ORDER BY p.id
        """)
    return [(riga["percorso"], riga["impronta"]) for riga in righe]


def _nella_copia_e_giusto(verso: Path, voce: dict | None, attesa: str) -> bool:
    if not verso.is_file():
        return False
    if voce and voce.get("impronta") == attesa:
        return True
    try:
        return _impronta(verso) == attesa
    except _Fermato:
        _scarta(verso)
        raise
    except OSError:
        return False


def _una_foto(sorgente: Path, attesa: str, verso: Path, voce: dict | None,
              lavoro: Lavoro) -> dict | None:
    try:
        stato = sorgente.stat()
    except OSError:
        lavoro.mancanti += 1
        return voce
    if (voce and voce.get("dimensione") == stato.st_size and voce.get("ns") == stato.st_mtime_ns
            and voce.get("impronta") == attesa and verso.is_file()
            and verso.stat().st_size == stato.st_size):
        lavoro.uguali += 1
        return voce
    letto = _copia_controllata(sorgente, verso)
    if letto != attesa and _nella_copia_e_giusto(verso, voce, attesa):
        _scarta(verso)
        lavoro.diversi += 1
        lavoro.sbaglio(f"«{sorgente.name}» è diverso da come era quando l'hai importato: "
                       "tengo la copia vecchia, che è quella giusta.")
        return voce if voce and voce.get("impronta") == attesa else None
    _metti_al_posto(verso)
    if letto != attesa:
        lavoro.diversi += 1
        lavoro.sbaglio(f"«{sorgente.name}» è diverso da come era quando l'hai importato.")
    lavoro.copiati += 1
    return {"dimensione": stato.st_size, "ns": stato.st_mtime_ns, "impronta": letto}


def _copia_le_foto(archivio, casa: Path, lavoro: Lavoro) -> None:
    lavoro.fase = "foto"
    elenco = _leggi_l_elenco(casa)
    file = _i_file(archivio)
    lavoro.totale = len(file)
    foto = casa / "foto"
    for numero, (percorso, attesa) in enumerate(file, start=1):
        chiave = relativo(percorso).as_posix()
        try:
            nuova = _una_foto(sul_disco(percorso), attesa, foto / chiave, elenco.get(chiave), lavoro)
        except ErroreOfficina as errore:
            lavoro.sbaglio(errore.messaggio)
            nuova = elenco.get(chiave)
        except OSError as guasto:
            lavoro.sbaglio(f"«{Path(percorso).name}»: {guasto.strerror or guasto}")
            nuova = elenco.get(chiave)
        if nuova is not None:
            elenco[chiave] = nuova
        lavoro.fatti = numero
        if numero % SALVA_OGNI == 0:
            _scrivi_json(casa / ELENCO, elenco)
    _scrivi_json(casa / ELENCO, elenco)


def _ricontrolla(casa: Path, lavoro: Lavoro) -> None:
    lavoro.fase = "ricontrollo"
    elenco = _leggi_l_elenco(casa)
    lavoro.totale, lavoro.fatti = len(elenco), 0
    for chiave, voce in list(elenco.items()):
        file = casa / "foto" / chiave
        try:
            giusto = file.is_file() and _impronta(file) == voce.get("impronta")
        except OSError:
            giusto = False
        if not giusto:
            lavoro.rovinati_nella_copia += 1
            lavoro.sbaglio(f"Nella copia «{Path(chiave).name}» non è più uguale: la rifaccio "
                           "la prossima volta.")
            elenco.pop(chiave)
        lavoro.fatti += 1
    _scrivi_json(casa / ELENCO, elenco)


def _fai(archivio, destinazione: Path, anche_il_ricontrollo: bool, lavoro: Lavoro) -> None:
    casa = dove_va(destinazione, archivio.dove.nome)
    try:
        casa.mkdir(parents=True, exist_ok=True)
        senza_nome = _lascia_stare_la_copia_di_un_altro(archivio, casa, lavoro)
        _copia_l_archivio(archivio, casa, lavoro, senza_nome)
        _scrivi_json(casa / DI_CHI, {"archivio": _identita(archivio)})
        _copia_le_foto(archivio, casa, lavoro)
        if anche_il_ricontrollo:
            _ricontrolla(casa, lavoro)
        lavoro.fase = "fatto"
        _scrivi_json(casa / ULTIMA, {
            "quando": adesso(), "copiati": lavoro.copiati, "uguali": lavoro.uguali,
            "mancanti": lavoro.mancanti, "diversi": lavoro.diversi,
            "rovinati_nella_copia": lavoro.rovinati_nella_copia,
            "errori": len(lavoro.errori), "ricontrollata": anche_il_ricontrollo})
        registro.evento("riserva.fatta", copiati=lavoro.copiati, uguali=lavoro.uguali,
                        errori=len(lavoro.errori))
    except _Fermato:
        lavoro.fermato = True
        lavoro.fase = "fermata"
    except ErroreOfficina as errore:
        lavoro.sbaglio(errore.messaggio)
        lavoro.fase = "rotta"
    except OSError as guasto:
        lavoro.sbaglio(f"Il disco della copia non risponde: {guasto.strerror or guasto}")
        lavoro.fase = "rotta"
    except Exception as guasto:
        registro.errore("riserva.rotta", **registro.dove_si_e_rotto(guasto))
        lavoro.sbaglio("Qualcosa non ha funzionato: quello già copiato resta copiato.")
        lavoro.fase = "rotta"
    finally:
        lavoro.finito = True


def parti(archivio, destinazione: Path, anche_il_ricontrollo: bool = False,
          in_sottofondo: bool = True) -> dict:
    global _lavoro, _filo
    with _lucchetto:
        if _lavoro is not None and not _lavoro.finito:
            raise ErroreOfficina(GIA_IN_CORSO)
        _ferma.clear()
        _lavoro = Lavoro()
        lavoro = _lavoro
    if in_sottofondo:
        _filo = threading.Thread(target=_fai, name="copia-esterna", daemon=True,
                                 args=(archivio, destinazione, anche_il_ricontrollo, lavoro))
        _filo.start()
    else:
        _fai(archivio, destinazione, anche_il_ricontrollo, lavoro)
    return lavoro.a_parole()
