from __future__ import annotations

import json
import re
import sys
import threading
import time
from pathlib import Path

from officina import cartelle

SETTE = "7b"
TRE = "3b"
IBRIDO = "ibrido"
LUCIDFLUX = "lucidflux"
KANDINSKY = "kandinsky"
BASI = (SETTE, TRE, IBRIDO, LUCIDFLUX, KANDINSKY)
NIENTE = "niente"
FACEME = "faceme"
CODEFORMER = "codeformer"
VOLTI = (NIENTE, FACEME, CODEFORMER)
MEZZO_LUCIDFLUX = "lucidflux-mezzo"
FACCE = "facce.json"
GUASTI = "guasti.json"
PASSI = "passi.json"
SCHEDA = "scheda.json"
TEMPI = "tempi.json"
IN_CORSO = "in-corso.json"
OGNI_QUANTO_SCRIVO = 60.0
TENTATIVI_SE_MANCA_MEMORIA = 2
MEGA = 2 ** 20
RIQUADRO = "volto.json"
DIFFERENZE = "differenze.json"
UGUALI = "uguali.json"
SOGLIA_DEL_CAMBIATO = 8
RILEVATORE = "rilevatore"
LARGO_DEL_VOLTO = 1.8
PRIMA_DI_KANDINSKY = (LUCIDFLUX, SETTE, TRE)
PEZZI_PER_FOTO = 100
SOLO_KANDINSKY = (KANDINSKY,)
OGNI_QUANTO_GUARDO = 1.0
CHIESTI = re.compile(r"tried to allocate ([0-9]+(?:\.[0-9]+)?) ?(bytes|kib|mib|gib)", re.IGNORECASE)
UNITA = {"bytes": 1, "kib": 2 ** 10, "mib": 2 ** 20, "gib": 2 ** 30}


def nome_di(base: str, volti: str) -> str:
    return f"{base}+{volti}"


def file_base(cartella: Path, base: str) -> Path:
    return Path(cartella) / f"{base}.png"


def file_fatto(cartella: Path, base: str, volti: str) -> Path:
    return Path(cartella) / f"{nome_di(base, volti)}.png"


def file_volto(cartella: Path, base: str | None, volti: str | None) -> Path:
    nome = "originale" if base is None else nome_di(base, volti)
    return Path(cartella) / "volto" / f"{nome}.png"


def _salva(immagine, verso: Path) -> None:
    verso.parent.mkdir(parents=True, exist_ok=True)
    provvisorio = verso.with_name(verso.name + ".parziale")
    immagine.save(provvisorio, "PNG", compress_level=1)
    cartelle.sostituisci(provvisorio, verso)


def _scrivi_json(dati, verso: Path) -> None:
    verso.parent.mkdir(parents=True, exist_ok=True)
    provvisorio = verso.with_name(verso.name + ".parziale")
    provvisorio.write_text(json.dumps(dati), encoding="utf-8")
    cartelle.sostituisci(provvisorio, verso)


def leggi_json_severo(posto: Path, vuoto):
    posto = Path(posto)
    if not posto.exists():
        return vuoto
    dati = json.loads(cartelle.leggi_testo(posto))
    if not isinstance(dati, type(vuoto)):
        raise TypeError(posto.name)
    return dati


def leggi_json(posto: Path, vuoto):
    try:
        dati = json.loads(cartelle.leggi_testo(Path(posto)))
    except (OSError, ValueError):
        return vuoto
    return dati if isinstance(dati, type(vuoto)) else vuoto


def numeri_della_scheda() -> dict | None:
    try:
        import torch

        if not torch.cuda.is_available():
            return None
        libera, tutta = torch.cuda.mem_get_info()
        return {"libera_mb": libera // MEGA, "tutta_mb": tutta // MEGA,
                "nostra_mb": torch.cuda.memory_reserved() // MEGA,
                "usata_mb": torch.cuda.memory_allocated() // MEGA,
                "picco_mb": torch.cuda.max_memory_reserved() // MEGA}
    except Exception:                                            # noqa: BLE001
        return None


def letti_dal_disco() -> int | None:
    try:
        import psutil

        return int(psutil.disk_io_counters().read_bytes)
    except Exception:                                            # noqa: BLE001
        return None


def uso_del_processore() -> float | None:
    try:
        import psutil

        return float(psutil.cpu_percent(None))
    except Exception:                                            # noqa: BLE001
        return None


def stato_della_scheda() -> dict:
    try:
        from officina.descrittori import torcia

        return torcia.stato_della_scheda()
    except Exception:                                            # noqa: BLE001
        return {}


def _media(valori: list) -> int:
    return round(sum(valori) / len(valori))


def numeri_della_ram() -> dict:
    try:
        import psutil

        ram = psutil.virtual_memory()
        scambio = psutil.swap_memory()
    except Exception:                                            # noqa: BLE001
        return {}
    return {"ram_libera_mb": int(ram.available) // MEGA, "ram_tutta_mb": int(ram.total) // MEGA,
            "scambio_usato_mb": int(scambio.used) // MEGA}


def codice_cuda(errore: BaseException | None) -> int | None:
    codice = getattr(errore, "error_code", None)
    return codice if type(codice) is int else None


def quale_memoria(errore: BaseException | None) -> str:
    if errore is None:
        return ""
    testo = str(errore).lower()
    if (type(errore).__name__ == "OutOfMemoryError" or codice_cuda(errore) == 2
            or ("cuda" in testo and "out of memory" in testo)
            or "cublas_status_alloc_failed" in testo):
        return "scheda"
    if (isinstance(errore, MemoryError) or "not enough memory" in testo
            or "defaultcpuallocator" in testo or "cannot allocate memory" in testo):
        return "ram"
    return "altro"


def _azzera_il_picco() -> None:
    import contextlib

    with contextlib.suppress(Exception):
        import torch

        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()


def _svuota_la_scheda() -> None:
    import contextlib
    import gc

    gc.collect()
    with contextlib.suppress(Exception):
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def segna_il_tempo(cartella: Path, chi: str, secondi: float) -> None:
    tempi = leggi_json(Path(cartella) / TEMPI, {})
    tempi[chi] = round(float(tempi.get(chi) or 0) + secondi, 1)
    _scrivi_json(tempi, Path(cartella) / TEMPI)


def mb_chiesti(errore: BaseException | None) -> int | None:
    trovato = CHIESTI.search(str(errore or ""))
    if trovato is None:
        return None
    return int(float(trovato.group(1)) * UNITA[trovato.group(2).lower()] // MEGA)


class Sentinella:

    def __init__(self, ogni: float = OGNI_QUANTO_GUARDO, verso: Path | None = None,
                 chi: str = "", ogni_scrittura: float = OGNI_QUANTO_SCRIVO) -> None:
        self.ogni = ogni
        self.verso, self.chi, self.ogni_scrittura = verso, chi, ogni_scrittura
        self.partita = time.monotonic()
        self._scritta = self.partita
        self.ram_minima: int | None = None
        self.scambio_massimo: int | None = None
        self.scheda: list[dict] = []
        self.processore: list[float] = []
        self.disco: list[tuple[float, int]] = []
        self._basta = threading.Event()
        self._filo: threading.Thread | None = None

    def _guarda(self) -> None:
        numeri = numeri_della_ram()
        libera, scambio = numeri.get("ram_libera_mb"), numeri.get("scambio_usato_mb")
        if isinstance(libera, int):
            self.ram_minima = libera if self.ram_minima is None else min(self.ram_minima, libera)
        if isinstance(scambio, int):
            self.scambio_massimo = (scambio if self.scambio_massimo is None
                                    else max(self.scambio_massimo, scambio))
        stato = stato_della_scheda()
        if stato:
            self.scheda.append(stato)
        processore = uso_del_processore()
        if processore is not None:
            self.processore.append(processore)
        letti = letti_dal_disco()
        if letti is not None:
            self.disco.append((time.monotonic(), letti))

    def _gira(self) -> None:
        while True:
            self._guarda()
            if self.verso is not None and time.monotonic() - self._scritta >= self.ogni_scrittura:
                self.scrivi()
            if self._basta.wait(self.ogni):
                return

    def scrivi(self) -> None:
        self._scritta = time.monotonic()
        dati = {"chi": self.chi, "secondi": round(self._scritta - self.partita)}
        dati.update({f"{chiave}_ora": valore
                     for chiave, valore in (numeri_della_scheda() or {}).items()})
        dati.update(numeri_della_ram())
        dati.update(self.numeri())
        try:
            _scrivi_json(dati, self.verso)
        except OSError:
            pass

    def __enter__(self):
        self._filo = threading.Thread(target=self._gira, name="gara-sentinella", daemon=True)
        self._filo.start()
        return self

    def __exit__(self, *_dettagli) -> None:
        self._basta.set()
        if self._filo is not None:
            self._filo.join(timeout=5)
        self._guarda()
        if self.verso is not None:
            Path(self.verso).unlink(missing_ok=True)

    def numeri(self) -> dict:
        dati = {}
        if self.ram_minima is not None:
            dati["ram_libera_minima_mb"] = self.ram_minima
        if self.scambio_massimo is not None:
            dati["scambio_massimo_mb"] = self.scambio_massimo
        dati.update(self._numeri_della_scheda())
        if len(self.processore) > 1:
            dati["processore_medio_pct"] = _media(self.processore[1:])
        if len(self.disco) > 1:
            velocita = [(b - a) / MEGA / max(tb - ta, 1e-3)
                        for (ta, a), (tb, b) in zip(self.disco, self.disco[1:], strict=False)]
            durata = max(self.disco[-1][0] - self.disco[0][0], 1e-3)
            dati["disco_letto_medio_mb_s"] = round((self.disco[-1][1] - self.disco[0][1])
                                                   / MEGA / durata)
            dati["disco_letto_massimo_mb_s"] = round(max(velocita))
        return dati

    def _numeri_della_scheda(self) -> dict:
        dati: dict = {}

        def tutti(chiave: str) -> list:
            return [int(stato[chiave]) for stato in self.scheda
                    if isinstance(stato.get(chiave), int)]

        uso = tutti("uso")
        if uso:
            dati["uso_scheda_medio_pct"] = _media(uso)
            dati["scheda_ferma_pct"] = _media([100 * (u < 50) for u in uso])
        if gradi := tutti("gradi"):
            dati["gradi_massimi"] = max(gradi)
        if mhz := tutti("mhz"):
            dati["mhz_medi"] = _media(mhz)
            dati["mhz_minimi"] = min(mhz)
        if watt := tutti("watt"):
            dati["watt_medi"] = _media(watt)
        if pcie := tutti("pcie_entrata_mb_s"):
            dati["pcie_entrata_media_mb_s"] = _media(pcie)
        if freni := tutti("freni"):
            from officina.descrittori import torcia

            dati["frenata_potenza_pct"] = _media(
                [100 * bool(f & torcia.FRENO_PER_POTENZA) for f in freni])
            dati["frenata_calore_pct"] = _media(
                [100 * bool(f & torcia.FRENO_PER_CALORE) for f in freni])
        return dati


def _segna_la_scheda(cartella: Path, chi: str, tentativo: int, motore,
                     errore: BaseException | None = None,
                     sentinella: Sentinella | None = None) -> None:
    numeri = numeri_della_scheda()
    if numeri is None:
        return
    numeri["finita_la_scheda"] = int(quale_memoria(errore) == "scheda")
    codice = codice_cuda(errore)
    if codice is not None:
        numeri["codice_cuda"] = codice
    numeri.update(numeri_della_ram())
    vero = getattr(motore, "motore", motore)
    posti = getattr(vero, "dove_stanno", None)
    if isinstance(posti, dict):
        numeri.update({f"blocchi_{k}_gb": float(v) for k, v in posti.items()
                       if isinstance(v, (int, float)) and k in ("scheda", "ram", "disco")})
    picchi = getattr(vero, "picchi", None)
    if isinstance(picchi, dict):
        numeri.update({f"picco_{k}_mb": int(v) for k, v in picchi.items() if isinstance(v, int)})
        tutta = numeri.get("tutta_mb")
        if isinstance(tutta, int) and picchi:
            numeri["oltre_la_scheda_mb"] = max(0, max(int(v) for v in picchi.values()) - tutta,
                                               int(numeri.get("picco_mb") or 0) - tutta)
    misure = getattr(vero, "misure", None)
    if isinstance(misure, dict):
        numeri.update({k: v for k, v in misure.items()
                       if isinstance(k, str) and type(v) in (int, float)})
    numeri["tentativo"] = tentativo
    numeri["riuscito"] = int(errore is None)
    chiesti = mb_chiesti(errore)
    if chiesti is not None:
        numeri["chiesti_mb"] = chiesti
    if sentinella is not None:
        numeri.update(sentinella.numeri())
    scheda = leggi_json(Path(cartella) / SCHEDA, {})
    scheda.setdefault(chi, []).append(numeri)
    _scrivi_json(scheda, Path(cartella) / SCHEDA)
    if errore is not None:
        from officina import registro

        passi = leggi_json(Path(cartella) / PASSI, {})
        passi[f"{chi}-tentativo-{tentativo}"] = registro.passi_del_guasto(errore)
        _scrivi_json(passi, Path(cartella) / PASSI)


def _guasto(cartella: Path, chi: str, errore: BaseException) -> None:
    from officina.descrittori import torcia

    guasti = leggi_json(Path(cartella) / GUASTI, {})
    if torcia.memoria_finita(errore):
        guasti[chi] = "memoria_scheda_finita"
    else:
        guasti[chi] = getattr(errore, "codice", None) or type(errore).__name__
    _scrivi_json(guasti, Path(cartella) / GUASTI)
    from officina import registro

    passi = leggi_json(Path(cartella) / PASSI, {})
    passi[chi] = registro.passi_del_guasto(errore)
    _scrivi_json(passi, Path(cartella) / PASSI)


def _apri(posto: Path):
    from officina.miglioria import metadati

    return metadati.apri(Path(posto)).immagine.convert("RGB")


def _misura(uno: dict) -> tuple[int, int]:
    return int(uno["larghezza"]), int(uno["altezza"])


def _a_misura(grande, uno: dict):
    from PIL import Image

    misura = _misura(uno)
    if grande.size != misura:
        grande = grande.resize(misura, Image.Resampling.LANCZOS)
    return grande.convert("RGB")


def _prima_di_lucidflux(uno: dict) -> tuple[int, int]:
    from officina.miglioria import misura

    originale = _apri(Path(uno["originale"]))
    return misura.di_lucidflux(*originale.size, uno.get("tetto"))


def _motore(nome: str, opzioni: dict):
    from officina.miglioria import motori, seedvr2

    if nome == SETTE:
        return motori.apri(motori.FOTO, motori.SEEDVR2, **opzioni)
    if nome == TRE:
        return motori.apri(motori.FOTO, motori.SEEDVR2, dit=seedvr2.DIT_3B, **opzioni)
    if nome == LUCIDFLUX:
        return motori.apri(motori.FOTO, motori.LUCIDFLUX, **opzioni)
    from officina.miglioria import kandinsky

    return kandinsky.Kandinsky(**opzioni)


def _da_fare(nome: str, uno: dict) -> list[tuple[Path, Path, tuple[int, int]]]:
    cartella = Path(uno["cartella"])
    if nome == LUCIDFLUX:
        mezzo = file_base(cartella, MEZZO_LUCIDFLUX)
        if mezzo.is_file() or file_base(cartella, LUCIDFLUX).is_file():
            return []
        return [(Path(uno["originale"]), mezzo, _prima_di_lucidflux(uno))]
    lavori = []
    if not file_base(cartella, nome).is_file():
        lavori.append((Path(uno["originale"]), file_base(cartella, nome), _misura(uno)))
    mezzo = file_base(cartella, MEZZO_LUCIDFLUX)
    if nome == SETTE and mezzo.is_file() and not file_base(cartella, LUCIDFLUX).is_file():
        lavori.append((mezzo, file_base(cartella, LUCIDFLUX), _misura(uno)))
    return lavori


def _fine_di_lucidflux(uno: dict) -> None:
    cartella = Path(uno["cartella"])
    mezzo = file_base(cartella, MEZZO_LUCIDFLUX)
    if not mezzo.is_file() or file_base(cartella, LUCIDFLUX).is_file():
        return
    from PIL import Image

    with Image.open(mezzo) as aperta:
        if aperta.size == _misura(uno):
            _salva(aperta.convert("RGB"), file_base(cartella, LUCIDFLUX))


def gli_ingranditori(lavoro: dict, al_passo, freno=None, motore_di=None,
                     al_dentro=None) -> None:
    from officina.miglioria import metadati, motori
    from officina.miglioria.seedvr2_blocchi import RamPoca

    foto = lavoro["foto"]
    opzioni = dict(lavoro.get("opzioni") or {})
    nomi = [n for n in lavoro.get("motori", PRIMA_DI_KANDINSKY) if n in BASI]
    totale = max(1, len(nomi) * len(foto)) * PEZZI_PER_FOTO
    fatti = 0
    al_passo(fatti, totale)

    def dentro_la_foto(frazione: float) -> None:
        al_passo(fatti + min(PEZZI_PER_FOTO - 1, int(frazione * PEZZI_PER_FOTO)), totale)

    for nome in nomi:
        if nome == SETTE:
            for uno in foto:
                _fine_di_lucidflux(uno)
        motore = None
        try:
            for numero, uno in enumerate(foto, start=1):
                for sorgente, verso, misura in _da_fare(nome, uno):
                    if nome in leggi_json(Path(uno["cartella"]) / GUASTI, {}):
                        continue
                    if al_dentro is not None:
                        al_dentro({"chiave": verso.stem, "foto_id": uno["id"], "foto": numero,
                                   "di": len(foto), "pezzi_da": fatti})
                    for tentativo in range(1, TENTATIVI_SE_MANCA_MEMORIA + 1):
                        sentinella = None
                        try:
                            if motore is None:
                                caricato = time.monotonic()
                                motore = (motore_di or _motore)(nome, opzioni)
                                segna_il_tempo(Path(uno["cartella"]), f"carica_{nome}",
                                               time.monotonic() - caricato)
                                vero = getattr(motore, "motore", motore)
                                if hasattr(vero, "al_passo_interno"):
                                    vero.al_passo_interno = dentro_la_foto
                            immagine = metadati.apri(sorgente).immagine
                            _azzera_il_picco()
                            partito = time.monotonic()
                            sentinella = Sentinella(verso=Path(uno["cartella"]) / IN_CORSO,
                                                    chi=nome)
                            with sentinella:
                                grande = motore.foto(immagine, *misura)
                            segna_il_tempo(Path(uno["cartella"]), verso.stem,
                                           time.monotonic() - partito)
                            _segna_la_scheda(Path(uno["cartella"]), nome, tentativo, motore,
                                             sentinella=sentinella)
                            if freno is not None:
                                riposo = freno.riposa(time.monotonic() - partito)
                                if riposo:
                                    segna_il_tempo(Path(uno["cartella"]), f"riposo_{nome}",
                                                   riposo)
                            salvato = time.monotonic()
                            _salva(_a_misura(grande, {"larghezza": misura[0],
                                                      "altezza": misura[1]}), verso)
                            segna_il_tempo(Path(uno["cartella"]), f"salva_{nome}",
                                           time.monotonic() - salvato)
                            break
                        except Exception as errore:
                            from officina.descrittori import torcia

                            manca = torcia.memoria_finita(errore)
                            if manca:
                                _segna_la_scheda(Path(uno["cartella"]), nome, tentativo, motore,
                                                 errore, sentinella)
                            if motore is not None:
                                try:
                                    motore.spegni()
                                finally:
                                    motore = None
                            if isinstance(errore, RamPoca) and not opzioni.get("disco"):
                                raise
                            if manca and tentativo < TENTATIVI_SE_MANCA_MEMORIA:
                                motori.spegni_tutti()
                                _svuota_la_scheda()
                                continue
                            _guasto(Path(uno["cartella"]), nome, errore)
                            break
                fatti += PEZZI_PER_FOTO
                al_passo(fatti, totale)
        finally:
            if motore is not None:
                motore.spegni()
            motori.spegni_tutti()


def _le_facce(uno: dict, rilevatore) -> list:
    cartella = Path(uno["cartella"])
    posto = cartella / FACCE
    if posto.is_file():
        return [tuple(f) for f in leggi_json(posto, [])]
    facce = [tuple(float(v) for v in f.riquadro)
             for f in rilevatore.guarda(_apri(uno["originale"]))]
    _scrivi_json([list(f) for f in facce], posto)
    return facce


def riquadro_del_volto(facce: list, larghezza: int, altezza: int) -> tuple[int, int, int, int] | None:
    if not facce:
        return None
    x, y, w, h = max(facce, key=lambda f: f[2] * larghezza * f[3] * altezza)
    centro_x, centro_y = (x + w / 2) * larghezza, (y + h / 2) * altezza
    lato = min(max(w * larghezza, h * altezza) * LARGO_DEL_VOLTO, larghezza, altezza)
    sinistra = round(min(max(0.0, centro_x - lato / 2), larghezza - lato))
    sopra = round(min(max(0.0, centro_y - lato / 2), altezza - lato))
    lato = round(lato)
    return sinistra, sopra, sinistra + lato, sopra + lato


def _ibrido(uno: dict, facce: list) -> None:
    import numpy as np
    from PIL import Image

    from officina.miglioria import ibrido

    cartella = Path(uno["cartella"])
    verso = file_base(cartella, IBRIDO)
    sette, tre = file_base(cartella, SETTE), file_base(cartella, TRE)
    if verso.is_file() or not (sette.is_file() and tre.is_file()):
        return
    with Image.open(sette) as a, Image.open(tre) as b:
        unita, _ = ibrido.unisci(np.asarray(a.convert("RGB")), np.asarray(b.convert("RGB")),
                                 facce)
    _salva(Image.fromarray(unita), verso)


def _con_i_volti(uno: dict, volti: str, motore, facce: list) -> None:
    import numpy as np
    from PIL import Image

    from officina.miglioria import finitura

    cartella = Path(uno["cartella"])
    originale = np.asarray(_apri(uno["originale"]))
    for base in BASI:
        sorgente, verso = file_base(cartella, base), file_fatto(cartella, base, volti)
        if verso.is_file() or not sorgente.is_file():
            continue
        with Image.open(sorgente) as aperta:
            fatta = aperta.convert("RGB")
        if motore is not None:
            persone = (uno.get("persone") or []) if volti == FACEME else []
            fatta = motore.sistema(fatta, persone).convert("RGB")
        rifinita, _ = finitura.rifinisci(originale, np.asarray(fatta), facce)
        _salva(Image.fromarray(np.asarray(rifinita)), verso)


def _ritagli(uno: dict, facce: list) -> None:
    from PIL import Image

    cartella = Path(uno["cartella"])
    larghezza, altezza = _misura(uno)
    riquadro = riquadro_del_volto(facce, larghezza, altezza)
    _scrivi_json(list(riquadro) if riquadro else None, cartella / RIQUADRO)
    if riquadro is None:
        return
    verso = file_volto(cartella, None, None)
    if not verso.is_file():
        grande = _a_misura(_apri(uno["originale"]), uno)
        _salva(grande.crop(riquadro), verso)
    for base in BASI:
        for volti in VOLTI:
            sorgente = file_fatto(cartella, base, volti)
            verso = file_volto(cartella, base, volti)
            if verso.is_file() or not sorgente.is_file():
                continue
            with Image.open(sorgente) as aperta:
                _salva(aperta.convert("RGB").crop(riquadro), verso)
    _misura_le_differenze(cartella)
    _trova_gli_uguali(cartella)


def _impronta_del_file(posto: Path) -> str:
    import hashlib

    impronta = hashlib.sha256()
    with open(posto, "rb") as aperto:
        for pezzo in iter(lambda: aperto.read(1 << 20), b""):
            impronta.update(pezzo)
    return impronta.hexdigest()


def _trova_gli_uguali(cartella: Path) -> None:
    gruppi = []
    for base in BASI:
        per_impronta: dict[str, list[str]] = {}
        for volti in VOLTI:
            posto = file_fatto(cartella, base, volti)
            if posto.is_file():
                per_impronta.setdefault(_impronta_del_file(posto), []).append(
                    nome_di(base, volti))
        gruppi.extend(sorted(nomi) for nomi in per_impronta.values() if len(nomi) > 1)
    _scrivi_json(gruppi, cartella / UGUALI)


def _misura_le_differenze(cartella: Path) -> None:
    import numpy as np
    from PIL import Image

    numeri = {}
    for base in BASI:
        senza = file_volto(cartella, base, NIENTE)
        if not senza.is_file():
            continue
        with Image.open(senza) as aperta:
            prima = np.asarray(aperta.convert("RGB"), dtype=np.int16)
        for volti in VOLTI:
            posto = file_volto(cartella, base, volti)
            if volti == NIENTE or not posto.is_file():
                continue
            with Image.open(posto) as aperta:
                dopo = np.asarray(aperta.convert("RGB"), dtype=np.int16)
            if dopo.shape != prima.shape:
                continue
            scarto = np.abs(dopo - prima).max(axis=2)
            numeri[f"{base}_{volti}_media_pct"] = round(float(scarto.mean()) / 255 * 100, 2)
            numeri[f"{base}_{volti}_cambiati_pct"] = round(
                float((scarto > SOGLIA_DEL_CAMBIATO).mean()) * 100, 1)
    _scrivi_json(numeri, cartella / DIFFERENZE)


def i_volti(lavoro: dict, al_passo, rilevatore_di=None, volti_di=None,
            al_dentro=None) -> None:
    from officina.errori import ErroreOfficina
    from officina.miglioria import motori

    foto = lavoro["foto"]
    opzioni = dict(lavoro.get("opzioni") or {})
    totale = max(1, len(foto) * (2 + len(VOLTI)))
    fatti = 0
    al_passo(fatti, totale)
    try:
        rilevatore = (rilevatore_di or _il_rilevatore)(opzioni.get("cartella_modelli", ""))
    except ErroreOfficina as errore:
        for uno in foto:
            _guasto(Path(uno["cartella"]), RILEVATORE, errore)
        al_passo(totale, totale)
        return
    facce = {}
    try:
        for uno in foto:
            facce[uno["id"]] = _le_facce(uno, rilevatore)
            _ibrido(uno, facce[uno["id"]])
            fatti += 1
            al_passo(fatti, totale)
    finally:
        rilevatore.spegni()
    for volti in VOLTI:
        motore = None
        try:
            if volti != NIENTE:
                nome = motori.FACEME if volti == FACEME else motori.CODEFORMER
                motore = (volti_di or (lambda n: motori.apri(
                    motori.VOLTI, n, **{**opzioni, "anche_grandi": True})))(nome)
            for numero, uno in enumerate(foto, start=1):
                if al_dentro is not None:
                    al_dentro({"chiave": f"volti_{volti}", "foto_id": uno["id"], "foto": numero,
                               "di": len(foto)})
                partito = time.monotonic()
                try:
                    _con_i_volti(uno, volti, motore, facce[uno["id"]])
                    segna_il_tempo(Path(uno["cartella"]), f"volti_{volti}",
                                   time.monotonic() - partito)
                except Exception as errore:                      # noqa: BLE001
                    _guasto(Path(uno["cartella"]), volti, errore)
                fatti += 1
                al_passo(fatti, totale)
        except ErroreOfficina as errore:
            for uno in foto:
                _guasto(Path(uno["cartella"]), volti, errore)
            fatti += len(foto)
        finally:
            if motore is not None:
                motore.spegni()
    for uno in foto:
        _ritagli(uno, facce[uno["id"]])
        fatti += 1
        al_passo(fatti, totale)


def _il_rilevatore(cartella_modelli: str):
    from officina.volti import insight

    rilevatore = insight.Rilevatore(Path(cartella_modelli))
    rilevatore.accendi()
    return rilevatore


def corri(lavoro: dict, al_passo, freno=None, al_dentro=None) -> dict:
    if lavoro.get("fase") == "volti":
        i_volti(lavoro, al_passo, al_dentro=al_dentro)
    else:
        gli_ingranditori(lavoro, al_passo, freno, al_dentro=al_dentro)
    return {"fatte": len(lavoro["foto"])}


def main() -> int:
    from officina.miglioria import stanza

    manda = stanza.manda_su(stanza._canale())
    try:
        lavoro = json.loads(sys.stdin.readline() or "{}")
    except ValueError:
        manda({"guasto": "lavoro_illeggibile"})
        return 2
    from officina.miglioria import stampa_stanza

    def con_dentro(lavoro: dict, al_passo, freno=None) -> dict:
        return corri(lavoro, al_passo, freno, al_dentro=lambda dentro: manda({"dentro": dentro}))

    return stampa_stanza.un_lavoro(lavoro, manda, con_dentro)


if __name__ == "__main__":
    raise SystemExit(main())
