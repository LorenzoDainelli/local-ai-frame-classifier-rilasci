from __future__ import annotations

import sys
import time
from pathlib import Path

from officina import cronometro, registro
from officina.errori import ErroreOfficina
from officina.volti import allineamento
from officina.volti import scheda as scheda_mod
from officina.volti.rilevatore import (Conteggio, Faccia, FILE_RICONOSCITORE,
                                       FILE_RILEVATORE, LATO_MINIMO, NOME, SICUREZZA_MINIMA,
                                       VERSIONE, c_e_onnxruntime,
                                       ci_sono_i_modelli, cosa_manca,
                                       dove_stanno, nitidezza_di,
                                       si_puo_usare)

GRADINI = (8, 16, 32)
PROPOSTE_PER_POSIZIONE = 2

SOVRAPPOSIZIONE_MASSIMA = 0.40

SOGLIA_DEL_MODELLO = 0.20

LATO_FACCIA = 112

LATO_DEL_QUADRATO = 640
LATI_DEL_QUADRATO = (640, 1280)
LATO_PER_I_VOLTI_GRANDI = 320
SICUREZZA_SOLO_GRANDE = 0.80
SICUREZZA_CONFERMA = 0.30
STESSO_VOLTO = 0.40
MISURA_LIBERA_DEL_RILEVATORE = "?"
MISURA_LIBERA_DEL_RICONOSCITORE = "batch_size"

SCARTO_SICUREZZA = "sicurezza"
SCARTO_CONFERMA = "conferma"
SCARTO_PICCOLO = "piccolo"
SCARTO_RADDRIZZA = "raddrizza"

__all__ = ["FILE_RICONOSCITORE", "FILE_RILEVATORE", "NOME", "VERSIONE",
           "ci_sono_i_modelli", "dove_stanno", "si_puo_usare"]


class MancaOnnxruntime(ErroreOfficina):
    codice = "manca_onnxruntime"


class MancanoIModelli(ErroreOfficina):
    codice = "mancano_modelli_volti"


class Rilevatore:

    def __init__(self, cartella_modelli: Path,
                 sicurezza_minima: float = SICUREZZA_MINIMA, solo_processore: bool = False):
        self.casa = dove_stanno(cartella_modelli)
        self.sicurezza_minima = sicurezza_minima
        self.solo_processore = solo_processore
        self.conteggio = Conteggio()
        self._trova = None
        self._riconosce = None
        self._sul_processore: tuple | None = None
        self._sulla_scheda: tuple | None = None
        self._prova = None
        self.scartate: list | None = None
        self.cronometro = None

    @property
    def versione(self) -> str:
        return VERSIONE


    def accendi(self) -> None:
        if self._trova is not None:
            return
        manca = cosa_manca(self.casa.parent)
        if manca:
            raise (MancaOnnxruntime(manca) if not c_e_onnxruntime()
                   else MancanoIModelli(manca))
        import onnxruntime

        self._sul_processore = self._sessioni(onnxruntime, ["CPUExecutionProvider"])
        self._trova, self._riconosce = self._sul_processore
        if self.solo_processore:
            return
        posto = self.casa / scheda_mod.FILE
        chiave = scheda_mod.chiave(onnxruntime.__version__, VERSIONE)
        if scheda_mod.FORNITORE not in onnxruntime.get_available_providers():
            if sys.platform == "win32":
                scheda_mod.non_si_usa(posto, chiave, "manca")
            return
        prova = scheda_mod.Prova(posto, chiave)
        if prova.esito == scheda_mod.PROCESSORE:
            return
        try:
            sulla = self._sessioni(onnxruntime, [scheda_mod.FORNITORE], sulla_scheda=True)
            _scalda(*sulla)
        except Exception as guasto:
            registro.avviso("volti.scheda_non_parte", **registro.dove_si_e_rotto(guasto))
            if not prova.decisa:
                prova.guasta("guasto", scheda_mod.dettaglio_del_guasto(guasto))
            return
        self._sulla_scheda = sulla
        if prova.esito == scheda_mod.SCHEDA:
            self._trova, self._riconosce = self._sulla_scheda
        else:
            prova.comincia()
            self._prova = prova

    def _sessioni(self, onnxruntime, fornitori: list, sulla_scheda: bool = False) -> tuple:
        if not sulla_scheda:
            opzioni = onnxruntime.SessionOptions()
            return tuple(onnxruntime.InferenceSession(str(self.casa / nome),
                                                      sess_options=opzioni,
                                                      providers=fornitori)
                         for nome in (FILE_RILEVATORE, FILE_RICONOSCITORE))

        def ferma(misure: dict):
            opzioni = onnxruntime.SessionOptions()
            opzioni.enable_mem_pattern = False
            opzioni.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
            for nome, valore in misure.items():
                opzioni.add_free_dimension_override_by_name(nome, valore)
            return opzioni

        trova = _UnaPerLato({
            lato: onnxruntime.InferenceSession(
                str(self.casa / FILE_RILEVATORE),
                sess_options=ferma({MISURA_LIBERA_DEL_RILEVATORE: lato}),
                providers=fornitori)
            for lato in (*LATI_DEL_QUADRATO, LATO_PER_I_VOLTI_GRANDI)})
        riconosce = onnxruntime.InferenceSession(
            str(self.casa / FILE_RICONOSCITORE),
            sess_options=ferma({MISURA_LIBERA_DEL_RICONOSCITORE: 1}), providers=fornitori)
        return trova, riconosce

    def spegni(self) -> None:
        self._trova = None
        self._riconosce = None
        self._sul_processore = None
        self._sulla_scheda = None
        self._prova = None

    @property
    def sulla_scheda(self) -> bool:
        return self._sulla_scheda is not None and self._trova is self._sulla_scheda[0]


    def guarda(self, immagine) -> list[Faccia]:
        self.accendi()
        if self.sulla_scheda:
            try:
                return self._guarda(immagine)
            except Exception as guasto:
                registro.avviso("volti.scheda_rotta", **registro.dove_si_e_rotto(guasto))
                self._torna_al_processore()
                return self._guarda(immagine)
        if self._prova is None:
            return self._guarda(immagine)
        partito = time.perf_counter()
        facce = self._guarda(immagine)
        secondi_processore = time.perf_counter() - partito
        conteggio, scartate = self.conteggio, self.scartate
        self.conteggio, self.scartate = Conteggio(), None
        self._trova, self._riconosce = self._sulla_scheda
        try:
            partito = time.perf_counter()
            sulla_scheda = self._guarda(immagine)
            secondi_scheda = time.perf_counter() - partito
        except Exception as guasto:
            registro.avviso("volti.scheda_rotta", **registro.dove_si_e_rotto(guasto))
            self._prova.guasta("guasto", scheda_mod.dettaglio_del_guasto(guasto))
            self._torna_al_processore()
            return facce
        finally:
            self.conteggio, self.scartate = conteggio, scartate
            if self._sul_processore is not None:
                self._trova, self._riconosce = self._sul_processore
        self._prova.segna(facce, sulla_scheda, secondi_processore, secondi_scheda)
        if self._prova.esito == scheda_mod.SCHEDA:
            self._trova, self._riconosce = self._sulla_scheda
            self._prova = None
        elif self._prova.esito == scheda_mod.PROCESSORE:
            self._torna_al_processore()
        return facce

    def _torna_al_processore(self) -> None:
        self._sulla_scheda = None
        self._prova = None
        self._trova, self._riconosce = self._sul_processore

    def _guarda(self, immagine) -> list[Faccia]:
        from officina.descrittori import vettori

        numpy = vettori.numpy_o_spiega()
        self.conteggio.immagini += 1

        intera = _in_rgb(immagine)
        altezza, larghezza = intera.shape[:2]
        if larghezza < 16 or altezza < 16:
            return []

        proposte = []
        per_lato = {}
        for lato in LATI_DEL_QUADRATO:
            piccola, scala = _rimpicciolita(intera, lato)
            queste = [([valore / scala for valore in riquadro],
                       [(x / scala, y / scala) for x, y in punti], sicurezza)
                      for riquadro, punti, sicurezza in self._proposte(piccola)]
            per_lato[lato] = queste
            proposte.extend(queste)
        self.conteggio.proposte += len(proposte)
        proposte.sort(key=lambda voce: -voce[2])
        tenute = _togli_i_doppioni(proposte, SOVRAPPOSIZIONE_MASSIMA)
        conferme = _conferme(per_lato)

        facce = []
        tenuti_qui: list = []
        for riquadro, punti, sicurezza in tenute:
            larga = (riquadro[2] - riquadro[0]) / larghezza
            alta = (riquadro[3] - riquadro[1]) / altezza
            if sicurezza < self.sicurezza_minima:
                self.conteggio.poco_sicure += 1
                self._scarta(riquadro, larghezza, altezza, sicurezza, SCARTO_SICUREZZA)
                continue
            if conferme is not None and sicurezza < SICUREZZA_SOLO_GRANDE and not any(
                    _quanto_si_sovrappongono(riquadro, altro) >= STESSO_VOLTO
                    for altro in conferme):
                self.conteggio.poco_sicure += 1
                self._scarta(riquadro, larghezza, altezza, sicurezza, SCARTO_CONFERMA)
                continue

            if min(larga, alta) < LATO_MINIMO or larga <= 0 or alta <= 0:
                self.conteggio.troppo_piccole += 1
                self._scarta(riquadro, larghezza, altezza, sicurezza, SCARTO_PICCOLO)
                continue

            dritta = self._raddrizza(immagine, intera, punti, numpy)
            if dritta is None:
                self.conteggio.non_raddrizzate += 1
                self._scarta(riquadro, larghezza, altezza, sicurezza, SCARTO_RADDRIZZA)
                continue

            tenuti_qui.append(riquadro)
            facce.append(self._faccia(riquadro, sicurezza, larga, alta, larghezza, altezza,
                                      dritta, numpy))
        for riquadro, punti, sicurezza in self._volti_grandi(intera):
            if any(_quanto_si_sovrappongono(riquadro, gia) >= STESSO_VOLTO
                   for gia in tenuti_qui):
                continue
            larga = (riquadro[2] - riquadro[0]) / larghezza
            alta = (riquadro[3] - riquadro[1]) / altezza
            if min(larga, alta) < LATO_MINIMO or larga <= 0 or alta <= 0:
                continue
            dritta = self._raddrizza(immagine, intera, punti, numpy)
            if dritta is None:
                continue
            self.conteggio.tenute += 1
            tenuti_qui.append(riquadro)
            facce.append(self._faccia(riquadro, sicurezza, larga, alta, larghezza, altezza,
                                      dritta, numpy))
        return facce

    def _faccia(self, riquadro, sicurezza: float, larga: float, alta: float,
                larghezza: int, altezza: int, dritta, numpy) -> Faccia:
        return Faccia(
            riquadro=(max(0.0, riquadro[0] / larghezza),
                      max(0.0, riquadro[1] / altezza),
                      min(1.0, larga), min(1.0, alta)),
            sicurezza=float(sicurezza),
            nitidezza=nitidezza_di(dritta),
            impronta=self._impronta_di(dritta, numpy),
        )

    def _volti_grandi(self, intera) -> list:
        piccola, scala = _rimpicciolita(intera, LATO_PER_I_VOLTI_GRANDI)
        proposte = [([valore / scala for valore in riquadro],
                     [(x / scala, y / scala) for x, y in punti], sicurezza)
                    for riquadro, punti, sicurezza in self._proposte(piccola)]
        self.conteggio.proposte += len(proposte)
        return [voce for voce in _togli_i_doppioni(proposte, SOVRAPPOSIZIONE_MASSIMA)
                if voce[2] >= self.sicurezza_minima]

    def _scarta(self, riquadro, larghezza: int, altezza: int, sicurezza: float,
                motivo: str) -> None:
        if self.scartate is None:
            return
        self.scartate.append(((riquadro[0] / larghezza, riquadro[1] / altezza,
                               (riquadro[2] - riquadro[0]) / larghezza,
                               (riquadro[3] - riquadro[1]) / altezza),
                              float(sicurezza), motivo))


    def _proposte(self, quadro) -> list:
        from officina.descrittori import vettori

        numpy = vettori.numpy_o_spiega()
        ingresso = _preparata_per_scrfd(quadro, numpy)
        with cronometro.passo(self.cronometro, "trovare"):
            uscite = self._trova.run(None, {self._trova.get_inputs()[0].name: ingresso})
        return leggi_le_uscite(uscite, quadro.shape[1], quadro.shape[0], numpy)

    def _raddrizza(self, originale, intera, punti, numpy):
        from PIL import Image

        try:
            sorgente = (originale if hasattr(originale, "convert")
                        else Image.fromarray(intera))
            return allineamento.raddrizza(sorgente, punti, lato=LATO_FACCIA)
        except Exception:
            return None

    def _impronta_di(self, dritta, numpy) -> list[float] | None:
        from officina.descrittori import vettori

        pixel = numpy.asarray(dritta.convert("RGB"), dtype=numpy.float32)
        pixel = (pixel / 255.0 - 0.5) / 0.5
        ingresso = numpy.ascontiguousarray(
            pixel.transpose(2, 0, 1)[None, ...], dtype=numpy.float32)
        nome = self._riconosce.get_inputs()[0].name
        with cronometro.passo(self.cronometro, "riconoscere"):
            grezza = self._riconosce.run(None, {nome: ingresso})[0]
        return vettori.normalizza(numpy.asarray(grezza).reshape(-1).tolist())


def leggi_le_uscite(uscite, larghezza: int, altezza: int, numpy) -> list:
    quanti = len(GRADINI)
    if len(uscite) < quanti * 3:
        return []

    fuori = []
    for indice, gradino in enumerate(GRADINI):
        sicurezze = numpy.asarray(uscite[indice]).reshape(-1)
        distanze = numpy.asarray(uscite[indice + quanti]).reshape(-1, 4)
        punti = numpy.asarray(uscite[indice + quanti * 2]).reshape(-1, 5, 2)

        alta = (altezza + gradino - 1) // gradino
        larga = (larghezza + gradino - 1) // gradino
        centri = _i_centri(larga, alta, gradino, numpy)
        if len(centri) != len(sicurezze):
            continue

        for riga in range(len(sicurezze)):
            sicurezza = float(sicurezze[riga])
            if sicurezza < SOGLIA_DEL_MODELLO:
                continue
            cx, cy = float(centri[riga][0]), float(centri[riga][1])
            sinistra, sopra, destra, sotto = (float(v) * gradino
                                              for v in distanze[riga])
            fuori.append((
                [cx - sinistra, cy - sopra, cx + destra, cy + sotto],
                [(cx + float(x) * gradino, cy + float(y) * gradino)
                 for x, y in punti[riga]],
                sicurezza,
            ))
    fuori.sort(key=lambda voce: voce[2], reverse=True)
    return fuori


def _i_centri(larga: int, alta: int, gradino: int, numpy):
    y, x = numpy.mgrid[:alta, :larga]
    centri = numpy.stack([x, y], axis=-1).astype(numpy.float32) * gradino
    centri = centri.reshape(-1, 2)
    if PROPOSTE_PER_POSIZIONE > 1:
        centri = numpy.repeat(centri, PROPOSTE_PER_POSIZIONE, axis=0)
    return centri


def _conferme(per_lato: dict) -> list | None:
    if len(per_lato) < 2:
        return None
    primo = per_lato[min(per_lato)]
    sicure = sorted((voce for voce in primo if voce[2] >= SICUREZZA_CONFERMA),
                    key=lambda voce: -voce[2])
    return [voce[0] for voce in _togli_i_doppioni(sicure, SOVRAPPOSIZIONE_MASSIMA)]


def _togli_i_doppioni(proposte, quanto: float) -> list:
    tenute: list = []
    for voce in proposte:
        if all(_quanto_si_sovrappongono(voce[0], gia[0]) <= quanto
               for gia in tenute):
            tenute.append(voce)
    return tenute


def _quanto_si_sovrappongono(uno, altro) -> float:
    sinistra = max(uno[0], altro[0])
    sopra = max(uno[1], altro[1])
    destra = min(uno[2], altro[2])
    sotto = min(uno[3], altro[3])
    dentro = max(0.0, destra - sinistra) * max(0.0, sotto - sopra)
    if dentro <= 0:
        return 0.0
    area_uno = max(0.0, uno[2] - uno[0]) * max(0.0, uno[3] - uno[1])
    area_altro = max(0.0, altro[2] - altro[0]) * max(0.0, altro[3] - altro[1])
    insieme = area_uno + area_altro - dentro
    return dentro / insieme if insieme > 0 else 0.0


def _in_rgb(immagine):
    from officina.descrittori import vettori

    numpy = vettori.numpy_o_spiega()
    if not hasattr(immagine, "convert"):
        return numpy.ascontiguousarray(immagine)
    return numpy.ascontiguousarray(
        numpy.asarray(immagine.convert("RGB"), dtype=numpy.uint8))


def _scalda(trova, riconosce) -> None:
    from officina.descrittori import vettori

    numpy = vettori.numpy_o_spiega()
    for lato in sorted(trova.sessioni):
        trova.run(None, {trova.get_inputs()[0].name:
                         numpy.zeros((1, 3, lato, lato), dtype=numpy.float32)})
    riconosce.run(None, {riconosce.get_inputs()[0].name:
                         numpy.zeros((1, 3, LATO_FACCIA, LATO_FACCIA), dtype=numpy.float32)})


class _UnaPerLato:

    def __init__(self, sessioni: dict):
        self.sessioni = sessioni
        self._prima = next(iter(sessioni.values()))

    def __getattr__(self, nome):
        if nome.startswith("_"):
            raise AttributeError(nome)
        return getattr(self._prima, nome)

    def get_inputs(self):
        return self._prima.get_inputs()

    def run(self, uscite, ingressi: dict):
        valore = next(iter(ingressi.values()))
        lato = valore.shape[2]
        if valore.shape[3] != lato or lato not in self.sessioni:
            raise ValueError(f"lato {valore.shape[2]}x{valore.shape[3]} senza sessione")
        return self.sessioni[lato].run(uscite, ingressi)


def _rimpicciolita(quadro, lato: int | None = None) -> tuple[object, float]:
    from PIL import Image
    from officina.descrittori import vettori

    numpy = vettori.numpy_o_spiega()
    altezza, larghezza = quadro.shape[:2]
    lato = lato or LATO_DEL_QUADRATO
    scala = lato / max(altezza, larghezza)
    nuova = (max(1, round(larghezza * scala)), max(1, round(altezza * scala)))
    piccola = _in_rgb(Image.fromarray(quadro).resize(nuova, Image.BILINEAR))
    quadrato = numpy.zeros((lato, lato, 3), dtype=numpy.uint8)
    quadrato[:nuova[1], :nuova[0]] = piccola
    return quadrato, scala


def in_tela_intera(quadro, numpy):
    passo = max(GRADINI)
    altezza, larghezza = quadro.shape[:2]
    alta = -(-altezza // passo) * passo
    larga = -(-larghezza // passo) * passo
    if (alta, larga) == (altezza, larghezza):
        return quadro
    tela = numpy.zeros((alta, larga) + tuple(quadro.shape[2:]), dtype=quadro.dtype)
    tela[:altezza, :larghezza] = quadro
    return tela


def _preparata_per_scrfd(quadro, numpy):
    pixel = (numpy.asarray(quadro, dtype=numpy.float32) - 127.5) / 128.0
    return numpy.ascontiguousarray(pixel.transpose(2, 0, 1)[None, ...],
                                   dtype=numpy.float32)
