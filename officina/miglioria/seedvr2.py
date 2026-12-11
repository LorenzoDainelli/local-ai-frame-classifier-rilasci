from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Iterable, Iterator

from PIL import Image

from officina.descrittori import torcia
from officina.descrittori.scaricamento import (
    ScaricamentoFallito,
    Sorvegliante,
    _dettaglio_tecnico,
    quanto_pesa,
)
from officina.errori import ErroreOfficina
from officina.miglioria import scaricamento, seedvr2_blocchi

NOME = "seedvr2"
DIT = "seedvr2_ema_7b_fp16.safetensors"
DIT_3B = "seedvr2_ema_3b_fp16.safetensors"
FACOLTATIVO_3B = "3b"
VERSIONE_3B = "3b-fp16"
DI_COSA_3B = "modello 3B che migliora foto e video"
CONTROLLATO = ".controllato"
VAE = "ema_vae_fp16.safetensors"
SEME = 42
MUCCHIO = 5
QUADRI_PER_VOLTA = 41
CONTESTO = 4
BLOCCHI_NORMALI = 26
BLOCCHI_STRETTI = 36
BLOCCHI_NORMALI_3B = 7
BLOCCHI_STRETTI_3B = 32
TESSERA = 1024
SOVRAPPOSTA = 128
FASI = {"encode": (0.0, 0.2), "upscale": (0.2, 0.8), "decode": (0.8, 0.97),
        "postprocess": (0.97, 1.0)}
TENUTI = ("dit_device", "vae_device", "dit_offload_device", "vae_offload_device",
          "tensor_offload_device", "compute_dtype")


class MancaSeedVR2(ErroreOfficina):
    codice = "motore_mancante"


def e_un_3b(dit: str) -> bool:
    return "7b" not in dit


def impostazioni(stretto: bool = False, precarico: bool = False, dit: str = DIT) -> dict:
    normali, stretti = ((BLOCCHI_NORMALI_3B, BLOCCHI_STRETTI_3B) if e_un_3b(dit)
                        else (BLOCCHI_NORMALI, BLOCCHI_STRETTI))
    return {
        "blocks_to_swap": (stretti if stretto else normali) + int(precarico),
        "swap_io_components": stretto,
        "tile": TESSERA,
        "overlap": SOVRAPPOSTA,
    }


def lati(larghezza: int, altezza: int) -> tuple[int, int]:
    return min(larghezza, altezza), max(larghezza, altezza)


def facoltativo_3b() -> dict:
    voluto = (scaricamento.manifesto(NOME).get("facoltativi") or {}).get(FACOLTATIVO_3B) or {}
    return {"file": dict(voluto.get("file") or {}), "pesi": list(voluto.get("pesi") or [])}


def _segno(posto: Path) -> Path:
    return posto.with_name(posto.name + CONTROLLATO)


def _segnato(posto: Path, peso: dict) -> bool:
    try:
        scritto = json.loads(_segno(posto).read_text(encoding="utf-8"))
        return (isinstance(scritto, dict) and scritto.get("sha256") == peso["sha256"]
                and posto.is_file() and not posto.is_symlink()
                and posto.stat().st_size == int(scritto.get("byte")))
    except (OSError, ValueError, TypeError):
        return False


def _segna(posto: Path, peso: dict) -> None:
    _segno(posto).write_text(json.dumps(
        {"sha256": peso["sha256"], "byte": posto.stat().st_size}), encoding="utf-8")


def motivo_del_3b_mancante(casa: Path) -> str | None:
    voluto = facoltativo_3b()
    if not voluto["pesi"]:
        return "il 3B non è nel manifesto"
    for file, impronta in sorted(voluto["file"].items()):
        posto = casa / scaricamento.CODICE / file
        if posto.is_symlink() or not posto.is_file():
            return f"manca «{file}»"
        if scaricamento.impronta(posto) != impronta:
            return f"«{file}» è diverso da quello scaricato"
    for peso in voluto["pesi"]:
        if not _segnato(casa / scaricamento.PESI / peso["nome"], peso):
            return f"manca «{peso['nome']}»"
    return None


def e_in_casa_3b(cartella_modelli: Path) -> bool:
    return (scaricamento.e_in_casa(Path(cartella_modelli))
            and motivo_del_3b_mancante(scaricamento.dove(Path(cartella_modelli))) is None)


def byte_circa_3b() -> int:
    return sum(int(p.get("byte_circa") or 0) for p in facoltativo_3b()["pesi"])


def _peso_3b_da_hf(repo: str, nome: str, cartella: Path, chiave: str | None) -> Path:
    voluta = next(p["sha256"] for p in facoltativo_3b()["pesi"]
                  if p["repo"] == repo and p["nome"] == nome)
    revisione = scaricamento.revisione_con_l_impronta(repo, nome, voluta, chiave)
    return scaricamento._peso_da_hf(repo, nome, cartella, chiave, revisione)


def _codice_3b(casa: Path, atteso: dict, voluto: dict, prendi_testo, di_passo,
               chiave: str | None) -> None:
    base = f"{scaricamento.GREZZO}/{atteso['deposito']}/{atteso['commit']}/"
    for file, impronta in sorted(voluto["file"].items()):
        posto = casa / scaricamento.CODICE / file
        if posto.is_file() and not posto.is_symlink() and \
                scaricamento.impronta(posto) == impronta:
            continue
        di_passo(f"codice «{file}»")
        try:
            contenuto = prendi_testo(base + file)
        except Exception as errore:
            raise ScaricamentoFallito(
                f"Non sono riuscito a scaricare il codice del {DI_COSA_3B}. "
                "Controlla la connessione e riprova.\n"
                + _dettaglio_tecnico(errore, chiave)) from errore
        if hashlib.sha256(contenuto).hexdigest() != impronta:
            raise ScaricamentoFallito(f"Il file «{file}» scaricato non è quello previsto: "
                                      "non lo uso. Riprova più tardi.")
        posto.parent.mkdir(parents=True, exist_ok=True)
        parte = posto.with_name(posto.name + ".parte")
        parte.write_bytes(contenuto)
        os.replace(parte, posto)


def _peso_3b(casa: Path, peso: dict, prendi_peso, di_passo, chiave: str | None,
             a_che_punto=None) -> None:
    posto = casa / scaricamento.PESI / peso["nome"]
    if _segnato(posto, peso):
        return
    if posto.is_file() and scaricamento.impronta(posto) == peso["sha256"]:
        _segna(posto, peso)
        return
    _segno(posto).unlink(missing_ok=True)
    posto.unlink(missing_ok=True)
    atteso = int(peso.get("byte_circa") or 0)
    appoggio = posto.parent.with_name(scaricamento.PESI + "." + FACOLTATIVO_3B)
    serve = scaricamento.MARGINE + max(0, atteso - quanto_pesa(appoggio))
    libero = shutil.disk_usage(posto.parent).free
    if libero < serve:
        raise ScaricamentoFallito(
            f"Sul disco dei modelli servono circa {serve / 2 ** 30:.0f} GB liberi e "
            f"ce ne sono {libero / 2 ** 30:.1f}. Libera spazio e riprova.")
    appoggio.mkdir(parents=True, exist_ok=True)
    di_passo(f"scarico «{peso['nome']}»")
    try:
        if a_che_punto is None:
            preso = Path(prendi_peso(peso["repo"], peso["nome"], appoggio, chiave))
        else:
            with Sorvegliante(appoggio, atteso, a_che_punto):
                preso = Path(prendi_peso(peso["repo"], peso["nome"], appoggio, chiave))
    except ScaricamentoFallito:
        raise
    except Exception as errore:
        raise ScaricamentoFallito(
            f"Non sono riuscito a scaricare i pesi del {DI_COSA_3B}. "
            "Controlla la connessione e riprova.\n"
            + _dettaglio_tecnico(errore, chiave)) from errore
    di_passo(f"controllo «{peso['nome']}»")
    if scaricamento.impronta(preso) != peso["sha256"]:
        shutil.rmtree(appoggio, ignore_errors=True)
        raise ScaricamentoFallito(
            f"«{peso['nome']}» scaricato non corrisponde all'impronta prevista: "
            "non lo uso. Riprova più tardi.")
    shutil.move(str(preso), str(posto))
    _segna(posto, peso)
    shutil.rmtree(appoggio, ignore_errors=True)


def scarica_il_3b(cartella_modelli: Path, al_passo=None, chiave: str | None = None,
                  prendi_testo=None, prendi_peso=None, a_che_punto=None) -> Path:
    cartella_modelli = Path(cartella_modelli)
    if not scaricamento.e_in_casa(cartella_modelli):
        raise MancaSeedVR2("Prima va scaricato il modello che migliora foto e video: "
                           "il 3B si aggiunge a quello.")
    voluto = facoltativo_3b()
    if not voluto["pesi"]:
        raise MancaSeedVR2("Questa versione del programma non sa scaricare il 3B.")
    casa = scaricamento.dove(cartella_modelli)
    di_passo = al_passo or (lambda _testo: None)
    prima = torcia.con_la_rete_accesa()
    try:
        _codice_3b(casa, scaricamento.manifesto(NOME), voluto,
                   prendi_testo or scaricamento._leggi_dalla_rete, di_passo, chiave)
        for peso in voluto["pesi"]:
            _peso_3b(casa, peso, prendi_peso or _peso_3b_da_hf, di_passo, chiave, a_che_punto)
    finally:
        torcia.rimetti_la_rete_com_era(prima)
    return casa


class SeedVR2:

    nome = NOME
    versione = "7b-fp16"
    resta_acceso = True

    def __init__(self, cartella_modelli: str | None = None, stretto: bool = False,
                 disco: bool = False, dit: str = DIT, cartella_pesi: str | None = None,
                 rumore_latente: float = 0.0, **_opzioni) -> None:
        if not cartella_modelli or not scaricamento.e_in_casa(Path(cartella_modelli)):
            raise MancaSeedVR2("Il modello che migliora foto e video non è ancora "
                               "stato scaricato.")
        self.casa = scaricamento.dove(Path(cartella_modelli))
        self.stretto = bool(stretto)
        self._ctx = None
        self._pronto = False
        self._s = None
        self._avanza = None
        self.tempi: list[dict] = []
        self._blocchi = seedvr2_blocchi.Blocchi(disco=disco)
        self.precarico = False
        self.dit = dit
        self.cartella_pesi = Path(cartella_pesi) if cartella_pesi else None
        self.rumore_latente = float(rumore_latente)
        if dit == DIT_3B:
            if motivo_del_3b_mancante(self.casa) is not None:
                raise MancaSeedVR2("Il modello 3B che migliora foto e video non è "
                                   "ancora stato scaricato.")
            self.versione = VERSIONE_3B + (f"-{self.rumore_latente:g}"
                                           if self.rumore_latente else "")
        elif dit != DIT or self.rumore_latente:
            self.versione = f"{SeedVR2.versione}-{Path(dit).stem}-{self.rumore_latente:g}"

    quadri_per_volta = QUADRI_PER_VOLTA

    def firma(self) -> dict:
        firma = {"nome": NOME, "versione": self.versione, "dit": self.dit, "vae": VAE,
                 "seme": SEME, "mucchio": MUCCHIO, "per_volta": QUADRI_PER_VOLTA,
                 "contesto": CONTESTO, "tessera": TESSERA, "sovrapposta": SOVRAPPOSTA}
        if self.rumore_latente:
            firma["rumore_latente"] = self.rumore_latente
        return firma

    def _carica(self):
        if self._s is not None:
            return self._s
        motivo = scaricamento.motivo_del_codice_diverso(
            self.casa, scaricamento.manifesto(NOME), ricorda=False)
        if motivo is not None:
            raise MancaSeedVR2(scaricamento.spiega_il_codice_diverso(
                motivo, "il modello che migliora foto e video"))
        if self.dit == DIT_3B:
            motivo = motivo_del_3b_mancante(self.casa)
            if motivo is not None:
                raise MancaSeedVR2(scaricamento.spiega_il_codice_diverso(
                    motivo, f"il {DI_COSA_3B}"))
        scaricamento.metti_il_codice_in_fondo(self.casa)
        import importlib

        with scaricamento.senza_scrivere_bytecode():
            moduli = [importlib.import_module(nome) for nome in (
                "src.core.generation_utils", "src.core.generation_phases",
                "src.optimization.memory_manager", "src.utils.debug",
                "src.core.model_configuration", "src.optimization.blockswap")]
        if scaricamento.moduli_fuori_dal_codice(moduli, self.casa):
            scaricamento.butta_i_moduli_di_un_altro_posto()
            raise MancaSeedVR2(
                "Nel computer c'è un'altra libreria che si chiama «src» e prende il "
                "posto di quella del modello che migliora foto e video: per sicurezza "
                "non lo uso.")
        self._s = {
            "utili": moduli[0],
            "fasi": moduli[1],
            "memoria": moduli[2],
            "debug": moduli[3].Debug(enabled=False),
        }
        self._aggancia(moduli[4], moduli[5])
        return self._s

    @property
    def dove_stanno(self) -> dict | None:
        return self._blocchi.dove_stanno()

    def _aggancia(self, configurazione, blockswap) -> None:
        originale = getattr(configurazione, "_officina_originale", None)
        if originale is None:
            originale = configurazione.apply_block_swap_to_dit
            configurazione._officina_originale = originale
        blocchi = self._blocchi

        def applica(runner, config, debug) -> None:
            originale(runner, config, debug)
            modello = getattr(runner.dit, "dit_model", runner.dit)
            blocchi.prendi(modello, seedvr2_blocchi.ram_libera())

        configurazione.apply_block_swap_to_dit = applica
        blockswap._wrap_block_forward = seedvr2_blocchi.non_avvolgere

    def _dispositivo(self) -> str:
        s = self._carica()
        genere = s["memoria"].get_gpu_backend()
        return "cpu" if genere == "cpu" else f"{genere}:0"

    def _prepara(self) -> None:
        s = self._carica()
        utili = s["utili"]
        if self._ctx is None:
            dispositivo = self._dispositivo()
            self._ctx = utili.setup_generation_context(
                dit_device=dispositivo, vae_device=dispositivo,
                dit_offload_device="cpu", vae_offload_device="cpu",
                tensor_offload_device="cpu", debug=s["debug"])
        else:
            for chiave in list(self._ctx):
                if chiave not in TENUTI:
                    del self._ctx[chiave]
        scelte = impostazioni(self.stretto, self._blocchi.precarico.attivo("cuda"), self.dit)
        tessera = (scelte["tile"], scelte["tile"])
        sopra = (scelte["overlap"], scelte["overlap"])
        esecutore, cache = utili.prepare_runner(
            dit_model=self.dit, vae_model=VAE,
            model_dir=str(self.cartella_pesi or self.casa / scaricamento.PESI),
            debug=s["debug"], ctx=self._ctx, dit_cache=True, vae_cache=True,
            dit_id="officina_dit" + ("" if self.dit == DIT else "_" + Path(self.dit).stem)
            + ("_stretto" if self.stretto else ""),
            vae_id="officina_vae" + ("_stretto" if self.stretto else ""),
            block_swap_config={"blocks_to_swap": scelte["blocks_to_swap"],
                               "swap_io_components": scelte["swap_io_components"],
                               "offload_device": "cpu"},
            encode_tiled=True, encode_tile_size=tessera, encode_tile_overlap=sopra,
            decode_tiled=True, decode_tile_size=tessera, decode_tile_overlap=sopra,
            tile_debug="false", attention_mode="sdpa",
            torch_compile_args_dit=None, torch_compile_args_vae=None)
        self._ctx["cache_context"] = cache
        if not self._pronto:
            self._ctx["text_embeds"] = utili.load_text_embeddings(
                utili.script_directory, self._ctx["dit_device"],
                self._ctx["compute_dtype"], s["debug"])
            self._pronto = True
        return esecutore

    def _ingrandisci(self, quadri, larghezza: int, altezza: int):
        self._blocchi.precarico.accendi(self.precarico)
        while True:
            try:
                return self._una_volta(quadri, larghezza, altezza)
            except Exception as errore:
                if not torcia.memoria_finita(errore):
                    raise
                if self.stretto and not self._blocchi.precarico.togli("memoria"):
                    raise
            self.stretto = True
            self._ctx = None
            self._pronto = False
            self._blocchi.togli()
            self._s["memoria"].clear_memory(debug=self._s["debug"], deep=True, force=True)

    def _fase(self, nome: str):
        if self._avanza is None:
            return None
        inizio, fine = FASI[nome]
        avanza = self._avanza

        def passo(fatti, totale, *_resto) -> None:
            try:
                frazione = min(max(float(fatti) / float(totale), 0.0), 1.0)
            except (TypeError, ValueError, ZeroDivisionError):
                return
            avanza(inizio + (fine - inizio) * frazione)
        return passo

    def _misura(self, torch, tempi: dict, nome: str, partito: float) -> float:
        import time

        if torch.cuda.is_available():
            torch.cuda.synchronize()
        adesso = time.monotonic()
        tempi[nome] = round(adesso - partito, 2)
        return adesso

    def _una_volta(self, quadri, larghezza: int, altezza: int):
        import time

        import numpy as np
        import torch

        s = self._carica()
        utili, fasi, debug = s["utili"], s["fasi"], s["debug"]
        corto, lungo = lati(larghezza, altezza)
        cuda = torch.cuda.is_available()
        if cuda:
            torch.cuda.reset_peak_memory_stats()
        tempi: dict = {"quadri": int(len(quadri)), "stretto": self.stretto}
        partito = time.monotonic()
        self._blocchi.ribilancia(seedvr2_blocchi.ram_libera())
        esecutore = self._prepara()
        partito = self._misura(torch, tempi, "prepara", partito)
        profondi = quadri.dtype == np.uint16
        if profondi:
            tensore = torch.empty(quadri.shape, dtype=torch.float16)
            for numero in range(len(quadri)):
                tensore[numero] = torch.from_numpy(quadri[numero].astype(np.float32) / 65535.0)
        else:
            tensore = torch.from_numpy(quadri).to(torch.float16).div_(255.0)
        tensore, _info = utili.compute_generation_info(
            ctx=self._ctx, images=tensore, resolution=corto, max_resolution=lungo,
            batch_size=MUCCHIO, uniform_batch_size=False, seed=SEME,
            prepend_frames=0, temporal_overlap=0, debug=debug)
        ctx = fasi.encode_all_batches(
            esecutore, ctx=self._ctx, images=tensore, debug=debug, batch_size=MUCCHIO,
            uniform_batch_size=False, seed=SEME, progress_callback=self._fase("encode"),
            temporal_overlap=0, resolution=corto, max_resolution=lungo,
            input_noise_scale=0.0, color_correction="lab")
        partito = self._misura(torch, tempi, "encode", partito)
        ctx = fasi.upscale_all_batches(esecutore, ctx=ctx, debug=debug,
                                       progress_callback=self._fase("upscale"), seed=SEME,
                                       latent_noise_scale=self.rumore_latente,
                                       cache_model=True)
        partito = self._misura(torch, tempi, "upscale", partito)
        ctx = fasi.decode_all_batches(esecutore, ctx=ctx, debug=debug,
                                      progress_callback=self._fase("decode"), cache_model=True)
        partito = self._misura(torch, tempi, "decode", partito)
        ctx = fasi.postprocess_all_batches(ctx=ctx, debug=debug,
                                           progress_callback=self._fase("postprocess"),
                                           color_correction="lab", prepend_frames=0,
                                           temporal_overlap=0, batch_size=MUCCHIO)
        self._misura(torch, tempi, "postprocess", partito)
        if cuda:
            libera, tutta = torch.cuda.mem_get_info()
            tempi.update(picco_mb=torch.cuda.max_memory_allocated() // 2 ** 20,
                         riservata_mb=torch.cuda.max_memory_reserved() // 2 ** 20,
                         libera_mb=libera // 2 ** 20, scheda_mb=tutta // 2 ** 20)
        stanno = self._blocchi.dove_stanno()
        if stanno is not None:
            tempi.update({f"{dove}_gb": giga for dove, giga in stanno.items()})
        precarico = getattr(self._blocchi, "precarico", None)
        if precarico is not None and precarico.acceso:
            tempi["precarico"] = precarico.riassunto()
        self._blocchi.girato = True
        self.tempi.append(tempi)
        uscita = ctx["final_video"].detach().to("cpu", torch.float32)
        if profondi:
            uscita = uscita[..., :3].clamp_(0, 1).mul_(65535).round_().to(torch.int32)
            uscita = uscita.numpy().astype(np.uint16)
        else:
            uscita = uscita[..., :3].clamp_(0, 1).mul_(255).round_().to(torch.uint8).numpy()
        self._ctx = ctx
        return uscita

    def foto(self, immagine: Image.Image, larghezza: int, altezza: int) -> Image.Image:
        import numpy as np

        quadro = np.asarray(immagine.convert("RGB"))[None]
        grande = self._ingrandisci(quadro, larghezza, altezza)[0]
        return Image.fromarray(grande).resize((larghezza, altezza), Image.Resampling.LANCZOS) \
            if grande.shape[1::-1] != (larghezza, altezza) else Image.fromarray(grande)

    def foto_profonda(self, pixel, larghezza: int, altezza: int):
        from officina.miglioria import profonda

        grande = self._ingrandisci(pixel[None], larghezza, altezza)[0]
        if grande.shape[1::-1] == (larghezza, altezza):
            return grande
        return profonda.a_sedici(profonda.ingrandisci(grande, larghezza, altezza))

    def video(self, quadri: Iterable, larghezza: int, altezza: int, salta: int = 0,
              al_pezzo=None) -> Iterator:
        import numpy as np

        prima: list = []
        nuovi: list = []
        visti = 0
        for quadro in quadri:
            if visti < salta:
                visti += 1
                prima = (prima + [np.asarray(quadro)])[-CONTESTO:]
                continue
            nuovi.append(np.asarray(quadro))
            if len(nuovi) >= QUADRI_PER_VOLTA:
                yield from self._pezzo(prima, nuovi, larghezza, altezza, al_pezzo)
                prima, nuovi = (prima + nuovi)[-CONTESTO:], []
        if nuovi:
            yield from self._pezzo(prima, nuovi, larghezza, altezza, al_pezzo)

    def _pezzo(self, prima: list, nuovi: list, larghezza: int, altezza: int,
               al_pezzo=None) -> Iterator:
        import numpy as np

        self._avanza = None if al_pezzo is None else (lambda frazione: al_pezzo(frazione, len(nuovi)))
        try:
            fatti = self._ingrandisci(np.stack(prima + nuovi), larghezza, altezza)
        finally:
            self._avanza = None
        yield from fatti[len(prima):len(prima) + len(nuovi)]

    def spegni(self) -> None:
        if self._s is None:
            return
        try:
            self._s["memoria"].clear_memory(debug=self._s["debug"], deep=True,
                                            force=True)
        except Exception:
            pass
        self._blocchi.togli()
        self._ctx = None
        self._s = None
