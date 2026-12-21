from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import time
from pathlib import Path

from officina import forziere, registro
from officina.archivio import motore
from officina.errori import ErroreOfficina
from officina.sicuro import cache_cifrata, originali_chiusi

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
CIFRA = "AES-256-GCM"
SALE = 16
NUMERO = 12
ACCENDI = "accendi"
PASSA = "passa"
SPEGNI = "spegni"

ROVINATO = (
    "L'inizio del forziere è rovinato e non c'è una copia buona accanto. Non "
    "tocco niente. Se hai una copia esterna (regola 42), è il momento di usarla.")
NON_SI_LEGGE = (
    "La password è giusta, ma il database dell'archivio non si legge con la sua "
    "chiave: il file è rovinato. Non ho toccato niente. Nelle Impostazioni, alla "
    "voce delle copie, puoi rimettere una copia di sicurezza.")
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


def _testa_buona(file: Path) -> dict | None:
    try:
        return leggi_la_testa(file.read_bytes())
    except (OSError, ErroreOfficina):
        return None


def _riserva(cassa) -> Path:
    return cassa.cartella / TESTA_DI_RISERVA


def _la_testa(cassa) -> dict:
    try:
        dati = cassa.file.read_bytes()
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
        corpo = leggi_la_testa(file.read_bytes())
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
        return
    try:
        prova = motore.connetti(database, forziere.figlia(chiave, forziere.DATABASE),
                                isolation_level=None)
    except motore.Error as errore:
        raise ErroreOfficina(NON_SI_LEGGE) from errore
    try:
        motore.si_legge(prova)
    except motore.Error as errore:
        raise ErroreOfficina(NON_SI_LEGGE) from errore
    finally:
        prova.close()


def apri(cassa, password: str) -> None:
    forziere._togli(forziere._cestino(cassa.cartella))
    corpo = _la_testa(cassa)
    chiave = apri_la_busta(cassa.file, password, corpo)
    _controlla_il_database(cassa, chiave)
    forziere.tieni_la_chiave(cassa.cartella, chiave, password, cassa.file)
    _apri_gli_originali(cassa, chiave)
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


def _apri_gli_originali(cassa, chiave: bytes) -> None:
    if not cassa.cartella.is_dir():
        return
    _passo("Apro gli originali arrivati dal portatile")
    quanti = originali_chiusi.apri(cassa.cartella, chiave)
    if quanti:
        registro.evento("forziere.originali_aperti", quanti=quanti)


def _chiudi_gli_originali(cassa, chiave: bytes) -> None:
    if not cassa.cartella.is_dir():
        return
    quanti = originali_chiusi.chiudi(cassa.cartella, chiave)
    if quanti:
        registro.evento("forziere.originali_chiusi", quanti=quanti)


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


def _leggi_il_giornale(cassa) -> str | None:
    try:
        scritto = json.loads(_giornale(cassa).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return "?"
    cosa = scritto.get("cosa") if isinstance(scritto, dict) else None
    return cosa if cosa in (ACCENDI, PASSA, SPEGNI) else "?"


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
    _scrivi_il_giornale(cassa, cosa)
    _completa_lo_scambio(cassa, cosa)


def _completa_lo_scambio(cassa, cosa: str) -> None:
    cantiere = _cantiere(cassa)
    cestino = forziere._cestino(cassa.cartella)
    if cantiere.exists():
        if cassa.cartella.exists():
            _rinomina(cassa.cartella, cestino)
        _rinomina(cantiere, cassa.cartella)
        _fsync_della_cartella(cassa.cartella.parent)
    if cosa == SPEGNI:
        cassa.file.unlink(missing_ok=True)
        _testa_nuova(cassa).unlink(missing_ok=True)
    elif _testa_nuova(cassa).exists():
        os.replace(_testa_nuova(cassa), cassa.file)
    _fsync_della_cartella(cassa.cartella.parent)
    _giornale(cassa).unlink(missing_ok=True)
    forziere._togli(cestino)


def finisci_un_lavoro_interrotto(cassa) -> None:
    cosa = _leggi_il_giornale(cassa)
    cantiere = _cantiere(cassa)
    if cosa in (ACCENDI, PASSA, SPEGNI):
        senza_testa = (cosa != SPEGNI and not _testa_nuova(cassa).exists()
                       and cassa.versione != forziere.VERSIONE_SEMPRE)
        if cantiere.exists() and (senza_testa or not _cantiere_finito(cantiere, cosa)):
            _annulla_lo_scambio(cassa)
            _butta_il_cantiere(cassa)
            _giornale(cassa).unlink(missing_ok=True)
            registro.avviso("forziere.scambio_annullato", cosa=registro.Parola(cosa))
        else:
            registro.avviso("forziere.scambio_ripreso", cosa=registro.Parola(cosa))
            _completa_lo_scambio(cassa, cosa)
        return
    if cosa == "?":
        registro.avviso("forziere.giornale_illeggibile")
        return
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
    return ".in-arrivo" in nome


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
    del_database = forziere.figlia(chiave, forziere.DATABASE)
    arrivo.mkdir(parents=True)
    tutti = sorted(origine.rglob("*"))
    for numero, sorgente in enumerate(tutti, start=1):
        relativo = sorgente.relative_to(origine).parts
        if _salta(relativo) or sorgente.is_symlink():
            continue
        destinazione = arrivo.joinpath(*relativo)
        if sorgente.is_dir():
            destinazione.mkdir(parents=True, exist_ok=True)
            continue
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        if _e_un_database(relativo):
            _metti_il_database(sorgente, destinazione, del_database, cifra, chiave,
                               relativo, conti)
        elif cifra:
            _metti_cifrato(origine, sorgente, destinazione, chiave, relativo, conti)
        else:
            _metti_in_chiaro(origine, sorgente, destinazione, chiave, relativo, conti)
        if al_passo is not None and numero % 500 == 0:
            al_passo(numero, len(tutti))
    (arrivo / (SEGNO if cifra else SEGNO_SPENTO)).write_text(
        "Questa cartella è pronta.\n", encoding="utf-8")
    _fsync_della_cartella(arrivo)
    return conti


def _metti_il_database(sorgente: Path, destinazione: Path, del_database: bytes, cifra: bool,
                       chiave: bytes, relativo: tuple[str, ...], conti: _Conti) -> None:
    chiave_da, chiave_verso = (None, del_database) if cifra else (del_database, None)
    try:
        motore.esporta(sorgente, destinazione, chiave_da, chiave_verso)
        conti.righe += motore.confronta(sorgente, chiave_da, destinazione, chiave_verso)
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
        _metti_uguale(sorgente, destinazione)
        conti.uguali += 1


def _metti_cifrato(origine: Path, sorgente: Path, destinazione: Path, chiave: bytes,
                   relativo: tuple[str, ...], conti: _Conti) -> None:
    trovata = cache_cifrata.famiglia(origine, sorgente)
    if trovata is None:
        _metti_uguale(sorgente, destinazione)
        conti.uguali += 1
        return
    nome, uso = trovata
    figlia = cache_cifrata.chiave_del_forziere(forziere.figlia(chiave, forziere.FILE + uso))
    dati = sorgente.read_bytes()
    _scrivi_verificato(cache_cifrata.cifrato(destinazione),
                       cache_cifrata.cifra(figlia, nome, dati, uso),
                       lambda letti: cache_cifrata.decifra(figlia, nome, letti, uso) == dati)
    conti.cifrati += 1


def _metti_in_chiaro(origine: Path, sorgente: Path, destinazione: Path, chiave: bytes,
                     relativo: tuple[str, ...], conti: _Conti) -> None:
    nome_file = relativo[-1]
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
    _metti_uguale(sorgente, destinazione)
    conti.uguali += 1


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


def accendi(cassa, password: str) -> None:
    motore.serve_la_cifratura()
    forziere._togli(forziere._cestino(cassa.cartella))
    chiave = secrets.token_bytes(motore.LUNGHEZZA_CHIAVE)
    try:
        conti = _costruisci_o_butta(cassa, chiave, True, "Cifro l'archivio")
        _scrivi_la_testa(cassa, password, chiave, _testa_nuova(cassa))
        _scrivi_sicuro(_cantiere(cassa) / TESTA_DI_RISERVA, _testa_nuova(cassa).read_bytes())
    except OSError as errore:
        _butta_il_cantiere(cassa)
        raise ErroreOfficina(forziere.perche(errore)) from errore
    try:
        _scambia(cassa, ACCENDI)
    except OSError as errore:
        _annulla_lo_scambio(cassa)
        raise ErroreOfficina(forziere.perche(errore)) from errore
    _chiudi_gli_originali(cassa, chiave)
    registro.evento("forziere.cifrato_sempre", righe=conti.righe, file=conti.cifrati,
                    uguali=conti.uguali)


def _annulla_lo_scambio(cassa) -> None:
    cestino = forziere._cestino(cassa.cartella)
    if not cassa.cartella.exists() and cestino.exists() and _cantiere(cassa).exists():
        _rinomina(cestino, cassa.cartella)
    if _cantiere(cassa).exists() and cassa.cartella.exists():
        _butta_il_cantiere(cassa)
        _giornale(cassa).unlink(missing_ok=True)


def c_e_da_sistemare(cassa) -> bool:
    return (_giornale(cassa).exists() or _cantiere(cassa).exists()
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
    except OSError as errore:
        _annulla_lo_scambio(cassa)
        registro.avviso("forziere.passaggio_rimandato", **forziere._motivo(errore))
        registro.evento("forziere.aperto")
        return
    forziere.tieni_la_chiave(cassa.cartella, chiave, password, cassa.file)
    registro.evento("forziere.passato_al_cifrato_sempre", righe=conti.righe,
                    file=conti.cifrati, uguali=conti.uguali)


def _tira_fuori_il_vecchio(cassa, password: str) -> None:
    forziere._togli(forziere._cestino(cassa.cartella))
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
    forziere._togli(forziere._cestino(cassa.cartella))
    _apri_gli_originali(cassa, chiave)
    try:
        _costruisci_o_butta(cassa, chiave, False, "Tolgo la cifratura")
    except OSError as errore:
        raise ErroreOfficina(forziere.perche(errore)) from errore
    try:
        _scambia(cassa, SPEGNI)
    except OSError as errore:
        _annulla_lo_scambio(cassa)
        raise ErroreOfficina(forziere.perche(errore)) from errore
    forziere.dimentica_la_chiave(cassa.cartella)
    vecchio(cassa).unlink(missing_ok=True)
