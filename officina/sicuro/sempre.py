from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import shutil
import time
from pathlib import Path

from officina import forziere, registro
from officina.archivio import in_anticipo, motore
from officina.errori import ErroreOfficina
from officina.sicuro import (
    avanzamento,
    blocchi,
    cache_cifrata,
    cassetto,
    figli,
    originali_chiusi,
)

TESTA_DI_RISERVA = ".forziere-testa"
SEGNO = forziere.SEGNO_SEMPRE
CANTIERE = ".nuovo"
GIORNALE = ".lavoro"
TESTA_NUOVA = ".nuovo"
PRIMA = ".prima-del-cifrato-sempre"
BUSTA = ".forziere-busta"
USO_DELLA_BUSTA = "file del forziere"
COMPAGNI = ("-wal", "-shm", "-journal")
DI_PASSAGGIO = ("miniature", "di_passaggio")
AAD_DELLA_BUSTA = b"officina-forziere-2-busta\x00"
IN_ARRIVO = ".in-arrivo"
SQLITE = b"SQLite format 3\x00"
CIFRA = "AES-256-GCM"
SALE = 16
PEZZO = 1024 * 1024
NUMERO = 12
ACCENDI = "accendi"
PASSA = "passa"
SPEGNI = "spegni"
RIMETTI = "rimetti"
LAVORI = (ACCENDI, PASSA, SPEGNI, RIMETTI)

ROVINATO = (
    "L'inizio del forziere è rovinato e non c'è una copia buona accanto. Non "
    "tocco niente. Se hai una copia esterna (regola 42), è il momento di usarla.")
NON_SI_LEGGE = (
    "La password è giusta, ma il database dell'archivio non si legge con la sua "
    "chiave: il file è rovinato. Non ho toccato niente. Puoi rimettere una copia "
    "di sicurezza.")
DATABASE_ROTTO = "database_rotto"
GIORNALE_MUTO = (
    "Il programma si era fermato mentre sistemava l'archivio, e il foglietto che dice a che "
    "punto era («{nome}») adesso non si legge. Mi fermo qui: non ho cancellato e non ho creato "
    "niente. Riavvia il computer e riprova; se torna questo avviso, copia da un'altra parte "
    "tutta la cartella {cartella} prima di fare altro.")
UNICA_COPIA = (
    "Al posto dell'archivio non c'è niente, ma nella cartella nascosta «{nome}» ce n'è uno: "
    "potrebbe essere l'unica copia. Mi fermo qui, senza cancellare niente. La cartella è in "
    "{cartella}.")
DA_RIAVVIARE = (
    "Ho sistemato l'archivio a metà: un altro programma tiene occupato un file. Non si è perso "
    "niente. Riavvia il computer e riapri il programma: finisce da solo.")
SENZA_DATABASE = (
    "La password è giusta, ma nella cartella dell'archivio manca il database. Non ne creo uno "
    "vuoto e non ho toccato niente. Se hai una copia esterna, è il momento di usarla.")
RESTANO_CIFRATI = (
    "Non tolgo la cifratura: {quanti} file non si aprono, e senza la chiave del forziere non si "
    "aprirebbero mai più. Non ho cancellato niente: l'archivio resta cifrato com'era. Il primo "
    "è «{primo}». Può essere un blocco di un momento: riprova. Se torna, sposta quei file fuori "
    "dall'archivio e tienili insieme a una copia esterna.")
NON_TORNA = (
    "Ho preparato l'archivio cifrato, ma rileggendolo qualcosa non torna. Non ho "
    "cancellato niente: l'archivio resta com'era.")


def _cantiere(cassa) -> Path:
    return cassa.cartella.parent / f".{cassa.cartella.name}{CANTIERE}"


def _testa_nuova(cassa) -> Path:
    return cassa.file.with_name(cassa.file.name + TESTA_NUOVA)


def _giornale(cassa) -> Path:
    return cassa.file.with_name(cassa.file.name + GIORNALE)


def vecchio(cassa) -> Path:
    return cassa.file.with_name(cassa.file.name + PRIMA)


def _fsync_della_cartella(cartella: Path) -> None:
    if os.name == "nt":
        return
    try:
        descrittore = os.open(str(cartella), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descrittore)
    except OSError:
        pass
    finally:
        os.close(descrittore)


def _scrivi_sicuro(destinazione: Path, dati: bytes) -> None:
    provvisorio = destinazione.with_name(f"{destinazione.name}.{secrets.token_hex(4)}.tmp")
    try:
        with open(provvisorio, "wb") as fuori:
            fuori.write(dati)
            fuori.flush()
            os.fsync(fuori.fileno())
        if provvisorio.read_bytes() != dati:
            raise OSError("il file appena scritto non si rilegge uguale")
        os.replace(provvisorio, destinazione)
    finally:
        provvisorio.unlink(missing_ok=True)
    _fsync_della_cartella(destinazione.parent)


def _aad(sale: bytes) -> bytes:
    return AAD_DELLA_BUSTA + sale


def _controllo(corpo: dict) -> str:
    senza = {chiave: valore for chiave, valore in corpo.items() if chiave != "controllo"}
    return hashlib.sha256(json.dumps(senza, sort_keys=True).encode("utf-8")).hexdigest()


def testa(password: str, chiave: bytes) -> bytes:
    sale = secrets.token_bytes(SALE)
    numero = secrets.token_bytes(NUMERO)
    cifratore = forziere._aead()(forziere._chiave(
        password, sale, forziere.COSTO, forziere.BLOCCO_SCRYPT, forziere.PARALLELO))
    corpo = {
        "versione": forziere.VERSIONE_SEMPRE,
        "kdf": "scrypt",
        "n": forziere.COSTO, "r": forziere.BLOCCO_SCRYPT, "p": forziere.PARALLELO,
        "sale": sale.hex(),
        "numero": numero.hex(),
        "busta": cifratore.encrypt(numero, bytes(chiave), _aad(sale)).hex(),
        "cifra": CIFRA,
        "pagine": {"pagina": motore.PAGINA, "hmac": motore.HMAC_DELLE_PAGINE,
                   "kdf": motore.KDF_DELLE_PAGINE},
    }
    corpo["controllo"] = _controllo(corpo)
    testo = json.dumps(corpo, sort_keys=True).encode("utf-8")
    return forziere.FIRMA + len(testo).to_bytes(4, "big") + testo


def leggi_la_testa(dati: bytes) -> dict:
    if not dati.startswith(forziere.FIRMA):
        raise ErroreOfficina("Questo file non è un forziere di questo programma.")
    inizio = len(forziere.FIRMA)
    quanto = int.from_bytes(dati[inizio:inizio + 4], "big")
    try:
        corpo = json.loads(dati[inizio + 4:inizio + 4 + quanto].decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as errore:
        raise ErroreOfficina(ROVINATO) from errore
    if not isinstance(corpo, dict) or corpo.get("controllo") != _controllo(corpo):
        raise ErroreOfficina(ROVINATO)
    if corpo.get("versione") != forziere.VERSIONE_SEMPRE:
        raise ErroreOfficina(
            "Questo forziere è stato scritto da una versione più nuova del "
            "programma. Aggiorna il programma prima di aprirlo.")
    if not forziere._parametri_noti(corpo.get("n"), corpo.get("r"), corpo.get("p")):
        raise ErroreOfficina(
            "Questo forziere chiede di calcolare la password in un modo che il "
            "programma non conosce. Per sicurezza non lo apro.")
    pagine = corpo.get("pagine") or {}
    if (corpo.get("cifra") != CIFRA or pagine.get("pagina") != motore.PAGINA
            or pagine.get("hmac") != motore.HMAC_DELLE_PAGINE
            or pagine.get("kdf") != motore.KDF_DELLE_PAGINE):
        raise ErroreOfficina(
            "Questo forziere usa una cifratura che il programma non conosce. "
            "Aggiorna il programma prima di aprirlo.")
    return corpo


def solo_la_testa(file: Path) -> bytes:
    with open(file, "rb") as dentro:
        inizio = dentro.read(len(forziere.FIRMA) + 4)
        if not inizio.startswith(forziere.FIRMA):
            return inizio
        quanto = int.from_bytes(inizio[len(forziere.FIRMA):], "big")
        return inizio + dentro.read(min(quanto, forziere.MASSIMO_DELLA_TESTA))


def _testa_buona(file: Path) -> dict | None:
    try:
        return leggi_la_testa(solo_la_testa(file))
    except (OSError, ErroreOfficina):
        return None


def _riserva(cassa) -> Path:
    return cassa.cartella / TESTA_DI_RISERVA


def _la_testa(cassa) -> dict:
    try:
        dati = solo_la_testa(cassa.file)
    except OSError:
        dati = b""
    try:
        return leggi_la_testa(dati)
    except ErroreOfficina:
        riserva = _testa_buona(_riserva(cassa))
        if riserva is None:
            raise
        registro.avviso("forziere.testa_rimessa_dalla_riserva")
        _scrivi_sicuro(cassa.file, _riserva(cassa).read_bytes())
        return riserva


def apri_la_busta(file: Path, password: str, corpo: dict | None = None) -> bytes:
    from cryptography.exceptions import InvalidTag

    if corpo is None:
        corpo = leggi_la_testa(solo_la_testa(file))
    sale = bytes.fromhex(corpo["sale"])
    cifratore = forziere._aead()(forziere._chiave(
        password, sale, corpo["n"], corpo["r"], corpo["p"]))
    try:
        chiave = cifratore.decrypt(bytes.fromhex(corpo["numero"]),
                                   bytes.fromhex(corpo["busta"]), _aad(sale))
    except InvalidTag as errore:
        raise forziere.PasswordSbagliata(forziere.PAROLA_SBAGLIATA) from errore
    if len(chiave) != motore.LUNGHEZZA_CHIAVE:
        raise ErroreOfficina(ROVINATO)
    return chiave


def _apre(file: Path, password: str, chiave: bytes) -> bool:
    try:
        return hmac.compare_digest(apri_la_busta(file, password), bytes(chiave))
    except (OSError, ErroreOfficina):
        return False


def apre_questa_chiave(cassa, password: str, chiave: bytes) -> bool:
    if _apre(cassa.file, password, chiave):
        return True
    riserva = _riserva(cassa)
    if _testa_buona(riserva) == _testa_buona(cassa.file):
        return False
    if not _apre(riserva, password, chiave):
        return False
    registro.avviso("forziere.testa_rimessa_dalla_riserva")
    try:
        if cassa.file.exists():
            os.replace(cassa.file, cassa.file.with_name(
                f"{cassa.file.name}.estraneo-{time.strftime('%Y%m%d-%H%M%S')}"))
        _scrivi_sicuro(cassa.file, riserva.read_bytes())
    except OSError as errore:
        registro.avviso("forziere.testa_non_rimessa", **forziere._motivo(errore))
    return True


def torna_dalla_riserva(cassa, password: str) -> bool:
    riserva = _riserva(cassa)
    corpo = _testa_buona(riserva)
    if corpo is None or cassa.file.exists() or not (cassa.cartella / SEGNO).exists():
        return False
    try:
        _controlla_il_database(cassa, apri_la_busta(riserva, password, corpo))
        _scrivi_sicuro(cassa.file, riserva.read_bytes())
    except forziere.PasswordSbagliata:
        return False
    except (ErroreOfficina, OSError) as errore:
        registro.avviso("forziere.testa_non_rimessa", **registro.dove_si_e_rotto(errore))
        return False
    registro.avviso("forziere.testa_rimessa_dalla_riserva")
    return True


def _scrivi_la_testa(cassa, password: str, chiave: bytes, dove: Path | None = None) -> None:
    dati = testa(password, chiave)
    if apri_la_busta(Path("."), password, leggi_la_testa(dati)) != bytes(chiave):
        raise ErroreOfficina(NON_TORNA)
    _scrivi_sicuro(dove or cassa.file, dati)
    if dove is None and cassa.cartella.is_dir():
        _scrivi_sicuro(_riserva(cassa), dati)


def _controlla_il_database(cassa, chiave: bytes) -> None:
    database = cassa.posizione.database
    if not database.exists():
        if (not (cassa.cartella / SEGNO).exists()
                or any(cassa.posizione.copie.glob("*.sqlite"))):
            raise ErroreOfficina(SENZA_DATABASE)
        return
    try:
        prova = motore.connetti(database, forziere.figlia(chiave, forziere.DATABASE),
                                isolation_level=None)
    except motore.Error as errore:
        raise ErroreOfficina(NON_SI_LEGGE, codice=DATABASE_ROTTO) from errore
    try:
        motore.si_legge(prova)
    except motore.Error as errore:
        raise ErroreOfficina(NON_SI_LEGGE, codice=DATABASE_ROTTO) from errore
    finally:
        prova.close()


def rimetti_una_copia(cassa, password: str | None):
    from officina.archivio import copie

    if not cassa.protetto:
        return copie.ripristina_l_ultima_buona(cassa.posizione)
    chiave = apri_la_busta(cassa.file, password or "", _la_testa(cassa))
    forziere.tieni_la_chiave(cassa.cartella, chiave, password or "", cassa.file)
    try:
        return copie.ripristina_l_ultima_buona(cassa.posizione)
    finally:
        forziere.dimentica_la_chiave(cassa.cartella)


def apri(cassa, password: str) -> None:
    figli.aspetta_i_figli(cassa.cartella)
    togli_il_cestino(cassa)
    corpo = _la_testa(cassa)
    chiave = apri_la_busta(cassa.file, password, corpo)
    from officina.sicuro import copia_intera

    copia_intera.sistema_se_e_al_posto_della_testa(cassa, password, chiave)
    _controlla_il_database(cassa, chiave)
    forziere.tieni_la_chiave(cassa.cartella, chiave, password, cassa.file)
    _richiudi_gli_avanzi(cassa, chiave)
    if _testa_buona(_riserva(cassa)) != corpo and cassa.cartella.is_dir():
        try:
            _scrivi_sicuro(_riserva(cassa), cassa.file.read_bytes())
        except OSError as errore:
            registro.avviso("forziere.riserva_della_testa_non_scritta", **forziere._motivo(errore))
    butta_le_copie_di_passaggio(cassa)
    _togli_il_vecchio_se_non_serve(cassa, chiave)
    registro.evento("forziere.aperto")


def chiudi(cassa, password: str) -> None:
    aperta = forziere.parola_di_apertura(cassa.cartella)
    chiave = forziere.chiave_aperta(cassa.cartella)
    try:
        if chiave is not None:
            _chiudi_gli_originali(cassa, chiave)
        if chiave is not None and aperta != forziere.impronta_della_parola(password):
            _scrivi_la_testa(cassa, password, chiave)
            registro.evento("forziere.password_cambiata")
    finally:
        forziere.dimentica_la_chiave(cassa.cartella)
        butta_le_copie_di_passaggio(cassa)
    registro.evento("forziere.chiuso")


def _richiudi_gli_avanzi(cassa, chiave: bytes) -> None:
    if not cassa.cartella.is_dir():
        return
    from officina.sicuro import ricevuti

    _passo("Chiudo gli originali rimasti aperti")
    quanti = ricevuti.finisci_i_prestiti(cassa.cartella, chiave)
    if quanti:
        registro.evento("forziere.prestiti_finiti", quanti=quanti)


def _chiudi_gli_originali(cassa, chiave: bytes) -> None:
    if not cassa.cartella.is_dir():
        return
    from officina.sicuro import ricevuti

    quanti = ricevuti.finisci_i_prestiti(cassa.cartella, chiave)
    if quanti:
        registro.evento("forziere.prestiti_finiti", quanti=quanti)


def butta_le_copie_di_passaggio(cassa) -> None:
    cartella = cassa.cartella.joinpath(*DI_PASSAGGIO)
    if not cartella.exists():
        return
    try:
        shutil.rmtree(cartella)
    except OSError as errore:
        registro.avviso("forziere.copie_di_passaggio_rimaste", **forziere._motivo(errore))


def _togli_il_vecchio_se_non_serve(cassa, chiave: bytes) -> None:
    prima = vecchio(cassa)
    if not prima.exists():
        return
    database = cassa.posizione.database
    try:
        prova = motore.connetti(database, forziere.figlia(chiave, forziere.DATABASE),
                                isolation_level=None)
        try:
            esito = prova.execute("PRAGMA quick_check").fetchone()
        finally:
            prova.close()
    except motore.Error:
        esito = None
    if not esito or esito[0] != "ok":
        registro.avviso("forziere.vecchio_tenuto")
        return
    try:
        prima.unlink()
    except OSError as errore:
        registro.avviso("forziere.vecchio_non_tolto", **forziere._motivo(errore))
        return
    registro.evento("forziere.vecchio_tolto")


def _scrivi_il_giornale(cassa, cosa: str) -> None:
    _scrivi_sicuro(_giornale(cassa), json.dumps({"cosa": cosa}).encode("utf-8"))


class ScambioSospeso(ErroreOfficina):
    codice = "forziere_a_meta"


def _leggi_il_giornale(cassa) -> str | None:
    file = _giornale(cassa)
    for volta in range(forziere.TENTATIVI):
        try:
            scritto = json.loads(file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            scritto = None
        cosa = scritto.get("cosa") if isinstance(scritto, dict) else None
        if cosa in LAVORI:
            return cosa
        if volta < forziere.TENTATIVI - 1:
            time.sleep(forziere.PAUSA)
    registro.avviso("forziere.giornale_illeggibile")
    raise ScambioSospeso(GIORNALE_MUTO.format(nome=file.name, cartella=file.parent))


def scambio_in_sospeso(cassa) -> bool:
    return os.path.lexists(_giornale(cassa))


def niente_in_sospeso(cassa) -> None:
    if scambio_in_sospeso(cassa):
        raise ScambioSospeso(DA_RIAVVIARE)


def _ha_l_archivio(cartella: Path) -> bool:
    if (cartella / "archivio.sqlite").exists() or (cartella / SEGNO).exists():
        return True
    return any((cartella / "copie").glob("*.sqlite"))


def _solo_nel_cestino(cassa) -> bool:
    return (_ha_l_archivio(forziere._cestino(cassa.cartella))
            and not _ha_l_archivio(cassa.cartella)
            and cassa.versione != forziere.VERSIONE)


def togli_il_cestino(cassa) -> None:
    cestino = forziere._cestino(cassa.cartella)
    if not cestino.exists():
        return
    niente_in_sospeso(cassa)
    if _solo_nel_cestino(cassa):
        registro.avviso("forziere.unica_copia_nel_cestino")
        raise ScambioSospeso(UNICA_COPIA.format(nome=cestino.name, cartella=cestino.parent))
    forziere._togli(cestino)


def _nome_da_parte(cassa) -> Path:
    base = f".{cassa.cartella.name}.da-guardare-{time.strftime('%Y%m%d-%H%M%S')}"
    numero, posto = 1, cassa.cartella.with_name(base)
    while os.path.lexists(posto):
        numero += 1
        posto = cassa.cartella.with_name(f"{base}-{numero}")
    return posto


def _metti_da_parte(cassa, cartella: Path) -> Path:
    posto = _nome_da_parte(cassa)
    _rinomina(cartella, posto)
    return posto


def _riporta_il_registro(cassa, da_parte: Path) -> None:
    vecchi, nuovi = da_parte / "registro", cassa.cartella / "registro"
    try:
        if vecchi.is_dir():
            nuovi.mkdir(parents=True, exist_ok=True)
            for file in sorted(vecchi.iterdir()):
                arrivo, numero = nuovi / file.name, 1
                while os.path.lexists(arrivo):
                    numero += 1
                    arrivo = nuovi / f"{file.stem}-{numero}{file.suffix}"
                os.rename(file, arrivo)
        for cartella in sorted(da_parte.rglob("*"), reverse=True):
            if cartella.is_dir() and not cartella.is_symlink() and not any(cartella.iterdir()):
                cartella.rmdir()
        da_parte.rmdir()
    except OSError:
        registro.avviso("forziere.cartella_ricreata_tenuta_da_parte")


def _rinomina(da: Path, verso: Path) -> None:
    for volta in range(forziere.TENTATIVI):
        try:
            da.rename(verso)
            return
        except OSError:
            if volta == forziere.TENTATIVI - 1:
                raise
            time.sleep(forziere.PAUSA)


def _scambia(cassa, cosa: str) -> None:
    try:
        _scrivi_il_giornale(cassa, cosa)
        _completa_lo_scambio(cassa, cosa)
    except OSError as errore:
        annullato = False
        try:
            annullato = _annulla_lo_scambio(cassa)
        except OSError as ancora:
            registro.avviso("forziere.scambio_non_annullato", **forziere._motivo(ancora))
        if annullato:
            raise ErroreOfficina(forziere.perche(errore)) from errore
        registro.avviso("forziere.scambio_a_meta", cosa=registro.Parola(cosa))
        raise ScambioSospeso(DA_RIAVVIARE) from errore


def _riprovando(fai, *argomenti) -> None:
    for volta in range(forziere.TENTATIVI):
        try:
            fai(*argomenti)
            return
        except FileNotFoundError:
            raise
        except OSError:
            if volta == forziere.TENTATIVI - 1:
                raise
            time.sleep(forziere.PAUSA)


def _metti_il_cantiere_al_posto(cassa) -> list[Path]:
    cantiere, cestino = _cantiere(cassa), forziere._cestino(cassa.cartella)
    da_parte = []
    if cassa.cartella.exists():
        if not cestino.exists():
            _rinomina(cassa.cartella, cestino)
        elif _ha_l_archivio(cassa.cartella):
            da_parte.append(_metti_da_parte(cassa, cestino))
            _rinomina(cassa.cartella, cestino)
    for volta in range(forziere.TENTATIVI):
        if cassa.cartella.exists():
            da_parte.append(_metti_da_parte(cassa, cassa.cartella))
        try:
            _rinomina(cantiere, cassa.cartella)
            break
        except OSError:
            if volta == forziere.TENTATIVI - 1 or not cassa.cartella.exists():
                raise
    _fsync_della_cartella(cassa.cartella.parent)
    return da_parte


def _metti_la_testa(cassa) -> None:
    if _testa_nuova(cassa).exists():
        _riprovando(os.replace, _testa_nuova(cassa), cassa.file)
    elif cassa.versione != forziere.VERSIONE_SEMPRE and _testa_buona(_riserva(cassa)) is not None:
        registro.avviso("forziere.testa_rimessa_dalla_riserva")
        _scrivi_sicuro(cassa.file, _riserva(cassa).read_bytes())


def _completa_lo_scambio(cassa, cosa: str) -> None:
    if cosa == RIMETTI:
        from officina.sicuro import copia_intera

        copia_intera.metti_via_quello_di_adesso(cassa)
    da_parte = _metti_il_cantiere_al_posto(cassa) if _cantiere(cassa).exists() else []
    if cosa == SPEGNI:
        _riprovando(_togli_se_c_e, _testa_nuova(cassa))
        _riprovando(_togli_se_c_e, cassa.file)
    else:
        _metti_la_testa(cassa)
    _fsync_della_cartella(cassa.cartella.parent)
    try:
        _riprovando(_togli_se_c_e, _giornale(cassa))
    except OSError as errore:
        registro.avviso("forziere.giornale_non_tolto", **forziere._motivo(errore))
        return
    for posto in da_parte:
        _riporta_il_registro(cassa, posto)
    forziere._togli(forziere._cestino(cassa.cartella))


def _togli_se_c_e(file: Path) -> None:
    file.unlink(missing_ok=True)


def finisci_un_lavoro_interrotto(cassa) -> None:
    cosa = _leggi_il_giornale(cassa)
    cantiere = _cantiere(cassa)
    if cosa is not None:
        senza_testa = (cosa != SPEGNI and not _testa_nuova(cassa).exists()
                       and cassa.versione != forziere.VERSIONE_SEMPRE)
        try:
            if cantiere.exists() and (senza_testa or not _cantiere_finito(cantiere, cosa)):
                if not _annulla_lo_scambio(cassa):
                    raise ScambioSospeso(DA_RIAVVIARE)
                registro.avviso("forziere.scambio_annullato", cosa=registro.Parola(cosa))
            else:
                registro.avviso("forziere.scambio_ripreso", cosa=registro.Parola(cosa))
                _completa_lo_scambio(cassa, cosa)
        except OSError as errore:
            registro.avviso("forziere.scambio_a_meta", cosa=registro.Parola(cosa))
            raise ScambioSospeso(DA_RIAVVIARE) from errore
        return
    if _solo_nel_cestino(cassa):
        cestino = forziere._cestino(cassa.cartella)
        raise ScambioSospeso(UNICA_COPIA.format(nome=cestino.name, cartella=cestino.parent))
    if cantiere.exists() or _testa_nuova(cassa).exists():
        _butta_il_cantiere(cassa)
    if not cassa.acceso:
        riserva = _riserva(cassa)
        if (cassa.cartella / SEGNO).exists() and _testa_buona(riserva) is not None:
            registro.avviso("forziere.testa_rimessa_dalla_riserva")
            _scrivi_sicuro(cassa.file, riserva.read_bytes())


def _cantiere_finito(cantiere: Path, cosa: str) -> bool:
    if cosa == SPEGNI:
        return (cantiere / SEGNO_SPENTO).exists()
    return (cantiere / SEGNO).exists()


SEGNO_SPENTO = ".forziere-spento"


def _butta_il_cantiere(cassa) -> None:
    _testa_nuova(cassa).unlink(missing_ok=True)
    cantiere = _cantiere(cassa)
    if not cantiere.exists():
        return
    try:
        shutil.rmtree(cantiere)
    except OSError as errore:
        registro.avviso("forziere.cantiere_rimasto", **forziere._motivo(errore))


def _salta(relativo: tuple[str, ...]) -> bool:
    nome = relativo[-1]
    if len(relativo) == 1 and nome in (forziere.MARCATORE_APERTO, SEGNO, SEGNO_SPENTO,
                                       TESTA_DI_RISERVA):
        return True
    if relativo[:2] == DI_PASSAGGIO:
        return True
    if nome.endswith(COMPAGNI) and nome.rsplit("-", 1)[0].endswith(".sqlite"):
        return True
    return (".sqlite" + IN_ARRIVO in nome
            and (len(relativo) == 1 or (len(relativo) == 2 and relativo[0] == "copie")))


def _e_un_resto(sorgente: Path, relativo: tuple[str, ...]) -> bool:
    if not originali_chiusi.e_un_originale(relativo) or not originali_chiusi._e_provvisorio(sorgente):
        return False
    nome = relativo[-1][:-len(IN_ARRIVO)]
    if not nome.endswith(originali_chiusi.CODA):
        nome = nome.rsplit(".", 1)[0]
    senza = nome.removesuffix(originali_chiusi.CODA)
    return any(sorgente.with_name(uno).is_file()
               for uno in (senza, senza + originali_chiusi.CODA))


def _e_un_database(relativo: tuple[str, ...]) -> bool:
    if relativo == ("archivio.sqlite",):
        return True
    return len(relativo) == 2 and relativo[0] == "copie" and relativo[1].endswith(".sqlite")


def _metti_uguale(sorgente: Path, arrivo: Path) -> None:
    try:
        os.link(sorgente, arrivo)
    except OSError:
        shutil.copy2(sorgente, arrivo)


def _busta(chiave: bytes, nome: str, dati: bytes) -> bytes:
    return cache_cifrata.cifra(cache_cifrata.chiave_del_forziere(
        forziere.figlia(chiave, forziere.FILE + USO_DELLA_BUSTA)), nome, dati, USO_DELLA_BUSTA)


def _apri_la_busta(chiave: bytes, nome: str, blob: bytes) -> bytes | None:
    return cache_cifrata.decifra(cache_cifrata.chiave_del_forziere(
        forziere.figlia(chiave, forziere.FILE + USO_DELLA_BUSTA)), nome, blob, USO_DELLA_BUSTA)


def _scrivi_verificato(arrivo: Path, dati: bytes, controlla) -> None:
    with open(arrivo, "wb") as fuori:
        fuori.write(dati)
        fuori.flush()
        os.fsync(fuori.fileno())
    if not controlla(arrivo.read_bytes()):
        raise ErroreOfficina(NON_TORNA)


class _Conti:

    def __init__(self) -> None:
        self.righe = 0
        self.database = 0
        self.cifrati = 0
        self.uguali = 0
        self.buste = 0


def costruisci(origine: Path, arrivo: Path, chiave: bytes, cifra: bool,
               al_passo=None) -> _Conti:
    conti = _Conti()
    restano: list[str] = []
    del_database = forziere.figlia(chiave, forziere.DATABASE)
    arrivo.mkdir(parents=True)
    tutti = sorted(origine.rglob("*"))
    pesi = _pesi(origine, tutti, None if cifra else del_database)
    riserve = [uno for uno in pesi if _e_un_database(uno.relative_to(origine).parts)
               and uno.parent != origine]
    avanzamento.comincia(_da_fare(origine, pesi))
    for numero, sorgente in enumerate(tutti, start=1):
        relativo = sorgente.relative_to(origine).parts
        if _salta(relativo) or _e_un_resto(sorgente, relativo):
            continue
        destinazione = arrivo.joinpath(*relativo)
        if sorgente.is_symlink():
            _rifai_il_collegamento(sorgente, destinazione)
            conti.uguali += 1
            continue
        if sorgente.is_dir():
            destinazione.mkdir(parents=True, exist_ok=True)
            continue
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        try:
            if _e_un_database(relativo):
                _metti_il_database(sorgente, destinazione, del_database, cifra, chiave,
                                   relativo, conti, pesi.get(sorgente, 0),
                                   _nome_del_database(sorgente, riserve))
            elif cifra:
                avanzamento.di(f"{avanzamento.COPIA} {avanzamento.FILE}")
                _metti_cifrato(origine, sorgente, destinazione, chiave, relativo, conti)
            else:
                _metti_in_chiaro(origine, sorgente, destinazione, chiave, relativo, conti)
        except RestaCifrato as errore:
            restano.append(errore.relativo)
        if al_passo is not None and numero % 500 == 0:
            al_passo(numero, len(tutti))
        if not _e_un_database(relativo):
            avanzamento.fatto(pesi.get(sorgente, 0))
    if restano:
        registro.avviso("forziere.non_spento", quanti=len(restano))
        raise ErroreOfficina(RESTANO_CIFRATI.format(quanti=len(restano), primo=restano[0]),
                             codice="restano_cifrati")
    (arrivo / (SEGNO if cifra else SEGNO_SPENTO)).write_text(
        "Questa cartella è pronta.\n", encoding="utf-8")
    _fsync_della_cartella(arrivo)
    return conti


class _Resta:

    def __init__(self, quanti: int):
        self.quanti = quanti

    def letti(self, byte: int) -> None:
        presi = min(byte, self.quanti)
        self.quanti -= presi
        avanzamento.fatto(presi)


def _pesi(origine: Path, tutti: list[Path], del_database: bytes | None) -> dict[Path, int]:
    pesi = {}
    for uno in tutti:
        relativo = uno.relative_to(origine).parts
        if _salta(relativo) or uno.is_symlink() or not uno.is_file():
            continue
        try:
            pesi[uno] = (motore.peso_pieno(uno, del_database) if _e_un_database(relativo)
                         else uno.stat().st_size)
        except (OSError, *motore.Error):
            pesi[uno] = 0
    return pesi


def _da_fare(origine: Path, pesi: dict[Path, int]) -> int:
    return sum(peso * (avanzamento.VOLTE_DI_UN_DATABASE
                       if _e_un_database(uno.relative_to(origine).parts) else 1)
               for uno, peso in pesi.items())


def _nome_del_database(sorgente: Path, riserve: list[Path]) -> str:
    if sorgente not in riserve:
        return avanzamento.DATABASE
    return avanzamento.RISERVA.format(numero=riserve.index(sorgente) + 1, quante=len(riserve))


def _rifai_il_collegamento(sorgente: Path, destinazione: Path) -> None:
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    verso = os.readlink(sorgente)
    try:
        os.symlink(verso, destinazione, target_is_directory=sorgente.is_dir())
    except OSError as errore:
        if not sorgente.is_file():
            raise ErroreOfficina(NON_TORNA) from errore
        shutil.copy2(sorgente, destinazione)


class RestaCifrato(ErroreOfficina):

    def __init__(self, relativo: tuple[str, ...]):
        super().__init__("/".join(relativo))
        self.relativo = "/".join(relativo)


def _metti_il_database(sorgente: Path, destinazione: Path, del_database: bytes, cifra: bool,
                       chiave: bytes, relativo: tuple[str, ...], conti: _Conti,
                       peso: int = 0, nome_chiaro: str = avanzamento.DATABASE) -> None:
    chiave_da, chiave_verso = (None, del_database) if cifra else (del_database, None)
    resta = _Resta(peso)
    try:
        avanzamento.di(f"{avanzamento.COPIA} {nome_chiaro}" if cifra else avanzamento.PREPARA)
        avanzamento.cresce(destinazione, peso)
        with in_anticipo.leggi(sorgente):
            motore.esporta(sorgente, destinazione, chiave_da, chiave_verso)
        avanzamento.fatto(peso)
        avanzamento.di(f"{avanzamento.CONTROLLA} {nome_chiaro}")
        with in_anticipo.leggi(sorgente, destinazione):
            conti.righe += motore.confronta(sorgente, chiave_da, destinazione, chiave_verso,
                                            resta.letti)
        avanzamento.fatto(resta.quanti)
        conti.database += 1
        return
    except (motore.Diversi, *motore.Error) as errore:
        for coda in ("", *COMPAGNI):
            Path(str(destinazione) + coda).unlink(missing_ok=True)
        if relativo == ("archivio.sqlite",):
            registro.avviso("forziere.database_non_passato", tipo=registro.tipo_di(errore))
            raise ErroreOfficina(NON_TORNA) from errore
        registro.avviso("forziere.copia_rovinata_tenuta_intera", tipo=registro.tipo_di(errore))
    if cifra:
        nome = "/".join(relativo)
        dati = sorgente.read_bytes()
        busta = destinazione.with_name(destinazione.name + BUSTA)
        _scrivi_verificato(busta, _busta(chiave, nome, dati),
                           lambda letti: _apri_la_busta(chiave, nome, letti) == dati)
        conti.buste += 1
    else:
        _solo_se_e_in_chiaro(sorgente, relativo)
        _metti_uguale(sorgente, destinazione)
        conti.uguali += 1


def _solo_se_e_in_chiaro(sorgente: Path, relativo: tuple[str, ...]) -> None:
    with open(sorgente, "rb") as dentro:
        testa = dentro.read(32)
    if _e_un_database(relativo):
        if testa and not testa.startswith(SQLITE):
            raise RestaCifrato(relativo)
        return
    if testa.startswith((cache_cifrata.FIRMA_DEL_FORZIERE, blocchi.DEL_FORZIERE,
                         originali_chiusi.FIRMA)):
        raise RestaCifrato(relativo)


def _metti_cifrato(origine: Path, sorgente: Path, destinazione: Path, chiave: bytes,
                   relativo: tuple[str, ...], conti: _Conti) -> None:
    if originali_chiusi.e_un_originale(relativo) and not originali_chiusi.e_cifrato(sorgente):
        nome = "/".join(relativo)
        originali_chiusi.cifra_verificato(
            sorgente, destinazione.with_name(destinazione.name + originali_chiusi.CODA),
            chiave, nome)
        conti.cifrati += 1
        return
    trovata = cache_cifrata.famiglia(origine, sorgente)
    if trovata is None:
        _metti_uguale(sorgente, destinazione)
        conti.uguali += 1
        return
    nome, uso = trovata
    figlia = cache_cifrata.chiave_del_forziere(forziere.figlia(chiave, forziere.FILE + uso))
    if uso == cache_cifrata.COPIE:
        with open(sorgente, "rb") as dentro:
            blocchi.scrivi_tutto(cache_cifrata.cifrato(destinazione), bytes(figlia), nome,
                                 iter(lambda: dentro.read(PEZZO), b""), blocchi.DEL_FORZIERE)
        conti.cifrati += 1
        return
    dati = sorgente.read_bytes()
    _scrivi_verificato(cache_cifrata.cifrato(destinazione),
                       cache_cifrata.cifra(figlia, nome, dati, uso),
                       lambda letti: cache_cifrata.decifra(figlia, nome, letti, uso) == dati)
    conti.cifrati += 1


def _metti_in_chiaro(origine: Path, sorgente: Path, destinazione: Path, chiave: bytes,
                     relativo: tuple[str, ...], conti: _Conti) -> None:
    nome_file = relativo[-1]
    if originali_chiusi.e_un_originale(relativo) and nome_file.endswith(originali_chiusi.CODA):
        _apri_l_originale(sorgente, destinazione, chiave, relativo, conti)
        return
    if nome_file.endswith(BUSTA) and _e_un_database(
            (*relativo[:-1], nome_file[:-len(BUSTA)])):
        nome = "/".join((*relativo[:-1], nome_file[:-len(BUSTA)]))
        dati = _apri_la_busta(chiave, nome, sorgente.read_bytes())
        if dati is not None:
            chiaro = destinazione.with_name(nome_file[:-len(BUSTA)])
            _scrivi_verificato(chiaro, dati, lambda letti: letti == dati)
            conti.buste += 1
            return
    if nome_file.endswith(cache_cifrata.CODA):
        chiaro_sorgente = sorgente.with_name(nome_file[:-len(cache_cifrata.CODA)])
        trovata = cache_cifrata.famiglia(origine, chiaro_sorgente)
        if trovata is not None and blocchi.firma_di(sorgente) == blocchi.DEL_FORZIERE:
            _apri_i_blocchi(sorgente, destinazione.with_name(chiaro_sorgente.name), chiave,
                            trovata, relativo)
            conti.cifrati += 1
            return
        blob = sorgente.read_bytes()
        if trovata is not None and blob.startswith(cache_cifrata.FIRMA_DEL_FORZIERE):
            nome, uso = trovata
            figlia = cache_cifrata.chiave_del_forziere(forziere.figlia(chiave, forziere.FILE + uso))
            dati = cache_cifrata.decifra(figlia, nome, blob, uso)
            if dati is not None:
                chiaro = destinazione.with_name(chiaro_sorgente.name)
                _scrivi_verificato(chiaro, dati, lambda letti: letti == dati)
                conti.cifrati += 1
                return
            registro.avviso("forziere.file_cifrato_rovinato_tenuto")
    _solo_se_e_in_chiaro(sorgente, relativo)
    _metti_uguale(sorgente, destinazione)
    conti.uguali += 1


def _apri_i_blocchi(sorgente: Path, chiaro: Path, chiave: bytes, trovata: tuple[str, str],
                    relativo: tuple[str, ...]) -> None:
    nome, uso = trovata
    figlia = forziere.figlia(chiave, forziere.FILE + uso)
    calcolo = hashlib.sha256()
    try:
        with blocchi.FileCifrato(sorgente, figlia, nome) as dentro, open(chiaro, "wb") as fuori:
            while pezzo := dentro.read(PEZZO):
                calcolo.update(pezzo)
                fuori.write(pezzo)
            fuori.flush()
            os.fsync(fuori.fileno())
    except OSError as errore:
        if str(blocchi.NON_SI_LEGGE) not in str(errore):
            raise
        raise RestaCifrato(relativo) from errore
    if originali_chiusi.impronta_del_chiaro(chiaro) != calcolo.hexdigest():
        raise ErroreOfficina(NON_TORNA)


def _apri_l_originale(sorgente: Path, destinazione: Path, chiave: bytes,
                      relativo: tuple[str, ...], conti: _Conti) -> None:
    coda = len(originali_chiusi.CODA)
    chiaro = destinazione.with_name(relativo[-1][:-coda])
    if sorgente.with_name(chiaro.name).exists() or chiaro.exists():
        chiaro = originali_chiusi.nome_libero(chiaro)
    try:
        originali_chiusi.decifra_verificato(
            sorgente, chiaro, chiave, "/".join((*relativo[:-1], relativo[-1][:-coda])))
    except ErroreOfficina as errore:
        raise RestaCifrato(relativo) from errore
    conti.cifrati += 1


def _passo(testo: str) -> None:
    from officina.archivio import apertura

    apertura.passo(testo)


def _al_passo(prefisso: str):
    def avanti(numero: int, quanti: int) -> None:
        _passo(f"{prefisso}: {numero} di {quanti}")
    return avanti


def _costruisci_o_butta(cassa, chiave: bytes, cifra: bool, testo: str) -> _Conti:
    _butta_il_cantiere(cassa)
    try:
        return costruisci(cassa.cartella, _cantiere(cassa), chiave, cifra, _al_passo(testo))
    except BaseException:
        _butta_il_cantiere(cassa)
        raise
    finally:
        avanzamento.finisci()


def accendi(cassa, password: str) -> None:
    motore.serve_la_cifratura()
    togli_il_cestino(cassa)
    chiave = secrets.token_bytes(motore.LUNGHEZZA_CHIAVE)
    try:
        conti = _costruisci_o_butta(cassa, chiave, True, "Cifro l'archivio")
        _scrivi_la_testa(cassa, password, chiave, _testa_nuova(cassa))
        _scrivi_sicuro(_cantiere(cassa) / TESTA_DI_RISERVA, _testa_nuova(cassa).read_bytes())
    except OSError as errore:
        _butta_il_cantiere(cassa)
        raise ErroreOfficina(forziere.perche(errore)) from errore
    _scambia(cassa, ACCENDI)
    registro.evento("forziere.cifrato_sempre", righe=conti.righe, file=conti.cifrati,
                    uguali=conti.uguali)


def _annulla_lo_scambio(cassa) -> bool:
    cestino, cantiere = forziere._cestino(cassa.cartella), _cantiere(cassa)
    da_parte = None
    if cassa.cartella.exists() and cestino.exists():
        if not cantiere.exists():
            _rinomina(cassa.cartella, cantiere)
        elif not _ha_l_archivio(cassa.cartella):
            da_parte = _metti_da_parte(cassa, cassa.cartella)
    if not cassa.cartella.exists() and cestino.exists():
        _rinomina(cestino, cassa.cartella)
        _fsync_della_cartella(cassa.cartella.parent)
    if not cassa.cartella.exists():
        return False
    _butta_il_cantiere(cassa)
    _riprovando(_togli_se_c_e, _giornale(cassa))
    if da_parte is not None:
        _riporta_il_registro(cassa, da_parte)
    return True


def c_e_da_sistemare(cassa) -> bool:
    return (scambio_in_sospeso(cassa) or _solo_nel_cestino(cassa) or _cantiere(cassa).exists()
            or _testa_nuova(cassa).exists()
            or (not cassa.acceso and (cassa.cartella / SEGNO).exists()))


def passa_al_cifrato_sempre(cassa, password: str) -> None:
    forziere._solo_la_password(cassa.file, password)
    if not (cassa.cartella / forziere.MARCATORE_APERTO).exists():
        _tira_fuori_il_vecchio(cassa, password)
    elif not (cassa.cartella / cassa.posizione.database.name).is_file():
        cassa._metti_da_parte_gli_avanzi(password)
        (cassa.cartella / forziere.MARCATORE_APERTO).unlink(missing_ok=True)
        _tira_fuori_il_vecchio(cassa, password)
    else:
        registro.avviso("forziere.era_rimasto_aperto")
    chiave = secrets.token_bytes(motore.LUNGHEZZA_CHIAVE)
    try:
        conti = _costruisci_o_butta(cassa, chiave, True, "Passo all'archivio sempre cifrato")
        _scrivi_la_testa(cassa, password, chiave, _testa_nuova(cassa))
        _scrivi_sicuro(_cantiere(cassa) / TESTA_DI_RISERVA, _testa_nuova(cassa).read_bytes())
        _copia_il_vecchio(cassa)
    except (OSError, ErroreOfficina) as errore:
        _butta_il_cantiere(cassa)
        registro.avviso("forziere.passaggio_rimandato", tipo=registro.tipo_di(errore))
        registro.evento("forziere.aperto")
        return
    try:
        _scambia(cassa, PASSA)
    except ScambioSospeso:
        raise
    except ErroreOfficina as errore:
        registro.avviso("forziere.passaggio_rimandato", tipo=registro.tipo_di(errore))
        registro.evento("forziere.aperto")
        return
    forziere.tieni_la_chiave(cassa.cartella, chiave, password, cassa.file)
    registro.evento("forziere.passato_al_cifrato_sempre", righe=conti.righe,
                    file=conti.cifrati, uguali=conti.uguali)


def _tira_fuori_il_vecchio(cassa, password: str) -> None:
    togli_il_cestino(cassa)
    _passo("Apro il forziere")
    forziere._leggi(cassa.file, cassa.cartella, password)
    (cassa.cartella / forziere.MARCATORE_APERTO).write_text(
        "Questo archivio è aperto. Il file sparisce quando si richiude.\n", encoding="utf-8")


def _copia_il_vecchio(cassa) -> None:
    arrivo = vecchio(cassa)
    provvisorio = arrivo.with_name(arrivo.name + ".tmp")
    provvisorio.unlink(missing_ok=True)
    try:
        try:
            os.link(cassa.file, provvisorio)
        except OSError:
            shutil.copyfile(cassa.file, provvisorio)
        with open(provvisorio, "rb+") as file:
            os.fsync(file.fileno())
        os.replace(provvisorio, arrivo)
    finally:
        provvisorio.unlink(missing_ok=True)


def spegni(cassa, password: str) -> None:
    motore.serve_la_cifratura()
    corpo = _la_testa(cassa)
    chiave = apri_la_busta(cassa.file, password, corpo)
    _controlla_il_database(cassa, chiave)
    _richiudi_gli_avanzi(cassa, chiave)
    togli_il_cestino(cassa)
    try:
        cassetto.riapri_tutto(cassa.posizione,
                              forziere.figlia(chiave, forziere.FILE + cassetto.USO))
        _costruisci_o_butta(cassa, chiave, False, "Tolgo la cifratura")
    except OSError as errore:
        raise ErroreOfficina(forziere.perche(errore)) from errore
    _scambia(cassa, SPEGNI)
    forziere.dimentica_la_chiave(cassa.cartella)
    vecchio(cassa).unlink(missing_ok=True)
