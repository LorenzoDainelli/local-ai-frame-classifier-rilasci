from __future__ import annotations

ALLINEA = 256
MENSOLA_MASSIMA = 2 ** 30
SCELTE = 6


def allinea(quanti: int) -> int:
    return (max(int(quanti), 1) + ALLINEA - 1) // ALLINEA * ALLINEA


def potenza_su(quanti: int) -> int:
    potenza = 1
    while potenza < quanti:
        potenza <<= 1
    return potenza


def potenza_giu(quanti: int) -> int:
    potenza = 1
    while potenza * 2 <= quanti:
        potenza <<= 1
    return potenza


def byte_di(dato) -> int:
    return int(dato.numel()) * int(dato.element_size())


def _riempi(allineate: list[int], restano: list[int], capienza: int):
    usato = 0
    dentro, tenuti = [], []
    for numero in restano:
        if usato + allineate[numero] <= capienza:
            dentro.append((numero, usato))
            usato += allineate[numero]
        else:
            tenuti.append(numero)
    return dentro, tenuti


def _capienze_da_provare(allineate: list[int], restano: list[int], massima: int) -> list[int]:
    resto = sum(allineate[numero] for numero in restano)
    minima = potenza_su(allineate[restano[0]])
    prove = {max(minima, min(massima, potenza_giu(resto))),
             max(minima, min(massima, potenza_su(resto)))}
    return sorted(prove)


def _migliore(allineate: list[int], restano: list[int], massima: int, scelte: int):
    if not restano:
        return 0, []
    migliore = None
    capienze = _capienze_da_provare(allineate, restano, massima)
    for capienza in capienze if scelte > 0 else capienze[:1]:
        dentro, tenuti = _riempi(allineate, restano, capienza)
        spesa, dopo = _migliore(allineate, tenuti, massima, scelte - 1)
        candidato = (capienza + spesa, [(capienza, dentro), *dopo])
        if migliore is None or (candidato[0], len(candidato[1])) < (migliore[0],
                                                                       len(migliore[1])):
            migliore = candidato
    return migliore


def scaffali(misure: list[int], massima: int = MENSOLA_MASSIMA,
             scelte: int = SCELTE) -> tuple[list[int], list[tuple[int, int]]]:
    allineate = [allinea(misura) for misura in misure]
    restano = sorted(range(len(misure)), key=lambda numero: (-allineate[numero], numero))
    _spesa, mensole = _migliore(allineate, restano, int(massima), int(scelte))
    posti: list[tuple[int, int]] = [(0, 0)] * len(misure)
    for indice, (_capienza, dentro) in enumerate(mensole):
        for numero, da in dentro:
            posti[numero] = (indice, da)
    return [capienza for capienza, _dentro in mensole], posti


def costo(misure: list[int]) -> int:
    return sum(scaffali(misure)[0])


def fissa(dati: list) -> list | None:
    import torch

    capienze, posti = scaffali([byte_di(dato) for dato in dati])
    try:
        mensole = [torch.empty(capienza, dtype=torch.uint8, pin_memory=True)
                   for capienza in capienze]
    except RuntimeError:
        return None
    copie = []
    for dato, (mensola, da) in zip(dati, posti, strict=True):
        vista = mensole[mensola][da:da + byte_di(dato)].view(dato.dtype).view(dato.shape)
        vista.copy_(dato)
        copie.append(vista)
    return copie


__all__ = ["ALLINEA", "MENSOLA_MASSIMA", "SCELTE", "allinea", "byte_di", "costo", "fissa",
           "potenza_giu", "potenza_su", "scaffali"]
