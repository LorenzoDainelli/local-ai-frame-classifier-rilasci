from __future__ import annotations

import hashlib
import io
import json
import shutil
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable

from officina import registro
from officina.descrittori import torcia
from officina.descrittori.scaricamento import (
    ScaricamentoFallito,
    Sorvegliante,
    _dettaglio_tecnico,
)
from officina.miglioria import scaricamento

NOME = "kandinsky"
VERSIONE = 1
PRONTO = "pronto.json"
CODICE = "codice"
PESI = "pesi"
GREZZI = "_da_hf"
MARGINE = 2 * 2 ** 30
BYTE_DELLA_LIBRERIA = 6 * 2 ** 20
LICENZA = "MIT"

DEPOSITO = "kandinskylab/kandinsky-image-sr"
COMMIT = "bf81cd813477f628953ad6454fb86e654183af72"
SORGENTI = {
    "LICENSE": "953ea2d26cdbc2f6e4f698b0fff0b3bf8c79cec96682c34fd146254a5487fbe0",
    "src/kandinsky_image_sr/__init__.py":
        "5e4e479e1aab951e48156cbc2c332008e9043d3fb1c54a7ba2acb50065d68a3f",
    "src/kandinsky_image_sr/attention.py":
        "c76abd7268be101b5278c4af2f3539fdb801a21cae6b6e859baa7d1fd0c5a1db",
    "src/kandinsky_image_sr/baked_transformer.py":
        "3ebaa4dfb968f9f54d5967415665439e1a293079e7f63669f32a705e98113a90",
    "src/kandinsky_image_sr/image_processor.py":
        "6a1ea6d61900dcb78eeb6b71ab008ae15d478193a51386d15f5492a7cd1d3308",
    "src/kandinsky_image_sr/pipeline.py":
        "7a4b1686b7c02260096cee0342e06bf878e0e435bdbc3eb3c6ded9a7146d6a65",
    "src/kandinsky_image_sr/png.py":
        "2c694c69a5e69f49c235bf82fe14040861d29e6e15b6d25e8355c46f2ed44c04",
    "src/kandinsky_image_sr/quantization.py":
        "3c01b2712ecc1beaf41218852f02f3209512b27ebc14d067138ddbcb03de03e6",
    "src/kandinsky_image_sr/tiling.py":
        "e98523b79175789b692d70993fd92a501ee55a3cee887540b2e1fd31d54f3e32",
}
PACCHETTO = "kandinsky_image_sr"

DIFFUSERS = "diffusers"
RUOTA = ("https://files.pythonhosted.org/packages/e1/e9/"
         "4328c781bc64f8b74363f66674c00e65021e9a857fb9cb4882ed447956cd/"
         "diffusers-0.42.1-py3-none-any.whl")
IMPRONTA_RUOTA = "9154faa704ce00e0b77f568e0d64786064368528aab5fc14eeea92f87d788014"
VERSIONE_DIFFUSERS = "0.42.1"

REPO = "kandinskylab/Kandinsky-ImageSR-2.0-GGUF"
REVISIONE = "a7404c7cee2ea0d3dc216dd181102543dc906f5c"
TRASFORMATORE = "Kandinsky-ImageSR-2.0-x1-Q8_0.gguf"
PESI_HF = {
    "LICENSE": ("0c9a4e6357cbd4a39175eb29ad411e49eb47e527046798909e0784048c0c13dc", 1068),
    "model_index.json":
        ("30b0f0c5820935680b243b3b1e388cc57db06f2cfa2d41f091ebcb99b29bbab7", 477),
    "transformer/config.json":
        ("6ea93df1a9e2279ca858862bbe1b03b1c3fa4568c1c26961022005b0b550bf9f", 737),
    "vae/config.json":
        ("d37d708148a6d63f00080f2e9ab67904de8a52cb75b2601b1ca9dbd3674850a1", 824),
    "vae/diffusion_pytorch_model.safetensors":
        ("f5b59a26851551b67ae1fe58d32e76486e1e812def4696a4bea97f16604d40a3", 167666902),
    TRASFORMATORE:
        ("4e56a9da4e37f0114283d2a62bdcf240a7047a3e2252d9fd73568b8f4aff5ac7", 4243504000),
}


def dove(cartella_modelli: Path) -> Path:
    return scaricamento.dove(cartella_modelli, NOME)


def byte_circa() -> int:
    return sum(byte for _impronta, byte in PESI_HF.values()) + 6 * 2 ** 20 * 4


def pesi_in_casa(cartella_modelli: Path) -> bool:
    pesi = dove(cartella_modelli) / PESI
    return all(scaricamento._pesa_come_prima(pesi / nome, byte)
               for nome, (_impronta, byte) in PESI_HF.items())


def byte_che_mancano(cartella_modelli: Path) -> int:
    return BYTE_DELLA_LIBRERIA if pesi_in_casa(cartella_modelli) else byte_circa()


def _sorgente_in_casa(casa: Path, file: str) -> Path:
    relativo = PurePosixPath(file)
    if relativo.parts[0] == "src":
        relativo = PurePosixPath(*relativo.parts[1:])
    return casa / CODICE / relativo


def motivo_del_codice_diverso(casa: Path) -> str | None:
    for file, voluta in SORGENTI.items():
        posto = _sorgente_in_casa(casa, file)
        if not posto.is_file():
            return f"manca «{file}»"
        if hashlib.sha256(posto.read_bytes()).hexdigest() != voluta:
            return f"«{file}» è cambiato"
    return None


def e_in_casa(cartella_modelli: Path) -> bool:
    casa = dove(cartella_modelli)
    try:
        scritto = json.loads((casa / PRONTO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if (scritto.get("versione") != VERSIONE or scritto.get("commit") != COMMIT
            or scritto.get("revisione") != REVISIONE
            or scritto.get("diffusers") != IMPRONTA_RUOTA):
        return False
    if not (casa / CODICE / DIFFUSERS / "__init__.py").is_file():
        return False
    if motivo_del_codice_diverso(casa) is not None:
        return False
    tenuti = scritto.get("file") or {}
    return all(tenuti.get(nome) == impronta and (casa / PESI / nome).is_file()
               and scaricamento._pesa_come_prima(casa / PESI / nome, byte)
               for nome, (impronta, byte) in PESI_HF.items())


def apri_la_ruota(contenuto: bytes, arrivo: Path) -> None:
    with zipfile.ZipFile(io.BytesIO(contenuto)) as ruota:
        for voce in ruota.infolist():
            percorso = PurePosixPath(voce.filename)
            if voce.is_dir() or not percorso.parts or percorso.parts[0] != DIFFUSERS:
                continue
            if ".." in percorso.parts or percorso.is_absolute():
                raise ScaricamentoFallito(
                    "La libreria di Kandinsky contiene un percorso strano: non la uso.")
            posto = arrivo.joinpath(*percorso.parts)
            posto.parent.mkdir(parents=True, exist_ok=True)
            posto.write_bytes(ruota.read(voce))


def _il_codice(nuova: Path, di, prendi_testo, chiave) -> None:
    base = f"{scaricamento.GREZZO}/{DEPOSITO}/{COMMIT}/"
    for numero, (file, voluta) in enumerate(sorted(SORGENTI.items()), 1):
        di(f"codice {numero} di {len(SORGENTI)}")
        try:
            contenuto = prendi_testo(base + file)
        except Exception as errore:
            registro.errore("miglioria.kandinsky_codice_non_scaricato")
            raise ScaricamentoFallito(
                "Non sono riuscito a scaricare il codice di Kandinsky. Controlla la "
                "connessione e riprova.\n" + _dettaglio_tecnico(errore, chiave)) from errore
        if hashlib.sha256(contenuto).hexdigest() != voluta:
            raise ScaricamentoFallito(
                f"Il file «{file}» di Kandinsky non è quello previsto: non lo uso.")
        posto = _sorgente_in_casa(nuova, file)
        posto.parent.mkdir(parents=True, exist_ok=True)
        posto.write_bytes(contenuto)
    di("scarico la libreria di Kandinsky")
    try:
        ruota = prendi_testo(RUOTA)
    except Exception as errore:
        registro.errore("miglioria.kandinsky_libreria_non_scaricata")
        raise ScaricamentoFallito(
            "Non sono riuscito a scaricare la libreria di Kandinsky. Controlla la "
            "connessione e riprova.\n" + _dettaglio_tecnico(errore, chiave)) from errore
    if hashlib.sha256(ruota).hexdigest() != IMPRONTA_RUOTA:
        raise ScaricamentoFallito(
            "La libreria di Kandinsky è arrivata diversa da com'è su PyPI: non la uso.")
    apri_la_ruota(ruota, nuova / CODICE)


def _prendi_hf(repo: str, nome: str, revisione: str, cartella: Path,
               chiave: str | None) -> Path:
    from officina.miglioria import da_hf

    return da_hf.prendi(repo, nome, revisione, cartella, chiave)


def _controlla_lo_spazio(cartella_modelli: Path, serve: int) -> None:
    posto = Path(cartella_modelli)
    while not posto.exists() and posto.parent != posto:
        posto = posto.parent
    try:
        libero = shutil.disk_usage(posto).free
    except OSError:
        return
    if libero < serve:
        raise ScaricamentoFallito(
            f"Sul disco dei modelli servono circa {serve / 2 ** 30:.1f} GB liberi e "
            f"ce ne sono {libero / 2 ** 30:.1f}. Libera spazio e riprova.")


def _i_pesi(arrivo: Path, nuova: Path, di, chiave, prendi_hf, tenuti: dict,
            spostati: list) -> None:
    grezzi = nuova / PESI / GREZZI
    for nome, (voluta, _byte) in PESI_HF.items():
        posto = nuova / PESI / nome
        posto.parent.mkdir(parents=True, exist_ok=True)
        vecchio = arrivo / PESI / nome
        if vecchio.is_file() and scaricamento.impronta(vecchio) == voluta:
            di(f"«{nome}» c'era già")
            posto.unlink(missing_ok=True)
            shutil.move(str(vecchio), str(posto))
            spostati.append((vecchio, posto))
            tenuti[nome] = voluta
            continue
        if scaricamento.gia_arrivato(posto, voluta):
            di(f"«{nome}» era già arrivato")
            tenuti[nome] = voluta
            continue
        posto.unlink(missing_ok=True)
        di(f"scarico «{nome}»")
        try:
            preso = prendi_hf(REPO, nome, REVISIONE, grezzi, chiave)
        except Exception as errore:
            registro.errore("miglioria.kandinsky_non_scaricato")
            raise ScaricamentoFallito(
                "Non sono riuscito a scaricare i pesi di Kandinsky. Controlla la "
                "connessione e riprova.\n" + _dettaglio_tecnico(errore, chiave)) from errore
        shutil.move(str(preso), str(posto))
        di(f"controllo «{nome}»")
        if scaricamento.impronta(posto) != voluta:
            posto.unlink(missing_ok=True)
            raise ScaricamentoFallito(
                f"«{nome}» scaricato non è identico a quello controllato: per sicurezza "
                "non lo uso. Riprova più tardi.")
        tenuti[nome] = voluta


def scarica(cartella_modelli: Path, al_passo: Callable[[str], None] | None = None,
            chiave: str | None = None, prendi_hf: Callable | None = None,
            prendi_testo: Callable[[str], bytes] | None = None,
            a_che_punto: Callable[[int, int], None] | None = None) -> Path:
    arrivo = dove(cartella_modelli)
    if e_in_casa(cartella_modelli):
        return arrivo
    di = al_passo or (lambda _testo: None)
    prendi_hf = prendi_hf or _prendi_hf
    prendi_testo = prendi_testo or scaricamento._leggi_dalla_rete

    nuova = arrivo.with_name(NOME + ".nuova")
    scaricamento.tieni_solo(nuova, {f"{PESI}/{nome}" for nome in PESI_HF} | {f"{PESI}/{GREZZI}"})
    (nuova / PESI).mkdir(parents=True, exist_ok=True)
    shutil.rmtree(nuova / CODICE, ignore_errors=True)
    prima = torcia.con_la_rete_accesa()
    tenuti: dict[str, str] = {}
    spostati: list[tuple[Path, Path]] = []
    try:
        _il_codice(nuova, di, prendi_testo, chiave)
        manca = sum(byte for nome, (_i, byte) in PESI_HF.items()
                    if not (nuova / PESI / nome).is_file())
        _controlla_lo_spazio(cartella_modelli, int(manca * 1.15) + MARGINE)
        if a_che_punto is None:
            _i_pesi(arrivo, nuova, di, chiave, prendi_hf, tenuti, spostati)
        else:
            totale = sum(byte for _i, byte in PESI_HF.values())
            with Sorvegliante(nuova / PESI, totale, a_che_punto):
                _i_pesi(arrivo, nuova, di, chiave, prendi_hf, tenuti, spostati)
        torcia.rimetti_la_rete_com_era(prima)
        prima = None
        shutil.rmtree(nuova / PESI / GREZZI, ignore_errors=True)
        (nuova / PRONTO).write_text(json.dumps(
            {"versione": VERSIONE, "commit": COMMIT, "revisione": REVISIONE,
             "diffusers": IMPRONTA_RUOTA, "file": tenuti}, indent=1), encoding="utf-8")
        scaricamento._metti_al_posto(nuova, arrivo)
    finally:
        if prima is not None:
            torcia.rimetti_la_rete_com_era(prima)
        if nuova.exists():
            scaricamento.rimetti_i_vecchi(spostati)
            scaricamento.tieni_solo(nuova, {f"{PESI}/{nome}" for nome in PESI_HF} | {f"{PESI}/{GREZZI}"})
    registro.evento("miglioria.scaricato", modello=NOME)
    return arrivo


def togli(cartella_modelli: Path) -> bool:
    casa = dove(cartella_modelli)
    if not casa.exists():
        return False
    shutil.rmtree(casa)
    return True


__all__ = ["LICENZA", "NOME", "TRASFORMATORE", "apri_la_ruota", "byte_che_mancano", "dove", "e_in_casa",
           "pesi_in_casa", "scarica", "togli"]
