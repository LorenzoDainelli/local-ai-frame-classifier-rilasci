from __future__ import annotations

import hashlib
import io
import json
import os
import secrets
import shutil
import stat
import tarfile
import time
from pathlib import Path

from officina import forziere, registro
from officina.archivio import motore
from officina.errori import ErroreOfficina
from officina.sicuro import sempre

SEGNO = b"OFCI1\x00"
SALE = 16
PREFISSO = 4
USO = "copia esterna\x00"
ELENCO = ".copia-esterna.json"
DATABASE = "archivio.sqlite"
PEZZO = 1024 * 1024
GIRI = 5

NON_INTERA = (
    "La copia esterna non si rilegge uguale: non la tengo. La copia di prima è ancora al suo "
    "posto e l'archivio non è stato toccato.")
CAMBIA_SEMPRE = (
    "Mentre facevo la copia esterna l'archivio continuava a cambiare: riprova quando il "
    "programma è fermo. La copia di prima è ancora al suo posto.")
ROVINATA = (
    "Questa copia esterna è rovinata o incompleta. Non ho toccato niente: l'archivio che c'era "
    "è ancora com'era.")


def _chiave(chiave: bytes, sale: bytes) -> bytes:
    return forziere.figlia(chiave, forziere.FILE + USO + sale.hex())


def dove_comincia(file: Path) -> int:
    try:
        with open(file, "rb") as dentro:
            if dentro.read(len(forziere.FIRMA)) != forziere.FIRMA:
                return 0
            quanto = int.from_bytes(dentro.read(4), "big")
            if not 0 < quanto <= forziere.MASSIMO_DELLA_TESTA:
                return 0
            dove = len(forziere.FIRMA) + 4 + quanto
            dentro.seek(dove)
            return dove if dentro.read(len(SEGNO)) == SEGNO else 0
    except OSError:
        return 0


def _si_salta(relativo: tuple[str, ...]) -> bool:
    return (relativo[:2] == sempre.DI_PASSAGGIO or relativo == (DATABASE,)
            or relativo[-1].endswith(sempre.COMPAGNI)
            or relativo in ((forziere.MARCATORE_APERTO,), (ELENCO,)))


class _Contato(io.RawIOBase):

    def __init__(self, file, quanti: int, passo):
        super().__init__()
        self._file = file
        self._resta = quanti
        self._passo = passo
        self.calcolo = hashlib.sha256()

    def readable(self) -> bool:
        return True

    def read(self, quanti: int = -1) -> bytes:
        if self._passo is not None:
            self._passo()
        quanti = self._resta if quanti < 0 else min(quanti, self._resta)
        letto = self._file.read(quanti)
        if len(letto) < quanti:
            raise ErroreOfficina(CAMBIA_SEMPRE)
        self._resta -= len(letto)
        self.calcolo.update(letto)
        return letto


def _metti(pacco: tarfile.TarFile, sorgente: Path, nome: str, elenco: dict, passo) -> bool:
    try:
        file = io.BufferedReader(io.FileIO(sorgente, "rb"))
    except FileNotFoundError:
        return False
    with file:
        visto = os.fstat(file.fileno())
        voce = tarfile.TarInfo(nome)
        voce.size, voce.mtime, voce.mode = visto.st_size, int(visto.st_mtime), 0o600
        voce.pax_headers = {"OFFICINA.ns": str(visto.st_mtime_ns)}
        contato = _Contato(file, visto.st_size, passo)
        pacco.addfile(voce, contato)
        elenco[nome] = [visto.st_size, contato.calcolo.hexdigest()]
    return True


def _riempi(pacco: tarfile.TarFile, radice: Path, database: Path, passo) -> dict:
    elenco: dict[str, list] = {}
    if not _metti(pacco, database, DATABASE, elenco, passo):
        raise ErroreOfficina(NON_INTERA)
    visti = {database}
    for _ in range(GIRI):
        nuovi = 0
        for sorgente in sorted(radice.rglob("*")):
            relativo = sorgente.relative_to(radice).parts
            if sorgente in visti or _si_salta(relativo):
                continue
            nome = "/".join(relativo)
            if sorgente.is_symlink() or sorgente.is_dir():
                visti.add(sorgente)
                pacco.add(sorgente, arcname=nome, recursive=False)
                continue
            if _metti(pacco, sorgente, nome, elenco, passo):
                visti.add(sorgente)
                nuovi += 1
        if not nuovi:
            break
    else:
        raise ErroreOfficina(CAMBIA_SEMPRE)
    scritto = json.dumps(elenco, ensure_ascii=False).encode("utf-8")
    voce = tarfile.TarInfo(ELENCO)
    voce.size = len(scritto)
    pacco.addfile(voce, io.BytesIO(scritto))
    return elenco


def scrivi(cassa, database: Path, verso: Path, passo=None) -> int:
    chiave = forziere.chiave_aperta(cassa.cartella)
    if chiave is None:
        raise ErroreOfficina("Il forziere è chiuso: aprilo e riprova.")
    sempre._la_testa(cassa)
    testa = sempre.solo_la_testa(cassa.file)
    sale, prefisso = secrets.token_bytes(SALE), secrets.token_bytes(PREFISSO)
    figlia = _chiave(chiave, sale)
    with open(verso, "wb") as fuori:
        fuori.write(testa + SEGNO + sale + prefisso)
        flusso = forziere._Cifrante(fuori, forziere._aead()(figlia), prefisso)
        with tarfile.open(fileobj=flusso, mode="w|", format=tarfile.PAX_FORMAT) as pacco:
            elenco = _riempi(pacco, cassa.cartella, Path(database), passo)
        flusso.finisci()
        fuori.flush()
        os.fsync(fuori.fileno())
    if _scorri(verso, chiave, None, passo) != elenco:
        raise ErroreOfficina(NON_INTERA)
    return len(elenco)


def _apri_il_pacco(dentro, chiave: bytes, dove: int):
    dentro.seek(dove + len(SEGNO))
    sale = dentro.read(SALE)
    prefisso = dentro.read(PREFISSO)
    return forziere._Decifrante(dentro, forziere._aead()(_chiave(chiave, sale)), prefisso)


def _scorri(file: Path, chiave: bytes, verso: Path | None, passo=None) -> dict:
    dove = dove_comincia(file)
    if not dove:
        raise ErroreOfficina(ROVINATA)
    letti: dict[str, list] = {}
    scritto = None
    try:
        with open(file, "rb") as dentro:
            flusso = _apri_il_pacco(dentro, chiave, dove)
            with tarfile.open(fileobj=flusso, mode="r|") as pacco:
                for voce in pacco:
                    if voce.name == ELENCO:
                        scritto = json.loads(pacco.extractfile(voce).read())
                        continue
                    if voce.isfile():
                        letti[voce.name] = _un_file(pacco, voce, verso, passo)
                    elif verso is not None:
                        _il_resto(voce, verso)
            flusso.fino_in_fondo()
            if dentro.read(1):
                raise ErroreOfficina(ROVINATA)
    except (tarfile.TarError, ValueError) as errore:
        raise ErroreOfficina(ROVINATA) from errore
    if scritto is None or letti != scritto:
        raise ErroreOfficina(ROVINATA)
    return letti


def _arrivo(verso: Path, nome: str) -> Path:
    pezzi = nome.split("/")
    if not nome or nome.startswith("/") or "\\" in nome or ":" in nome or any(
            pezzo in ("", ".", "..") for pezzo in pezzi):
        raise ErroreOfficina(ROVINATA)
    return verso.joinpath(*pezzi)


def _un_file(pacco: tarfile.TarFile, voce, verso: Path | None, passo) -> list:
    calcolo = hashlib.sha256()
    dentro = pacco.extractfile(voce)
    fuori = None
    if verso is not None:
        arrivo = _arrivo(verso, voce.name)
        arrivo.parent.mkdir(parents=True, exist_ok=True)
        fuori = io.BufferedWriter(io.FileIO(arrivo, "wb"))
    try:
        while pezzo := dentro.read(PEZZO):
            if passo is not None:
                passo()
            calcolo.update(pezzo)
            if fuori is not None:
                fuori.write(pezzo)
        if fuori is not None:
            fuori.flush()
            os.fsync(fuori.fileno())
    finally:
        if fuori is not None:
            fuori.close()
    if verso is not None:
        if _riletto(arrivo) != calcolo.hexdigest():
            raise ErroreOfficina(ROVINATA)
        ns = int(voce.pax_headers.get("OFFICINA.ns") or int(voce.mtime) * 10 ** 9)
        os.utime(arrivo, ns=(ns, ns))
    return [voce.size, calcolo.hexdigest()]


def _riletto(file: Path) -> str:
    from officina.sicuro import originali_chiusi

    return originali_chiusi.impronta_del_chiaro(file)


def _il_resto(voce, verso: Path) -> None:
    arrivo = _arrivo(verso, voce.name)
    if voce.isdir():
        arrivo.mkdir(parents=True, exist_ok=True)
        return
    if voce.issym():
        arrivo.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(voce.linkname, arrivo)
        except OSError:
            registro.avviso("riserva.collegamento_non_rimesso")


def _pieno(cartella: Path) -> bool:
    return cartella.is_dir() and any(
        file.is_symlink() or stat.S_ISREG(file.lstat().st_mode) for file in cartella.rglob("*"))


def rimetti(cassa, copia: Path, password: str, passo=None) -> list[Path]:
    copia = Path(copia)
    if not dove_comincia(copia):
        raise ErroreOfficina(ROVINATA)

    def riempi(cantiere: Path, chiave: bytes) -> None:
        _scorri(copia, chiave, cantiere, passo)

    return _rimetti(cassa, copia, password, riempi)


def rimetti_solo_il_database(cassa, copia: Path, dati: Path, password: str) -> list[Path]:
    def riempi(cantiere: Path, chiave: bytes) -> None:
        shutil.copyfile(dati, cantiere / DATABASE)
        if _riletto(dati) != _riletto(cantiere / DATABASE):
            raise ErroreOfficina(ROVINATA)

    return _rimetti(cassa, copia, password, riempi)


def rimetti_quella_di_prima(cassa, copia: Path, password: str) -> list[Path]:
    _pronto(cassa)
    forziere._rileggi_per_controllo(copia, password)
    if cassa.file.exists() and os.path.samefile(cassa.file, copia):
        return []
    prima = set(_messi_via(cassa))
    arrivo = sempre._testa_nuova(cassa)
    try:
        cassa.file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(copia, arrivo)
        with open(arrivo, "rb+") as file:
            os.fsync(file.fileno())
        if _riletto(copia) != _riletto(arrivo):
            raise ErroreOfficina(ROVINATA)
        if cassa.file.exists():
            _tieni_una_copia(cassa.file)
        if _pieno(cassa.cartella):
            sempre._rinomina(cassa.cartella, _posto_libero(cassa.cartella))
        os.replace(arrivo, cassa.file)
    finally:
        arrivo.unlink(missing_ok=True)
    registro.evento("riserva.rimessa")
    return sorted(set(_messi_via(cassa)) - prima)


def _tieni_una_copia(file: Path) -> None:
    posto = _posto_libero(file)
    try:
        os.link(file, posto)
    except OSError:
        shutil.copyfile(file, posto)
        if _riletto(file) != _riletto(posto):
            raise ErroreOfficina(NON_INTERA) from None


def _pronto(cassa) -> None:
    cassa.sistema()
    if cassa.aperto and forziere.chiave_aperta(cassa.cartella) is not None:
        raise ErroreOfficina("L'archivio è aperto: chiudi il programma e riprova.")
    sempre.togli_il_cestino(cassa)


def _rimetti(cassa, copia: Path, password: str, riempi) -> list[Path]:
    _pronto(cassa)
    corpo = sempre.leggi_la_testa(sempre.solo_la_testa(copia))
    chiave = sempre.apri_la_busta(copia, password, corpo)
    cantiere = sempre._cantiere(cassa)
    sempre._butta_il_cantiere(cassa)
    testa = sempre.solo_la_testa(copia)
    try:
        cantiere.mkdir(parents=True)
        riempi(cantiere, chiave)
        _controlla(cantiere / DATABASE, chiave)
        (cantiere / sempre.SEGNO).write_text("Questa cartella è pronta.\n", encoding="utf-8")
        sempre._scrivi_sicuro(cantiere / sempre.TESTA_DI_RISERVA, testa)
        sempre._scrivi_sicuro(sempre._testa_nuova(cassa), testa)
    except BaseException:
        sempre._butta_il_cantiere(cassa)
        raise
    prima = set(_messi_via(cassa))
    sempre._scambia(cassa, sempre.RIMETTI)
    registro.evento("riserva.rimessa")
    return sorted(set(_messi_via(cassa)) - prima)


MESSO_VIA = ".prima-della-copia-"


def _messi_via(cassa) -> list[Path]:
    return [posto for posto in cassa.file.parent.iterdir()
            if posto.name.startswith((cassa.file.name + MESSO_VIA,
                                      cassa.cartella.name + MESSO_VIA))]


def _posto_libero(da: Path) -> Path:
    base = f"{da.name}{MESSO_VIA}{time.strftime('%Y%m%d-%H%M%S')}"
    numero, posto = 1, da.with_name(base)
    while os.path.lexists(posto):
        numero += 1
        posto = da.with_name(f"{base}-{numero}")
    return posto


def metti_via_quello_di_adesso(cassa) -> None:
    if sempre._testa_nuova(cassa).exists() and cassa.file.exists():
        sempre._rinomina(cassa.file, _posto_libero(cassa.file))
    if sempre._cantiere(cassa).exists() and _pieno(cassa.cartella):
        sempre._rinomina(cassa.cartella, _posto_libero(cassa.cartella))


def sistema_se_e_al_posto_della_testa(cassa, password: str, chiave: bytes) -> None:
    if not dove_comincia(cassa.file):
        return
    if cassa.posizione.database.exists():
        try:
            sempre._controlla_il_database(cassa, chiave)
        except ErroreOfficina:
            pass
        else:
            testa = sempre.solo_la_testa(cassa.file)
            sempre._rinomina(cassa.file, _posto_libero(cassa.file))
            sempre._scrivi_sicuro(cassa.file, testa)
            registro.evento("riserva.copia_esterna_messa_via")
            return
    rimetti(cassa, cassa.file, password)


def _controlla(database: Path, chiave: bytes) -> None:
    try:
        prova = motore.connetti(database, forziere.figlia(chiave, forziere.DATABASE),
                                isolation_level=None)
        try:
            esito = prova.execute("PRAGMA quick_check").fetchone()
        finally:
            prova.close()
    except motore.Error as errore:
        raise ErroreOfficina(ROVINATA) from errore
    if not esito or esito[0] != "ok":
        raise ErroreOfficina(ROVINATA)
