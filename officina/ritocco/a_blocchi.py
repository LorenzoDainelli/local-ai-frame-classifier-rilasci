from __future__ import annotations


def _aggiunge(strato, dentro, uscita):
    piu = (dentro[0].to(strato.giu.dtype) @ strato.giu.T) @ strato.su.T
    return (uscita + piu).to(uscita.dtype)


def aggiungi(rete, insiemi) -> None:
    import torch

    pezzi: dict[str, list] = {}
    for pesi, davanti, forza in insiemi:
        for nome in [nome for nome in pesi if ".lora_A." in nome]:
            strato = nome.removeprefix(davanti).split(".lora_A.")[0]
            su = pesi[nome.replace(".lora_A.", ".lora_B.")].float() * forza
            pezzi.setdefault(strato, []).append((pesi[nome].float(), su))
    for nome, coppie in pezzi.items():
        strato = rete.get_submodule(nome)
        strato.register_buffer("giu", torch.cat([giu for giu, _ in coppie]), persistent=False)
        strato.register_buffer("su", torch.cat([su for _, su in coppie], dim=1),
                               persistent=False)
        strato.register_forward_hook(_aggiunge)


def _a_turno(blocco, dove: str) -> None:
    fermi: list[tuple] = []

    def porta(questo, _dentro) -> None:
        fermi.extend((voce, voce.data) for voce in (*questo.parameters(), *questo.buffers()))
        for voce, dati in fermi:
            voce.data = dati.to(dove, copy=True)

    def riporta(_questo, _dentro, _uscita) -> None:
        for voce, dati in fermi:
            voce.data = dati
        fermi.clear()

    blocco.register_forward_pre_hook(porta)
    blocco.register_forward_hook(riporta, always_call=True)


def uno_alla_volta(rete, file: tuple[str, ...], dove: str) -> None:
    for nome, pezzo in rete.named_children():
        dentro = tuple(voce.removeprefix(nome + ".") for voce in file
                       if voce.startswith(nome + "."))
        if nome in file:
            for blocco in pezzo:
                _a_turno(blocco, dove)
        elif dentro:
            uno_alla_volta(pezzo, dentro, dove)
        else:
            pezzo.to(dove)
