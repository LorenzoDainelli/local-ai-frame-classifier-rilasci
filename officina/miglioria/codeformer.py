from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from officina.errori import ErroreOfficina
from officina.miglioria import codeformer_pesi

NOME = "codeformer"
FEDELTA = 0.7
LATO = 512
GRIGIO = (135, 133, 132)
SAGOMA = (0, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 255, 0, 255, 0, 0, 0)
BORDO_DELLA_SAGOMA = 10
MODELLO = (
    (192.98138, 239.94708),
    (318.90277, 240.1936),
    (256.63416, 314.01935),
    (201.26117, 371.41043),
    (313.08905, 371.15118),
)
LATO_PER_CERCARE = 1280
SICUREZZA_MINIMA = 0.60


def ingrandimento(matrice) -> float:
    import numpy as np

    return float(abs(np.linalg.det(np.asarray(matrice, np.float64)[:, :2])) ** 0.5)


def senza_fili(quadro, matrice, scala: float):
    import cv2
    import numpy as np

    altezza, larghezza = quadro.shape[:2]
    larga = max(1, round(larghezza * scala))
    alta = max(1, round(altezza * scala))
    piccolo = cv2.resize(quadro, (larga, alta), interpolation=cv2.INTER_AREA)
    fx, fy = larga / larghezza, alta / altezza
    matrice = np.asarray(matrice, np.float64)
    adattata = matrice.copy()
    adattata[:, 0] = matrice[:, 0] / fx
    adattata[:, 1] = matrice[:, 1] / fy
    adattata[:, 2] = matrice[:, :2] @ np.array([0.5 / fx - 0.5, 0.5 / fy - 0.5]) + matrice[:, 2]
    return cv2.warpAffine(piccolo, adattata, (LATO, LATO),
                          borderMode=cv2.BORDER_CONSTANT, borderValue=GRIGIO)


def senza_scalini(rifatto, scala: float):
    import cv2

    sigma = (scala - 1.0) / 2.0
    if sigma <= 0:
        return rifatto
    return cv2.GaussianBlur(rifatto, (0, 0), sigma)


class MancaCodeFormer(ErroreOfficina):
    codice = "motore_mancante"


@dataclass
class Volto:

    punti: object
    riquadro: tuple[float, float, float, float]


class CodeFormer:

    nome = NOME
    versione = f"0.2.0-w{FEDELTA}"

    def __init__(self, cartella_modelli: str | None = None, fedelta: float = FEDELTA,
                 anche_grandi: bool = False, **_opzioni) -> None:
        from officina.volti import rilevatore

        if not cartella_modelli or not codeformer_pesi.e_in_casa(Path(cartella_modelli)):
            raise MancaCodeFormer("Il modello che sistema i volti non è ancora stato "
                                  "scaricato.")
        if not rilevatore.ci_sono_i_modelli(Path(cartella_modelli)):
            raise MancaCodeFormer("Per sistemare i volti servono anche i modelli che "
                                  "li trovano, e non sono ancora stati scaricati.")
        self.casa = codeformer_pesi.dove(Path(cartella_modelli))
        self.file_rilevatore = rilevatore.dove_stanno(Path(cartella_modelli)) / \
            rilevatore.FILE_RILEVATORE
        self._reti = None
        self._trova = None
        self.fedelta = float(fedelta)
        self.anche_grandi = bool(anche_grandi)
        if self.fedelta != FEDELTA:
            self.versione = f"0.2.0-w{self.fedelta:g}"
        if self.anche_grandi:
            self.versione += "-grandi"

    def _accendi(self):
        if self._reti is not None:
            if self._reti.get("a_riposo"):
                for nome in ("volto", "sagoma"):
                    self._reti[nome].to(self._reti["dispositivo"])
                self._reti["a_riposo"] = False
            return self._reti
        import torch
        from safetensors.torch import load_file

        from officina.miglioria import codeformer_rete

        dispositivo = "cuda" if torch.cuda.is_available() else "cpu"
        volto = codeformer_rete.CodeFormer()
        volto.load_state_dict(load_file(str(self.casa / "codeformer.safetensors")), strict=True)
        sagoma = codeformer_rete.ParseNet()
        sagoma.load_state_dict(load_file(str(self.casa / "sagoma.safetensors")), strict=True)
        self._reti = {"volto": volto.eval().to(dispositivo),
                      "sagoma": sagoma.eval().to(dispositivo), "dispositivo": dispositivo}
        return self._reti

    def _cercatore(self):
        if self._trova is None:
            import onnxruntime

            self._trova = onnxruntime.InferenceSession(
                str(self.file_rilevatore), providers=["CPUExecutionProvider"])
        return self._trova

    def trova(self, quadro) -> list:
        from officina.volti import insight

        volti = []
        tenuti = []
        for lato in (LATO_PER_CERCARE, insight.LATO_PER_I_VOLTI_GRANDI):
            for riquadro, volto in self._cerca(quadro, lato):
                if any(insight._quanto_si_sovrappongono(riquadro, gia) >= insight.STESSO_VOLTO
                       for gia in tenuti):
                    continue
                tenuti.append(riquadro)
                volti.append(volto)
        return volti

    def _cerca(self, quadro, lato: int) -> list:
        import cv2
        import numpy as np

        from officina.volti import insight

        altezza, larghezza = quadro.shape[:2]
        scala = min(1.0, lato / max(altezza, larghezza))
        piccolo = quadro if scala == 1.0 else cv2.resize(
            quadro, (max(1, int(larghezza * scala)), max(1, int(altezza * scala))),
            interpolation=cv2.INTER_AREA)
        cercatore = self._cercatore()
        tela = insight.in_tela_intera(np.ascontiguousarray(piccolo[:, :, ::-1]), np)
        ingresso = insight._preparata_per_scrfd(tela, np)
        uscite = cercatore.run(None, {cercatore.get_inputs()[0].name: ingresso})
        proposte = [p for p in insight.leggi_le_uscite(
                        uscite, tela.shape[1], tela.shape[0], np)
                    if p[2] >= SICUREZZA_MINIMA]
        trovati = []
        for riquadro, punti, _sicurezza in insight._togli_i_doppioni(
                proposte, insight.SOVRAPPOSIZIONE_MASSIMA):
            x1, y1, x2, y2 = (float(v) / scala for v in riquadro)
            trovati.append(((x1, y1, x2, y2), Volto(
                punti=np.asarray(punti, dtype=np.float32) / scala,
                riquadro=(x1 / larghezza, y1 / altezza,
                          (x2 - x1) / larghezza, (y2 - y1) / altezza))))
        return trovati

    def sistema(self, immagine: Image.Image, persone=None) -> Image.Image:
        return self.sistema_con(immagine, lambda _volto: self._rifai)

    def sistema_con(self, immagine: Image.Image, chi_rifa) -> Image.Image:
        import numpy as np

        quadro = np.ascontiguousarray(np.asarray(immagine.convert("RGB"))[:, :, ::-1])
        volti = self.trova(quadro)
        if not volti:
            return immagine
        tela = quadro.astype(np.float32)
        for volto in volti:
            tela = self._una(quadro, tela, volto.punti, chi_rifa(volto))
        finita = np.clip(tela, 0, 255).astype(np.uint8)[:, :, ::-1]
        return Image.fromarray(np.ascontiguousarray(finita))

    def ritaglia(self, quadro, punti):
        import cv2
        import numpy as np

        matrice = cv2.estimateAffinePartial2D(punti, np.asarray(MODELLO, np.float32),
                                              method=cv2.LMEDS)[0]
        if matrice is None:
            return None, None
        return matrice, cv2.warpAffine(quadro, matrice, (LATO, LATO),
                                       borderMode=cv2.BORDER_CONSTANT, borderValue=GRIGIO)

    def _una(self, quadro, tela, punti, rifai=None):
        import cv2
        import numpy as np

        matrice, ritaglio = self.ritaglia(quadro, punti)
        if matrice is None:
            return tela
        scala = ingrandimento(matrice)
        if scala < 1.0:
            if not self.anche_grandi:
                return tela
            ritaglio = senza_fili(quadro, matrice, scala)
        rifatto = (rifai or self._rifai)(ritaglio)
        inversa = cv2.invertAffineTransform(matrice)
        altezza, larghezza = quadro.shape[:2]
        rimesso = cv2.warpAffine(senza_scalini(rifatto, scala), inversa, (larghezza, altezza),
                                 flags=cv2.INTER_LANCZOS4 if scala < 1.0 else cv2.INTER_LINEAR
                                 ).astype(np.float32)
        maschera = cv2.warpAffine(np.ones((LATO, LATO), np.float32), inversa,
                                  (larghezza, altezza))
        maschera = cv2.erode(maschera, np.ones((2, 2), np.uint8))
        rimesso = maschera[:, :, None] * rimesso
        bordo = int(float(maschera.sum()) ** 0.5) // 20
        centro = cv2.erode(maschera, np.ones((bordo * 2, bordo * 2), np.uint8)) \
            if bordo else maschera
        morbida = cv2.GaussianBlur(centro, (bordo * 2 + 1, bordo * 2 + 1), 0)[:, :, None]
        sagoma = cv2.warpAffine(self._sagoma(rifatto), inversa, (larghezza, altezza),
                                flags=3)[:, :, None]
        dentro = (sagoma < morbida).astype(np.float32)
        morbida = sagoma * dentro + morbida * (1 - dentro)
        return morbida * rimesso + (1 - morbida) * tela

    def _in_tensore(self, quadro_bgr):
        import torch

        reti = self._accendi()
        rgb = torch.from_numpy(quadro_bgr[:, :, ::-1].copy()).permute(2, 0, 1).float()
        return ((rgb / 255.0 - 0.5) / 0.5).unsqueeze(0).to(reti["dispositivo"])

    def _rifai(self, ritaglio):
        import torch

        reti = self._accendi()
        with torch.inference_mode():
            uscita = reti["volto"](self._in_tensore(ritaglio), w=self.fedelta, adain=True)
            uscita = (uscita.squeeze(0).float().cpu().clamp(-1, 1) + 1) / 2
        rgb = (uscita.permute(1, 2, 0).numpy() * 255.0).round().astype("uint8")
        return rgb[:, :, ::-1].copy()

    def _sagoma(self, rifatto):
        import cv2
        import numpy as np
        import torch

        reti = self._accendi()
        with torch.inference_mode():
            parti = reti["sagoma"](self._in_tensore(rifatto))[0]
        parti = parti.argmax(dim=0).cpu().numpy()
        maschera = np.asarray(SAGOMA, np.float64)[parti]
        maschera = cv2.GaussianBlur(maschera, (101, 101), 11)
        maschera = cv2.GaussianBlur(maschera, (101, 101), 11)
        b = BORDO_DELLA_SAGOMA
        maschera[:b, :] = 0
        maschera[-b:, :] = 0
        maschera[:, :b] = 0
        maschera[:, -b:] = 0
        return (maschera / 255.0).astype(np.float32)

    def parcheggia(self) -> int:
        reti = self._reti
        if reti is None:
            return 0
        peso = sum(int(p.numel()) * int(p.element_size())
                   for nome in ("volto", "sagoma")
                   for p in list(reti[nome].parameters()) + list(reti[nome].buffers()))
        if reti["dispositivo"] != "cpu" and not reti.get("a_riposo"):
            import torch

            for nome in ("volto", "sagoma"):
                reti[nome].to("cpu")
            reti["a_riposo"] = True
            torch.cuda.empty_cache()
        return peso

    def spegni(self) -> None:
        reti, self._reti, self._trova = self._reti, None, None
        if reti is None:
            return
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
