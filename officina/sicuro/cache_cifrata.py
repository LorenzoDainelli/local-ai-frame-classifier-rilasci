from __future__ import annotations

import os
import secrets
import threading
import time
import weakref
from collections import OrderedDict
from pathlib import Path

from officina import registro

SPENTA = "spenta"
APERTA = "aperta"
CHIUSA = "chiusa"
CODA = ".sicuro"
FIRMA = b"OFCC1"
FIRMA_DEL_FORZIERE = b"OFCF1"
NONCE = 12
USO = "cache delle miniature"
AIUTI = "foto di aiuto"
STANZE = "stanze 3D"
SUPERFICI = "superfici delle persone"
PROFILI = "foto profilo"
CODE_DEI_PROFILI = (".jpg", ".jpeg", ".png", ".heic", ".heif")
RICONTROLLO = 2.0

_serratura = threading.Lock()
_chiavi: dict[str, tuple] = {}
_c_e: dict[str, tuple[float, bool]] = {}
PESO_DELLE_DECIFRATE = 64 * 1024 * 1024
_decifrate: OrderedDict[str, tuple[bytes, str, tuple, bytes]] = OrderedDict()
_peso_decifrate = 0


def cifrato(percorso: Path) -> Path:
    return percorso.with_name(percorso.name + CODA)


def _aead():
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    return AESGCM


class ChiaveDelForziere(bytes):
    sicuro: bytes | None = None


def chiave_del_forziere(chiave: bytes, sicuro: bytes | None = None) -> ChiaveDelForziere:
    nuova = ChiaveDelForziere(chiave)
    nuova.sicuro = sicuro
    return nuova


def cifra(chiave: bytes, nome: str, dati: bytes, uso: str = USO) -> bytes:
    numero = secrets.token_bytes(NONCE)
    firma = FIRMA_DEL_FORZIERE if isinstance(chiave, ChiaveDelForziere) else FIRMA
    return firma + numero + _aead()(bytes(chiave)).encrypt(numero, bytes(dati),
                                                           _aad(nome, uso))


def _chiave_giusta(chiave: bytes, blob: bytes) -> bytes | None:
    if blob.startswith(FIRMA_DEL_FORZIERE):
        return chiave if isinstance(chiave, ChiaveDelForziere) else None
    if blob.startswith(FIRMA):
        return chiave.sicuro if isinstance(chiave, ChiaveDelForziere) else chiave
    return None


def si_puo_aprire(chiave: bytes, blob: bytes) -> bool:
    return blob.startswith((FIRMA, FIRMA_DEL_FORZIERE)) and _chiave_giusta(chiave, blob) is not None


def decifra(chiave: bytes, nome: str, blob: bytes, uso: str = USO) -> bytes | None:
    from cryptography.exceptions import InvalidTag

    giusta = _chiave_giusta(chiave, blob)
    if giusta is None or len(blob) < len(FIRMA) + NONCE + 16:
        return None
    inizio = len(FIRMA)
    numero = blob[inizio:inizio + NONCE]
    try:
        return _aead()(bytes(giusta)).decrypt(numero, blob[inizio + NONCE:], _aad(nome, uso))
    except InvalidTag:
        return None


def _aad(nome: str, uso: str = USO) -> bytes:
    nome = nome.replace("\\", "/").encode("utf-8")
    if uso == USO:
        return b"officina-miniatura\x00" + nome
    return b"officina-" + uso.encode("utf-8") + b"\x00" + nome


def _chiave_di(apertura, uso: str = USO) -> bytes:
    with _serratura:
        legata, chiave = _chiavi.get(uso, (None, None))
        if legata is not None and legata() is apertura:
            return chiave
        chiave = apertura.chiave.per(uso)
        _chiavi[uso] = (weakref.ref(apertura), chiave)
        return chiave


def _archivio_esiste(dove) -> bool:
    from officina.programma import archivio_sicuro

    chiave = str(dove.radice)
    adesso = time.monotonic()
    with _serratura:
        visto = _c_e.get(chiave)
    if visto is not None and (visto[1] or adesso - visto[0] < RICONTROLLO):
        return visto[1]
    try:
        c_e = archivio_sicuro.c_e(dove)
    except Exception:
        c_e = True
    with _serratura:
        _c_e[chiave] = (adesso, c_e)
    return c_e


def dimentica() -> None:
    with _serratura:
        _chiavi.clear()
        _c_e.clear()
    dimentica_le_decifrate()


def dimentica_le_chiavi() -> None:
    with _serratura:
        _chiavi.clear()
    dimentica_le_decifrate()


def dimentica_le_decifrate(percorso: Path | None = None) -> None:
    global _peso_decifrate
    with _serratura:
        if percorso is None:
            _decifrate.clear()
            _peso_decifrate = 0
            return
        tolta = _decifrate.pop(str(percorso), None)
        if tolta is not None:
            _peso_decifrate -= len(tolta[3])


def _impronta_sul_disco(sicuro: Path) -> tuple | None:
    try:
        visto = sicuro.stat()
    except OSError:
        return None
    return visto.st_size, visto.st_mtime_ns, visto.st_ino


def _gia_decifrata(percorso: Path, nome: str, chiave: bytes,
                   sul_disco: tuple | None) -> bytes | None:
    if sul_disco is None:
        return None
    with _serratura:
        trovata = _decifrate.get(str(percorso))
        if trovata is None or trovata[:3] != (chiave, nome, sul_disco):
            return None
        _decifrate.move_to_end(str(percorso))
        return trovata[3]


def _tieni_decifrata(percorso: Path, nome: str, chiave: bytes, sul_disco: tuple | None,
                     dati: bytes) -> None:
    global _peso_decifrate
    if sul_disco is None or len(dati) > PESO_DELLE_DECIFRATE:
        return
    with _serratura:
        vecchia = _decifrate.pop(str(percorso), None)
        if vecchia is not None:
            _peso_decifrate -= len(vecchia[3])
        _decifrate[str(percorso)] = (chiave, nome, sul_disco, bytes(dati))
        _peso_decifrate += len(dati)
        while _peso_decifrate > PESO_DELLE_DECIFRATE:
            _, (_, _, _, tolta) = _decifrate.popitem(last=False)
            _peso_decifrate -= len(tolta)


def _vero(dove) -> bool:
    from officina.impostazioni import REALE

    return getattr(dove, "nome", None) == REALE


def _chiave_del_sicuro(uso: str) -> bytes | None:
    from officina.sicuro import servizio as modulo
    from officina.sicuro import sportello

    if sportello.qui() is not None:
        return None
    servizio = modulo.attuale()
    apertura = servizio.apertura if servizio is not None else None
    return None if apertura is None else _chiave_di(apertura, uso)


def stato(dove, uso: str = USO) -> tuple[str, bytes | None]:
    from officina import forziere
    from officina.sicuro import servizio as modulo
    from officina.sicuro import sportello

    del_forziere = forziere.chiave_dei_file(dove, uso)
    if del_forziere is not None:
        sicuro = _chiave_del_sicuro(uso) if _vero(dove) else None
        return APERTA, chiave_del_forziere(del_forziere, sicuro)
    if forziere.chiuso_a_chiave(dove):
        return CHIUSA, None
    if not _vero(dove):
        return SPENTA, None
    if sportello.qui() is None:
        servizio = modulo.attuale()
        apertura = servizio.apertura if servizio is not None else None
        if apertura is not None:
            return APERTA, _chiave_di(apertura, uso)
        if _chiavi:
            dimentica_le_chiavi()
    if _archivio_esiste(dove):
        return CHIUSA, None
    return SPENTA, None


def scrivi(percorso: Path, nome: str, dati: bytes, chiave: bytes, uso: str = USO) -> Path:
    destinazione = cifrato(percorso)
    destinazione.parent.mkdir(parents=True, exist_ok=True)
    temporaneo = destinazione.with_name(
        f"{destinazione.name}.{secrets.token_hex(4)}.parziale")
    try:
        temporaneo.write_bytes(cifra(chiave, nome, dati, uso))
        if decifra(chiave, nome, temporaneo.read_bytes(), uso) != bytes(dati):
            raise OSError("la copia cifrata non si rilegge uguale")
        os.replace(temporaneo, destinazione)
    except BaseException:
        temporaneo.unlink(missing_ok=True)
        raise
    percorso.unlink(missing_ok=True)
    dimentica_le_decifrate(percorso)
    return destinazione


def leggi(percorso: Path, nome: str, chiave: bytes, uso: str = USO,
          butta_se_rovinata: bool = True) -> bytes | None:
    sicuro = cifrato(percorso)
    if uso != USO:
        return _leggi_dal_disco(percorso, sicuro, nome, chiave, uso, butta_se_rovinata)
    prima = _impronta_sul_disco(sicuro)
    gia = _gia_decifrata(percorso, nome, chiave, prima)
    if gia is not None:
        return gia
    dati = _leggi_dal_disco(percorso, sicuro, nome, chiave, uso, butta_se_rovinata)
    dopo = _impronta_sul_disco(sicuro)
    if dati is not None and prima is not None and prima == dopo:
        _tieni_decifrata(percorso, nome, chiave, dopo, dati)
    return dati


def _leggi_dal_disco(percorso: Path, sicuro: Path, nome: str, chiave: bytes, uso: str,
                     butta_se_rovinata: bool) -> bytes | None:
    try:
        blob = sicuro.read_bytes()
    except FileNotFoundError:
        blob = None
    except OSError:
        return None
    if blob is not None:
        dati = decifra(chiave, nome, blob, uso)
        if dati is None:
            if not si_puo_aprire(chiave, blob):
                return None
            registro.avviso("miniature.cifrata_rovinata", uso=uso)
            if butta_se_rovinata:
                sicuro.unlink(missing_ok=True)
        elif isinstance(chiave, ChiaveDelForziere) and not blob.startswith(FIRMA_DEL_FORZIERE):
            _ricifra_col_forziere(percorso, nome, dati, chiave, uso)
        return dati
    try:
        dati = percorso.read_bytes()
    except OSError:
        return None
    try:
        scrivi(percorso, nome, dati, chiave, uso)
    except OSError as guasto:
        registro.avviso("miniature.cifratura_rimandata", uso=uso,
                        **registro.dove_si_e_rotto(guasto))
    return dati


def _ricifra_col_forziere(percorso: Path, nome: str, dati: bytes, chiave: bytes,
                          uso: str) -> None:
    try:
        scrivi(percorso, nome, dati, chiave, uso)
    except OSError as guasto:
        registro.avviso("miniature.cifratura_rimandata", uso=uso,
                        **registro.dove_si_e_rotto(guasto))


def famiglia(radice: Path, percorso: Path) -> tuple[str, str] | None:
    try:
        pezzi = Path(percorso).relative_to(radice).parts
    except ValueError:
        return None
    nome = pezzi[-1] if pezzi else ""
    if (not pezzi or nome.endswith((CODA, ".tmp", ".parziale")) or ".parziale." in nome):
        return None
    coda = Path(nome).suffix.lower()
    if pezzi[0] == "miniature" and len(pezzi) == 3:
        relativo = "/".join(pezzi[1:])
        if len(pezzi[1]) == 2 and coda in SOLO_MINIATURE:
            return relativo, USO
        if (len(pezzi[1]) == 2 or pezzi[1] in CON_LE_COPIE) and coda == ".mp4":
            return relativo, COPIE
        if pezzi[1] == SAGOME and coda == ".pacco":
            return nome, USO_DELLE_SAGOME
        return None
    if len(pezzi) != 2:
        return None
    if pezzi[0] == "aiuti" and coda in SOLO_MINIATURE:
        return nome, AIUTI
    if pezzi[0] == "stanze" and coda == ".npz":
        return nome, STANZE
    if pezzi[0] == "superfici" and coda == ".npz":
        return nome, SUPERFICI
    if pezzi[0] == "profili" and coda in CODE_DEI_PROFILI:
        return nome, PROFILI
    return None


SAGOME = "sagome"
USO_DELLE_SAGOME = "fotogrammi delle sagome"


def c_e(percorso: Path) -> bool:
    return percorso.exists() or cifrato(percorso).exists()


def butta(percorso: Path) -> None:
    dimentica_le_decifrate(percorso)
    for uno in (percorso, cifrato(percorso)):
        try:
            uno.unlink(missing_ok=True)
        except OSError:
            pass


CON_LE_COPIE = ("revisione", "revisione-ritocco")
SOLO_MINIATURE = frozenset({".avif", ".jpg", ".jpeg", ".png", ".webp"})
OGNI = 64
RIPOSO = 0.02
_in_corso = threading.Lock()


def _da_cifrare(cartella: Path):
    try:
        sotto = sorted(cartella.iterdir())
    except OSError:
        return
    for gruppo in sotto:
        if not gruppo.is_dir() or len(gruppo.name) != 2:
            continue
        try:
            dentro = sorted(gruppo.iterdir())
        except OSError:
            continue
        for percorso in dentro:
            if percorso.suffix.lower() in SOLO_MINIATURE and percorso.is_file():
                yield percorso


def _aiuti_da_cifrare(cartella: Path, code=SOLO_MINIATURE):
    try:
        dentro = sorted(cartella.iterdir())
    except OSError:
        return
    for percorso in dentro:
        if (percorso.suffix.lower() in code and percorso.is_file()
                and not percorso.name.endswith((CODA, ".tmp", ".parziale"))
                and ".parziale." not in percorso.name):
            yield percorso


def _tutte(archivio):
    miniature = Path(archivio.dove.miniature)
    for percorso in _da_cifrare(miniature):
        yield percorso, percorso.relative_to(miniature).as_posix(), USO
    for percorso in _aiuti_da_cifrare(Path(archivio.dove.aiuti)):
        yield percorso, percorso.name, AIUTI
    for cartella, uso in ((archivio.dove.stanze, STANZE),
                          (archivio.dove.superfici, SUPERFICI)):
        for percorso in _aiuti_da_cifrare(Path(cartella), (".npz",)):
            yield percorso, percorso.name, uso
    for percorso in _aiuti_da_cifrare(Path(archivio.dove.profili), CODE_DEI_PROFILI):
        yield percorso, percorso.name, PROFILI
    for percorso in _copie_da_cifrare(miniature):
        yield percorso, percorso.relative_to(miniature).as_posix(), COPIE


def _copie_da_cifrare(miniature: Path):
    try:
        sotto = sorted(miniature.iterdir())
    except OSError:
        return
    for cartella in sotto:
        if not cartella.is_dir() or cartella.is_symlink():
            continue
        if len(cartella.name) != 2 and cartella.name not in CON_LE_COPIE:
            continue
        for percorso in _aiuti_da_cifrare(cartella, (".mp4",)):
            yield percorso


def cifra_le_vecchie(archivio) -> int:
    if not _in_corso.acquire(blocking=False):
        return 0
    fatte = 0
    try:
        for percorso, nome, uso in _tutte(archivio):
            stato_ora, chiave = stato(archivio.dove, uso)
            if stato_ora != APERTA:
                break
            try:
                dati = percorso.read_bytes()
                scrivi(percorso, nome, dati, chiave, uso)
            except OSError:
                continue
            fatte += 1
            if fatte % OGNI == 0:
                time.sleep(RIPOSO)
    finally:
        _in_corso.release()
    if fatte:
        registro.evento("miniature.cifrate", quante=fatte)
    return fatte


def in_sottofondo(archivio) -> threading.Thread:
    def gira() -> None:
        try:
            cifra_le_vecchie(archivio)
        except Exception as guasto:
            registro.errore("miniature.cifratura_ferma", **registro.dove_si_e_rotto(guasto))

    filo = threading.Thread(target=gira, name="miniature-cifrate", daemon=True)
    filo.start()
    return filo


def scrivi_file(dove, uso: str, percorso: Path, dati: bytes) -> Path:
    from officina.sicuro import dall_archivio

    stato_ora, chiave = stato(dove, uso)
    if stato_ora == CHIUSA:
        raise dall_archivio.da_rifare(dall_archivio.CHIUSO_ADESSO)
    if stato_ora == APERTA:
        return scrivi(percorso, percorso.name, dati, chiave, uso)
    percorso.parent.mkdir(parents=True, exist_ok=True)
    temporaneo = percorso.with_name(f"{percorso.name}.{secrets.token_hex(4)}.tmp")
    temporaneo.write_bytes(dati)
    os.replace(temporaneo, percorso)
    cifrato(percorso).unlink(missing_ok=True)
    return percorso


def leggi_file(dove, uso: str, percorso: Path) -> bytes:
    stato_ora, chiave = stato(dove, uso)
    if stato_ora == SPENTA:
        return percorso.read_bytes()
    if stato_ora == CHIUSA:
        raise FileNotFoundError("archivio sicuro chiuso")
    dati = leggi(percorso, percorso.name, chiave, uso, butta_se_rovinata=False)
    if dati is None:
        raise FileNotFoundError("non si legge")
    return dati


COPIE = "copie dei video"
_si_apre = threading.Lock()
APERTE = "aperte"


def copie_cifrate(dove) -> bool:
    return stato(dove, COPIE)[0] != SPENTA


def copie_aperte(dove) -> bool:
    return stato(dove, COPIE)[0] == APERTA


def _nome_copia(dove, percorso: Path) -> str:
    try:
        return Path(percorso).relative_to(Path(dove.miniature)).as_posix()
    except ValueError:
        return Path(percorso).name


def copia_aperta_in(dove, percorso: Path) -> Path:
    piatto = _nome_copia(dove, percorso).replace("/", "_")
    return Path(dove.miniature) / "di_passaggio" / APERTE / piatto


def copia_c_e(dove, percorso: Path) -> bool:
    stato_ora, _ = stato(dove, COPIE)
    if stato_ora == SPENTA:
        return Path(percorso).is_file()
    if stato_ora == CHIUSA:
        return False
    return (cifrato(percorso).is_file() or Path(percorso).is_file()
            or copia_aperta_in(dove, percorso).is_file())


def copia_da_guardare(dove, percorso: Path) -> Path | None:
    percorso = Path(percorso)
    stato_ora, chiave = stato(dove, COPIE)
    if stato_ora == SPENTA:
        return percorso if percorso.is_file() else None
    if stato_ora == CHIUSA:
        return None
    aperta = copia_aperta_in(dove, percorso)
    if aperta.is_file():
        return aperta
    with _si_apre:
        return _apri_la_copia(dove, percorso, chiave, aperta)


def _apri_la_copia(dove, percorso: Path, chiave: bytes, aperta: Path) -> Path | None:
    if aperta.is_file():
        return aperta
    if not cifrato(percorso).is_file() and not percorso.is_file():
        return None
    dati = leggi(percorso, _nome_copia(dove, percorso), chiave, COPIE,
                 butta_se_rovinata=False)
    if dati is None:
        return None
    if stato(dove, COPIE)[0] != APERTA:
        return None
    aperta.parent.mkdir(parents=True, exist_ok=True)
    temporaneo = aperta.with_name(f"{aperta.stem}.{secrets.token_hex(4)}.parziale.mp4")
    try:
        temporaneo.write_bytes(dati)
        os.replace(temporaneo, aperta)
    except OSError:
        temporaneo.unlink(missing_ok=True)
        return None
    return aperta


def copia_da_fare(dove, percorso: Path) -> Path:
    percorso = Path(percorso)
    if stato(dove, COPIE)[0] == SPENTA:
        arrivo = percorso
    else:
        arrivo = copia_aperta_in(dove, percorso)
    return arrivo.with_name(f"{arrivo.stem}.{secrets.token_hex(4)}.parziale.mp4")


def copia_salva(dove, percorso: Path, fatta: Path) -> Path:
    from officina.sicuro import dall_archivio

    percorso = Path(percorso)
    stato_ora, chiave = stato(dove, COPIE)
    if stato_ora == CHIUSA:
        Path(fatta).unlink(missing_ok=True)
        raise dall_archivio.da_rifare(dall_archivio.CHIUSO_ADESSO)
    if stato_ora == SPENTA:
        percorso.parent.mkdir(parents=True, exist_ok=True)
        os.replace(fatta, percorso)
        cifrato(percorso).unlink(missing_ok=True)
        return percorso
    try:
        scrivi(percorso, _nome_copia(dove, percorso), Path(fatta).read_bytes(),
               chiave, COPIE)
    except BaseException:
        Path(fatta).unlink(missing_ok=True)
        raise
    aperta = copia_aperta_in(dove, percorso)
    aperta.parent.mkdir(parents=True, exist_ok=True)
    os.replace(fatta, aperta)
    return aperta


def copia_butta(dove, percorso: Path) -> None:
    butta(Path(percorso))
    try:
        copia_aperta_in(dove, percorso).unlink(missing_ok=True)
    except OSError:
        pass
