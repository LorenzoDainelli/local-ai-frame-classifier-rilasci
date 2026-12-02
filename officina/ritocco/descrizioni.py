from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field
from pathlib import Path

DISCESA = (b"moov", b"trak", b"mdia", b"minf", b"stbl")
INIZIO_FIGLI_VIDEO = 86


class DescrizioneSbagliata(ValueError):
    pass


@dataclass
class Scatola:
    tipo: bytes
    corpo: bytes = b""
    figli: list[Scatola] | None = None

    def figlio(self, tipo: bytes) -> Scatola | None:
        return next((f for f in self.figli or [] if f.tipo == tipo), None)

    def figli_di(self, tipo: bytes) -> list[Scatola]:
        return [f for f in self.figli or [] if f.tipo == tipo]

    def in_byte(self) -> bytes:
        dentro = b"".join(f.in_byte() for f in self.figli) if self.figli is not None \
            else self.corpo
        misura = 8 + len(dentro)
        if misura > 0xFFFFFFFF:
            return struct.pack(">I4sQ", 1, self.tipo, misura + 8) + dentro
        return struct.pack(">I4s", misura, self.tipo) + dentro


def _leggi(dati: bytes, inizio: int, fine: int, scendi: bool) -> list[Scatola]:
    fuori: list[Scatola] = []
    dove = inizio
    while dove + 8 <= fine:
        misura, tipo = struct.unpack(">I4s", dati[dove:dove + 8])
        testa = 8
        if misura == 1:
            if dove + 16 > fine:
                raise DescrizioneSbagliata("misura")
            misura = struct.unpack(">Q", dati[dove + 8:dove + 16])[0]
            testa = 16
        elif misura == 0:
            misura = fine - dove
        if misura < testa or dove + misura > fine:
            raise DescrizioneSbagliata("misura")
        if scendi and tipo in DISCESA:
            fuori.append(Scatola(tipo, figli=_leggi(dati, dove + testa, dove + misura, True)))
        else:
            fuori.append(Scatola(tipo, corpo=dati[dove + testa:dove + misura]))
        dove += misura
    if dove != fine:
        raise DescrizioneSbagliata(f"avanzo {dati[dove:fine].hex()} dopo "
                                   f"{[f.tipo.decode('latin-1') for f in fuori]}")
    return fuori


def in_lettura(percorso):
    from officina.sicuro.dall_archivio import DallArchivio

    if isinstance(percorso, DallArchivio):
        return percorso.apri()
    return open(percorso, "rb")


def _cima(percorso: Path) -> list[tuple[bytes, int, int]]:
    scatole = []
    with in_lettura(percorso) as file:
        totale = file.seek(0, os.SEEK_END)
        dove = 0
        while dove + 8 <= totale:
            file.seek(dove)
            testa = file.read(16)
            misura, tipo = struct.unpack(">I4s", testa[:8])
            if misura == 1:
                misura = struct.unpack(">Q", testa[8:16])[0]
            elif misura == 0:
                misura = totale - dove
            if misura < 8 or dove + misura > totale:
                raise DescrizioneSbagliata("misura")
            scatole.append((tipo, dove, misura))
            dove += misura
        if dove != totale:
            raise DescrizioneSbagliata("avanzo")
    return scatole


def _piena(corpo: bytes) -> tuple[bytes, bytes]:
    return corpo[:4], corpo[4:]


def _voci_stsd(corpo: bytes) -> tuple[bytes, list[bytes]]:
    testa, resto = _piena(corpo)
    quante = struct.unpack(">I", resto[:4])[0]
    voci, dove = [], 4
    for _ in range(quante):
        misura = struct.unpack(">I", resto[dove:dove + 4])[0]
        if misura < 8 or dove + misura > len(resto):
            raise DescrizioneSbagliata("stsd")
        voci.append(resto[dove:dove + misura])
        dove += misura
    return testa, voci


def _stsc(corpo: bytes) -> list[tuple[int, int, int]]:
    _, resto = _piena(corpo)
    quante = struct.unpack(">I", resto[:4])[0]
    return [struct.unpack(">III", resto[4 + 12 * i:16 + 12 * i]) for i in range(quante)]


def _stsz(corpo: bytes) -> list[int]:
    _, resto = _piena(corpo)
    uguale, quante = struct.unpack(">II", resto[:8])
    if uguale:
        return [uguale] * quante
    return list(struct.unpack(f">{quante}I", resto[8:8 + 4 * quante]))


def _offset(scatola: Scatola) -> list[int]:
    _, resto = _piena(scatola.corpo)
    quante = struct.unpack(">I", resto[:4])[0]
    forma = "I" if scatola.tipo == b"stco" else "Q"
    return list(struct.unpack(f">{quante}{forma}", resto[4:4 + quante * struct.calcsize(forma)]))


def _gruppi(stsc: list[tuple[int, int, int]], blocchi: int) -> list[tuple[int, int]]:
    fuori = []
    for numero, (primo, quanti, voce) in enumerate(stsc):
        ultimo = stsc[numero + 1][0] - 1 if numero + 1 < len(stsc) else blocchi
        fuori += [(quanti, voce)] * max(0, ultimo - primo + 1)
    if len(fuori) != blocchi:
        raise DescrizioneSbagliata("stsc")
    return fuori


@dataclass
class Traccia:
    trak: Scatola
    stbl: Scatola
    gestore: bytes
    voci: list[bytes] = field(default_factory=list)


def _tracce(moov: Scatola) -> list[Traccia]:
    fuori = []
    for trak in moov.figli_di(b"trak"):
        mdia = trak.figlio(b"mdia")
        hdlr = mdia.figlio(b"hdlr") if mdia else None
        minf = mdia.figlio(b"minf") if mdia else None
        stbl = minf.figlio(b"stbl") if minf else None
        if hdlr is None or stbl is None or len(hdlr.corpo) < 12:
            raise DescrizioneSbagliata("trak")
        stsd = stbl.figlio(b"stsd")
        if stsd is None:
            raise DescrizioneSbagliata("stsd")
        fuori.append(Traccia(trak, stbl, hdlr.corpo[8:12], _voci_stsd(stsd.corpo)[1]))
    return fuori


def leggi_moov(percorso: Path) -> tuple[Scatola, int, int, int]:
    cima = _cima(percorso)
    moov = [(dove, misura) for tipo, dove, misura in cima if tipo == b"moov"]
    if len(moov) != 1:
        raise DescrizioneSbagliata("moov")
    dove, misura = moov[0]
    with in_lettura(percorso) as file:
        file.seek(dove)
        dati = file.read(misura)
    scatole = _leggi(dati, 0, len(dati), True)
    if len(scatole) != 1:
        raise DescrizioneSbagliata("moov")
    return scatole[0], dove, misura, cima[-1][1] + cima[-1][2]


TERMINATORE = b"\0\0\0\0"


def _figli_della_voce(voce: bytes, inizio_figli: int) -> tuple[list[Scatola], bytes]:
    try:
        return _leggi(voce, inizio_figli, len(voce), False), b""
    except DescrizioneSbagliata:
        if len(voce) - inizio_figli < len(TERMINATORE) or not voce.endswith(TERMINATORE):
            raise
    return _leggi(voce, inizio_figli, len(voce) - len(TERMINATORE), False), TERMINATORE


def figlio_della_voce(voce: bytes, tipo: bytes, inizio_figli: int = INIZIO_FIGLI_VIDEO) -> bytes | None:
    for figlio in _figli_della_voce(voce, inizio_figli)[0]:
        if figlio.tipo == tipo:
            return figlio.corpo
    return None


def voce_con(voce: bytes, tipo: bytes, corpo: bytes,
             inizio_figli: int = INIZIO_FIGLI_VIDEO) -> bytes:
    figli, coda = _figli_della_voce(voce, inizio_figli)
    if sum(1 for f in figli if f.tipo == tipo) != 1:
        raise DescrizioneSbagliata("voce")
    nuovi = b"".join(Scatola(f.tipo, corpo=corpo if f.tipo == tipo else f.corpo).in_byte()
                     for f in figli) + coda
    testa = voce[:inizio_figli]
    return struct.pack(">I", inizio_figli + len(nuovi)) + testa[4:] + nuovi


def voci_della_traccia(percorso: Path, numero: int) -> list[bytes]:
    tracce = _tracce(leggi_moov(percorso)[0])
    if not 0 <= numero < len(tracce):
        raise DescrizioneSbagliata("traccia")
    return tracce[numero].voci


def _ricostruisci(stbl: Scatola, scelte: list[int]) -> None:
    stsd = stbl.figlio(b"stsd")
    stsc_scatola = stbl.figlio(b"stsc")
    stsz_scatola = stbl.figlio(b"stsz")
    stco_scatola = stbl.figlio(b"stco") or stbl.figlio(b"co64")
    if None in (stsd, stsc_scatola, stsz_scatola, stco_scatola):
        raise DescrizioneSbagliata("stbl")
    misure = _stsz(stsz_scatola.corpo)
    blocchi = _offset(stco_scatola)
    gruppi = _gruppi(_stsc(stsc_scatola.corpo), len(blocchi))
    if sum(q for q, _ in gruppi) != len(misure) or len(scelte) != len(misure):
        raise DescrizioneSbagliata("campioni")
    nuovi: list[tuple[int, int, int]] = []
    campione = 0
    for inizio, (quanti, _) in zip(blocchi, gruppi, strict=True):
        dove = inizio
        for _ in range(quanti):
            voce = scelte[campione]
            if nuovi and nuovi[-1][2] == voce and nuovi[-1][3] == dove and nuovi[-1][4] == inizio:
                ultimo = nuovi[-1]
                nuovi[-1] = (ultimo[0], ultimo[1] + 1, voce, dove + misure[campione], inizio)
            else:
                nuovi.append((dove, 1, voce, dove + misure[campione], inizio))
            dove += misure[campione]
            campione += 1
    corse: list[tuple[int, int, int]] = []
    for numero, (_, quanti, voce, _, _) in enumerate(nuovi, start=1):
        if not corse or corse[-1][1:] != (quanti, voce):
            corse.append((numero, quanti, voce))
    stsc_scatola.corpo = (stsc_scatola.corpo[:4] + struct.pack(">I", len(corse))
                          + b"".join(struct.pack(">III", *c) for c in corse))
    inizi = [n[0] for n in nuovi]
    if max(inizi, default=0) <= 0xFFFFFFFF:
        nuovo = Scatola(b"stco", corpo=b"\0\0\0\0" + struct.pack(f">I{len(inizi)}I",
                                                                  len(inizi), *inizi))
    else:
        nuovo = Scatola(b"co64", corpo=b"\0\0\0\0" + struct.pack(f">I{len(inizi)}Q",
                                                                  len(inizi), *inizi))
    stbl.figli[stbl.figli.index(stco_scatola)] = nuovo


def aggiungi_voce(percorso: Path, numero: int, voce: bytes, campioni: set[int]) -> None:
    moov, dove, misura, fine = leggi_moov(percorso)
    if dove + misura != fine:
        raise DescrizioneSbagliata("moov non in fondo")
    tracce = _tracce(moov)
    if not 0 <= numero < len(tracce) or tracce[numero].gestore != b"vide":
        raise DescrizioneSbagliata("traccia")
    traccia = tracce[numero]
    if len(traccia.voci) != 1:
        raise DescrizioneSbagliata("voci")
    stsd = traccia.stbl.figlio(b"stsd")
    testa, voci = _voci_stsd(stsd.corpo)
    stsd.corpo = testa + struct.pack(">I", len(voci) + 1) + b"".join(voci) + voce
    quanti = len(_stsz(traccia.stbl.figlio(b"stsz").corpo))
    if campioni and (min(campioni) < 0 or max(campioni) >= quanti):
        raise DescrizioneSbagliata("campioni")
    _ricostruisci(traccia.stbl, [2 if i in campioni else 1 for i in range(quanti)])
    _scrivi_moov(percorso, moov, dove)


def descrizioni_dei_campioni(percorso: Path, numero: int) -> list[int]:
    stbl = _tracce(leggi_moov(percorso)[0])[numero].stbl
    blocchi = _offset(stbl.figlio(b"stco") or stbl.figlio(b"co64"))
    fuori = []
    for quanti, voce in _gruppi(_stsc(stbl.figlio(b"stsc").corpo), len(blocchi)):
        fuori += [voce] * quanti
    return fuori


def _scrivi_moov(percorso: Path, moov: Scatola, dove: int) -> None:
    nuovo = moov.in_byte()
    with percorso.open("r+b") as file:
        file.seek(dove)
        file.write(nuovo)
        file.truncate(dove + len(nuovo))
        file.flush()
        os.fsync(file.fileno())


def rimetti_le_voci(uscita: Path, fonte: Path, coppie: list[tuple[int, int]]) -> list[int]:
    moov, dove, misura, fine = leggi_moov(uscita)
    if dove + misura != fine:
        raise DescrizioneSbagliata("moov non in fondo")
    tracce = _tracce(moov)
    originali = _tracce(leggi_moov(fonte)[0])
    rimesse = []
    for mia, sua in coppie:
        if not (0 <= mia < len(tracce) and 0 <= sua < len(originali)):
            continue
        nostra, loro = tracce[mia], originali[sua]
        if nostra.gestore != loro.gestore or len(nostra.voci) != 1 or len(loro.voci) != 1:
            continue
        if nostra.voci[0][4:8] != loro.voci[0][4:8] or nostra.voci[0] == loro.voci[0]:
            continue
        stsd = nostra.stbl.figlio(b"stsd")
        testa, _ = _voci_stsd(stsd.corpo)
        stsd.corpo = testa + struct.pack(">I", 1) + loro.voci[0]
        nostra.voci = [loro.voci[0]]
        rimesse.append(mia)
    if rimesse:
        _scrivi_moov(uscita, moov, dove)
    return rimesse


VOCI_HEVC = {b"hvc1", b"hev1", b"dvh1", b"dvhe"}
GRUPPO_SYNC = b"sync"


def _lunghezza_hevc(voce: bytes) -> int | None:
    if voce[4:8] not in VOCI_HEVC:
        return None
    hvcc = figlio_della_voce(voce, b"hvcC")
    if hvcc is None or len(hvcc) < 23:
        return None
    return (hvcc[21] & 3) + 1


def _tipo_della_prima_immagine(dati: bytes, lunghezza: int) -> int | None:
    dove = 0
    while dove + lunghezza <= len(dati):
        misura = int.from_bytes(dati[dove:dove + lunghezza], "big")
        dove += lunghezza
        if misura < 2 or dove + misura > len(dati):
            return None
        tipo = (dati[dove] >> 1) & 0x3F
        if tipo < 32:
            return tipo
        dove += misura
    return None


def _stss(corpo: bytes) -> list[int]:
    _, resto = _piena(corpo)
    quante = struct.unpack(">I", resto[:4])[0]
    return list(struct.unpack(f">{quante}I", resto[4:4 + 4 * quante]))


def _gruppi_sync(file, traccia: Traccia) -> tuple[bytes, bytes] | None:
    lunghezze = {_lunghezza_hevc(voce) for voce in traccia.voci}
    if len(lunghezze) != 1 or None in lunghezze:
        return None
    lunghezza = lunghezze.pop()
    stbl = traccia.stbl
    stss = stbl.figlio(b"stss")
    stsz = stbl.figlio(b"stsz")
    stsc = stbl.figlio(b"stsc")
    stco = stbl.figlio(b"stco") or stbl.figlio(b"co64")
    if None in (stss, stsz, stsc, stco):
        return None
    misure = _stsz(stsz.corpo)
    blocchi = _offset(stco)
    inizi = []
    for inizio, (quanti, _) in zip(blocchi, _gruppi(_stsc(stsc.corpo), len(blocchi)), strict=True):
        for _ in range(quanti):
            inizi.append(inizio)
            inizio += misure[len(inizi) - 1]
    if len(inizi) != len(misure):
        raise DescrizioneSbagliata("campioni")
    tipi = {}
    for numero in _stss(stss.corpo):
        if not 1 <= numero <= len(misure):
            raise DescrizioneSbagliata("stss")
        file.seek(inizi[numero - 1])
        tipo = _tipo_della_prima_immagine(file.read(misure[numero - 1]), lunghezza)
        if tipo is None or not 16 <= tipo <= 23:
            return None
        tipi[numero] = tipo
    if not tipi:
        return None
    elenco = sorted(set(tipi.values()))
    sgpd = struct.pack(">B3s4sII", 1, b"\0\0\0", GRUPPO_SYNC, 1, len(elenco)) + bytes(elenco)
    corse: list[list[int]] = []
    for numero in range(1, len(misure) + 1):
        indice = elenco.index(tipi[numero]) + 1 if numero in tipi else 0
        if corse and corse[-1][1] == indice:
            corse[-1][0] += 1
        else:
            corse.append([1, indice])
    sbgp = (struct.pack(">I4sI", 0, GRUPPO_SYNC, len(corse))
            + b"".join(struct.pack(">II", *c) for c in corse))
    return sgpd, sbgp


def _del_gruppo(scatola: Scatola) -> bool:
    return scatola.tipo in (b"sgpd", b"sbgp") and scatola.corpo[4:8] == GRUPPO_SYNC


def metti_i_gruppi_sync(percorso: Path) -> list[int]:
    moov, dove, misura, fine = leggi_moov(percorso)
    if dove + misura != fine:
        raise DescrizioneSbagliata("moov non in fondo")
    tracce = _tracce(moov)
    messe = []
    with in_lettura(percorso) as file:
        for numero, traccia in enumerate(tracce):
            if traccia.gestore != b"vide":
                continue
            gruppi = _gruppi_sync(file, traccia)
            if gruppi is None:
                continue
            figli = [f for f in traccia.stbl.figli if not _del_gruppo(f)]
            stsd = next(i for i, f in enumerate(figli) if f.tipo == b"stsd")
            figli[stsd + 1:stsd + 1] = [Scatola(b"sgpd", corpo=gruppi[0]),
                                        Scatola(b"sbgp", corpo=gruppi[1])]
            traccia.stbl.figli = figli
            messe.append(numero)
    if messe:
        _scrivi_moov(percorso, moov, dove)
    return messe
