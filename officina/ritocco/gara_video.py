from __future__ import annotations

import json
import shutil
import threading
import time
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Callable

from PIL import Image, ImageFilter

from officina import registro
from officina.descrittori import vettori
from officina.errori import ErroreOfficina
from officina.ritocco import (
    elenco,
    gara_live,
    gara_raccolta,
    maschere,
    pellicola,
    ricontrollo,
    togli_wan,
    togliere,
    togliere_video,
)

COSA = "gara_video"
CARTELLA = "gara-video"
VOTI = "voti.json"
SCELTI = "togli_video_motori"
SCELTI_FOTO = "togli_foto_motori"
SCELTI_LIVE = "togli_live_motori"
PRIMI = 2
ASPETTA_LA_SCHEDA = 30.0
CANDIDATI = ("svor", "effecterase", "h3remover")
NECESSARI = ("svor", "effecterase")
CANDIDATI_FOTO = ("objectclear", "osor", "qwen")
LIMITE = 6 * 3600.0
PARTE_DELLE_FOTO = 1 / 3
DOVE_LE_FOTO = (1 / 6, 1 / 2, 5 / 6)
MARGINE_DI_TEMPO = 0.95
OGNI_QUANTI = 5
AVANZO = 20
SALTATI_AL_MASSIMO = 3
AVANZO_MINIMO = 0.001
CON, SENZA, BUCO = "con.mp4", "senza.mp4", "buco.mp4"
NON_PRONTO = "non è installato"
NON_REGGE = "non regge su questo computer"
SENZA_PROVE = "Non ci sono video di prova: la gara non può partire."


@dataclass(frozen=True)
class Giro:

    chi: str
    candidati: tuple[str, ...]
    necessari: tuple[str, ...]
    scelti: str
    parte: float
    su: str


def _psnr(a, b, dove) -> float | None:
    numpy = vettori.numpy_o_spiega()
    if not dove.any():
        return None
    errore = float(((a.astype(numpy.float32) - b.astype(numpy.float32))[dove] ** 2).mean())
    return 99.0 if errore <= 1e-9 else 10.0 * float(numpy.log10(255.0 ** 2 / errore))


def _media(valori) -> float | None:
    valori = [valore for valore in valori if valore is not None]
    return round(sum(valori) / len(valori), 3) if valori else None


def prove(cartella: Path) -> list[Path]:
    dove = Path(cartella) / "prove"
    if not dove.is_dir():
        return []
    return gara_raccolta.in_ordine([clip for clip in dove.iterdir()
                                    if all((clip / nome).is_file()
                                           for nome in (CON, SENZA, BUCO))])


def strato_del_buco(percorso: Path) -> pellicola.Strato:
    numpy = vettori.numpy_o_spiega()
    tutte: dict[int, bytes] = {}
    larga = alta = 0
    for numero, quadro in enumerate(togliere_video.leggi(percorso)):
        alta, larga = quadro.shape[:2]
        piena = numpy.asarray(quadro).max(axis=2) > 127
        if piena.any():
            tutte[numero] = maschere.comprimi(piena, (0, 0), larga, alta)
        quanti = numero + 1
    if not tutte:
        raise togliere.NienteDaTogliere("Nel video di prova non c'è niente da togliere.")
    return pellicola.Strato(larga, alta, quanti, tutte, elenco.OGGETTO)


def _buco_intero(strato: pellicola.Strato, numero: int):
    numpy = vettori.numpy_o_spiega()
    dati = strato.maschere.get(numero)
    if dati is None:
        return numpy.zeros((strato.altezza, strato.larghezza), dtype=bool)
    return maschere.intera(maschere.per_misura(maschere.apri(dati), strato.larghezza,
                                               strato.altezza))


class _Ombre:

    def __init__(self):
        self.rimasto = 0.0
        self.da_togliere = 0.0
        self.pixel = 0
        self.guardati = 0

    def guarda(self, rifatto, vero, con, fuori) -> None:
        numpy = vettori.numpy_o_spiega()
        liscio = ImageFilter.GaussianBlur(2)
        tre = [numpy.asarray(Image.fromarray(pixel, "RGB").filter(liscio), dtype=numpy.float32)
               for pixel in (rifatto, vero, con)]
        prima = numpy.abs(tre[2] - tre[1]).max(axis=2)
        dove = fuori & (prima > AVANZO)
        self.guardati += fuori.size
        self.pixel += int(dove.sum())
        self.da_togliere += float(prima[dove].sum())
        self.rimasto += float(numpy.abs(tre[0] - tre[1]).max(axis=2)[dove].sum())

    def voto(self) -> float | None:
        if not self.guardati or self.pixel < self.guardati * AVANZO_MINIMO:
            return None
        return round(max(0.0, 1.0 - self.rimasto / self.da_togliere), 3)


def vota(clip: Path, toppa: Path, fatto: dict, strato: pellicola.Strato,
         cerca: ricontrollo.Cerca | None = None, dove_guardare: Path | None = None,
         tieni: Callable[..., None] | None = None) -> dict:
    numpy = vettori.numpy_o_spiega()
    voluti = _dove_le_foto(strato) if tieni is not None else []
    x, y, larga, alta = fatto["x"], fatto["y"], fatto["larghezza"], fatto["altezza"]
    uguale, resto, bordi = [], [], []
    mezzo = strato.quanti // 2
    resta = False
    ombre = _Ombre()
    pesi = togliere_video.Peso(x, y, larga, alta, (strato.larghezza, strato.altezza))
    for numero, (rifatto, vero, con) in enumerate(zip(
            togliere_video.leggi(toppa), togliere_video.leggi(clip / SENZA),
            togliere_video.leggi(clip / CON), strict=False)):
        buco = _buco_intero(strato, numero)[y:y + alta, x:x + larga]
        qui = con[y:y + alta, x:x + larga]
        peso = pesi.al(rifatto, qui, buco)[..., None]
        zona = qui.astype(numpy.float32)
        messo = (zona * (1.0 - peso) + rifatto.astype(numpy.float32) * peso).astype(numpy.uint8)
        vero_qui = vero[y:y + alta, x:x + larga]
        uguale.append(_psnr(messo, vero_qui, buco))
        if numero in voluti:
            tutto = con.copy()
            tutto[y:y + alta, x:x + larga] = messo
            tieni(numero, tutto, _buco_intero(strato, numero))
        if numero % OGNI_QUANTI == 0:
            ombre.guarda(messo, vero_qui, qui, togliere_video.alfa(buco) == 0)
        resto.append(_psnr(messo, zona.astype(numpy.uint8), ~(peso[..., 0] > 0)))
        if not buco.any():
            continue
        alfa = Image.fromarray((peso[..., 0] * 255).astype(numpy.uint8), "L")
        immagine = Image.fromarray(rifatto, "RGB").convert("RGBA")
        immagine.putalpha(alfa)
        intera = Image.fromarray(con, "RGB")
        toppa_qui = togliere.Toppa(x, y, immagine, False)
        dopo = toppa_qui.metti(intera)
        bordi.append(ricontrollo.bordo_visibile(dopo, toppa_qui))
        if numero == mezzo and cerca is not None and dove_guardare is not None:
            intero = numpy.zeros((strato.altezza, strato.larghezza), dtype=bool)
            intero[y:y + alta, x:x + larga] = buco
            dopo.save(dove_guardare)
            try:
                resta = ricontrollo.controlla(dopo, toppa_qui, intero, cerca,
                                              dove_guardare).resta
            finally:
                dove_guardare.unlink(missing_ok=True)
    return {"resta": resta, "tremola": bool(fatto.get("tremola")), "uguale": _media(uguale),
            "resto": _media(resto), "ombre": ombre.voto(), "bordo": bool(bordi) and sum(bordi) * 2 > len(bordi)}


def _dove_le_foto(strato: pellicola.Strato) -> list[int]:
    pieni = sorted(strato.maschere)
    return sorted({pieni[int(len(pieni) * parte)] for parte in DOVE_LE_FOTO})


def _pezzi_di_foto(clip: Path, strato: pellicola.Strato) -> list[tuple]:
    voluti = _dove_le_foto(strato)
    return [(numero, con.copy(), vero.copy()) for numero, (con, vero) in enumerate(zip(
        togliere_video.leggi(clip / CON), togliere_video.leggi(clip / SENZA), strict=False))
        if numero in voluti]


def vota_foto(con, vero, buco, toppa: togliere.Toppa,
              cerca: ricontrollo.Cerca | None = None, dove_guardare: Path | None = None,
              tieni: Callable[..., None] | None = None) -> dict:
    numpy = vettori.numpy_o_spiega()
    dopo = toppa.metti(Image.fromarray(con, "RGB"))
    messo = numpy.asarray(dopo)
    if tieni is not None:
        tieni(messo, buco)
    qui = (slice(toppa.y, toppa.y + toppa.immagine.height),
           slice(toppa.x, toppa.x + toppa.immagine.width))
    fuori = numpy.asarray(toppa.immagine.getchannel("A")) == 0
    ombre = _Ombre()
    ombre.guarda(messo[qui], vero[qui], con[qui], togliere_video.alfa(buco[qui]) == 0)
    resta = False
    if cerca is not None and dove_guardare is not None:
        dopo.save(dove_guardare)
        try:
            resta = ricontrollo.controlla(dopo, toppa, buco, cerca, dove_guardare).resta
        finally:
            dove_guardare.unlink(missing_ok=True)
    return {"resta": resta, "uguale": _psnr(messo, vero, buco),
            "resto": _psnr(messo[qui], con[qui], fuori), "ombre": ombre.voto(),
            "bordo": ricontrollo.bordo_visibile(dopo, toppa)}


def _insieme(voti: list[dict]) -> dict:
    return {"resta": any(voto["resta"] for voto in voti), "tremola": False,
            **{quale: _media(voto[quale] for voto in voti)
               for quale in ("uguale", "resto", "ombre")},
            "bordo": sum(voto["bordo"] for voto in voti) * 2 > len(voti)}


def _medie(fatte: list[dict]) -> dict:
    quante = len(fatte)
    return {"quante": quante,
            "resta": round(sum(voto["resta"] for voto in fatte) / quante, 3),
            "tremola": round(sum(voto["tremola"] for voto in fatte) / quante, 3),
            "uguale": _media(voto["uguale"] for voto in fatte),
            "resto": _media(voto["resto"] for voto in fatte),
            "ombre": _media(voto.get("ombre") for voto in fatte),
            "bordo": round(sum(voto["bordo"] for voto in fatte) / quante, 3),
            "secondi": _media(voto.get("secondi") for voto in fatte)}


def riassumi(voti: dict, solo: set[str] | None = None) -> dict:
    righe = []
    for chi, suoi in voti.items():
        if not isinstance(suoi, dict) or suoi.get("non_pronto"):
            continue
        fatte = {nome: voto for nome, voto in suoi.get("clip", {}).items()
                 if isinstance(voto, dict) and (solo is None or nome in solo)}
        if not fatte:
            continue
        riga = {"chi": chi, **_medie(list(fatte.values()))}
        difficili = [voto for nome, voto in fatte.items() if gara_raccolta.difficile(nome)]
        riga["difficili"] = _medie(difficili) if difficili else None
        righe.append(riga)
    return {"classifica": sorted(righe, key=ordine)}


def ordine(riga: dict) -> tuple:
    conta = riga.get("difficili") or riga
    return (conta["resta"], conta["tremola"], -(conta["uguale"] or 0.0),
            -(conta["ombre"] or 0.0), -(conta["resto"] or 0.0), conta["bordo"], riga["chi"])


def titolo(chi: str) -> str:
    from officina.ritocco import pesi_gara

    return pesi_gara.elenco()["modelli"].get(chi, {}).get("titolo", chi)


def in_comune(candidati: dict) -> set[str]:
    fatti = [set(suoi["clip"]) for suoi in candidati.values()
             if not suoi.get("non_pronto") and suoi.get("clip")]
    return set.intersection(*fatti) if fatti else set()


def quanti_ce_ne_stanno(secondi: list[float], restano: float, tutti: int) -> int:
    giro = sum(secondi)
    if giro <= 0:
        return tutti
    return max(1, min(tutti, 1 + int(max(0.0, restano) * MARGINE_DI_TEMPO / giro)))


def _leggi_i_voti(cartella: Path) -> dict:
    percorso = Path(cartella) / VOTI
    if not percorso.is_file():
        return {}
    try:
        dati = json.loads(percorso.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return dati if isinstance(dati, dict) else {}


def _scrivi_i_voti(cartella: Path, voti: dict) -> None:
    percorso = Path(cartella) / VOTI
    parziale = percorso.with_name(percorso.name + ".parziale")
    parziale.write_text(json.dumps(voti, ensure_ascii=False, indent=1), encoding="utf-8")
    parziale.replace(percorso)


class Gara:

    def __init__(self, archivio, cartella: Path | None = None,
                 candidati: tuple[str, ...] = CANDIDATI, foto: tuple[str, ...] = (),
                 apri: Callable[..., object] = togliere.apri,
                 scarica: Callable[[Path], None] | None = None,
                 cerca: ricontrollo.Cerca | None = None, turno=None, limite: float = LIMITE,
                 orologio: Callable[[], float] = time.monotonic):
        from officina.web.lavori import Lavoro

        self.archivio = archivio
        self.cartella = Path(cartella) if cartella else Path(archivio.dove.modelli) / CARTELLA
        self.giri = tuple(giro for giro in (
            Giro("foto", tuple(foto), tuple(foto), SCELTI_FOTO, PARTE_DELLE_FOTO, "sulla foto"),
            Giro("video", tuple(candidati), NECESSARI, SCELTI, 1.0, "sul video"))
            if giro.candidati)
        self._apri = apri
        self._scarica = scarica
        self.cerca = cerca
        self._turno = turno
        self.limite = limite
        self._orologio = orologio
        self.lavoro = Lavoro(COSA, scheda=True, avvisa=True)
        self._fermati = threading.Event()
        self._chi = ""

    @property
    def turno(self):
        if self._turno is None:
            from officina.web import lavori

            return lavori.turno
        return self._turno

    def _ci_sono_tutti(self, giro: Giro) -> bool:
        from officina.ritocco import pesi_gara

        return all(chi in togliere.MOTORI
                   and pesi_gara.e_in_casa(Path(self.archivio.dove.modelli), chi)
                   for chi in giro.candidati if chi in giro.necessari)

    def _pronti(self) -> list[Giro]:
        return [giro for giro in self.giri
                if any(chi in togliere.MOTORI for chi in giro.candidati)
                and self._ci_sono_tutti(giro)]

    def pronta(self) -> bool:
        if not self._pronti():
            return False
        return self._scarica is not None or bool(prove(self.cartella))

    def parti(self) -> bool:
        if self.lavoro.sta_lavorando or not self.pronta():
            return False
        self._fermati.clear()
        return self.lavoro.parti(self._gira, nome=COSA)

    def ferma(self, aspetta: float = 0.0) -> None:
        self._fermati.set()
        if aspetta:
            self.lavoro.aspetta_che_finisca(aspetta)

    def come_va(self) -> dict:
        stato = self.lavoro.come_va()
        voti = _leggi_i_voti(self.cartella)
        stato["classifica"] = riassumi(voti.get("candidati", {}))["classifica"]
        stato["finita"] = voti.get("finita")
        stato["foto"] = voti.get("foto", {}).get("finita")
        stato["primi"] = {cosa: [titolo(chi) for chi in finita["primi"]]
                          for cosa, finita in (("foto", stato["foto"]), ("video", stato["finita"]))
                          if finita}
        live = [{**riga, "titolo": f"{titolo(riga['foto'])} + {titolo(riga['video'])}"}
                for riga in voti.get("live") or []]
        stato["live"] = [live[0]["titolo"]] if live else None
        stato["voti"] = {"foto": self._voti_da_leggere(voti.get("foto", {})),
                         "video": self._voti_da_leggere(voti), "live": live}
        return stato

    @staticmethod
    def _voti_da_leggere(voti: dict) -> list[dict]:
        candidati = voti.get("candidati", {})
        righe = (voti.get("finita") or {}).get("classifica") or riassumi(candidati)["classifica"]
        fuori = [{"titolo": titolo(chi), "fuori": suoi["non_pronto"]}
                 for chi, suoi in candidati.items() if suoi.get("non_pronto")]
        return [{**riga, "titolo": titolo(riga["chi"])} for riga in righe] + fuori

    def _intensita(self) -> int:
        return int(self.archivio.impostazione("intensita_scheda") or 100)

    def _prendi_la_scheda(self) -> None:
        try:
            self._aspetta_la_scheda()
        finally:
            self.lavoro.in_pausa(False)

    def _aspetta_la_scheda(self) -> None:
        while not self.turno.prendi_se_libera(self.lavoro):
            if self.turno.chi is self.lavoro:
                return
            self.lavoro.di("aspetto che la scheda si liberi")
            self.lavoro.in_pausa(True)
            if self._fermati.wait(ASPETTA_LA_SCHEDA):
                raise pellicola.Fermato()

    def _gira(self) -> None:
        try:
            self._prendi_la_scheda()
            self._corri()
        except pellicola.Fermato:
            self.lavoro.di("gara fermata: riprende da qui")
        finally:
            self.turno.lascia(self.lavoro)

    def _corri(self) -> None:
        from officina.descrittori import torcia

        self.cartella.mkdir(parents=True, exist_ok=True)
        voti = _leggi_i_voti(self.cartella)
        giri = [giro for giro in self._pronti() if "finita" not in self._del_giro(voti, giro)]
        if not giri:
            self.lavoro.di("la gara è già finita")
            return
        self.lavoro.fasi(scarico=5, **({"foto": 30, "video": 65} if len(giri) > 1
                                       else {giri[0].chi: 95}))
        if not prove(self.cartella) and self._scarica is not None:
            self.lavoro.fase("scarico")
            self.lavoro.di("scarico i video pubblici di prova")
            self._scarica(self.cartella)
        clip = prove(self.cartella)
        if not clip:
            raise ErroreOfficina(SENZA_PROVE, codice="gara_video_senza_prove")
        self._freno = torcia.Freno(self._intensita(), fermato=self._fermati.is_set)
        (self.cartella / "fatti").mkdir(exist_ok=True)
        self._clip = len(clip)
        self._tutti = voti
        self._partito, self._gia = self._orologio(), float(voti.get("secondi") or 0.0)
        for giro in giri:
            self.lavoro.fase(giro.chi)
            self._un_giro(giro, self._del_giro(voti, giro), clip)
        self._le_live(voti)
        shutil.rmtree(self.cartella / "prove", ignore_errors=True)
        if all("finita" in self._del_giro(voti, giro) for giro in self.giri):
            shutil.rmtree(self.cartella / "fatti", ignore_errors=True)

    def _le_live(self, voti: dict) -> None:
        foto = voti.get("foto", {})
        if "finita" not in foto or "finita" not in voti:
            return
        voti["live"] = gara_live.classifica(
            self.cartella / "fatti", foto["candidati"], voti["candidati"],
            foto["finita"]["primi"], voti["finita"]["primi"])
        self._segna()
        if voti["live"]:
            prima = voti["live"][0]
            self.archivio.imposta(SCELTI_LIVE, json.dumps([prima["foto"], prima["video"]]))
        registro.evento("gara_video.live", quante=len(voti["live"]))

    @staticmethod
    def _del_giro(voti: dict, giro: Giro) -> dict:
        suoi = voti if giro.chi == "video" else voti.setdefault(giro.chi, {})
        suoi.setdefault("candidati", {})
        return suoi

    def _un_giro(self, giro: Giro, voti: dict, clip: list[Path]) -> None:
        self._giro, self._fino = giro, self.limite * giro.parte
        try:
            for chi in giro.candidati:
                self._prova(voti, chi, clip[:1])
            corrono = self._chi_corre(voti)
            if corrono and "quanti" not in voti:
                secondi = [voti["candidati"][chi]["clip"][clip[0].name]["secondi"]
                           for chi in corrono]
                voti["quanti"] = quanti_ce_ne_stanno(secondi, self._fino - self._passati(),
                                                     len(clip))
            for chi in corrono:
                self._prova(voti, chi, clip[:voti["quanti"]])
        finally:
            self._segna()
        self._chiudi(giro, voti)

    def _segna(self) -> None:
        self._tutti["secondi"] = round(self._passati(), 1)
        _scrivi_i_voti(self.cartella, self._tutti)

    def _passati(self) -> float:
        return self._gia + self._orologio() - self._partito

    def _chi_corre(self, voti: dict) -> list[str]:
        return [chi for chi in self._giro.candidati
                if voti["candidati"][chi]["clip"] and not voti["candidati"][chi].get("non_pronto")]

    def _finito_il_tempo(self, suoi: dict) -> bool:
        durate = [voto["secondi"] for voto in suoi["clip"].values()]
        prossimo = max(durate) if durate else 0.0
        return self._passati() + prossimo > self._fino

    def _prova(self, voti: dict, chi: str, clip: list[Path]) -> None:
        suoi = voti["candidati"].setdefault(chi, {"clip": {}})
        saltati = suoi.setdefault("saltati", [])
        mancano = [prova for prova in clip
                   if prova.name not in suoi["clip"] and prova.name not in saltati]
        if suoi.get("non_pronto") or not mancano or self._finito_il_tempo(suoi):
            return
        try:
            motore = self._apri(chi, cartella_modelli=str(self.archivio.dove.modelli))
        except togliere.MotoreSconosciuto:
            self._fuori(voti, chi, NON_PRONTO)
            return
        try:
            for prova in mancano:
                if self._fermati.is_set():
                    raise pellicola.Fermato()
                if self._finito_il_tempo(suoi):
                    return
                numero = clip.index(prova) + 1
                self.lavoro.di(f"provo «{titolo(chi)}» {self._giro.su} {numero} di {len(clip)}")
                self._di_a_che_punto(voti)
                try:
                    self._chi = chi
                    suoi["clip"][prova.name] = self._una(motore, prova, self.cartella / "fatti",
                                                         self._freno)
                except togli_wan.MancaWan as guasto:
                    if not self._scheda_pronta():
                        raise
                    registro.errore("gara_video.pesi_guasti")
                    self._fuori(voti, chi, guasto.messaggio)
                    return
                except (MemoryError, RuntimeError) as guasto:
                    registro.errore("gara_video.non_regge")
                    saltati.append(prova.name)
                    if not suoi["clip"] or len(saltati) >= SALTATI_AL_MASSIMO:
                        self._fuori(voti, chi, f"{NON_REGGE} ({type(guasto).__name__})")
                        return
                self._segna()
        finally:
            motore.spegni()

    @staticmethod
    def _scheda_pronta() -> bool:
        from officina.descrittori import torcia

        return torcia.torch_o_spiega().cuda.is_available()

    def _di_a_che_punto(self, voti: dict) -> None:
        dentro = [chi for chi in self._giro.candidati
                  if not voti["candidati"].get(chi, {}).get("non_pronto")]
        fatti = sum(len(voti["candidati"][chi]["clip"]) + len(voti["candidati"][chi]["saltati"])
                    for chi in dentro if chi in voti["candidati"])
        totale = max(fatti + 1, len(dentro) * voti.get("quanti", self._clip))
        self.lavoro.numeri.update(prova_n=fatti + 1, prova_di=totale)
        self.lavoro.a_che_punto(fatti, totale, self._giro.chi)

    def _fuori(self, voti: dict, chi: str, perche: str) -> None:
        voti["candidati"][chi]["non_pronto"] = perche
        self._segna()
        registro.avviso("gara_video.non_pronto", chi=chi)

    def _una(self, motore, prova: Path, fatti_dove: Path, freno) -> dict:
        if self._giro.chi == "foto":
            return self._una_foto(motore, prova, fatti_dove)
        strato = strato_del_buco(prova / BUCO)
        toppa = fatti_dove / f"{prova.name}.mkv"
        partito = time.monotonic()
        try:
            fatto = togliere_video.togli_nel_video(prova / CON, strato, motore, toppa,
                                                   fermati=self._fermati.is_set, freno=freno)
            voto = vota(prova, toppa, fatto, strato, self.cerca,
                        fatti_dove / f"{prova.name}-dopo.png",
                        partial(gara_live.tieni, fatti_dove, prova.name, "video", self._chi))
        finally:
            toppa.unlink(missing_ok=True)
        voto["secondi"] = round(time.monotonic() - partito, 1)
        return voto

    def _una_foto(self, motore, prova: Path, fatti_dove: Path) -> dict:
        strato = strato_del_buco(prova / BUCO)
        if hasattr(motore, "fermati"):
            motore.fermati = self._fermati.is_set
        voti, durata = [], 0.0
        for numero, con, vero in _pezzi_di_foto(prova, strato):
            buco = _buco_intero(strato, numero)
            partito = time.monotonic()
            toppa = togliere.togli(Image.fromarray(con, "RGB"), buco, motore)
            voti.append(vota_foto(con, vero, buco, toppa, self.cerca,
                                  fatti_dove / f"{prova.name}-dopo.png",
                                  partial(gara_live.tieni, fatti_dove, prova.name, "foto",
                                          self._chi, numero)))
            durata += time.monotonic() - partito
        return {**_insieme(voti), "secondi": round(durata, 1)}

    def _chiudi(self, giro: Giro, voti: dict) -> None:
        comuni = in_comune(voti["candidati"])
        classifica = riassumi(voti["candidati"], comuni)["classifica"]
        primi = [riga["chi"] for riga in classifica][:PRIMI]
        voti["finita"] = {"primi": primi, "classifica": classifica, "video": len(comuni),
                          "fuori": {chi: suoi["non_pronto"]
                                    for chi, suoi in voti["candidati"].items()
                                    if suoi.get("non_pronto")}}
        self._segna()
        if primi:
            self.archivio.imposta(giro.scelti, json.dumps(primi))
        registro.evento("gara_video.finita", giro=giro.chi, primi=primi, quanti=len(classifica))
        self.lavoro.di(f"gara finita ({giro.chi}): " + (", ".join(primi) if primi else "nessuno ha finito"))
