from __future__ import annotations

import io
import json
import struct
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

ALLINEA = 256
TESTA_MASSIMA = 100 * 2 ** 20


def _allinea(quanti: int) -> int:
    return (int(quanti) + ALLINEA - 1) // ALLINEA * ALLINEA


def _byte(dato) -> int:
    return int(dato.numel()) * int(dato.element_size())


def serve_per(misure) -> int:
    return sum(_allinea(misura) for misura in misure)


def costo_appoggio(quanti: int) -> int:
    serve = _allinea(quanti)
    potenza = 1
    while potenza < serve:
        potenza <<= 1
    return potenza


def indice_dei_pesi(percorso) -> dict[str, tuple[int, int, str]]:
    with open(percorso, "rb") as file:
        quanti = struct.unpack("<Q", file.read(8))[0]
        if quanti > TESTA_MASSIMA:
            raise ValueError("testa dei pesi troppo grande")
        testa = json.loads(file.read(quanti))
    inizio = 8 + quanti
    indice = {}
    for nome, dato in testa.items():
        if nome == "__metadata__":
            continue
        da, a = dato["data_offsets"]
        indice[nome] = (inizio + int(da), int(a) - int(da), str(dato["dtype"]))
    return indice


class Lettore:

    def __init__(self, percorso) -> None:
        self.percorso = str(percorso)
        self._file = None
        self._appoggio = None
        self._lucchetto = threading.Lock()

    def _leggi(self, inizio: int, vista) -> None:
        if self._file is None:
            self._file = io.FileIO(self.percorso, "r")
        self._file.seek(inizio)
        memoria = memoryview(vista.numpy()).cast("B")
        fatti = 0
        while fatti < len(memoria):
            letti = self._file.readinto(memoria[fatti:])
            if not letti:
                raise EOFError("il file dei pesi finisce prima del previsto")
            fatti += letti

    def leggi_in(self, parte, vista) -> None:
        with self._lucchetto:
            self._leggi(parte._nel_file[0], vista)

    def porta_insieme(self, parti: list, dispositivo) -> list:
        import torch

        serve = serve_per(parte._nel_file[1] for parte in parti)
        with self._lucchetto:
            if self._appoggio is None or int(self._appoggio.numel()) < serve:
                self._appoggio = None
                self._appoggio = torch.empty(serve, dtype=torch.uint8)
            viste = []
            da = 0
            for parte in parti:
                inizio, quanti = parte._nel_file
                vista = self._appoggio[da:da + quanti]
                self._leggi(inizio, vista)
                viste.append(vista.view(parte._in_ram.dtype).view(parte._in_ram.shape))
                da += _allinea(quanti)
            portati = []
            for dato in viste:
                portato = dato.to(dispositivo)
                if portato.data_ptr() == dato.data_ptr():
                    portato = dato.clone()
                portati.append(portato)
            return portati

    def chiudi(self) -> None:
        with self._lucchetto:
            if self._file is not None:
                self._file.close()
            self._file = None
            self._appoggio = None


def porta_tutte(parti: list, dispositivo) -> list:
    gruppi: dict[int, list] = {}
    for parte in parti:
        lettore = getattr(parte, "_lettore", None)
        if lettore is not None:
            gruppi.setdefault(id(lettore), []).append(parte)
    portati: dict[int, object] = {}
    for gruppo in gruppi.values():
        for parte, dato in zip(gruppo, gruppo[0]._lettore.porta_insieme(gruppo, dispositivo),
                               strict=True):
            portati[id(parte)] = dato
    return [portati[id(parte)] if id(parte) in portati
            else parte._in_ram.to(dispositivo, non_blocking=True) for parte in parti]


def _sulla_scheda(dispositivo) -> bool:
    tipo = getattr(dispositivo, "type", None)
    if tipo is None:
        tipo = str(dispositivo).split(":")[0]
    return tipo == "cuda"


class Precarico:

    def __init__(self) -> None:
        self.acceso = False
        self.tolto: str | None = None
        self.usati = 0
        self._attesi: dict[int, tuple] = {}
        self._laterale = None
        self._fondo: ThreadPoolExecutor | None = None
        self._appoggio = None

    def attivo(self, dispositivo) -> bool:
        return self.acceso and self.tolto is None and _sulla_scheda(dispositivo)

    def accendi(self, acceso: bool) -> None:
        acceso = bool(acceso)
        if acceso == self.acceso:
            return
        self.lascia()
        self.acceso = acceso
        self.tolto = None

    def togli(self, motivo: str) -> bool:
        if not self.acceso or self.tolto is not None:
            return False
        self.tolto = motivo
        self.lascia()
        return True

    def ha_appoggio(self) -> bool:
        return self._appoggio is not None

    def fai_appoggio(self, quanti: int) -> bool:
        import torch

        quanti = costo_appoggio(quanti)
        if self._appoggio is not None and int(self._appoggio.numel()) >= quanti:
            return True
        self._appoggio = None
        try:
            self._appoggio = torch.empty(quanti, dtype=torch.uint8, pin_memory=True)
        except RuntimeError:
            self._appoggio = None
        return self._appoggio is not None

    def riassunto(self) -> dict:
        fatto = {"usati": self.usati, **({"tolto": self.tolto} if self.tolto else {})}
        self.usati = 0
        return fatto

    def entra(self, blocchi: list, numero: int, dispositivo, parti_di) -> None:
        import torch

        pronto = self._attesi.pop(numero, None)
        self._scarta()
        corrente = torch.cuda.current_stream(dispositivo)
        preso = None
        if pronto is not None:
            try:
                preso = self._aspetta(pronto)
            except Exception as errore:
                self.togli(type(errore).__name__)
        parti = parti_di(blocchi[numero])
        if preso is None:
            for parte, dato in zip(parti, porta_tutte(parti, dispositivo), strict=True):
                parte.data = dato
        else:
            evento, nuovi = preso
            corrente.wait_event(evento)
            for parte, dato in zip(parti, nuovi, strict=True):
                dato.record_stream(corrente)
                parte.data = dato
            self.usati += 1
        if self.tolto is None and numero + 1 < len(blocchi):
            try:
                lanciato = self._lancia(parti_di(blocchi[numero + 1]), dispositivo)
            except Exception as errore:
                self.togli(type(errore).__name__)
                return
            if lanciato is not None:
                self._attesi[numero + 1] = lanciato

    def _flusso(self, dispositivo):
        import torch

        if self._laterale is None:
            self._laterale = torch.cuda.Stream(device=dispositivo)
        return self._laterale

    def _lancia(self, parti: list, dispositivo):
        import torch

        sorgenti = [parte._in_ram for parte in parti]
        dal_file = [getattr(parte, "_lettore", None) is not None for parte in parti]
        if any(sorgente.device.type != "cpu" for sorgente in sorgenti):
            return None
        if not any(dal_file) and all(sorgente.is_pinned() for sorgente in sorgenti):
            flusso = self._flusso(dispositivo)
            evento = torch.cuda.Event()
            flusso.wait_stream(torch.cuda.current_stream(dispositivo))
            with torch.cuda.stream(flusso):
                nuovi = [sorgente.to(dispositivo, non_blocking=True)
                         for sorgente in sorgenti]
                evento.record(flusso)
            return ("subito", evento, nuovi)
        if self._appoggio is None or not all(
                letto or sorgente.is_contiguous()
                for letto, sorgente in zip(dal_file, sorgenti, strict=True)):
            return None
        if sum(_allinea(_byte(s)) for s in sorgenti) > int(self._appoggio.numel()):
            return None
        flusso = self._flusso(dispositivo)
        flusso.wait_stream(torch.cuda.current_stream(dispositivo))
        if self._fondo is None:
            self._fondo = ThreadPoolExecutor(max_workers=1,
                                             thread_name_prefix="miglioria-precarico")
        return ("fondo", self._fondo.submit(self._dal_disco, parti, dispositivo), None)

    def _dal_disco(self, parti: list, dispositivo):
        import torch

        viste = []
        da = 0
        for parte in parti:
            sorgente = parte._in_ram
            quanti = _byte(sorgente)
            pezzo = self._appoggio[da:da + quanti]
            lettore = getattr(parte, "_lettore", None)
            if lettore is not None:
                lettore.leggi_in(parte, pezzo)
            vista = pezzo.view(sorgente.dtype).view(sorgente.shape)
            if lettore is None:
                vista.copy_(sorgente)
            viste.append(vista)
            da += _allinea(quanti)
        flusso = self._flusso(dispositivo)
        evento = torch.cuda.Event()
        with torch.cuda.stream(flusso):
            nuovi = [vista.to(dispositivo, non_blocking=True) for vista in viste]
            evento.record(flusso)
        evento.synchronize()
        return evento, nuovi

    def _aspetta(self, pronto: tuple):
        genere, primo, secondo = pronto
        if genere == "fondo":
            return primo.result()
        return primo, secondo

    def _scarta(self) -> None:
        attesi, self._attesi = self._attesi, {}
        for pronto in attesi.values():
            try:
                evento, _nuovi = self._aspetta(pronto)
                evento.synchronize()
            except Exception:
                pass

    def svuota(self) -> None:
        self._scarta()

    def lascia(self) -> None:
        self._scarta()
        if self._fondo is not None:
            self._fondo.shutdown(wait=True)
            self._fondo = None
        if self._appoggio is not None:
            self._appoggio = None
            _rendi_la_ram_bloccata()


def _rendi_la_ram_bloccata() -> None:
    torch = sys.modules.get("torch")
    svuota = getattr(getattr(torch, "_C", None), "_host_emptyCache", None)
    if svuota is None:
        return
    try:
        svuota()
    except RuntimeError:
        return


__all__ = ["ALLINEA", "Lettore", "Precarico", "costo_appoggio", "indice_dei_pesi",
           "porta_tutte", "serve_per"]
