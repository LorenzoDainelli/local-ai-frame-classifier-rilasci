from __future__ import annotations

import hashlib
from collections.abc import Callable
from itertools import pairwise

CORRETTORE = "correttore"
PRUDENTE = "correttore_prudente"
DENTRO = "correttore_prudente_dentro"
VERSIONE = "1"
RETI = 4
SPESSO = 3
PARTE_SPESSA = 0.06
LATO = 128
QUADRETTI = 288
MARGINE = 0.35
CANALI = 32
PASSI = 400
INSIEME = 8
MINIMO = 2
AL_MASSIMO = 48
VELOCITA = 2e-3
RESTA_ALMENO = 1 / 3
GIRA = 0.25
CONTROLLA_OGNI = 10
SEME = 20261224


def scegli(scelte: dict, quante: int = AL_MASSIMO) -> list[int]:
    import numpy

    piene = sorted(int(f) for f, m in scelte.items()
                   if m is not None and numpy.asarray(m, dtype=bool).any())
    if len(piene) <= quante:
        return piene
    return [piene[round(n * (len(piene) - 1) / (quante - 1))] for n in range(quante)]


def segno(scelte: dict) -> str:
    import numpy

    somma = hashlib.sha256(repr((VERSIONE, LATO, PASSI, INSIEME, CANALI)).encode())
    for f in scegli(scelte):
        pezzo = numpy.ascontiguousarray(numpy.asarray(scelte[f], dtype=bool))
        somma.update(repr((f, pezzo.shape)).encode())
        somma.update(numpy.packbits(pezzo).tobytes())
    return somma.hexdigest()


def _rete(entrano: int):
    import torch
    from torch import nn
    from torch.nn import functional

    def blocco(da: int, a: int):
        return nn.Sequential(nn.Conv2d(da, a, 3, padding=1), nn.GroupNorm(8, a), nn.GELU(),
                             nn.Conv2d(a, a, 3, padding=1), nn.GroupNorm(8, a), nn.GELU())

    class Rete(nn.Module):

        def __init__(self) -> None:
            super().__init__()
            self.prima = nn.Conv2d(entrano, CANALI, 1)
            misure = (CANALI, CANALI, 2 * CANALI, 2 * CANALI, 2 * CANALI)
            self.scende = nn.ModuleList(blocco(a, b) for a, b in pairwise(misure))
            self.sale = nn.ModuleList(
                blocco(misure[n + 1] + misure[n], misure[n]) for n in range(1, len(misure) - 1))
            self.fine = nn.Conv2d(misure[1], 1, 1)

        def forward(self, dati):
            dati = self.prima(dati)
            visti = []
            for posto, passo in enumerate(self.scende):
                dati = passo(functional.max_pool2d(dati, 2) if posto else dati)
                visti.append(dati)
            for posto in range(len(self.sale) - 1, -1, -1):
                dati = functional.interpolate(dati, scale_factor=2, mode="bilinear",
                                              align_corners=False)
                dati = self.sale[posto](torch.cat([dati, visti[posto]], dim=1))
            return self.fine(dati)

    return Rete()


def riquadri(piene, margine: float = MARGINE):
    import torch

    alto, largo = piene.shape[-2:]
    colonne, righe = piene.any(-2), piene.any(-1)
    fuori = []
    for riga, colonna in zip(righe, colonne, strict=True):
        y, x = torch.nonzero(riga).flatten(), torch.nonzero(colonna).flatten()
        if not len(y):
            fuori.append([0.0, 0.0, 1.0])
            continue
        su, giu = float(y[0]) / alto, float(y[-1] + 1) / alto
        qui, la = float(x[0]) / largo, float(x[-1] + 1) / largo
        mezzo = max(giu - su, la - qui, 8.0 / alto) / 2 * (1 + 2 * margine)
        fuori.append([qui + la - 1, su + giu - 1, 2 * mezzo])
    return torch.tensor(fuori, dtype=torch.float32, device=piene.device)


def _trasforma(posti, gira=None, specchia=None):
    import torch

    gira = torch.zeros(len(posti), device=posti.device) if gira is None else gira
    specchia = torch.ones_like(gira) if specchia is None else specchia
    coseno, seno, grande = torch.cos(gira), torch.sin(gira), posti[:, 2]
    return torch.stack([
        torch.stack([grande * coseno * specchia, -grande * seno, posti[:, 0]], dim=1),
        torch.stack([grande * seno * specchia, grande * coseno, posti[:, 1]], dim=1)], dim=1)


def ritaglia(mappa, forma, lato: int = LATO, modo: str = "bilinear"):
    from torch.nn import functional

    punti = functional.affine_grid(forma, (len(forma), 1, lato, lato), align_corners=False)
    return functional.grid_sample(mappa.float(), punti, mode=modo, padding_mode="zeros",
                                  align_corners=False)


def rimetti(ritaglio, posti, lato: int, fuori: float):
    import torch
    from torch.nn import functional

    assi = (torch.arange(lato, device=ritaglio.device, dtype=torch.float32) + 0.5) / lato * 2 - 1
    y, x = torch.meshgrid(assi, assi, indexing="ij")
    punti = torch.stack([(x[None] - posti[:, 0, None, None]) / posti[:, 2, None, None],
                         (y[None] - posti[:, 1, None, None]) / posti[:, 2, None, None]], dim=-1)
    pieno = functional.grid_sample(ritaglio, punti, mode="bilinear", padding_mode="border",
                                   align_corners=False)
    dentro = (punti.abs() <= 1).all(-1)[:, None]
    return torch.where(dentro, pieno, torch.full_like(pieno, fuori))


def rovina(giuste, caso):
    import torch
    from torch.nn import functional

    quante, _, alto, largo = giuste.shape
    dove = giuste.device

    def a_caso(basso: float, alta: float):
        return basso + (alta - basso) * torch.rand(quante, generator=caso).to(dove)

    piene = giuste.flatten(1).sum(1).clamp(min=1)
    misura = 2 * torch.sqrt(piene / (alto * largo))
    verso = a_caso(0.0, 6.2832)
    lungo = a_caso(0.05, 1.2) * misura
    cresciute = giuste.clone()
    unita = torch.eye(2, 3, device=dove)[None].repeat(quante, 1, 1)
    for passo in range(1, 9):
        forma = unita.clone()
        forma[:, 0, 2] = -torch.cos(verso) * lungo * passo / 8
        forma[:, 1, 2] = -torch.sin(verso) * lungo * passo / 8
        cresciute = torch.maximum(cresciute, ritaglia(giuste, forma, alto))
    grezzo = torch.rand(quante, 1, 5, 5, generator=caso).to(dove)
    chiazze = functional.interpolate(grezzo, size=(alto, largo), mode="bicubic",
                                     align_corners=False)
    tiene = (chiazze > a_caso(-0.2, 0.6)[:, None, None, None]).float()
    fuori = torch.maximum(giuste, cresciute * tiene)
    attorno = functional.max_pool2d(giuste, 9, stride=1, padding=4)
    fuori = torch.where((a_caso(0, 1) < 0.3)[:, None, None, None],
                        torch.maximum(fuori, attorno * (chiazze > 0.5)), fuori)
    fuori = torch.where((a_caso(0, 1) < 0.2)[:, None, None, None], giuste, fuori)
    return (fuori > 0.5).float()


def _ingresso(viste: list, sagome, forma):
    import torch

    return torch.cat([*(ritaglia(vista, forma) for vista in viste), sagome * 2 - 1], dim=1)


class Correttore:

    def __init__(self, rete, medie: list, scarti: list):
        self.rete = rete
        self.medie = medie
        self.scarti = scarti
        self.corretti = 0
        self.lasciati = 0

    def _pari(self, viste: list) -> list:
        return [(vista.float() - media) / scarto for vista, media, scarto
                in zip((v[:1] for v in viste), self.medie, self.scarti, strict=True)]

    def parere(self, viste: list, sopra):
        import torch

        with torch.no_grad(), torch.autocast(sopra.device.type, enabled=False):
            posti = riquadri(sopra[:, 0])
            forma = _trasforma(posti)
            sagoma = (ritaglia(sopra, forma) > 0.5).float()
            detto = self.rete(_ingresso(self._pari(viste), sagoma, forma))
            return rimetti(detto, posti, sopra.shape[-1], -10.0)

    def correggi(self, viste: list, bassa):
        import torch

        sopra = bassa[:1, :1] > 0
        prima = int(sopra.sum())
        if not prima:
            return bassa
        nuova = torch.minimum(bassa[:1, :1].float(), self.parere(viste, sopra))
        if int((nuova > 0).sum()) < RESTA_ALMENO * prima:
            self.lasciati += 1
            return bassa
        self.corretti += 1
        fuori = bassa.clone()
        fuori[:1, :1] = nuova.to(bassa.dtype)
        return fuori


def solo_spessi(taglio, area: int):
    import cv2
    import numpy

    raggio = min(SPESSO, max(1, round(PARTE_SPESSA * area ** 0.5)))
    tondo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * raggio + 1, 2 * raggio + 1))
    aperto = cv2.morphologyEx(taglio.astype(numpy.uint8), cv2.MORPH_OPEN, tondo)
    vicino = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    return taglio & (cv2.dilate(aperto, vicino) > 0)


class Prudente:

    def __init__(self, correttori: list, prudenze: tuple):
        self.correttori = correttori
        self.prudenze = prudenze
        self.ultimi: list | None = None

    def tagli(self, viste: list, bassa) -> list:
        import torch

        sopra = bassa[:1, :1] > 0
        area = int(sopra.sum())
        if not area:
            return [bassa[:1, :1]] * len(self.prudenze)
        pareri = [uno.parere(viste, sopra) for uno in self.correttori]
        medio = torch.stack(pareri).mean(0)
        fuori = []
        for prudenza in self.prudenze:
            taglio = solo_spessi((sopra & (medio < -prudenza))[0, 0].cpu().numpy(), area)
            quanto = int(taglio.sum())
            if not quanto or area - quanto < RESTA_ALMENO * area:
                fuori.append(bassa[:1, :1])
                continue
            dove = torch.from_numpy(taglio).to(bassa.device)[None, None]
            fuori.append(torch.where(dove, medio.clamp(max=-1.0).to(bassa.dtype),
                                     bassa[:1, :1]))
        return fuori

    def correggi(self, viste: list, bassa):
        nuova = self.tagli(viste, bassa)[len(self.prudenze) // 2]
        if bool((nuova == bassa[:1, :1]).all()):
            return bassa
        fuori = bassa.clone()
        fuori[:1, :1] = nuova
        return fuori

    def prendi(self) -> list | None:
        ultimi, self.ultimi = self.ultimi, None
        return ultimi


def allena(viste: list[list], giuste, fermati: Callable[[], bool] = lambda: False,
           passi: int = PASSI, seme: int = SEME) -> Correttore | None:
    import torch
    from torch.nn import functional

    if len(giuste) < MINIMO:
        return None
    dove = giuste.device
    livelli = [torch.cat([per_quadro[n] for per_quadro in viste]).float()
               for n in range(len(viste[0]))]
    medie = [livello.mean((0, 2, 3), keepdim=True) for livello in livelli]
    scarti = [livello.std((0, 2, 3), keepdim=True).clamp(min=1e-4) for livello in livelli]
    livelli = [(livello - media) / scarto for livello, media, scarto
               in zip(livelli, medie, scarti, strict=True)]
    entrano = sum(livello.shape[1] for livello in livelli) + 1
    altri = [dove] if dove.type == "cuda" else []
    with torch.random.fork_rng(devices=altri):
        torch.manual_seed(seme)
        rete = _rete(entrano).to(dove)
    caso = torch.Generator().manual_seed(seme)
    guida = torch.optim.AdamW(rete.parameters(), lr=VELOCITA, weight_decay=1e-2)
    ritmo = torch.optim.lr_scheduler.OneCycleLR(guida, VELOCITA, total_steps=passi)
    larghe = riquadri(giuste[:, 0] > 0.5, 1.0)

    def a_caso(basso: float, alto: float):
        return basso + (alto - basso) * torch.rand(INSIEME, generator=caso).to(dove)

    for passo in range(passi):
        if passo % CONTROLLA_OGNI == 0 and fermati():
            return None
        quali = torch.randint(len(giuste), (INSIEME,), generator=caso).to(dove)
        gira = a_caso(-GIRA, GIRA)
        specchia = torch.where(a_caso(0, 1) < 0.5, -1.0, 1.0)
        prima = rovina(ritaglia(giuste[quali], _trasforma(larghe[quali])), caso)
        stretti = riquadri(prima[:, 0] > 0.5)
        grande = larghe[quali, 2]
        posti = torch.stack([larghe[quali, 0] + grande * (stretti[:, 0] + a_caso(-0.1, 0.1)),
                             larghe[quali, 1] + grande * (stretti[:, 1] + a_caso(-0.1, 0.1)),
                             grande * stretti[:, 2] * a_caso(0.85, 1.2)], dim=1)
        forma = _trasforma(posti, gira, specchia)
        intera = rimetti(prima, larghe[quali], giuste.shape[-1], 0.0)
        sagome = (ritaglia(intera, forma) > 0.5).float()
        vere = ritaglia(giuste[quali], forma)
        dati = _ingresso([livello[quali] for livello in livelli], sagome, forma)
        detto = rete(dati)
        vista = torch.sigmoid(detto)
        sopra = (2 * (vista * vere).flatten(1).sum(1) + 1) / (
            (vista + vere).flatten(1).sum(1) + 1)
        perdita = functional.binary_cross_entropy_with_logits(detto, vere) + (1 - sopra).mean()
        guida.zero_grad(set_to_none=True)
        perdita.backward()
        guida.step()
        ritmo.step()
    return Correttore(rete.eval().requires_grad_(False), medie, scarti)


def _viste_di(modello, stato, fotogramma: int) -> list:
    import torch

    dispositivo = torch.device(stato["device"])
    with torch.no_grad(), torch.autocast(dispositivo.type, dtype=torch.bfloat16):
        modello._get_image_feature(stato, int(fotogramma), 1)
    uscita = stato["cached_features"][int(fotogramma)][1]["sam2_backbone_out"]
    return [voce.tensors.float().clone() for voce in uscita["backbone_fpn"][:2]]


def _sagome_viste(modello, stato, scelte: dict, fermati: Callable[[], bool]):
    import numpy
    import torch
    from torch.nn import functional

    quali = scegli(scelte)
    if len(quali) < MINIMO:
        return None
    dispositivo = torch.device(stato["device"])
    viste, giuste = [], []
    with torch.inference_mode(False):
        for f in quali:
            if fermati():
                return None
            viste.append(_viste_di(modello, stato, f))
            piena = torch.from_numpy(numpy.asarray(scelte[f], dtype=numpy.float32))
            giuste.append(functional.interpolate(piena[None, None], size=(QUADRETTI, QUADRETTI),
                                                 mode="area"))
        return viste, torch.cat(giuste).to(dispositivo)


def impara(modello, stato, scelte: dict, fermati: Callable[[], bool]) -> Correttore | None:
    import torch

    pronte = _sagome_viste(modello, stato, scelte, fermati)
    if pronte is None:
        return None
    with torch.inference_mode(False), torch.enable_grad():
        return allena(*pronte, fermati)


def impara_prudente(modello, stato, scelte: dict, fermati: Callable[[], bool],
                    prudenze: tuple) -> Prudente | None:
    import torch

    pronte = _sagome_viste(modello, stato, scelte, fermati)
    if pronte is None:
        return None
    reti = []
    with torch.inference_mode(False), torch.enable_grad():
        for numero in range(RETI):
            una = allena(*pronte, fermati, seme=SEME + numero)
            if una is None:
                return None
            reti.append(una)
    return Prudente(reti, tuple(prudenze))


def aggancia_prudente(modello, prudente: Prudente | None) -> None:
    if "_forward_sam_heads" in vars(modello):
        del modello._forward_sam_heads
    if prudente is None:
        return
    testa = modello._forward_sam_heads

    def _forward_sam_heads(*argomenti, **altro):
        fuori = testa(*argomenti, **altro)
        viste = altro.get("propagation_high_res_features")
        prudente.ultimi = None
        if viste is not None and altro.get("point_inputs") is None \
                and altro.get("mask_inputs") is None:
            prudente.ultimi = prudente.tagli(viste, fuori["low_res_masks"])
        return fuori

    modello._forward_sam_heads = _forward_sam_heads


def aggancia(modello, correttore: Correttore | None) -> None:
    from torch.nn import functional

    if "_forward_sam_heads" in vars(modello):
        del modello._forward_sam_heads
    if correttore is None:
        return
    testa = modello._forward_sam_heads

    def _forward_sam_heads(*argomenti, **altro):
        fuori = testa(*argomenti, **altro)
        viste = altro.get("propagation_high_res_features")
        if viste is None or altro.get("point_inputs") is not None \
                or altro.get("mask_inputs") is not None:
            return fuori
        bassa = correttore.correggi(viste, fuori["low_res_masks"])
        if bassa is fuori["low_res_masks"]:
            return fuori
        lato = modello.image_size
        alta = functional.interpolate(bassa.float(), size=(lato, lato), mode="bilinear",
                                      align_corners=False)
        return {**fuori, "low_res_masks": bassa, "high_res_masks": alta}

    modello._forward_sam_heads = _forward_sam_heads


__all__ = ["CORRETTORE", "DENTRO", "PRUDENTE", "Correttore", "Prudente", "aggancia",
           "aggancia_prudente", "allena", "impara", "impara_prudente", "scegli", "segno"]
