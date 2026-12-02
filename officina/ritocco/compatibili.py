from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from pathlib import Path

from officina.ritocco import taglio

FAMIGLIE_MP4 = ("mov", "mp4", "3gp")
CONTENITORI = (b"moov", b"trak", b"mdia", b"minf", b"stbl", b"edts")

DIVERSO_FORMATO = "è un formato di file diverso ({uno} e {altro})"
DIVERSE_IMMAGINI = "le immagini sono fatte in modo diverso ({motivo})"
DIVERSO_SUONO = "il suono è fatto in modo diverso"
SENZA_SUONO = "uno ha il suono e l'altro no"
DIVERSO_GIRO = "uno è girato in un altro verso"
ILLEGGIBILE = "non riesco a leggere com'è fatto"


@dataclass
class Traccia:
    genere: str
    impronta: str
    scala: int = 0
    giro: bytes = b""
    dettagli: dict = field(default_factory=dict)


@dataclass
class Scheda:
    formato: str
    tracce: list[Traccia]

    def prima(self, genere: str) -> Traccia | None:
        return next((t for t in self.tracce if t.genere == genere), None)


def _scatole(dati: bytes, inizio: int, fine: int):
    dove = inizio
    while dove + 8 <= fine:
        misura, tipo = struct.unpack(">I4s", dati[dove:dove + 8])
        testa = 8
        if misura == 1:
            if dove + 16 > fine:
                return
            misura = struct.unpack(">Q", dati[dove + 8:dove + 16])[0]
            testa = 16
        elif misura == 0:
            misura = fine - dove
        if misura < testa or dove + misura > fine:
            return
        yield tipo, dove + testa, dove + misura
        dove += misura


def _moov(percorso: Path) -> bytes:
    from officina.ritocco.descrizioni import in_lettura

    with in_lettura(percorso) as file:
        file.seek(0, 2)
        totale = file.tell()
        dove = 0
        while dove + 8 <= totale:
            file.seek(dove)
            testa = file.read(16)
            if len(testa) < 8:
                break
            misura, tipo = struct.unpack(">I4s", testa[:8])
            if misura == 1:
                misura = struct.unpack(">Q", testa[8:16])[0]
            elif misura == 0:
                misura = totale - dove
            if misura < 8:
                break
            if tipo == b"moov":
                file.seek(dove)
                return file.read(misura)
            dove += misura
    raise ValueError("moov")


def _cerca(dati: bytes, inizio: int, fine: int, strada: tuple[bytes, ...]):
    for tipo, da, a in _scatole(dati, inizio, fine):
        if tipo == strada[0]:
            if len(strada) == 1:
                return da, a
            trovato = _cerca(dati, da, a, strada[1:])
            if trovato is not None:
                return trovato
    return None


GENERI = {b"vide": "video", b"soun": "audio", b"meta": "dati", b"text": "testo",
          b"sbtl": "sottotitoli", b"tmcd": "tempo", b"subt": "sottotitoli"}


SOLO_NOTE = (b"btrt",)


def _lunghezza(dati: bytes, dove: int) -> tuple[int, int]:
    quanto = 0
    for _ in range(4):
        byte = dati[dove]
        dove += 1
        quanto = (quanto << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return quanto, dove
    raise ValueError("esds")


def _esds_pulito(dati: bytes) -> bytes:
    pulito = bytearray(dati)
    dove = 4
    if pulito[dove] != 0x03:
        raise ValueError("esds")
    _, dove = _lunghezza(pulito, dove + 1)
    bandiere = pulito[dove + 2]
    dove += 3
    if bandiere & 0x80:
        dove += 2
    if bandiere & 0x40:
        dove += 1 + pulito[dove]
    if bandiere & 0x20:
        dove += 2
    if pulito[dove] != 0x04:
        raise ValueError("esds")
    _, dove = _lunghezza(pulito, dove + 1)
    if dove + 13 > len(pulito):
        raise ValueError("esds")
    pulito[dove + 2:dove + 13] = bytes(11)
    return bytes(pulito)


def _figli_puliti(dati: bytes, inizio: int, fine: int) -> bytes:
    pezzi, dove = [], inizio
    for tipo, da, a in _scatole(dati, inizio, fine):
        if da - 8 < dove or a > fine:
            raise ValueError("voce")
        dove = a
        if tipo in SOLO_NOTE:
            continue
        if tipo == b"esds":
            pezzi.append(tipo + _esds_pulito(dati[da:a]))
        elif tipo == b"wave":
            pezzi.append(tipo + _figli_puliti(dati, da, a))
        else:
            pezzi.append(tipo + dati[da:a])
    if dove != fine:
        raise ValueError("voce")
    return b"".join(len(p).to_bytes(4, "big") + p for p in pezzi)


def _fissa(genere: str, dati: bytes, da: int) -> int:
    if genere == "video":
        return 86
    if genere == "audio":
        return {0: 36, 1: 52, 2: 72}[struct.unpack(">H", dati[da + 16:da + 18])[0]]
    raise ValueError("voce")


def _voce_pulita(genere: str, dati: bytes, inizio: int, fine: int) -> bytes:
    if genere not in ("video", "audio"):
        return dati[inizio:fine]
    try:
        pezzi = [dati[inizio:inizio + 8]]
        for _, da, a in _scatole(dati, inizio + 8, fine):
            voce = da - 8
            fissa = _fissa(genere, dati, voce)
            if voce + fissa > a:
                raise ValueError("voce")
            pezzi.append(dati[voce + 4:voce + fissa] + _figli_puliti(dati, voce + fissa, a))
        return b"".join(pezzi)
    except (ValueError, KeyError, IndexError, struct.error):
        return dati[inizio:fine]


def _traccia_mp4(dati: bytes, da: int, a: int) -> Traccia | None:
    gestore = _cerca(dati, da, a, (b"mdia", b"hdlr"))
    tempo = _cerca(dati, da, a, (b"mdia", b"mdhd"))
    elenco = _cerca(dati, da, a, (b"mdia", b"minf", b"stbl", b"stsd"))
    testa = _cerca(dati, da, a, (b"tkhd",))
    if gestore is None or tempo is None or elenco is None or testa is None:
        return None
    genere = GENERI.get(dati[gestore[0] + 8:gestore[0] + 12], "altro")
    versione = dati[tempo[0]]
    if versione == 1:
        scala = struct.unpack(">I", dati[tempo[0] + 20:tempo[0] + 24])[0]
    else:
        scala = struct.unpack(">I", dati[tempo[0] + 12:tempo[0] + 16])[0]
    versione_testa = dati[testa[0]]
    matrice = testa[0] + (52 if versione_testa == 1 else 40)
    giro = dati[matrice:matrice + 36]
    voce = dati[elenco[0]:elenco[1]]
    dettagli = {"voce": voce[8:16]}
    if genere == "video" and len(voce) >= 44:
        dettagli["misura"] = struct.unpack(">HH", voce[40:44])
    pulita = _voce_pulita(genere, dati, elenco[0], elenco[1])
    return Traccia(genere, hashlib.sha256(pulita).hexdigest(), scala, giro, dettagli)


def _scheda_mp4(percorso: Path, formato: str) -> Scheda:
    dati = _moov(percorso)
    tracce = []
    for tipo, da, a in _scatole(dati, 8, len(dati)):
        if tipo == b"trak":
            traccia = _traccia_mp4(dati, da, a)
            tracce.append(traccia if traccia is not None else Traccia(
                "altro", hashlib.sha256(dati[da:a]).hexdigest()))
    return Scheda(formato, tracce)


def _scheda_av(percorso: Path, formato: str) -> Scheda:
    tracce = []
    with taglio.apri(percorso) as contenitore:
        for flusso in contenitore.streams:
            contesto = flusso.codec_context
            parti = [contesto.name, bytes(contesto.extradata or b""),
                     str(flusso.time_base)]
            dettagli = {}
            if flusso.type == "video":
                dettagli = {"misura": (contesto.width, contesto.height),
                            "pixel": contesto.format.name if contesto.format else None,
                            "colori": (contesto.color_primaries, contesto.color_trc,
                                       contesto.colorspace, contesto.color_range)}
            elif flusso.type == "audio":
                dettagli = {"campioni": contesto.sample_rate,
                            "canali": contesto.layout.name if contesto.layout else None,
                            "forma": contesto.format.name if contesto.format else None}
            parti.append(repr(sorted(dettagli.items())))
            giro = b""
            if flusso.type == "video":
                giro = str(_giro_dal_fotogramma(contenitore, flusso)).encode()
            tracce.append(Traccia(flusso.type, hashlib.sha256(
                repr(parti).encode()).hexdigest(), flusso.time_base.denominator, giro,
                dettagli))
    return Scheda(formato, tracce)


def _giro_dal_fotogramma(contenitore, flusso) -> int:
    try:
        contenitore.seek(0, stream=flusso)
        for fotogramma in contenitore.decode(flusso):
            return round(getattr(fotogramma, "rotation", 0) or 0) % 360
    except Exception:                                   # noqa: BLE001
        return 0
    return 0


def scheda(percorso: Path) -> Scheda:
    formato = taglio.formato_di(percorso)
    if formato in FAMIGLIE_MP4:
        return _scheda_mp4(percorso, formato)
    return _scheda_av(percorso, formato)


@dataclass
class Esito:
    si: bool
    perche: str = ""
    lasciate: list[str] = field(default_factory=list)
    tracce: list[dict[int, int]] = field(default_factory=list)


def _abbina(prima: Scheda, altra: Scheda, tenute: list[int]) -> dict[int, int] | None:
    fuori: dict[int, int] = {}
    prese: set[int] = set()
    for indice in tenute:
        traccia = prima.tracce[indice]
        if traccia is prima.prima(traccia.genere) and traccia.genere in ("video", "audio"):
            sua = altra.prima(traccia.genere)
            trovata = None if sua is None else altra.tracce.index(sua)
        else:
            trovata = next((i for i, t in enumerate(altra.tracce) if i not in prese
                            and t.genere == traccia.genere and t.impronta == traccia.impronta
                            and t.scala == traccia.scala), None)
        if trovata is None:
            return None
        prese.add(trovata)
        fuori[indice] = trovata
    return fuori


def _perche_le_immagini(una: Traccia, altra: Traccia) -> str:
    if una.scala != altra.scala:
        return "velocità diverse"
    voce_una, voce_altra = una.dettagli.get("voce"), altra.dettagli.get("voce")
    if voce_una is not None and voce_altra is not None and voce_una[4:8] != voce_altra[4:8]:
        return "codifiche diverse"
    if una.dettagli.get("misura") != altra.dettagli.get("misura"):
        return "misure diverse"
    return "impostazioni diverse"


def confronta(schede: list[Scheda]) -> Esito:
    if not schede:
        return Esito(False, ILLEGGIBILE)
    prima = schede[0]
    for altra in schede[1:]:
        if altra.formato != prima.formato:
            return Esito(False, DIVERSO_FORMATO.format(uno=prima.formato, altro=altra.formato))
    immagini = [s.prima("video") for s in schede]
    if any(i is None for i in immagini):
        return Esito(False, ILLEGGIBILE)
    for altra in immagini[1:]:
        if altra.impronta != immagini[0].impronta or altra.scala != immagini[0].scala:
            return Esito(False, DIVERSE_IMMAGINI.format(
                motivo=_perche_le_immagini(immagini[0], altra)))
        if altra.giro != immagini[0].giro:
            return Esito(False, DIVERSO_GIRO)
    suoni = [s.prima("audio") for s in schede]
    if any(s is None for s in suoni) and not all(s is None for s in suoni):
        return Esito(False, SENZA_SUONO)
    if suoni[0] is not None and any(s.impronta != suoni[0].impronta or s.scala != suoni[0].scala
                                    for s in suoni[1:]):
        return Esito(False, DIVERSO_SUONO)
    lasciate, tenute = [], []
    principali = (prima.prima("video"), prima.prima("audio"))
    for indice, traccia in enumerate(prima.tracce):
        if not any(traccia is p for p in principali) and not all(
                _abbina(prima, s, [indice]) is not None for s in schede[1:]):
            lasciate.append(traccia.genere)
            continue
        tenute.append(indice)
    abbinate = [{i: i for i in tenute}]
    for altra in schede[1:]:
        abbinata = _abbina(prima, altra, tenute)
        if abbinata is None:
            return Esito(False, ILLEGGIBILE)
        abbinate.append(abbinata)
    return Esito(True, "", lasciate, abbinate)


def si_uniscono(percorsi: list[Path]) -> Esito:
    try:
        schede = [scheda(p) for p in percorsi]
    except taglio.TaglioFermato:
        raise
    except (OSError, ValueError, struct.error):
        return Esito(False, ILLEGGIBILE)
    return confronta(schede)
