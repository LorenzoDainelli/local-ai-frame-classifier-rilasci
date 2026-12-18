from __future__ import annotations

import csv
import hashlib
import json
import os
import threading
import urllib.request
from collections.abc import Callable
from pathlib import Path

from officina.descrittori.scaricamento import ScaricamentoFallito

INDIRIZZO = "https://storage.googleapis.com/openimages/"
INDICI = {
    "classi": (INDIRIZZO + "v7/oidv7-class-descriptions.csv",
               "2aacb919b207c50f2a084822a5c2736c", 501178),
    "riquadrabili": (INDIRIZZO + "v7/oidv7-class-descriptions-boxable.csv",
                     "c5e7cb6b85d0539b2105db2d1974681f", 12064),
    "etichette": (INDIRIZZO + "v7/oidv7-val-annotations-human-imagelabels.csv",
                  "8720e72fb87b89ac4bad277e076bd1ec", 28392297),
    "riquadri": (INDIRIZZO + "v5/validation-annotations-bbox.csv",
                 "c5e8200df129ea6867e913e8b21fcab9", 25105048),
    "foto": (INDIRIZZO + "2018_04/validation/validation-images-with-rotation.csv",
             "643a54e43b0bab8acce8817b4a569780", 15245485),
}
FOTO = "https://s3.amazonaws.com/open-images-dataset/validation/{}.jpg"
LICENZA_FOTO = "https://creativecommons.org/licenses/by/2.0/"
DRITTA = "0.0"
CON = 40
SENZA = 40
PESO_MEDIO_FOTO = 404_000
PEZZO = 1 << 20
PARTE = ".parte"
CONTROLLATI = "controllati.json"
SCELTE = "scelte.json"
AUTORI = "autori.json"
CHI_SONO = "officina"
UMANE = ("verification", "crowdsource-verification")
LETTERE_BUONE = frozenset("abcdefghijklmnopqrstuvwxyz0123456789 -'")


def peso_degli_indici() -> int:
    return sum(peso for _, _, peso in INDICI.values())


def _md5(file: Path) -> str:
    calcolo = hashlib.md5(usedforsecurity=False)
    with open(file, "rb") as dentro:
        for pezzo in iter(lambda: dentro.read(PEZZO), b""):
            calcolo.update(pezzo)
    return calcolo.hexdigest()


def _sha(file: Path) -> str:
    calcolo = hashlib.sha256()
    with open(file, "rb") as dentro:
        for pezzo in iter(lambda: dentro.read(PEZZO), b""):
            calcolo.update(pezzo)
    return calcolo.hexdigest()


def scarica(url: str, dove: Path, al_pezzo: Callable[[int], None] | None = None,
            fermata: Callable[[], bool] | None = None) -> Path:
    dove.parent.mkdir(parents=True, exist_ok=True)
    parte = dove.with_name(dove.name + PARTE)
    gia = parte.stat().st_size if parte.exists() else 0
    intestazioni = {"User-Agent": CHI_SONO}
    if gia:
        intestazioni["Range"] = f"bytes={gia}-"
    richiesta = urllib.request.Request(url, headers=intestazioni)
    try:
        with urllib.request.urlopen(richiesta, timeout=120) as risposta:
            if gia and risposta.status != 206:
                gia = 0
            with open(parte, "ab" if gia else "wb") as scrivi:
                while True:
                    if fermata and fermata():
                        return dove
                    pezzo = risposta.read(PEZZO)
                    if not pezzo:
                        break
                    scrivi.write(pezzo)
                    if al_pezzo:
                        al_pezzo(len(pezzo))
    except OSError as guasto:
        raise ScaricamentoFallito(
            "Non riesco a scaricare le foto pubbliche della gara: controlla che internet "
            "funzioni e premi di nuovo «Avvia». Riprende da dove era.") from guasto
    os.replace(parte, dove)
    return dove


class Pubbliche:

    def __init__(self, cartella: Path, scarica_file: Callable | None = None):
        self.cartella = Path(cartella)
        self._scarica = scarica_file or scarica
        self._serratura = threading.Lock()
        self._controllati = self._leggi(CONTROLLATI, {})

    def _leggi(self, nome: str, vuoto):
        try:
            return json.loads((self.cartella / nome).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return vuoto

    def _scrivi(self, nome: str, dati) -> None:
        self.cartella.mkdir(parents=True, exist_ok=True)
        nuovo = self.cartella / (nome + PARTE)
        nuovo.write_text(json.dumps(dati), encoding="utf-8")
        os.replace(nuovo, self.cartella / nome)

    def file_di(self, nome: str) -> Path:
        return self.cartella / INDICI[nome][0].rsplit("/", 1)[-1]

    def foto_di(self, numero: str) -> Path:
        return self.cartella / "foto" / f"{numero}.jpg"

    def _buono(self, file: Path, controllo: Callable[[Path], str], voluto: str) -> bool:
        try:
            stato = file.stat()
        except OSError:
            return False
        segno = [voluto, stato.st_size, stato.st_mtime_ns]
        if self._controllati.get(file.name) == segno:
            return True
        if controllo(file) != voluto:
            return False
        self._segna(file.name, segno)
        return True

    def _segna(self, nome: str, segno: list) -> None:
        with self._serratura:
            self._controllati[nome] = segno
            self._scrivi(CONTROLLATI, self._controllati)

    def indici_pronti(self, quali=tuple(INDICI)) -> bool:
        return all(self._buono(self.file_di(n), _md5, INDICI[n][1]) for n in quali)

    def da_scaricare(self) -> int:
        return sum(INDICI[n][2] for n in INDICI if not self.file_di(n).exists())

    def scarica_gli_indici(self, al_pezzo: Callable[[int], None] | None = None,
                           fermata: Callable[[], bool] | None = None,
                           quali=tuple(INDICI)) -> bool:
        for nome in quali:
            url, voluto, _peso = INDICI[nome]
            file = self.file_di(nome)
            if self._buono(file, _md5, voluto):
                continue
            if file.exists():
                os.replace(file, file.with_name(file.name + ".sbagliato"))
            self._scarica(url, file, al_pezzo, fermata)
            if fermata and fermata():
                return False
            if not self._buono(file, _md5, voluto):
                os.replace(file, file.with_name(file.name + ".sbagliato"))
                raise ScaricamentoFallito(
                    "Un elenco di Open Images non è uguale a quello controllato: non lo "
                    "uso, così la gara resta pulita. Riprova più tardi.")
        return True

    def classi(self) -> list[tuple[str, str]]:
        file = self.file_di("classi")
        if not file.exists():
            return []
        with open(file, encoding="utf-8", newline="") as dentro:
            return [(r["LabelName"], r["DisplayName"]) for r in csv.DictReader(dentro)]

    def riquadrabili(self) -> set[str]:
        file = self.file_di("riquadrabili")
        if not file.exists():
            return set()
        with open(file, encoding="utf-8", newline="") as dentro:
            return {r["LabelName"] for r in csv.DictReader(dentro)}

    def proponi(self, parole: list[str], classi=None, riquadrabili=None) -> str | None:
        classi = self.classi() if classi is None else classi
        riquadrabili = self.riquadrabili() if riquadrabili is None else riquadrabili
        per_nome: dict[str, list[str]] = {}
        for etichetta, nome in classi:
            per_nome.setdefault(nome.strip().lower(), []).append(etichetta)
        for parola in parole:
            for forma in forme_di(parola):
                trovate = per_nome.get(forma)
                if trovate:
                    return min(trovate, key=lambda e: (e not in riquadrabili, e))
        return None

    def cerca(self, testo: str, quante: int = 20) -> list[dict]:
        cercato = " ".join(str(testo or "").lower().split())
        if not cercato:
            return []
        riquadrabili = self.riquadrabili()
        uscita = []
        for etichetta, nome in self.classi():
            basso = nome.lower()
            if cercato in basso:
                uscita.append((basso != cercato, not basso.startswith(cercato),
                               etichetta not in riquadrabili, len(nome), nome, etichetta))
        uscita.sort()
        return [{"etichetta": e, "nome": n, "riquadri": not r}
                for _, _, r, _, n, e in uscita[:quante]]

    def nome_di(self, etichetta: str) -> str:
        return dict(self.classi()).get(etichetta, "")

    def scegli(self, etichette: list[str]) -> dict:
        volute = sorted({e for e in etichette if e})
        gia = self._leggi(SCELTE, {})
        if gia.get("etichette") == volute and gia.get("versione") == 1:
            return gia
        dritte, autori = self._foto_dritte()
        si: dict[str, set[str]] = {e: set() for e in volute}
        no: dict[str, set[str]] = {e: set() for e in volute}
        with open(self.file_di("etichette"), encoding="utf-8", newline="") as dentro:
            for riga in csv.DictReader(dentro):
                etichetta = riga["LabelName"]
                if etichetta not in si or riga["Source"] not in UMANE:
                    continue
                if riga["ImageID"] not in dritte:
                    continue
                if float(riga["Confidence"]) >= 0.5:
                    si[etichetta].add(riga["ImageID"])
                else:
                    no[etichetta].add(riga["ImageID"])
        riquadrabili = self.riquadrabili()
        riquadri: dict[tuple[str, str], list] = {}
        disegnate: set[tuple[str, str]] = set()
        with open(self.file_di("riquadri"), encoding="utf-8", newline="") as dentro:
            for riga in csv.DictReader(dentro):
                chiave = (riga["LabelName"], riga["ImageID"])
                if chiave[0] not in si:
                    continue
                if riga["IsDepiction"] == "1":
                    disegnate.add(chiave)
                    continue
                x0, x1 = float(riga["XMin"]), float(riga["XMax"])
                y0, y1 = float(riga["YMin"]), float(riga["YMax"])
                riquadri.setdefault(chiave, []).append(
                    [round(x0, 5), round(y0, 5), round(x1 - x0, 5), round(y1 - y0, 5)])
        fuori: dict = {"versione": 1, "etichette": volute, "classi": {}}
        for etichetta in volute:
            con_riquadri = etichetta in riquadrabili
            buone = []
            for numero in si[etichetta]:
                propri = riquadri.get((etichetta, numero))
                if con_riquadri and not propri:
                    continue
                buone.append(numero)
            senza = no[etichetta] - si[etichetta] - {
                n for (e, n) in disegnate if e == etichetta}
            scelte_si = sorted(buone, key=lambda n: _ordine(f"{etichetta}|si|{n}"))[:CON]
            scelte_no = sorted(senza, key=lambda n: _ordine(f"{etichetta}|no|{n}"))[:SENZA]
            fuori["classi"][etichetta] = {
                "si": [[n, riquadri.get((etichetta, n)) if con_riquadri else None]
                       for n in scelte_si],
                "no": scelte_no, "ci_sono": len(buone), "mancano": len(senza)}
        self._scrivi(SCELTE, fuori)
        gia_autori = self._leggi(AUTORI, {})
        for voce in fuori["classi"].values():
            for numero in [n for n, _ in voce["si"]] + voce["no"]:
                if numero in autori:
                    gia_autori[numero] = autori[numero]
        self._scrivi(AUTORI, gia_autori)
        return fuori

    def _foto_dritte(self) -> tuple[set[str], dict]:
        dritte: set[str] = set()
        autori: dict = {}
        with open(self.file_di("foto"), encoding="utf-8", newline="") as dentro:
            for riga in csv.DictReader(dentro):
                if riga["Rotation"] != DRITTA or riga["License"] != LICENZA_FOTO:
                    continue
                dritte.add(riga["ImageID"])
                autori[riga["ImageID"]] = [riga["Author"], riga["OriginalLandingURL"]]
        return dritte, autori

    def scelte(self) -> dict:
        return self._leggi(SCELTE, {})

    def autori(self) -> dict:
        return self._leggi(AUTORI, {})

    def foto_pronta(self, numero: str) -> bool:
        voluto = self._controllati.get(f"{numero}.jpg")
        return bool(voluto) and self._buono(self.foto_di(numero), _sha, voluto[0])

    def prendi_la_foto(self, numero: str, al_pezzo: Callable[[int], None] | None = None,
                       fermata: Callable[[], bool] | None = None) -> bool:
        if self.foto_pronta(numero):
            return True
        file = self.foto_di(numero)
        self._scarica(FOTO.format(numero), file, al_pezzo, fermata)
        if fermata and fermata():
            return False
        if not _si_apre(file):
            os.replace(file, file.with_name(file.name + ".sbagliato"))
            return False
        stato = file.stat()
        self._segna(file.name, [_sha(file), stato.st_size, stato.st_mtime_ns])
        return True


def _si_apre(file: Path) -> bool:
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(file) as foto:
            foto.load()
            return foto.width > 0 and foto.height > 0
    except (OSError, UnidentifiedImageError, ValueError):
        return False


def _ordine(testo: str) -> str:
    return hashlib.sha256(testo.encode()).hexdigest()


def forme_di(parola: str) -> list[str]:
    base = " ".join(str(parola or "").lower().split())
    if not base or not set(base) <= LETTERE_BUONE:
        return []
    forme = [base]
    if base.endswith("ies"):
        forme.append(base[:-3] + "y")
    if base.endswith("es"):
        forme.append(base[:-2])
    if base.endswith("s"):
        forme.append(base[:-1])
    if base.endswith("y"):
        forme.append(base[:-1] + "ies")
    forme.append(base + "s")
    forme.append(base + "es")
    return list(dict.fromkeys(forme))
