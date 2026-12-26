from __future__ import annotations

import contextlib
import functools
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self

from officina import forziere, registro
from officina.errori import ErroreOfficina
from officina.sicuro import originali_chiusi
from officina.sicuro.dall_archivio import ChiusoSulDisco

DENTRO = re.compile(r"[\\/](?:ricevute|rovinati|\.in-revisione|giusti-in-arrivo)[\\/]", re.IGNORECASE)
CODICE = re.compile(r"[0-9a-f]{64}")
GIORNALE = ".prestito-"
APRO = "apro"
APERTO = "aperto"
MARGINE = 256 * 1024 * 1024
TENUTI = 3
SENZA_SPAZIO = (
    "Sul disco non c'è abbastanza spazio per aprire dal forziere i file che servono a questo "
    "lavoro. Libera un po' di spazio e riprova. Non ho toccato niente.")

_serratura = threading.RLock()


class LettoreChiuso(io.RawIOBase):

    def __init__(self, chiuso: Path, chiave: bytes):
        super().__init__()
        self.name = str(chiuso)
        self._dove = 0
        self._blocchi: OrderedDict[int, bytes] = OrderedDict()
        self._insieme = threading.Lock()
        self._file = io.FileIO(chiuso, "rb")
        try:
            testa = len(originali_chiusi.FIRMA)
            if self._file.read(testa) != originali_chiusi.FIRMA:
                raise OSError(originali_chiusi.NON_TORNA)
            self._prefisso = self._file.read(originali_chiusi.PREFISSO)
            self._inizio = testa + originali_chiusi.PREFISSO
            corpo = os.fstat(self._file.fileno()).st_size - self._inizio
            passo = forziere.BLOCCO + ANCHE
            self._quanti = max(1, (corpo + passo - 1) // passo)
            self.dimensione = corpo - self._quanti * ANCHE
            self._cifra = forziere._aead()(chiave)
            if self.dimensione < 0:
                raise OSError(originali_chiusi.NON_TORNA)
        except BaseException:
            self._file.close()
            raise

    def _blocco(self, numero: int) -> bytes:
        tenuto = self._blocchi.get(numero)
        if tenuto is not None:
            self._blocchi.move_to_end(numero)
            return tenuto
        from cryptography.exceptions import InvalidTag

        self._file.seek(self._inizio + numero * (forziere.BLOCCO + ANCHE))
        ultimo = numero == self._quanti - 1
        resta = 4 + 16 + (self.dimensione - numero * forziere.BLOCCO if ultimo
                          else forziere.BLOCCO)
        dati = bytearray()
        while len(dati) < resta:
            pezzo = self._file.read(resta - len(dati))
            if not pezzo:
                raise OSError(originali_chiusi.NON_TORNA)
            dati += pezzo
        try:
            chiaro = self._cifra.decrypt(
                forziere._nonce(self._prefisso, numero + 1), bytes(dati[4:]),
                forziere._accompagnamento(numero + 1, ultimo))
        except InvalidTag as errore:
            raise OSError(originali_chiusi.NON_TORNA) from errore
        self._blocchi[numero] = chiaro
        while len(self._blocchi) > TENUTI:
            self._blocchi.popitem(last=False)
        return chiaro

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._dove

    def seek(self, dove: int, da: int = io.SEEK_SET) -> int:
        if da == io.SEEK_CUR:
            dove += self._dove
        elif da == io.SEEK_END:
            dove += self.dimensione
        if dove < 0:
            raise ValueError("posizione prima dell'inizio")
        self._dove = dove
        return dove

    def readinto(self, spazio) -> int:
        with self._insieme:
            resta = self.dimensione - self._dove
            if resta <= 0 or not len(spazio):
                return 0
            numero, da = divmod(self._dove, forziere.BLOCCO)
            pezzo = memoryview(self._blocco(numero))[da:da + min(len(spazio), resta)]
            spazio[:len(pezzo)] = pezzo
            self._dove += len(pezzo)
            return len(pezzo)

    def close(self) -> None:
        if not self.closed:
            self._file.close()
            self._blocchi.clear()
            super().close()


ANCHE = 4 + 16


def _la_radice(percorso: str) -> str | None:
    norma = os.path.normcase(percorso)
    for radice in tuple(forziere._aperte):
        if not norma.startswith(radice + os.sep):
            continue
        primo = percorso[len(radice) + 1:].replace("\\", "/").split("/", 1)[0]
        if primo in originali_chiusi.CARTELLE:
            return percorso[:len(radice)]
    return None


def sul_disco(percorso) -> Path:
    if not forziere._aperte:
        return percorso if isinstance(percorso, Path) else Path(percorso)
    testo = str(percorso)
    if DENTRO.search(testo) is None:
        return percorso if isinstance(percorso, Path) else Path(percorso)
    radice = _la_radice(testo)
    if radice is None:
        return Path(testo)
    chiaro = ChiusoSulDisco(testo)
    chiuso = Path(testo + originali_chiusi.CODA)
    nome = originali_chiusi._nome(Path(radice), Path(testo))

    def prendi():
        chiave = forziere.chiave_aperta(radice)
        if chiave is None:
            raise FileNotFoundError("il forziere è chiuso")
        return LettoreChiuso(chiuso, originali_chiusi._chiave(chiave, nome))

    return chiaro.con(chiuso, prendi)


def da_mandare(percorso: ChiusoSulDisco) -> dict | str:
    radice = _la_radice(str(percorso))
    chiave = None if radice is None else forziere.chiave_aperta(radice)
    if chiave is None or not percorso._chiuso.is_file():
        return str(percorso)
    nome = originali_chiusi._nome(Path(radice), Path(str(percorso)))
    return {"chiuso": str(percorso._chiuso), "chiaro": str(percorso),
            "chiave": originali_chiusi._chiave(chiave, nome)}


def arrivato(dati: dict) -> ChiusoSulDisco:
    chiuso, chiave = Path(dati["chiuso"]), bytes(dati["chiave"])
    return ChiusoSulDisco(dati["chiaro"]).con(chiuso, lambda: LettoreChiuso(chiuso, chiave))


class ArrivoChiuso:

    def __init__(self, radice: Path, chiaro: Path, chiave: bytes):
        self._chiuso = chiaro.with_name(chiaro.name + originali_chiusi.CODA)
        self._chiave = originali_chiusi._chiave(chiave, originali_chiusi._nome(radice, chiaro))
        self._provvisorio = originali_chiusi._provvisorio(self._chiuso)
        self._impronta = hashlib.sha256()

    def __enter__(self) -> Self:
        self._provvisorio.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self._provvisorio, "wb")
        prefisso = secrets.token_bytes(originali_chiusi.PREFISSO)
        self._file.write(originali_chiusi.FIRMA + prefisso)
        self._flusso = forziere._Cifrante(self._file, forziere._aead()(self._chiave), prefisso)
        return self

    def write(self, dati) -> int:
        self._impronta.update(dati)
        return self._flusso.write(dati)

    def finisci(self) -> None:
        self._flusso.finisci()
        self._file.flush()
        os.fsync(self._file.fileno())
        self._file.close()
        if (originali_chiusi._decifra(self._provvisorio, self._chiave, None)
                != self._impronta.hexdigest()):
            raise ErroreOfficina(originali_chiusi.NON_TORNA)
        os.replace(self._provvisorio, self._chiuso)

    def __exit__(self, *_) -> None:
        self._file.close()
        self._provvisorio.unlink(missing_ok=True)


def arrivo_chiuso(destinazione: Path) -> ArrivoChiuso | None:
    if not forziere._aperte:
        return None
    radice = _la_radice(str(destinazione))
    chiave = None if radice is None else forziere.chiave_aperta(radice)
    if chiave is None:
        return None
    return ArrivoChiuso(Path(radice), Path(destinazione), chiave)


def butta(percorso: Path) -> None:
    percorso.unlink(missing_ok=True)
    if arrivo_chiuso(percorso) is not None:
        percorso.with_name(percorso.name + originali_chiusi.CODA).unlink(missing_ok=True)


def copia_fuori(da: Path, verso: Path) -> None:
    if not isinstance(da, ChiusoSulDisco):
        shutil.copy2(da, verso, follow_symlinks=True)
        return
    visto = da.stat()
    with da.apri() as dentro, open(verso, "wb") as fuori:
        shutil.copyfileobj(dentro, fuori, originali_chiusi.PEZZO)
    os.utime(verso, ns=(visto.st_mtime_ns, visto.st_mtime_ns))


@dataclass
class _Prestito:
    radice: Path
    cima: tuple[str, ...]
    segno: str
    giornale: Path
    quanti: int = 1
    pulito: bool = True
    nomi: dict[str, str] = field(default_factory=dict)


_prestiti: dict[tuple, _Prestito] = {}


def _famiglia(radice: Path, percorso: Path) -> tuple[tuple[str, ...], str] | None:
    parti = percorso.relative_to(radice).parts
    if len(parti) < 2:
        return None
    cima = parti[:2] if parti[0] == "ricevute" and len(parti) > 2 else parti[:1]
    trovato = CODICE.search(parti[-1])
    if trovato is not None:
        return cima, trovato.group()
    if parti[0] == ".in-revisione":
        prima = parti[1].split("-", 1)[0]
        return cima, prima + "-" if prima.isdecimal() and "-" in parti[1] else DI_TUTTI
    return cima, parti[-1]


DI_TUTTI = "*"


def _e_suo(relativo: str, segno: str) -> bool:
    parti = relativo.split("/")
    if parti[0] == ".in-revisione":
        return (parti[1].startswith(segno) if segno != DI_TUTTI
                else not parti[1].split("-", 1)[0].isdecimal()) or segno in parti[1]
    if any(segno in parte for parte in parti[1:]):
        return True
    return (parti[0] == "ricevute" and len(parti) > 3
            and not any(CODICE.search(parte) for parte in parti[2:]))


def _i_file(base: Path) -> list[Path]:
    if not base.is_dir():
        return []
    return sorted(f for f in base.rglob("*") if f.is_file() and not f.is_symlink())


def _del_segno(radice: Path, cima: tuple[str, ...], segno: str) -> list[Path]:
    trovati = []
    for file in _i_file(radice.joinpath(*cima)):
        if (file.name.endswith(originali_chiusi.CODA)
                and _e_suo(originali_chiusi._nome(radice, file), segno)):
            trovati.append(file)
    return trovati


def _marca(chiave: bytes, impronta: str) -> str:
    return hmac.new(bytes(chiave), b"officina-prestito\x00" + impronta.encode(),
                    hashlib.sha256).hexdigest()


def _scrivi_il_giornale(prestito: _Prestito, stato: str) -> None:
    dati = json.dumps({"stato": stato, "cima": list(prestito.cima), "segno": prestito.segno,
                       "nomi": prestito.nomi}).encode("utf-8")
    provvisorio = prestito.giornale.with_name(prestito.giornale.name + ".tmp")
    with open(provvisorio, "wb") as fuori:
        fuori.write(dati)
        fuori.flush()
        os.fsync(fuori.fileno())
    os.replace(provvisorio, prestito.giornale)


def _apri(prestito: _Prestito, chiave: bytes) -> None:
    radice = prestito.radice
    chiusi = _del_segno(radice, prestito.cima, prestito.segno)
    serve = sum(file.stat().st_size for file in chiusi)
    if chiusi and shutil.disk_usage(radice).free < serve + MARGINE:
        raise ErroreOfficina(SENZA_SPAZIO, codice="spazio")
    _scrivi_il_giornale(prestito, APRO)
    for chiuso in chiusi:
        chiaro = chiuso.with_name(chiuso.name[:-len(originali_chiusi.CODA)])
        nome = originali_chiusi._nome(radice, chiaro)
        if chiaro.exists():
            impronta = originali_chiusi.impronta_del_chiaro(chiaro)
            if impronta == originali_chiusi._decifra(
                    chiuso, originali_chiusi._chiave(chiave, nome), None):
                prestito.nomi[nome] = _marca(chiave, impronta)
                continue
            if _prestato_da_altri(radice, nome, prestito):
                continue
            originali_chiusi.chiudi_uno(radice, chiaro, chiave)
        impronta = originali_chiusi.decifra_verificato(chiuso, chiaro, chiave, nome)
        prestito.nomi[nome] = _marca(chiave, impronta)
    _scrivi_il_giornale(prestito, APERTO)


def _prestato_da_altri(radice: Path, nome: str, mio: _Prestito | None) -> bool:
    cima = nome.split("/")
    return any(altro is not mio and altro.radice == radice
               and tuple(cima[:len(altro.cima)]) == altro.cima and _e_suo(nome, altro.segno)
               for altro in _prestiti.values())


def _si_puo_sostituire(radice: Path, chiaro: Path, chiave: bytes, impronta: str,
                       prestito: _Prestito, salvi, pulito: bool) -> bool:
    nome = originali_chiusi._nome(radice, chiaro)
    marca = prestito.nomi.get(nome)
    if marca is None or marca == _marca(chiave, impronta):
        return False
    chiuso = chiaro.with_name(chiaro.name + originali_chiusi.CODA)
    try:
        dentro = originali_chiusi._decifra(chiuso, originali_chiusi._chiave(chiave, nome), None)
    except ErroreOfficina:
        return False
    return _marca(chiave, dentro) == marca and (pulito or marca in salvi)


def _senza_segno(provvisorio: Path) -> Path:
    return provvisorio.with_name(provvisorio.name.rsplit(".", 2)[0])


def _di_un_chiuso(provvisorio: Path) -> bool:
    return (provvisorio.name.endswith(originali_chiusi.CODA + originali_chiusi.IN_ARRIVO)
            or _senza_segno(provvisorio).name.endswith(originali_chiusi.CODA))


def _e_l_inizio_del_chiuso(radice: Path, provvisorio: Path, chiave: bytes) -> bool:
    intero = _senza_segno(provvisorio)
    chiuso = intero.with_name(intero.name + originali_chiusi.CODA)
    if not chiuso.is_file():
        return False
    figlia = originali_chiusi._chiave(chiave, originali_chiusi._nome(radice, intero))
    try:
        originali_chiusi._decifra(chiuso, figlia, None)
        with open(provvisorio, "rb") as meta, LettoreChiuso(chiuso, figlia) as tutto:
            while pezzo := meta.read(originali_chiusi.PEZZO):
                if tutto.read(len(pezzo)) != pezzo:
                    return False
    except ErroreOfficina:
        return False
    return True


def _prima_i_nuovi(file: Path) -> bool:
    return file.with_name(file.name + originali_chiusi.CODA).is_file()


def _chiudi_i_chiari(radice: Path, chiave: bytes, base: Path, mio: _Prestito | None,
                     pulito: bool = False, e_estraneo=None) -> tuple[dict[str, str], bool]:
    chiusi, tutto = {}, True
    for chiaro in sorted(_i_file(base), key=_prima_i_nuovi):
        if chiaro.name.endswith((originali_chiusi.CODA, originali_chiusi.NON_SI_APRE)):
            continue
        nome = originali_chiusi._nome(radice, chiaro)
        if _prestato_da_altri(radice, nome, mio):
            continue
        try:
            if (e_estraneo is not None and mio is not None and nome in mio.nomi
                    and _prima_i_nuovi(chiaro)
                    and not originali_chiusi._e_provvisorio(chiaro) and e_estraneo(chiaro)):
                chiaro = _a_parte(chiaro)
                nome = originali_chiusi._nome(radice, chiaro)
            if originali_chiusi._e_provvisorio(chiaro):
                if _di_un_chiuso(chiaro):
                    continue
                if _e_l_inizio_del_chiuso(radice, chiaro, chiave):
                    originali_chiusi.togli(chiaro)
                    continue
            impronta = originali_chiusi.impronta_del_chiaro(chiaro)
            al_suo_posto = (mio is not None and _prima_i_nuovi(chiaro) and _si_puo_sostituire(
                radice, chiaro, chiave, impronta, mio, chiusi.values(), pulito))
            if originali_chiusi.chiudi_uno(radice, chiaro, chiave, al_suo_posto):
                chiusi[nome] = _marca(chiave, impronta)
            else:
                tutto = False
        except (OSError, ErroreOfficina) as errore:
            tutto = False
            registro.avviso("forziere.originale_non_chiuso", tipo=registro.tipo_di(errore))
    return chiusi, tutto


def _rendi(prestito: _Prestito, chiave: bytes, non_serve_piu=None, e_estraneo=None) -> bool:
    radice = prestito.radice
    mancanti = [nome for nome in prestito.nomi if not os.path.lexists(radice / nome)]
    chiusi, tutto = _chiudi_i_chiari(radice, chiave, radice.joinpath(*prestito.cima), prestito,
                                     non_serve_piu is not None, e_estraneo)
    for nome in mancanti:
        resto = radice / (nome + originali_chiusi.CODA)
        if not resto.is_file() or _prestato_da_altri(radice, nome, prestito):
            continue
        marca = prestito.nomi[nome]
        spostato = any(sua == marca and (radice / (altro + originali_chiusi.CODA)).is_file()
                       for altro, sua in chiusi.items() if altro != nome)
        if spostato or (non_serve_piu is not None and non_serve_piu(radice / nome)):
            tutto = _tolto(resto) and tutto
        else:
            registro.avviso("forziere.originale_sparito_tenuto")
    if tutto and _tolto(prestito.giornale):
        _togli_le_vuote(radice, prestito.cima)
        return True
    return False


def _tolto(file: Path) -> bool:
    try:
        originali_chiusi.togli(file)
    except FileNotFoundError:
        return True
    except OSError as errore:
        registro.avviso("forziere.resto_non_tolto", tipo=registro.tipo_di(errore))
        return False
    return True


def _togli_le_vuote(radice: Path, cima: tuple[str, ...]) -> None:
    base = radice.joinpath(*cima)
    if not base.is_dir():
        return
    for cartella in sorted((c for c in base.rglob("*") if c.is_dir()), reverse=True):
        if cartella.name.endswith(".pezzi"):
            with contextlib.suppress(OSError):
                cartella.rmdir()


def _nessuno_lo_vuole(archivio, percorso: Path) -> bool:
    from officina.archivio import accesso
    from officina.archivio.database import uno

    testo = str(percorso)
    try:
        archivio = archivio or accesso.aperto()
        with archivio.lettura() as connessione:
            for domanda, volte in DOMANDE:
                if uno(connessione, domanda, *([testo] * volte)) is not None:
                    return False
    except (ErroreOfficina, OSError) as errore:
        registro.avviso("forziere.prestito_senza_archivio", tipo=registro.tipo_di(errore))
        return False
    return True


def _a_parte(chiaro: Path) -> Path:
    altro = originali_chiusi.nome_libero(chiaro)
    os.rename(chiaro, altro)
    registro.avviso("forziere.originale_cambiato_messo_a_parte")
    return altro


def _non_e_quello_scritto(archivio, percorso: Path) -> bool:
    from officina.archivio import accesso
    from officina.archivio.database import uno
    from officina.importazione import impronta

    try:
        archivio = archivio or accesso.aperto()
        with archivio.lettura() as connessione:
            riga = uno(connessione, "SELECT f.impronta FROM percorsi p JOIN file_media f "
                       "ON f.id = p.file_id WHERE p.percorso = ? AND p.presente = 1",
                       str(percorso))
    except (ErroreOfficina, OSError) as errore:
        registro.avviso("forziere.prestito_senza_archivio", tipo=registro.tipo_di(errore))
        return False
    return riga is not None and impronta.del_file(percorso) != riga["impronta"]


DOMANDE = (
    ("SELECT 1 FROM percorsi WHERE percorso = ? AND presente = 1", 1),
    (("SELECT 1 FROM migliorie WHERE stato NOT IN ('rifiutata', 'fallita') "
      "AND (in_revisione = ? OR percorso_spostato = ? OR percorso_migliorata = ?)"), 3),
    (("SELECT 1 FROM ritoccate WHERE percorso_copia = ? OR percorso_base = ? "
      "OR in_preparazione = ?"), 3),
    ("SELECT 1 FROM ritocchi WHERE risultato = ?", 1),
    ("SELECT 1 FROM ritocchi_lavori_file WHERE pronta = ?", 1),
    ("SELECT 1 FROM sfide_togli WHERE pronta_b = ?", 1),
    ("SELECT 1 FROM ritocchi_in_chiaro WHERE percorso = ?", 1),
    ("SELECT 1 FROM salute_file WHERE dettaglio = ?", 1))


@contextlib.contextmanager
def presta(archivio, percorsi):
    if not forziere._aperte:
        yield
        return
    chieste = OrderedDict()
    for percorso in percorsi:
        testo = str(percorso) if percorso else ""
        if DENTRO.search(testo) is None:
            continue
        radice = _la_radice(testo)
        famiglia = None if radice is None else _famiglia(Path(radice), Path(testo))
        if famiglia is not None:
            chieste[(radice, *famiglia)] = None
    if not chieste:
        yield
        return
    presi = []
    pulito = False
    try:
        for radice, cima, segno in chieste:
            _prendi(radice, cima, segno)
            presi.append((radice, cima, segno))
        yield
        pulito = True
    finally:
        for quale in presi:
            _lascia(archivio, quale, pulito)


def _dal_padre():
    from officina.sicuro import sportello

    return sportello.qui()


def _prendi(radice: str, cima: tuple[str, ...], segno: str) -> None:
    lontano = _dal_padre()
    if lontano is None:
        prendi_qui(radice, cima, segno)
    else:
        lontano.presta(radice, cima, segno)


def _lascia(archivio, quale: tuple, pulito: bool) -> None:
    lontano = _dal_padre()
    if lontano is None:
        lascia_qui(archivio, quale, pulito)
        return
    try:
        lontano.rendi(*quale, pulito)
    except ErroreOfficina as errore:
        registro.avviso("forziere.prestito_non_reso", tipo=registro.tipo_di(errore))


def prendi_qui(radice: str, cima: tuple[str, ...], segno: str) -> None:
    quale = (radice, cima, segno)
    with _serratura:
        gia = _prestiti.get(quale)
        if gia is not None:
            gia.quanti += 1
            return
        chiave = forziere.chiave_aperta(radice)
        if chiave is None:
            raise ErroreOfficina("L'archivio è chiuso: aprilo e riprova.")
        prestito = _Prestito(Path(radice), cima, segno,
                             Path(radice) / f"{GIORNALE}{secrets.token_hex(6)}.json")
        _prestiti[quale] = prestito
        try:
            _apri(prestito, chiave)
        except BaseException:
            _prestiti.pop(quale, None)
            _rendi(prestito, chiave)
            raise


def lascia_qui(archivio, quale: tuple, pulito: bool) -> None:
    with _serratura:
        prestito = _prestiti.get(quale)
        if prestito is None:
            return
        prestito.quanti -= 1
        prestito.pulito = prestito.pulito and pulito
        if prestito.quanti:
            return
        _prestiti.pop(quale, None)
        chiave = forziere.chiave_aperta(quale[0])
        if chiave is None:
            return
        if prestito.pulito:
            _rendi(prestito, chiave, functools.partial(_nessuno_lo_vuole, archivio),
                   functools.partial(_non_e_quello_scritto, archivio))
        else:
            _rendi(prestito, chiave)


def percorsi_del_file(archivio, file_id: int | None) -> list[str]:
    if not forziere._aperte or file_id is None:
        return []
    from officina.archivio.database import tutti

    trovati: list[str] = []
    with archivio.lettura() as connessione:
        for domanda in (
                "SELECT percorso FROM percorsi WHERE file_id = ?",
                ("SELECT percorso_originale, percorso_spostato, percorso_migliorata, "
                 "in_revisione FROM migliorie WHERE file_id = ?"),
                ("SELECT percorso_copia, percorso_base, in_preparazione FROM ritoccate "
                 "WHERE file_id = ?")):
            for riga in tutti(connessione, domanda, file_id):
                trovati += [valore for valore in tuple(riga) if valore]
    return trovati


@contextlib.contextmanager
def presta_il_file(archivio, file_id: int | None, *altri):
    if not forziere._aperte:
        yield
        return
    attesa = Path(archivio.dove.radice) / ".in-revisione" / "ritocco"
    with presta(archivio, [*percorsi_del_file(archivio, file_id), attesa, *altri]):
        yield


@contextlib.contextmanager
def presta_gli_scatti(archivio, scatti_ids):
    if not forziere._aperte:
        yield
        return
    from officina.modello import file_media

    with archivio.lettura() as connessione:
        file = [riga["id"] for scatto_id in scatti_ids
                for riga in file_media.di_scatto(connessione, int(scatto_id))]
    with contextlib.ExitStack() as pila:
        for file_id in file:
            pila.enter_context(presta_il_file(archivio, file_id))
        yield


def con_il_file(fai):
    @functools.wraps(fai)
    def fatto(archivio, file_id, *altro, **come):
        with presta_il_file(archivio, file_id):
            return fai(archivio, file_id, *altro, **come)
    return fatto


def con_gli_scatti(fai):
    @functools.wraps(fai)
    def fatto(archivio, scatti_ids, *altro, **come):
        quali = scatti_ids if isinstance(scatti_ids, (list, tuple)) else [scatti_ids]
        with presta_gli_scatti(archivio, quali):
            return fai(archivio, scatti_ids, *altro, **come)
    return fatto


def percorsi_della_miglioria(archivio, miglioria_id: int) -> list[str]:
    if not forziere._aperte:
        return []
    from officina.archivio.database import uno

    with archivio.lettura() as connessione:
        riga = uno(connessione, "SELECT file_id FROM migliorie WHERE id = ?", miglioria_id)
        trovati = [] if riga is None else [riga["file_id"]]
    fuori = [str(Path(archivio.dove.radice) / ".in-revisione" / f"{int(miglioria_id)}-x")]
    for file_id in trovati:
        fuori += percorsi_del_file(archivio, file_id)
    return fuori


def con_la_miglioria(fai):
    @functools.wraps(fai)
    def fatto(archivio, miglioria_id, *altro, **come):
        with presta(archivio, percorsi_della_miglioria(archivio, miglioria_id)):
            return fai(archivio, miglioria_id, *altro, **come)
    return fatto


def richiudi(archivio, cartella: Path) -> None:
    if not forziere._aperte:
        return
    radice = _la_radice(str(Path(cartella) / "x"))
    chiave = None if radice is None else forziere.chiave_aperta(radice)
    if chiave is None:
        return
    lontano = _dal_padre()
    if lontano is not None:
        lontano.richiudi(cartella)
        return
    with _serratura:
        _chiudi_i_chiari(Path(radice), chiave, Path(cartella), None)


def _dal_giornale(radice: Path, giornale: Path) -> _Prestito:
    scritto = json.loads(giornale.read_text(encoding="utf-8"))
    cima, segno, nomi = tuple(scritto["cima"]), scritto["segno"], dict(scritto["nomi"])
    pezzi = [*cima, segno, *nomi, *nomi.values()]
    if (not all(isinstance(pezzo, str) for pezzo in pezzi)
            or cima[:1] not in {(cartella,) for cartella in originali_chiusi.CARTELLE}
            or any(".." in Path(pezzo).parts for pezzo in (*cima, *nomi))):
        raise ValueError
    prestito = _Prestito(radice, cima, segno, giornale, nomi=nomi)
    if scritto["stato"] != APERTO:
        prestito.nomi.clear()
    return prestito


def finisci_i_prestiti(radice: Path, chiave: bytes) -> int:
    quanti = 0
    with _serratura:
        for quale in [q for q, p in _prestiti.items() if p.radice == Path(radice)]:
            _prestiti.pop(quale)
        for giornale in sorted(Path(radice).glob(f"{GIORNALE}*.json")):
            try:
                prestito = _dal_giornale(Path(radice), giornale)
            except (OSError, ValueError, KeyError, TypeError) as errore:
                registro.avviso("forziere.prestito_illeggibile", tipo=registro.tipo_di(errore))
                continue
            quanti += _rendi(prestito, chiave)
        for avanzo in Path(radice).glob(f"{GIORNALE}*.json.tmp"):
            _tolto(avanzo)
        for cartella in originali_chiusi.CARTELLE:
            _chiudi_i_chiari(Path(radice), chiave, Path(radice) / cartella, None)
    return quanti


__all__ = ["LettoreChiuso", "arrivato", "arrivo_chiuso", "butta", "con_gli_scatti",
           "con_il_file", "con_la_miglioria", "copia_fuori", "da_mandare", "finisci_i_prestiti",
           "lascia_qui", "percorsi_del_file", "prendi_qui", "presta", "presta_gli_scatti",
           "presta_il_file", "richiudi", "sul_disco"]
