from __future__ import annotations

import math
import os
import sys
import types
from pathlib import Path

from PIL import Image

from officina.errori import ErroreOfficina
from officina.miglioria import lucidflux_pesi, lucidflux_strisce, motori, scaricamento
from officina.miglioria.precarico import Precarico

NOME = "lucidflux"
SEME = 42
PASSI = 20
GUIDA = 4.0
MULTIPLO = 16
RISERVA = 5 * 2 ** 30
MARGINE_RAM = 3 * 2 ** 30
BYTE_PER_STRISCIA = 256 * 2 ** 20
BORDO_SWINIR = 2
PARTE_DEI_PASSI = 0.95
GIGA = 2 ** 30


class MancaLucidFlux(ErroreOfficina):
    codice = "motore_mancante"
    senza_nomi = True


class RamPoca(ErroreOfficina):
    codice = "memoria_finita"
    senza_nomi = True


class SoloFoto(ErroreOfficina):
    codice = "solo_foto"
    senza_nomi = True


def misura_di_lavoro(larghezza: int, altezza: int) -> tuple[int, int]:
    return (max(MULTIPLO, larghezza // MULTIPLO * MULTIPLO),
            max(MULTIPLO, altezza // MULTIPLO * MULTIPLO))


def per_swinir(swinir, unita):
    import torch.nn.functional as F

    lato = int(swinir.window_size) * int(getattr(swinir, "unshuffle_scale", None) or 1)
    alto, largo = unita.shape[-2:]
    basso = (-alto) % lato
    destra = (-largo) % lato
    dentro = unita
    if basso or destra:
        modo = "reflect" if basso < alto and destra < largo else "replicate"
        dentro = F.pad(unita, (0, destra, 0, basso), mode=modo)
    if getattr(swinir, "upsampler", None) != "nearest+conv" or int(swinir.upscale) != 8:
        return swinir(dentro)[..., :alto, :largo].float().clamp(0.0, 1.0)
    return _swinir_a_strisce(swinir, dentro)[..., :alto, :largo].float().clamp(0.0, 1.0)


def righe_per_striscia(larghezza_bassa: int, scala: int = 8, canali: int = 64,
                       byte: int = 4) -> int:
    per_riga = larghezza_bassa * scala * scala * canali * byte
    return max(1, BYTE_PER_STRISCIA // per_riga)


def _swinir_a_strisce(swinir, dentro):
    import torch
    import torch.nn.functional as F

    swinir.mean = swinir.mean.type_as(dentro)
    x = (dentro - swinir.mean) * swinir.img_range
    x = swinir.conv_first(x)
    x = swinir.conv_after_body(swinir.forward_features(x)) + x
    x = swinir.conv_before_upsample(x)
    alto = x.shape[-2]
    passo = righe_per_striscia(x.shape[-1])
    fuori = torch.empty((x.shape[0], 3, alto * 8, x.shape[-1] * 8), dtype=x.dtype,
                        device=x.device)
    for inizio in range(0, alto, passo):
        fine = min(alto, inizio + passo)
        da, a = max(0, inizio - BORDO_SWINIR), min(alto, fine + BORDO_SWINIR)
        y = x[:, :, da:a]
        for conv in (swinir.conv_up1, swinir.conv_up2, swinir.conv_up3):
            y = swinir.lrelu(conv(F.interpolate(y, scale_factor=2, mode="nearest")))
        y = swinir.conv_last(swinir.lrelu(swinir.conv_hr(y)))
        y = y / swinir.img_range + swinir.mean
        fuori[:, :, inizio * 8:fine * 8] = y[:, :, (inizio - da) * 8:(fine - da) * 8]
        del y
    return fuori


def quanti_ne_stanno(pesi: list[int], posto: int) -> int:
    usati = 0
    for numero, peso in enumerate(pesi):
        if usati + peso > posto:
            return numero
        usati += peso
    return len(pesi)


def ram_libera() -> int | None:
    try:
        import psutil
    except ImportError:
        return None
    return int(psutil.virtual_memory().available)


def dove_vanno(pesi: list[int], posto: int, libera: int | None,
               dal_disco: bool = True) -> tuple[int, int]:
    dentro = quanti_ne_stanno(pesi, max(0, posto))
    fuori = pesi[dentro:]
    if libera is None:
        return dentro, dentro if dal_disco else len(pesi)
    serve = MARGINE_RAM + (max(fuori, default=0) if dal_disco else sum(fuori))
    if libera < serve:
        raise RamPoca(f"Per LucidFlux servono almeno {math.ceil(serve / GIGA)} GB di RAM "
                      f"libera e ce ne sono {libera // GIGA}.")
    return dentro, dentro + quanti_ne_stanno(fuori, libera - MARGINE_RAM)


def tensori_dal_file(file: Path, nomi) -> dict:
    import json
    import struct
    import warnings

    import numpy as np
    import torch

    with open(file, "rb") as aperto:
        lungo = struct.unpack("<Q", aperto.read(8))[0]
        testa = json.loads(aperto.read(lungo))
    mappa = np.memmap(file, dtype=np.uint8, mode="r")
    inizio = 8 + lungo
    fuori = {}
    for nome in nomi:
        voce = testa[nome]
        if voce["dtype"] != "BF16":
            raise ValueError(f"{nome} non è BF16")
        da, a = voce["data_offsets"]
        crudo = mappa[inizio + da:inizio + a].view(np.int16)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            fuori[nome] = torch.from_numpy(crudo).view(torch.bfloat16).view(
                tuple(voce["shape"]))
    return fuori


def in_giga(quanti: int) -> float:
    return round(quanti / GIGA, 1)


class Scambiatore:

    def __init__(self, dispositivo, fissa: bool = True) -> None:
        self.dispositivo = dispositivo
        self.fissa = fissa
        self.fuori: list = []
        self._ganci: list = []
        self.precarico = Precarico()

    def metti_fuori(self, blocco, in_ram: bool = True) -> None:
        import torch

        for parte in list(blocco.parameters()) + list(blocco.buffers()):
            copia = parte.data.to("cpu")
            if in_ram and self.fissa and torch.cuda.is_available():
                try:
                    copia = copia.pin_memory()
                except RuntimeError:
                    self.fissa = False
            parte._in_ram = copia
            parte.data = copia
        blocco._officina_numero = len(self.fuori)
        self._ganci.append(blocco.register_forward_pre_hook(self._entra))
        self._ganci.append(blocco.register_forward_hook(self._esce))
        self.fuori.append(blocco)

    def _entra(self, blocco, _ingresso) -> None:
        if self.precarico.attivo(self.dispositivo):
            self.precarico.entra(self.fuori, blocco._officina_numero, self.dispositivo,
                                 _parti_di)
            return
        for parte in list(blocco.parameters()) + list(blocco.buffers()):
            parte.data = parte._in_ram.to(self.dispositivo, non_blocking=True)

    def _esce(self, blocco, _ingresso, _uscita) -> None:
        for parte in list(blocco.parameters()) + list(blocco.buffers()):
            parte.data = parte._in_ram

    def togli(self) -> None:
        self.precarico.lascia()
        for gancio in self._ganci:
            gancio.remove()
        self._ganci = []


def _parti_di(blocco) -> list:
    return list(blocco.parameters()) + list(blocco.buffers())


def finto_timm() -> None:
    if "timm.models.layers" in sys.modules:
        return
    import collections.abc
    from itertools import repeat

    import torch
    from torch import nn

    class DropPath(nn.Module):

        def __init__(self, drop_prob: float = 0.0, scale_by_keep: bool = True) -> None:
            super().__init__()
            self.drop_prob = drop_prob

        def forward(self, x):
            return x

    def to_2tuple(x):
        if isinstance(x, collections.abc.Iterable) and not isinstance(x, str):
            return tuple(x)
        return tuple(repeat(x, 2))

    def trunc_normal_(tensore, mean=0.0, std=1.0, a=-2.0, b=2.0):
        return torch.nn.init.trunc_normal_(tensore, mean=mean, std=std, a=a, b=b)

    livelli = types.ModuleType("timm.models.layers")
    livelli.DropPath = DropPath
    livelli.to_2tuple = to_2tuple
    livelli.trunc_normal_ = trunc_normal_
    modelli = types.ModuleType("timm.models")
    modelli.layers = livelli
    radice = types.ModuleType("timm")
    radice.models = modelli
    import importlib.machinery

    for nome, modulo in (("timm", radice), ("timm.models", modelli),
                         ("timm.models.layers", livelli)):
        modulo.__spec__ = importlib.machinery.ModuleSpec(nome, None)
    sys.modules.update({"timm": radice, "timm.models": modelli,
                        "timm.models.layers": livelli})


def per_siglip(tensore, lato: int):
    import numpy as np
    import torch

    quadro = (tensore[0].permute(1, 2, 0).float().cpu().numpy() * 255).astype(np.uint8)
    immagine = Image.fromarray(quadro, mode="RGB")
    if immagine.size != (lato, lato):
        immagine = immagine.resize((lato, lato), resample=Image.Resampling.BILINEAR)
    numeri = np.asarray(immagine, dtype=np.float32) / 255.0
    return ((torch.from_numpy(numeri).permute(2, 0, 1) - 0.5) / 0.5)[None]


class LucidFlux:

    nome = NOME
    versione = "flux-dev-bf16"
    al_passo_interno = None

    def __init__(self, cartella_modelli: str | None = None, tieni: bool = False,
                 **_opzioni) -> None:
        if not cartella_modelli or not lucidflux_pesi.e_in_casa(Path(cartella_modelli)):
            raise MancaLucidFlux("LucidFlux non è ancora stato scaricato.")
        self.casa = lucidflux_pesi.dove(Path(cartella_modelli))
        self.pesi = self.casa / lucidflux_pesi.PESI
        self._pezzi = None
        self._scambio: Scambiatore | None = None
        self.dove_stanno: dict | None = None
        self.tieni = bool(tieni)
        self._parcheggiati: list | None = None
        self.precarico = False
        self._con_precarico = False

    def _dispositivo(self):
        import torch

        return torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def _importa(self):
        motivo = scaricamento.motivo_del_codice_diverso(
            self.casa, lucidflux_pesi.manifesto(), ricorda=False)
        if motivo is not None:
            raise MancaLucidFlux(scaricamento.spiega_il_codice_diverso(
                motivo, "LucidFlux"))
        scaricamento.metti_il_codice_in_fondo(self.casa)
        os.environ["FLUX_DEV_FLOW"] = str(self.pesi / lucidflux_pesi.FLUSSO)
        os.environ["FLUX_DEV_AE"] = str(self.pesi / lucidflux_pesi.AE)
        finto_timm()
        import importlib

        with scaricamento.senza_scrivere_bytecode():
            moduli = {nome: importlib.import_module(f"src.flux.{nome}")
                      for nome in ("util", "lucidflux", "sampling", "align_color", "swinir")}
        if scaricamento.moduli_fuori_dal_codice(moduli.values(), self.casa):
            scaricamento.butta_i_moduli_di_un_altro_posto()
            raise MancaLucidFlux(
                "Nel computer c'è un'altra libreria che si chiama «src» e prende il "
                "posto di quella di LucidFlux: per sicurezza non lo uso.")
        return moduli

    def _flusso(self, s, dispositivo, posto: int):
        import torch
        from safetensors import safe_open

        spec = s["util"].configs["flux-dev"]
        with torch.device("meta"):
            modello = s["util"].Flux(spec.params).to(torch.bfloat16)
        blocchi = list(modello.double_blocks) + list(modello.single_blocks)
        prefissi = [f"double_blocks.{i}." for i in range(len(modello.double_blocks))] + \
            [f"single_blocks.{i}." for i in range(len(modello.single_blocks))]
        with safe_open(str(self.pesi / lucidflux_pesi.FLUSSO), framework="pt") as file:
            nomi = list(file.keys())
            pesi_blocchi = []
            for prefisso in prefissi:
                pesi_blocchi.append(sum(_conta(file.get_slice(n).get_shape()) * 2
                                        for n in nomi if n.startswith(prefisso)))
            dentro = in_ram = len(blocchi)
            appoggio = 0
            if dispositivo.type == "cuda":
                dal_disco = all(file.get_slice(n).get_dtype() == "BF16" for n in nomi)
                grande = max(pesi_blocchi, default=0)
                con_precarico = getattr(self, "_con_precarico", False)
                if con_precarico:
                    posto -= grande
                libera = motori.libera_per(MARGINE_RAM + sum(pesi_blocchi), ram_libera())
                dentro, in_ram = dove_vanno(pesi_blocchi, posto, libera, dal_disco)
                if con_precarico and in_ram < len(blocchi) and libera is not None:
                    try:
                        dentro, in_ram = dove_vanno(pesi_blocchi, posto, libera - grande,
                                                    dal_disco)
                    except RamPoca:
                        pass
                    else:
                        appoggio = grande
                self.dove_stanno = {"scheda": in_giga(sum(pesi_blocchi[:dentro])),
                                    "ram": in_giga(sum(pesi_blocchi[dentro:in_ram])),
                                    "disco": in_giga(sum(pesi_blocchi[in_ram:]))}
            stato = {}
            dal_file = []
            for n in nomi:
                indice = next((i for i, p in enumerate(prefissi) if n.startswith(p)), None)
                if indice is not None and indice >= in_ram:
                    dal_file.append(n)
                    continue
                dove_va = dispositivo if indice is None or indice < dentro else "cpu"
                stato[n] = file.get_tensor(n).to(torch.bfloat16).to(dove_va)
        if dal_file:
            stato.update(tensori_dal_file(self.pesi / lucidflux_pesi.FLUSSO, dal_file))
        modello.load_state_dict(stato, strict=False, assign=True)
        del stato
        self._scambio = Scambiatore(dispositivo)
        self._scambio.precarico.accendi(getattr(self, "_con_precarico", False))
        if appoggio:
            self._scambio.precarico.fai_appoggio(appoggio)
        for numero, blocco in enumerate(blocchi[dentro:], start=dentro):
            self._scambio.metti_fuori(blocco, in_ram=numero < in_ram)
        modello.eval()
        return modello, dentro, len(blocchi)

    def _carica(self):
        vuole = bool(getattr(self, "precarico", False))
        if self._pezzi is not None and getattr(self, "_con_precarico", False) != vuole:
            self.spegni()
        if self._pezzi is not None:
            if self._parcheggiati is not None:
                self._riprendi(self._pezzi)
            return self._pezzi
        import torch
        from safetensors.torch import load_file

        s = self._importa()
        dispositivo = self._dispositivo()
        self._con_precarico = vuole
        tipo = torch.bfloat16 if dispositivo.type == "cuda" else torch.float32
        rami = lucidflux_pesi.rialza(load_file(str(self.pesi / lucidflux_pesi.RAMI)))
        ramo = s["lucidflux"].load_dual_condition_branch(
            name="flux-dev", lucidflux_weights=rami, device=dispositivo, offload=False,
            branch_dtype=torch.bfloat16)
        ramo.eval()
        frase = load_file(str(self.pesi / lucidflux_pesi.FRASE))

        swinir = s["swinir"].SwinIR(
            img_size=64, patch_size=1, in_chans=3, embed_dim=180,
            depths=[6] * 8, num_heads=[6] * 8, window_size=8, mlp_ratio=2, sf=8,
            img_range=1.0, upsampler="nearest+conv", resi_connection="1conv",
            unshuffle=True, unshuffle_scale=8)
        swinir.load_state_dict(load_file(str(self.pesi / lucidflux_pesi.SWINIR)), strict=False)
        swinir.eval()

        from transformers import SiglipVisionModel

        siglip = SiglipVisionModel.from_pretrained(
            str(self.pesi / lucidflux_pesi.SIGLIP), local_files_only=True).eval().to(dtype=tipo)
        from diffusers.pipelines.flux.modeling_flux import ReduxImageEncoder

        redux = ReduxImageEncoder()
        redux.load_state_dict(rami["connector"], strict=False)
        redux.eval().to(dtype=tipo)
        ae = s["util"].load_ae("flux-dev", device="cpu")
        ae.eval()

        posto = 0
        if dispositivo.type == "cuda":
            libera, _tutta = torch.cuda.mem_get_info()
            posto = libera - RISERVA
        flusso, dentro, tutti = self._flusso(s, dispositivo, posto)
        self._pezzi = {"s": s, "dispositivo": dispositivo, "tipo": tipo, "ramo": ramo,
                       "frase": frase, "swinir": swinir, "siglip": siglip,
                       "redux": redux, "ae": ae, "flusso": flusso,
                       "dentro": dentro, "tutti": tutti}
        return self._pezzi

    def _a_turno(self, modulo, dispositivo, fai):
        import torch

        modulo.to(dispositivo)
        try:
            return fai()
        finally:
            modulo.to("cpu")
            if dispositivo.type == "cuda":
                torch.cuda.empty_cache()

    def foto(self, immagine: Image.Image, larghezza: int, altezza: int) -> Image.Image:
        import numpy as np
        import torch
        from einops import rearrange

        p = self._carica()
        s, dispositivo, tipo = p["s"], p["dispositivo"], p["tipo"]
        lavoro_l, lavoro_a = misura_di_lavoro(larghezza, altezza)
        bassa = immagine.convert("RGB").resize((lavoro_l, lavoro_a),
                                               Image.Resampling.BICUBIC)
        condizione = torch.from_numpy(np.asarray(bassa, dtype=np.float32) / 127.5 - 1.0)
        condizione = condizione.permute(2, 0, 1)[None].to(torch.bfloat16).to(dispositivo)

        with torch.no_grad():
            unita = ((condizione.float() + 1.0) / 2.0).clamp(0.0, 1.0)
            pulita = self._a_turno(p["swinir"], dispositivo,
                                   lambda: per_swinir(p["swinir"], unita))
            condizione_pulita = (pulita * 2.0 - 1.0).to(torch.bfloat16)

            rumore = s["sampling"].get_noise(1, lavoro_a, lavoro_l, device=dispositivo,
                                             dtype=torch.bfloat16, seed=SEME)
            ingresso = s["lucidflux"].prepare_with_embeddings(
                img=rumore, precomputed_txt=p["frase"]["txt"].to(dispositivo),
                precomputed_vec=p["frase"]["vec"].to(dispositivo))

            lato = getattr(getattr(p["siglip"], "config", None), "image_size", 512)
            pixel = per_siglip(pulita, lato).to(device=dispositivo, dtype=tipo)
            tratti = self._a_turno(p["siglip"], dispositivo,
                                   lambda: p["siglip"](pixel_values=pixel)
                                   .last_hidden_state.to(dtype=tipo))
            tipo_redux = p["redux"].redux_up.weight.dtype
            vista = self._a_turno(p["redux"], dispositivo,
                                  lambda: p["redux"](tratti.to(dtype=tipo_redux))
                                  ["image_embeds"])

            testo = ingresso["txt"].to(device=dispositivo, dtype=torch.bfloat16)
            testo_ids = ingresso["txt_ids"].to(device=dispositivo, dtype=torch.bfloat16)
            con_vista = torch.cat([testo, vista.to(dtype=torch.bfloat16)], dim=1)
            quanti, _lungo, canali = testo_ids.shape
            in_piu = torch.zeros((quanti, vista.shape[1], canali), device=dispositivo,
                                 dtype=torch.bfloat16)
            con_vista_ids = torch.cat([testo_ids, in_piu], dim=1)

            tempi = s["sampling"].get_schedule(
                PASSI, (lavoro_l // 8) * (lavoro_a // 8) // (16 * 16), shift=True)
            avvisa = getattr(self, "al_passo_interno", None)
            contati = [0]

            def un_passo(_modulo, _ingresso, _uscita) -> None:
                contati[0] += 1
                if avvisa is not None:
                    avvisa(min(1.0, contati[0] / PASSI) * PARTE_DEI_PASSI)

            gancio = p["flusso"].register_forward_hook(un_passo)
            try:
                fatto = s["sampling"].denoise_lucidflux(
                    p["flusso"], dual_condition_model=p["ramo"], img=ingresso["img"],
                    img_ids=ingresso["img_ids"], txt=testo, txt_ids=testo_ids,
                    siglip_txt=con_vista, siglip_txt_ids=con_vista_ids,
                    vec=ingresso["vec"], timesteps=tempi, guidance=GUIDA,
                    condition_cond_lq=condizione, condition_cond_pre=condizione_pulita)
            finally:
                gancio.remove()
            self._libera_la_scheda(p)
            latente = s["sampling"].unpack(fatto.float(), lavoro_a, lavoro_l)
            decodificata = self._a_turno(p["ae"], dispositivo,
                                         lambda: lucidflux_strisce.decodifica(
                                             p["ae"], latente))

        uscita = rearrange(decodificata.clamp(-1, 1)[-1], "c h w -> h w c")
        alta = s["align_color"].wavelet_reconstruction(
            (uscita.permute(2, 0, 1) + 1.0) / 2, pulita.squeeze(0)).clamp(0, 1)
        quadro = (alta.permute(1, 2, 0).float().cpu().numpy() * 255).round().astype(np.uint8)
        grande = Image.fromarray(quadro)
        if grande.size != (larghezza, altezza):
            grande = grande.resize((larghezza, altezza), Image.Resampling.LANCZOS)
        return grande

    def _in_scheda(self, pezzi: dict) -> list:
        visti: set[int] = set()
        parti = []
        for modulo, tutte in ((pezzi["ramo"], True), (pezzi["flusso"], False)):
            for parte in list(modulo.parameters()) + list(modulo.buffers()):
                if id(parte) in visti or (not tutte and hasattr(parte, "_in_ram")):
                    continue
                visti.add(id(parte))
                if parte.data.is_cuda:
                    parti.append(parte)
        return parti

    def _parcheggia(self, pezzi: dict) -> bool:
        import torch

        if pezzi["dispositivo"].type != "cuda":
            return True
        parti = self._in_scheda(pezzi)
        peso = sum(parte.data.numel() * parte.data.element_size() for parte in parti)
        libera = motori.libera_per(MARGINE_RAM + peso, ram_libera())
        if libera is not None and libera - MARGINE_RAM < peso:
            return False
        for parte in parti:
            parte.data = parte.data.to("cpu")
        self._parcheggiati = parti
        torch.cuda.empty_cache()
        return True

    def _riprendi(self, pezzi: dict) -> None:
        parti, self._parcheggiati = self._parcheggiati or [], None
        for parte in parti:
            parte.data = parte.data.to(pezzi["dispositivo"])

    def _libera_la_scheda(self, pezzi: dict) -> None:
        import torch

        precarico = getattr(getattr(self, "_scambio", None), "precarico", None)
        if precarico is not None:
            precarico.svuota()
        if getattr(self, "tieni", False) and self._parcheggia(pezzi):
            return
        if self._scambio is not None:
            self._scambio.togli()
        self._scambio = None
        pezzi.pop("flusso", None)
        pezzi.pop("ramo", None)
        self._pezzi = None
        if pezzi["dispositivo"].type == "cuda":
            torch.cuda.empty_cache()

    def video(self, quadri, larghezza: int, altezza: int):
        raise SoloFoto("LucidFlux migliora solo le foto.")

    def spegni(self) -> None:
        if self._scambio is not None:
            self._scambio.togli()
        self._scambio = None
        self._pezzi = None
        self._parcheggiati = None
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass


def _conta(forma) -> int:
    quanti = 1
    for lato in forma:
        quanti *= int(lato)
    return quanti
