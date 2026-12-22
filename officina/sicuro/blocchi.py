from __future__ import annotations

import errno
import hashlib
import hmac
import io
import os
import secrets
import struct
import threading
from collections import OrderedDict
from pathlib import Path

DEL_FORZIERE = b"OFCBF1"
DEL_SICURO = b"OFCBS1"
FIRME = (DEL_FORZIERE, DEL_SICURO)
SALE = 16
NUMERO = 12
MARCA = 16
BLOCCO = 256 * 1024
TESTA = NUMERO + 8 + MARCA
INIZIO = len(DEL_FORZIERE) + SALE + TESTA
SUL_DISCO = NUMERO + BLOCCO + MARCA
TENUTI = 32
NON_SI_LEGGE = "il file cifrato è rovinato"


def _aead(chiave: bytes):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    return AESGCM(chiave)


def _figlia(chiave: bytes, sale: bytes, nome: str) -> bytes:
    return hmac.new(bytes(chiave), b"officina-blocchi-1\x00" + sale + nome.encode("utf-8"),
                    hashlib.sha256).digest()


def _guasto() -> OSError:
    return OSError(errno.EIO, NON_SI_LEGGE)


class FileCifrato(io.RawIOBase):

    def __init__(self, percorso, chiave: bytes, nome: str, scrivi: bool = False,
                 firma: bytes = DEL_FORZIERE):
        super().__init__()
        self.name = str(percorso)
        self._scrive = scrivi
        self._dove = 0
        self._finito = False
        self._serratura = threading.RLock()
        self._blocchi: OrderedDict[int, bytearray] = OrderedDict()
        self._sporchi: set[int] = set()
        self._file = io.FileIO(percorso, "w+b" if scrivi else "rb")
        try:
            if scrivi:
                self._firma, self._sale = firma, secrets.token_bytes(SALE)
                self._quanto = 0
                self._scritti = 0
                self._cifra = _aead(_figlia(chiave, self._sale, nome))
                self._al_disco(0, self._firma + self._sale + bytes(TESTA))
            else:
                testa = self._dal_disco(0, INIZIO)
                self._firma, self._sale = testa[:6], testa[6:6 + SALE]
                if self._firma not in FIRME or len(testa) != INIZIO:
                    raise _guasto()
                self._cifra = _aead(_figlia(chiave, self._sale, nome))
                self._quanto, = struct.unpack(">Q", self._apri(testa[6 + SALE:], b"testa"))
                self._scritti = self._quanti_blocchi()
                attesa = INIZIO + self._quanto + self._scritti * (NUMERO + MARCA)
                if os.fstat(self._file.fileno()).st_size != attesa:
                    raise _guasto()
        except BaseException:
            self._file.close()
            raise

    def _al_disco(self, dove: int, dati: bytes) -> None:
        self._file.seek(dove)
        vista = memoryview(dati)
        while vista:
            vista = vista[self._file.write(vista):]

    def _dal_disco(self, dove: int, quanti: int) -> bytes:
        self._file.seek(dove)
        pezzi = []
        while quanti:
            letto = self._file.read(quanti)
            if not letto:
                break
            pezzi.append(letto)
            quanti -= len(letto)
        return pezzi[0] if len(pezzi) == 1 else b"".join(pezzi)

    def _quanti_blocchi(self) -> int:
        return (self._quanto + BLOCCO - 1) // BLOCCO

    def _accanto(self, segno: bytes) -> bytes:
        return self._firma + self._sale + segno

    def _apri(self, chiuso: bytes, segno: bytes) -> bytes:
        from cryptography.exceptions import InvalidTag

        try:
            return self._cifra.decrypt(chiuso[:NUMERO], chiuso[NUMERO:], self._accanto(segno))
        except (InvalidTag, ValueError) as errore:
            raise _guasto() from errore

    def _chiudi(self, chiaro: bytes, segno: bytes) -> bytes:
        numero = secrets.token_bytes(NUMERO)
        return numero + self._cifra.encrypt(numero, chiaro, self._accanto(segno))

    def _blocco(self, numero: int) -> bytearray:
        tenuto = self._blocchi.get(numero)
        if tenuto is not None:
            self._blocchi.move_to_end(numero)
            return tenuto
        if numero < self._scritti:
            lungo = SUL_DISCO if self._scrive else min(
                BLOCCO, self._quanto - numero * BLOCCO) + NUMERO + MARCA
            chiuso = self._dal_disco(INIZIO + numero * SUL_DISCO, lungo)
            tenuto = bytearray(self._apri(chiuso, struct.pack(">Q", numero)))
        else:
            tenuto = bytearray(BLOCCO)
        self._blocchi[numero] = tenuto
        while len(self._blocchi) > TENUTI:
            vecchio, dati = self._blocchi.popitem(last=False)
            if vecchio in self._sporchi:
                self._scarica(vecchio, dati)
        return tenuto

    def _scarica(self, numero: int, dati: bytearray, corto: int | None = None) -> None:
        while self._scritti < numero:
            vuoto = self._scritti
            self._scritti += 1
            pieno = self._blocchi.get(vuoto)
            self._al_disco(INIZIO + vuoto * SUL_DISCO, self._chiudi(
                bytes(pieno) if pieno is not None else bytes(BLOCCO), struct.pack(">Q", vuoto)))
            self._sporchi.discard(vuoto)
        self._al_disco(INIZIO + numero * SUL_DISCO, self._chiudi(
            bytes(dati if corto is None else dati[:corto]), struct.pack(">Q", numero)))
        self._scritti = max(self._scritti, numero + 1)
        self._sporchi.discard(numero)

    @property
    def dimensione(self) -> int:
        return self._quanto

    def readable(self) -> bool:
        return True

    def writable(self) -> bool:
        return self._scrive

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._dove

    def seek(self, dove: int, da: int = io.SEEK_SET) -> int:
        if da == io.SEEK_CUR:
            dove += self._dove
        elif da == io.SEEK_END:
            dove += self._quanto
        if dove < 0:
            raise ValueError("posizione prima dell'inizio")
        self._dove = dove
        return dove

    def readinto(self, spazio) -> int:
        with self._serratura:
            resta = self._quanto - self._dove
            if resta <= 0 or not len(spazio):
                return 0
            numero, da = divmod(self._dove, BLOCCO)
            quanti = min(len(spazio), BLOCCO - da, resta)
            spazio[:quanti] = memoryview(self._blocco(numero))[da:da + quanti]
            self._dove += quanti
            return quanti

    def read(self, quanti: int = -1) -> bytes:
        with self._serratura:
            resta = max(0, self._quanto - self._dove)
            quanti = resta if quanti is None or quanti < 0 else min(quanti, resta)
            fuori = bytearray(quanti)
            vista, fatti = memoryview(fuori), 0
            while fatti < quanti:
                fatti += self.readinto(vista[fatti:])
            return bytes(fuori)

    def readall(self) -> bytes:
        return self.read(-1)

    def write(self, dati) -> int:
        if not self._scrive:
            raise io.UnsupportedOperation("solo lettura")
        with self._serratura:
            vista = memoryview(dati).cast("B")
            fatti = 0
            while fatti < len(vista):
                numero, da = divmod(self._dove, BLOCCO)
                quanti = min(len(vista) - fatti, BLOCCO - da)
                self._blocco(numero)[da:da + quanti] = vista[fatti:fatti + quanti]
                self._sporchi.add(numero)
                self._dove += quanti
                fatti += quanti
                self._quanto = max(self._quanto, self._dove)
            return fatti

    def truncate(self, quanto: int | None = None) -> int:
        if not self._scrive:
            raise io.UnsupportedOperation("solo lettura")
        with self._serratura:
            quanto = self._dove if quanto is None else quanto
            if quanto > self._quanto:
                raise ValueError("si può solo accorciare")
            self._quanto = quanto
            pieni = self._quanti_blocchi()
            for numero in [n for n in self._blocchi if n >= pieni]:
                del self._blocchi[numero]
                self._sporchi.discard(numero)
            self._scritti = min(self._scritti, pieni)
            if quanto % BLOCCO:
                self._blocco(pieni - 1)[quanto % BLOCCO:] = bytes(BLOCCO - quanto % BLOCCO)
                self._sporchi.add(pieni - 1)
            return quanto

    def finisci(self) -> None:
        with self._serratura:
            if self._finito or not self._scrive:
                return
            quanti = self._quanti_blocchi()
            for numero in range(self._scritti, quanti - 1):
                self._scarica(numero, self._blocco(numero))
            for numero in sorted(self._sporchi):
                if numero < quanti - 1:
                    self._scarica(numero, self._blocchi[numero])
            if quanti:
                ultimo = quanti - 1
                self._scarica(ultimo, self._blocco(ultimo), self._quanto - ultimo * BLOCCO)
            self._file.truncate(INIZIO + self._quanto + quanti * (NUMERO + MARCA))
            self._al_disco(len(self._firma) + SALE,
                           self._chiudi(struct.pack(">Q", self._quanto), b"testa"))
            os.fsync(self._file.fileno())
            self._finito = True

    def close(self) -> None:
        if not self.closed:
            self._file.close()
            self._blocchi.clear()
            super().close()


class Vista(io.RawIOBase):

    def __init__(self, file: FileCifrato):
        super().__init__()
        self.name = file.name
        self._file = file
        self._dove = 0

    def readable(self) -> bool:
        return True

    def writable(self) -> bool:
        return self._file.writable()

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._dove

    def seek(self, dove: int, da: int = io.SEEK_SET) -> int:
        if da == io.SEEK_CUR:
            dove += self._dove
        elif da == io.SEEK_END:
            dove += self._file.dimensione
        self._dove = dove
        return dove

    def read(self, quanti: int = -1) -> bytes:
        with self._file._serratura:
            self._file.seek(self._dove)
            letto = self._file.read(quanti)
            self._dove += len(letto)
            return letto

    def write(self, dati) -> int:
        with self._file._serratura:
            self._file.seek(self._dove)
            fatti = self._file.write(dati)
            self._dove += fatti
            return fatti

    def truncate(self, quanto: int | None = None) -> int:
        return self._file.truncate(self._dove if quanto is None else quanto)


def e_a_blocchi(percorso) -> bool:
    try:
        with open(percorso, "rb") as dentro:
            return dentro.read(len(DEL_FORZIERE)) in FIRME
    except OSError:
        return False


def firma_di(percorso) -> bytes:
    with open(percorso, "rb") as dentro:
        return dentro.read(len(DEL_FORZIERE))


def scorri(percorso: Path, chiave: bytes, nome: str) -> str:
    calcolo = hashlib.sha256()
    with FileCifrato(percorso, chiave, nome) as dentro:
        while pezzo := dentro.read(4 * BLOCCO):
            calcolo.update(pezzo)
    return calcolo.hexdigest()


def scrivi_tutto(percorso: Path, chiave: bytes, nome: str, dati, firma: bytes) -> None:
    calcolo = hashlib.sha256()
    with FileCifrato(percorso, chiave, nome, scrivi=True, firma=firma) as fuori:
        for pezzo in dati:
            calcolo.update(pezzo)
            fuori.write(pezzo)
        fuori.finisci()
    if scorri(percorso, chiave, nome) != calcolo.hexdigest():
        raise OSError(errno.EIO, "la copia cifrata non si rilegge uguale")
