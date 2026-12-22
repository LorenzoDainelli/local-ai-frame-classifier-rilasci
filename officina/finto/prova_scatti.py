from __future__ import annotations

import json
import os
import random
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageOps

from officina import registro
from officina.finto import come_iphone, generatore
from officina.finto.prova_scarico import Fermato

MODELLI_PER_ANNO = ((2016, "iPhone 6s"), (2018, "iPhone 8"), (2020, "iPhone 11 Pro"),
                    (2022, "iPhone 13"), (2099, "iPhone 15 Pro"))
CODA_VERTICALE = 6
ORIENTAMENTO = 274
QUALITA_JPEG = 92
UNA_IN_JPEG_OGNI = 8
PER_CARTELLA = 999
PRESET = "superfast"
CRF = 21
FILI_FOTO = 4
FREQUENZA_SENSATA = (5, 240)
INIZIO = datetime.fromisoformat("1970-01-01T00:00:00")
SENZA_DATA = datetime.fromisoformat("2020-06-01T12:00:00")
MOMENTO_DEI_SENZA_DATA = datetime.fromisoformat("2024-05-04T18:30:00")


@dataclass
class Pezzo:
    tipo: str
    chiave: str
    nome: str
    da: str
    quando: str | None = None
    fuso: int = 60
    luogo: tuple[float, float] | None = None
    dettagli: dict = field(default_factory=dict)

    @property
    def file(self) -> list[str]:
        base = Path(self.nome)
        if self.tipo == "live":
            return [str(base.with_suffix(".HEIC").as_posix()), base.with_suffix(".MOV").as_posix()]
        return [self.nome]


def _dove(luogo: dict | None) -> tuple[float, float] | None:
    return None if not luogo else (luogo["latitudine"], luogo["longitudine"])


def modello_del(quando: datetime) -> str:
    return next(modello for anno, modello in MODELLI_PER_ANNO if quando.year < anno)


def piano(elenco: dict) -> list[Pezzo]:
    grezzi: list[tuple[str, str, dict]] = []
    for foto in elenco["foto"]:
        grezzi.append(("foto", foto["id"], foto))
    sha = {voce["url"]: voce["sha1"] for voce in elenco["video"]}
    durate = {voce["url"]: voce for voce in elenco["video"]}
    for voce in elenco["video"]:
        grezzi.append(("video", voce["sha1"], voce))
    for numero, live in enumerate(elenco["live"]):
        grezzi.append(("live", f"live-{numero:02d}", live))
    grezzi.sort(key=lambda t: (t[2].get("data") or "9999", t[0], t[1]))

    pezzi: list[Pezzo] = []
    nomi: dict[str, str] = {}
    for posto, (tipo, chiave, dati) in enumerate(grezzi):
        cartella = f"DCIM/{100 + posto // PER_CARTELLA}APPLE"
        numero = posto % PER_CARTELLA + 1
        comune = {"quando": dati.get("data"), "fuso": 60 if dati.get("fuso_minuti") is None else dati["fuso_minuti"],
                  "luogo": _dove(dati.get("luogo"))}
        if tipo == "foto":
            coda = ".JPG" if int(chiave[-4:], 16) % UNA_IN_JPEG_OGNI == 0 else ".HEIC"
            pezzo = Pezzo("foto", chiave, f"{cartella}/IMG_{numero:04d}{coda}",
                          f"foto/{chiave}.jpg", **comune,
                          dettagli={"rotazione": dati["rotazione"] or 0,
                                    "lato": dati["lato_lungo_finale"]})
            nomi[chiave] = pezzo.nome
        elif tipo == "video":
            pezzo = Pezzo("video", chiave, f"{cartella}/IMG_{numero:04d}.MOV",
                          f"video/{chiave}.webm", **comune,
                          dettagli=_del_video(dati))
        else:
            voce = durate[dati["video"]]
            pezzo = Pezzo("live", chiave, f"{cartella}/IMG_{numero:04d}.HEIC",
                          f"video/{sha[dati['video']]}.webm", **comune,
                          dettagli={**_del_video(voce), "istante": dati["istante_s"],
                                    "durata": dati["durata_s"],
                                    "durata_origine": voce["durata_s"]})
        pezzi.append(pezzo)

    for gruppo, cartella in (("doppioni", "Copie"), ("rotti", "Da controllare")):
        for voce in elenco[gruppo]:
            da = nomi[voce["id"]]
            coda = Path(da).suffix if voce["modo"] in ("identico", "troncato",
                                                       "intestazione_rovinata") else ".JPG"
            pezzi.append(Pezzo("doppione" if gruppo == "doppioni" else "rotto", voce["id"],
                               f"{cartella}/{Path(da).stem} ({voce['modo'].replace('_', ' ')})"
                               f"{coda}", da, dettagli=dict(voce)))
    return pezzi


def _del_video(voce: dict) -> dict:
    fps = voce.get("fps") or 0
    basso, alto = FREQUENZA_SENSATA
    frequenza = None if basso <= fps <= alto else str(voce.get("fps_nominale") or 30)
    return {"frequenza": frequenza, "pixel": voce["larghezza"] * voce["altezza"] / 1e6,
            "lavoro": voce["durata_s"] * min(fps or 30, 60 if frequenza is None else 30)
            * voce["larghezza"] * voce["altezza"] / 1e6}


def costo(pezzo: Pezzo) -> float:
    if pezzo.tipo == "video":
        return 5.0 + pezzo.dettagli["lavoro"]
    if pezzo.tipo == "live":
        return 5.0 + pezzo.dettagli["lavoro"] * min(
            1.0, 2 * pezzo.dettagli["durata"] / max(pezzo.dettagli["durata_origine"], 0.1))
    if pezzo.tipo == "foto":
        return 25.0 if pezzo.dettagli["lato"] <= 1024 else 180.0
    return 2.0


def raddrizza(immagine: Image.Image, rotazione: int) -> Image.Image:
    giri = {90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180,
            270: Image.Transpose.ROTATE_270}
    return immagine.transpose(giri[rotazione]) if rotazione in giri else immagine


def dritta(aperta: Image.Image) -> Image.Image:
    return ImageOps.exif_transpose(aperta).convert("RGB")


def converti_foto(origine: Path, arrivo: Path, pezzo: Pezzo) -> None:
    with Image.open(origine) as aperta:
        lavoro = raddrizza(aperta.convert("RGB"), pezzo.dettagli["rotazione"])
    grande = max(lavoro.size)
    lato = pezzo.dettagli["lato"]
    if lato != grande:
        lavoro = lavoro.resize((max(1, round(lavoro.width * lato / grande)),
                                max(1, round(lavoro.height * lato / grande))),
                               Image.Resampling.LANCZOS)
    formato = {"format": "JPEG", "quality": QUALITA_JPEG} if arrivo.suffix == ".JPG" else \
        {"format": "HEIF", "quality": come_iphone.QUALITA_HEIC}
    if pezzo.quando:
        quando = datetime.fromisoformat(pezzo.quando)
        orientamento = 1
        if lavoro.height > lavoro.width:
            lavoro = lavoro.transpose(Image.Transpose.ROTATE_90)
            orientamento = CODA_VERTICALE
        formato["exif"] = generatore.costruisci_exif(
            quando, pezzo.fuso, modello_del(quando), None, pezzo.luogo, orientamento)
    lavoro.save(arrivo, **formato)


def _scatto(pezzo: Pezzo) -> come_iphone.Scatto:
    quando = datetime.fromisoformat(pezzo.quando) if pezzo.quando else SENZA_DATA
    return come_iphone.Scatto(quando, pezzo.fuso, pezzo.luogo, modello_del(quando))


def _frequenza(pezzo: Pezzo) -> Fraction | None:
    scritta = pezzo.dettagli.get("frequenza")
    return Fraction(scritta) if scritta else None


def _data_del_file(file: Path, pezzo: Pezzo) -> None:
    quando = (datetime.fromisoformat(pezzo.quando) if pezzo.quando else MOMENTO_DEI_SENZA_DATA)
    secondi = (quando - timedelta(minutes=pezzo.fuso) - INIZIO).total_seconds()
    os.utime(file, (secondi, secondi))


class Conversione:

    def __init__(self, scaricati: Path, scatti: Path, pezzi: list[Pezzo],
                 basta: threading.Event, al_passo=None):
        self.scaricati = Path(scaricati)
        self.scatti = Path(scatti)
        self.pezzi = pezzi
        self.basta = basta
        self.al_passo = al_passo or (lambda _parte: None)
        self.totale = sum(costo(p) for p in pezzi) or 1.0
        self.fatto = 0.0
        self.mancanti: list[str] = []
        self._lucchetto = threading.Lock()

    def tutto(self) -> list[str]:
        foto = [p for p in self.pezzi if p.tipo == "foto"]
        with ThreadPoolExecutor(FILI_FOTO, thread_name_prefix="prova-foto") as fili:
            for _ in fili.map(self._uno, foto):
                pass
        for pezzo in self.pezzi:
            if pezzo.tipo != "foto":
                self._uno(pezzo)
        return self.mancanti

    def _uno(self, pezzo: Pezzo) -> None:
        if self.basta.is_set():
            raise Fermato()
        arrivi = [self.scatti / nome for nome in pezzo.file]
        origine = (self.scatti if pezzo.tipo in ("doppione", "rotto") else self.scaricati) / pezzo.da
        if not all(arrivo.exists() for arrivo in arrivi):
            if not origine.exists():
                self.mancanti.append(pezzo.nome)
            else:
                self._fai(pezzo, origine, arrivi)
        self._avanti(costo(pezzo))

    def _avanti(self, quanto: float) -> None:
        with self._lucchetto:
            self.fatto += quanto
            parte = self.fatto / self.totale
        self.al_passo(min(1.0, parte))

    def _dentro_il_video(self, pezzo: Pezzo):
        prima = self.fatto
        intero = costo(pezzo)
        fotogrammi = max(1.0, pezzo.dettagli["lavoro"])

        def al_fotogramma(indice: int) -> None:
            if self.basta.is_set():
                raise Fermato()
            if indice % 15 == 0:
                parte = min(0.99, indice * pezzo.dettagli.get("pixel", 0.0) / fotogrammi)
                self.al_passo(min(1.0, (prima + intero * parte) / self.totale))

        return al_fotogramma

    def _fai(self, pezzo: Pezzo, origine: Path, arrivi: list[Path]) -> None:
        cartella = arrivi[0].parent
        cartella.mkdir(parents=True, exist_ok=True)
        if pezzo.tipo == "live":
            self._fai_live(pezzo, origine, arrivi)
        else:
            parte = arrivi[0].with_name(f"parte-{arrivi[0].name}")
            if pezzo.tipo == "foto":
                converti_foto(origine, parte, pezzo)
            elif pezzo.tipo == "video":
                come_iphone.converti_video(
                    origine, parte, _scatto(pezzo), crf=CRF, preset=PRESET,
                    frequenza=_frequenza(pezzo), al_fotogramma=self._dentro_il_video(pezzo))
            else:
                _rovina_o_copia(pezzo, origine, parte)
            parte.replace(arrivi[0])
        if pezzo.tipo in ("foto", "video", "live"):
            for arrivo in arrivi:
                _data_del_file(arrivo, pezzo)

    def _fai_live(self, pezzo: Pezzo, origine: Path, arrivi: list[Path]) -> None:
        base = f"parte-{arrivi[0].stem}"
        foto, video, _ = come_iphone.live_photo(
            origine, pezzo.dettagli["istante"], arrivi[0].parent, base, _scatto(pezzo),
            pezzo.dettagli["durata"], pezzo.dettagli["durata_origine"], preset=PRESET,
            frequenza=_frequenza(pezzo))
        video.replace(arrivi[1])
        foto.replace(arrivi[0])


def _rovina_o_copia(pezzo: Pezzo, origine: Path, arrivo: Path) -> None:
    voce = pezzo.dettagli
    modo = voce["modo"]
    if modo == "identico":
        come_iphone.doppione_identico(origine, arrivo)
    elif modo == "ricompresso":
        come_iphone.doppione_ricompresso(origine, arrivo, voce["qualita"])
    elif modo == "rimpicciolito":
        come_iphone.doppione_rimpicciolito(origine, arrivo, voce["lato_lungo"])
    elif modo == "troncato":
        come_iphone.file_troncato(origine, arrivo, voce["tieni_frazione"])
    elif modo == "intestazione_rovinata":
        come_iphone.intestazione_rovinata(origine, arrivo, voce["byte_rovinati"])
    else:
        raise ValueError(f"non so fare «{modo}»")


def butta_i_pezzi_a_meta(scatti: Path) -> int:
    quanti = 0
    for file in list(Path(scatti).rglob("parte-*")):
        if file.is_file() and not file.is_symlink():
            file.unlink()
            quanti += 1
    return quanti


def scrivi_il_foglio(pezzi: list[Pezzo], dove: Path) -> None:
    dove.write_text(json.dumps([asdict(p) for p in pezzi], ensure_ascii=False), encoding="utf-8")


def leggi_il_foglio(dove: Path) -> list[Pezzo]:
    return [Pezzo(**voce) for voce in json.loads(dove.read_text(encoding="utf-8"))]


def foto_da_aggiungere(cartella: Path, quante: int = 12) -> None:
    cartella = Path(cartella)
    if cartella.exists() and any(cartella.iterdir()):
        return
    generatore.genera(cartella, quanti=quante, seme=random.Random(quante).randint(1, 999),
                      con_rotti=False, leggero=True)
    registro.evento("prova.da_aggiungere", quante=quante)


__all__ = ["Conversione", "Pezzo", "butta_i_pezzi_a_meta", "converti_foto", "costo",
           "dritta", "foto_da_aggiungere", "leggi_il_foglio", "piano", "raddrizza",
           "scrivi_il_foglio"]
