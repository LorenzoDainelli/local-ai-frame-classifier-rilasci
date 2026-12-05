from __future__ import annotations

import math

from officina.errori import ErroreOfficina
from officina.miglioria import ram_fissata
from officina.miglioria.precarico import Precarico, costo_appoggio, serve_per

MARGINE_RAM = 3 * 2 ** 30
GIGA = 2 ** 30


class RamPoca(ErroreOfficina):
    codice = "ram_poca"
    senza_nomi = True

    def __init__(self, serve: int, libera: int, chi: str = "SeedVR2") -> None:
        super().__init__(f"Per {chi} servono almeno {math.ceil(serve / GIGA)} GB di RAM "
                         f"libera e ce ne sono {libera // GIGA}.")
        self.serve = int(serve)
        self.libera = int(libera)
        self.misure = misure_della_ram()

    def dati(self) -> dict:
        return {"serve": self.serve, "libera": self.libera, **self.misure}


class DiscoNonBasta(RamPoca):
    codice = "ram_poca_anche_col_disco"


def ram_libera() -> int | None:
    try:
        import psutil
    except ImportError:
        return None
    return int(psutil.virtual_memory().available)


def misure_della_ram() -> dict:
    try:
        import psutil

        tutta = psutil.virtual_memory()
        stanza = psutil.Process().memory_info()
    except Exception:
        return {}
    return {"ram_totale": int(tutta.total), "ram_in_uso": int(tutta.total - tutta.available),
            "ram_della_stanza": int(stanza.rss)}


def in_giga(quanti: int) -> float:
    return round(quanti / GIGA, 1)


def _parti(modulo) -> list:
    return list(modulo.parameters()) + list(modulo.buffers())


def peso(modulo) -> int:
    return sum(int(parte.numel()) * int(parte.element_size()) for parte in _parti(modulo))


def quanti_ne_stanno(pesi: list[int], posto: int) -> int:
    usati = 0
    for numero, quanto in enumerate(pesi):
        if usati + quanto > posto:
            return numero
        usati += quanto
    return len(pesi)


def quanti_in_ram(pesi: list[int], libera: int | None, fisso: int, disco: bool,
                  chi: str = "SeedVR2") -> int:
    if libera is None:
        return len(pesi)
    posto = libera - MARGINE_RAM - fisso
    if posto >= sum(pesi):
        return len(pesi)
    if not disco:
        raise RamPoca(MARGINE_RAM + fisso + sum(pesi), libera, chi)
    if posto < max(pesi, default=0):
        raise DiscoNonBasta(MARGINE_RAM + fisso + max(pesi, default=0), libera, chi)
    return quanti_ne_stanno(pesi, posto)


def _svuota_la_ram_fissata() -> None:
    try:
        import torch
    except ImportError:
        return
    svuota = getattr(getattr(torch, "_C", None), "_host_emptyCache", None)
    if svuota is not None:
        try:
            svuota()
        except RuntimeError:
            pass


def _fai_posto(serve: int, libera: int | None) -> int | None:
    from officina.miglioria import motori

    return motori.libera_per(serve, libera)


class Blocchi:

    def __init__(self, disco: bool = False, fissa: bool = True,
                 chi: str = "SeedVR2") -> None:
        self.disco = bool(disco)
        self.chi = chi
        self.fissa = fissa
        self.fuori: list = []
        self.in_ram: list[bool] = []
        self.pesi: list[int] = []
        self.costi: list[int] = []
        self.appoggio = 0
        self.fisso = 0
        self.girato = False
        self.dispositivo = None
        self._ganci: list = []
        self.precarico = Precarico()

    def _copie(self, dati: list) -> list:
        if self.fissa:
            copie = ram_fissata.fissa(dati)
            if copie is not None:
                return copie
            self.fissa = False
        return [dato.clone() for dato in dati]

    def _costo(self, blocco) -> int:
        if not self.fissa:
            return peso(blocco)
        return ram_fissata.costo([ram_fissata.byte_di(parte) for parte in _parti(blocco)])

    def prendi(self, modello, libera: int | None) -> None:
        quanti = int(getattr(modello, "blocks_to_swap", -1)) + 1
        blocchi = list(modello.blocks)[:max(quanti, 0)]
        if blocchi == self.fuori and all(getattr(b, "_officina", False) for b in blocchi):
            return
        nuovi = {id(blocco) for blocco in blocchi}
        tutti = {id(blocco) for blocco in modello.blocks}
        vecchi = [blocco for blocco in self.fuori
                  if id(blocco) not in nuovi and id(blocco) in tutti]
        self.togli()
        for blocco in vecchi:
            blocco.to(modello.main_device)
        pesi = [peso(blocco) for blocco in blocchi]
        costi = [self._costo(blocco) for blocco in blocchi]
        appoggio = max((serve_per([ram_fissata.byte_di(parte) for parte in _parti(blocco)])
                        for blocco in blocchi), default=0)
        fisso = max(peso(modello) - sum(pesi), 0)
        libera = _fai_posto(MARGINE_RAM + fisso + sum(costi), libera)
        dentro = quanti_in_ram(costi, libera, fisso, self.disco, self.chi)
        if self.precarico.acceso and dentro < len(pesi):
            try:
                dentro = quanti_in_ram(costi, libera, fisso + costo_appoggio(appoggio),
                                       self.disco, self.chi)
            except RamPoca:
                pass
            else:
                self.precarico.fai_appoggio(appoggio)
        self.dispositivo = modello.main_device
        self.pesi, self.costi, self.fisso = pesi, costi, fisso
        self.appoggio = appoggio
        for numero, blocco in enumerate(blocchi):
            blocco._officina_numero = numero
            parti = _parti(blocco)
            copie = (self._copie([parte.data for parte in parti]) if numero < dentro
                     else [parte.data for parte in parti])
            for parte, copia in zip(parti, copie, strict=True):
                parte._dal_file = parte.data
                parte._in_ram = copia
                parte.data = copia
            blocco._officina = True
            self._ganci.append(blocco.register_forward_pre_hook(self._entra))
            self._ganci.append(blocco.register_forward_hook(self._esce))
            self.fuori.append(blocco)
            self.in_ram.append(numero < dentro)

    def _entra(self, blocco, _ingresso) -> None:
        if self.precarico.attivo(self.dispositivo):
            self.precarico.entra(self.fuori, blocco._officina_numero, self.dispositivo,
                                 _parti)
            return
        for parte in _parti(blocco):
            parte.data = parte._in_ram.to(self.dispositivo, non_blocking=True)

    def _esce(self, blocco, _ingresso, _uscita) -> None:
        for parte in _parti(blocco):
            parte.data = parte._in_ram

    def _sul_disco(self, numero: int) -> None:
        for parte in _parti(self.fuori[numero]):
            parte._in_ram = parte._dal_file
            parte.data = parte._dal_file
        self.in_ram[numero] = False

    def _nella_ram(self, numero: int) -> None:
        parti = _parti(self.fuori[numero])
        for parte, copia in zip(parti, self._copie([parte._dal_file for parte in parti]),
                                strict=True):
            parte._in_ram = copia
            parte.data = copia
        self.in_ram[numero] = True

    def ribilancia(self, libera: int | None) -> bool:
        if libera is None or not self.fuori:
            return False
        libera = _fai_posto(MARGINE_RAM + self.fisso + sum(self.costi), libera)
        posto = libera - MARGINE_RAM - (self.fisso if not self.girato else 0)
        cambiato = False
        if posto < 0:
            for numero in reversed(range(len(self.fuori))):
                if posto >= 0:
                    break
                if self.in_ram[numero]:
                    self._sul_disco(numero)
                    posto += self.costi[numero]
                    cambiato = True
            if cambiato:
                self._appoggio_se_serve()
                _svuota_la_ram_fissata()
            return cambiato
        if self.precarico.acceso and not self.precarico.ha_appoggio():
            fuori = sum(c for c, dentro in zip(self.costi, self.in_ram, strict=True)
                        if not dentro)
            if fuori > posto:
                posto -= costo_appoggio(self.appoggio)
        for numero in range(len(self.fuori)):
            if not self.in_ram[numero] and self.costi[numero] <= posto:
                self._nella_ram(numero)
                posto -= self.costi[numero]
                cambiato = True
        manca = not all(self.in_ram) and not self.precarico.ha_appoggio()
        if manca and self.precarico.acceso:
            self.precarico.fai_appoggio(self.appoggio)
        return cambiato

    def _appoggio_se_serve(self) -> None:
        if not self.precarico.acceso or all(self.in_ram) or self.precarico.ha_appoggio():
            return
        for numero in reversed(range(len(self.fuori))):
            if self.in_ram[numero]:
                self._sul_disco(numero)
                break
        _svuota_la_ram_fissata()
        self.precarico.fai_appoggio(self.appoggio)

    def dove_stanno(self) -> dict | None:
        if not self.fuori:
            return None
        in_ram = sum(p for p, dentro in zip(self.pesi, self.in_ram, strict=True) if dentro)
        return {"scheda": in_giga(self.fisso), "ram": in_giga(in_ram),
                "disco": in_giga(sum(self.pesi) - in_ram)}

    def togli(self) -> None:
        self.precarico.lascia()
        for gancio in self._ganci:
            gancio.remove()
        for blocco in self.fuori:
            for parte in _parti(blocco):
                dal_file = getattr(parte, "_dal_file", None)
                if dal_file is not None:
                    parte.data = dal_file
                for nome in ("_in_ram", "_dal_file"):
                    if hasattr(parte, nome):
                        delattr(parte, nome)
            for nome in ("_officina", "_officina_numero"):
                if hasattr(blocco, nome):
                    delattr(blocco, nome)
        tenuti = any(self.in_ram)
        self._ganci, self.fuori, self.in_ram, self.pesi, self.costi = [], [], [], [], []
        self.appoggio = 0
        self.fisso = 0
        self.girato = False
        if tenuti:
            _svuota_la_ram_fissata()


def non_avvolgere(*_argomenti, **_chiavi) -> None:
    return None


__all__ = ["Blocchi", "DiscoNonBasta", "GIGA", "MARGINE_RAM", "RamPoca", "in_giga",
           "non_avvolgere", "peso", "quanti_in_ram", "quanti_ne_stanno", "ram_libera"]
