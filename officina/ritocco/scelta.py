from __future__ import annotations

import io
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from officina.ritocco import maschere

QUANTE_GUARDATE = 6
PUNTI_AL_MASSIMO = 40
SOGLIA = 0.0
SCHEDA = "scheda"
PROCESSORE = "processore"


@dataclass(frozen=True)
class Punto:

    x: float
    y: float
    dentro: bool


@dataclass(frozen=True)
class Riquadro:

    x1: float
    y1: float
    x2: float
    y2: float


@dataclass
class Scelta:

    maschera: bytes
    punteggio: float
    larghezza: int
    altezza: int
    dove: str


def _tra_zero_e_uno(valore) -> float:
    numero = float(valore)
    if numero != numero:
        raise ValueError
    return min(1.0, max(0.0, numero))


def leggi_i_punti(dati) -> list[Punto]:
    if not isinstance(dati, list) or len(dati) > PUNTI_AL_MASSIMO:
        raise ValueError
    punti = []
    for punto in dati:
        if not isinstance(punto, dict):
            raise ValueError
        punti.append(Punto(_tra_zero_e_uno(punto["x"]), _tra_zero_e_uno(punto["y"]),
                           bool(punto.get("dentro", True))))
    return punti


def leggi_il_riquadro(dati) -> Riquadro | None:
    if dati is None:
        return None
    if not isinstance(dati, dict):
        raise ValueError
    x1, x2 = sorted((_tra_zero_e_uno(dati["x1"]), _tra_zero_e_uno(dati["x2"])))
    y1, y2 = sorted((_tra_zero_e_uno(dati["y1"]), _tra_zero_e_uno(dati["y2"])))
    if x2 <= x1 or y2 <= y1:
        raise ValueError
    return Riquadro(x1, y1, x2, y2)


def in_pixel(punti: list[Punto], riquadro: Riquadro | None, larga: int,
             alta: int) -> tuple[list[list[float]], list[int], list[float] | None]:
    coordinate = [[punto.x * larga, punto.y * alta] for punto in punti]
    etichette = [1 if punto.dentro else 0 for punto in punti]
    scatola = None
    if riquadro is not None:
        scatola = [riquadro.x1 * larga, riquadro.y1 * alta,
                   riquadro.x2 * larga, riquadro.y2 * alta]
    return coordinate, etichette, scatola


def tre_contorni(punti: list[Punto], riquadro: Riquadro | None) -> bool:
    return riquadro is None and len(punti) == 1 and punti[0].dentro


def in_png(dati: bytes) -> tuple[bytes, dict] | None:
    pezzo = maschere.apri(dati)
    if pezzo is None:
        return None
    alta, larga = pezzo.maschera.shape
    scritto = io.BytesIO()
    Image.fromarray(pezzo.maschera).convert("1").save(scritto, "PNG", optimize=True)
    return scritto.getvalue(), {"larghezza": pezzo.larghezza, "altezza": pezzo.altezza,
                                "x": pezzo.x, "y": pezzo.y, "larga": larga, "alta": alta}


def piene_per_misura(scelte: dict, larghezza: int, altezza: int) -> dict:
    piene = {}
    for indice, dati in scelte.items():
        pezzo = maschere.apri(dati)
        if pezzo is None:
            raise ValueError
        piene[int(indice)] = maschere.intera(maschere.per_misura(pezzo, larghezza, altezza))
    return piene


def piani_insieme(piene: dict, quanti: int, tratti_per: dict | None) -> list:
    from officina.ritocco import segui

    if tratti_per is None:
        return segui.passaggi(piene, quanti)
    return segui.passaggi_dei_tratti(
        {chi: [segui.Tratto(*tratto) for tratto in tratti] for chi, tratti in tratti_per.items()
         if chi in piene}, piene)


class Sceglitore:

    def __init__(self, cartella: Path):
        self.cartella = Path(cartella)
        self._modello = None
        self._preparatore = None
        self._dispositivo: str | None = None
        self._tipo = None
        self._guardate: OrderedDict = OrderedDict()
        self._chi_segue = None
        self._filmato = None
        self._chiave_del_filmato: str | None = None

    @property
    def dispositivo(self) -> str | None:
        return self._dispositivo

    def ha_la_scheda(self) -> bool:
        from officina.descrittori import torcia

        return torcia.macchina().e_scheda_video

    def accendi(self, sulla_scheda: bool) -> str:
        import torch
        from transformers import Sam3TrackerModel, Sam3TrackerProcessor

        from officina.descrittori import torcia
        from officina.descrittori.grandi import _come_si_chiama_il_tipo

        macchina = torcia.macchina()
        voluto = macchina.dispositivo if sulla_scheda and macchina.e_scheda_video else "cpu"
        if self._modello is not None and voluto == self._dispositivo:
            return voluto
        self.spegni()
        tipo = torch.float32
        if voluto == "cuda" and torch.cuda.is_bf16_supported():
            tipo = torch.bfloat16
        self._preparatore = Sam3TrackerProcessor.from_pretrained(
            str(self.cartella), local_files_only=True)
        modello = Sam3TrackerModel.from_pretrained(
            str(self.cartella), local_files_only=True, **{_come_si_chiama_il_tipo(): tipo})
        modello.to(voluto)
        modello.eval()
        self._modello, self._dispositivo, self._tipo = modello, voluto, tipo
        return voluto

    def spegni(self) -> None:
        if self._chi_segue is not None:
            self._chi_segue.spegni()
        if self._modello is None:
            return
        from officina.descrittori import torcia

        self._modello = None
        self._preparatore = None
        self._dispositivo = None
        self._guardate.clear()
        torcia.libera()

    def ha_il_filmato(self, chiave: str) -> bool:
        return self._filmato is not None and self._chiave_del_filmato == chiave

    def prepara(self, chiave: str, percorso: Path, al_passo=None, fermati=None,
                salvati=None):
        from officina.ritocco import filmato

        if self.ha_il_filmato(chiave):
            return self._filmato
        self._filmato, self._chiave_del_filmato = None, None
        self._guardate.clear()
        if salvati is not None:
            pronto = filmato.Filmato.da_salvati(percorso, *salvati)
        else:
            pronto = filmato.Filmato(percorso, fermati=fermati or filmato._mai,
                                     al_passo=al_passo)
        self._filmato, self._chiave_del_filmato = pronto, chiave
        return pronto

    def segui(self, chiave: str, percorso: Path, scelte: dict, tratti: list,
              sulla_scheda: bool, al_fotogramma, al_passo=None, fermati=None,
              salvati=None) -> dict:
        from officina.ritocco import segui

        pronto = self.prepara(chiave, percorso, al_passo, fermati, salvati)
        piene = {}
        for indice, dati in scelte.items():
            pezzo = maschere.apri(dati)
            if pezzo is None:
                raise ValueError
            pezzo = maschere.per_misura(pezzo, pronto.larghezza, pronto.altezza)
            piene[int(indice)] = maschere.intera(pezzo)
        if self._modello is not None:
            self._spegni_solo_l_immagine()
        if self._chi_segue is None:
            self._chi_segue = segui.Seguitore(self.cartella)
        self._chi_segue.accendi(sulla_scheda)
        fatti = self._chi_segue.segui(pronto, piene, list(tratti), al_fotogramma,
                                      fermati or segui._mai, chiave)
        return {"fatti": fatti, "dove": self._chi_segue.dove(), "quanti": pronto.quanti,
                "larghezza": pronto.larghezza, "altezza": pronto.altezza}

    def segui_insieme(self, chiave: str, percorso: Path, scelte_per: dict, sulla_scheda: bool,
                      al_fotogramma, al_passo=None, fermati=None, al_conto=None,
                      salvati=None, tratti_per=None) -> dict:
        from officina.ritocco import segui

        pronto = self.prepara(chiave, percorso, al_passo, fermati, salvati)
        piene = {chi: piene_per_misura(scelte, pronto.larghezza, pronto.altezza)
                 for chi, scelte in scelte_per.items()}
        piani = piani_insieme(piene, pronto.quanti, tratti_per)
        if self._modello is not None:
            self._spegni_solo_l_immagine()
        if self._chi_segue is None:
            self._chi_segue = segui.Seguitore(self.cartella)
        self._chi_segue.accendi(sulla_scheda)
        fatti = self._chi_segue.segui_insieme(pronto, piene, piani, al_fotogramma,
                                              fermati or segui._mai, al_conto, chiave)
        return {"fatti": fatti, "dove": self._chi_segue.dove(), "quanti": pronto.quanti,
                "passaggi": len(piani), "larghezza": pronto.larghezza,
                "altezza": pronto.altezza}

    def _spegni_solo_l_immagine(self) -> None:
        from officina.descrittori import torcia

        self._modello = None
        self._preparatore = None
        self._dispositivo = None
        self._guardate.clear()
        torcia.libera()

    def _immagine(self, chiave: str, percorso, fotogramma: int | None):
        from officina.miglioria import metadati
        from officina.sicuro.dall_archivio import DallArchivio

        if fotogramma is None:
            if not isinstance(percorso, DallArchivio):
                percorso = Path(percorso)
            return metadati.apri(percorso).immagine
        pronto = self.prepara(chiave, percorso)
        if not 0 <= fotogramma < pronto.quanti:
            raise ValueError
        return pronto.quadro(fotogramma)

    def _guardata(self, chiave: str, percorso: Path, fotogramma: int | None = None):
        import torch

        if self._chi_segue is not None:
            self._chi_segue.spegni()
        segno = chiave if fotogramma is None else f"{chiave}#{fotogramma}"
        if segno in self._guardate:
            self._guardate.move_to_end(segno)
            return self._guardate[segno]
        immagine = self._immagine(chiave, percorso, fotogramma)
        larga, alta = immagine.size
        ingresso = self._preparatore(images=immagine, return_tensors="pt")
        pixel = ingresso["pixel_values"].to(self._dispositivo, dtype=self._tipo)
        with torch.inference_mode():
            guardata = self._modello.get_image_embeddings(pixel)
        self._guardate[segno] = (guardata, larga, alta)
        while len(self._guardate) > QUANTE_GUARDATE:
            self._guardate.popitem(last=False)
        return self._guardate[segno]

    def guarda(self, chiave: str, percorso: Path, sulla_scheda: bool,
               fotogramma: int | None = None) -> tuple[int, int, str]:
        self.accendi(sulla_scheda)
        _, larga, alta = self._guardata(chiave, percorso, fotogramma)
        return larga, alta, self._dove()

    def _dove(self) -> str:
        return PROCESSORE if self._dispositivo == "cpu" else SCHEDA

    def scegli_su(self, segno: str, immagine, punti: list[Punto],
                  riquadro: Riquadro | None, sulla_scheda: bool) -> Scelta:
        import torch

        self.accendi(sulla_scheda)
        if segno not in self._guardate:
            larga, alta = immagine.size
            ingresso = self._preparatore(images=immagine, return_tensors="pt")
            pixel = ingresso["pixel_values"].to(self._dispositivo, dtype=self._tipo)
            with torch.inference_mode():
                guardata = self._modello.get_image_embeddings(pixel)
            self._guardate[segno] = (guardata, larga, alta)
            while len(self._guardate) > QUANTE_GUARDATE:
                self._guardate.popitem(last=False)
        self._guardate.move_to_end(segno)
        guardata, larga, alta = self._guardate[segno]
        return self._rispondi(guardata, larga, alta, punti, riquadro)

    def scegli(self, chiave: str, percorso: Path, punti: list[Punto],
               riquadro: Riquadro | None, sulla_scheda: bool,
               fotogramma: int | None = None) -> Scelta:
        self.accendi(sulla_scheda)
        guardata, larga, alta = self._guardata(chiave, percorso, fotogramma)
        return self._rispondi(guardata, larga, alta, punti, riquadro)

    def _rispondi(self, guardata, larga: int, alta: int, punti: list[Punto],
                  riquadro: Riquadro | None) -> Scelta:
        import torch

        coordinate, etichette, scatola = in_pixel(punti, riquadro, larga, alta)
        richiesta = {}
        if coordinate:
            richiesta["input_points"] = [[coordinate]]
            richiesta["input_labels"] = [[etichette]]
        if scatola is not None:
            richiesta["input_boxes"] = [[scatola]]
        ingresso = self._preparatore(original_sizes=[[alta, larga]], return_tensors="pt",
                                     **richiesta)
        ingresso = {nome: ingresso[nome].to(self._dispositivo)
                    for nome in ("input_points", "input_labels", "input_boxes") if nome in ingresso}
        if "input_points" in ingresso:
            ingresso["input_points"] = ingresso["input_points"].to(self._tipo)
        if "input_boxes" in ingresso:
            ingresso["input_boxes"] = ingresso["input_boxes"].to(self._tipo)
        with torch.inference_mode():
            uscita = self._modello(image_embeddings=guardata,
                                   multimask_output=tre_contorni(punti, riquadro), **ingresso)
        voti = uscita.iou_scores[0, 0].float()
        migliore = int(torch.argmax(voti))
        bassa = uscita.pred_masks[:, :, migliore:migliore + 1].float()
        piena = self._preparatore.post_process_masks(
            [bassa[0]], [[alta, larga]], mask_threshold=SOGLIA, binarize=True)[0]
        maschera = piena[0, 0].cpu().numpy()
        return Scelta(maschere.comprimi(maschera, (0, 0), larga, alta),
                      float(voti[migliore]), larga, alta, self._dove())
