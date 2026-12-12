from __future__ import annotations

import os
import time

CAMPIONI_DEGLI_ULTIMI_SECONDI = 10


def _nvml():
    from officina.descrittori import torcia

    return torcia._maniglia_del_termometro()


def _prova(leggi, altrimenti=None, nvml=None):
    errori = (AttributeError, TypeError, ValueError, OSError)
    if nvml is not None:
        errori = (*errori, getattr(nvml, "NVMLError", OSError))
    try:
        return leggi()
    except errori:
        return altrimenti


def _psutil():
    try:
        import psutil
    except ImportError:
        return None
    return psutil


def _nome_del_processo(pid: int) -> str:
    psutil = _psutil()
    if psutil is None:
        return "?"
    try:
        return psutil.Process(pid).name()
    except psutil.Error:
        return "?"


def _i_nostri() -> dict[int, str]:
    nostri = {os.getpid(): "programma"}
    psutil = _psutil()
    if psutil is None:
        return nostri
    try:
        figli = psutil.Process(os.getpid()).children(recursive=True)
    except psutil.Error:
        figli = []
    nostri.update({figlio.pid: "nostro aiutante" for figlio in figli})
    return nostri


def _per_processo(nvml, maniglia) -> dict[int, dict]:
    visti: dict[int, dict] = {}
    for chi, leggi in (("calcolo", nvml.nvmlDeviceGetComputeRunningProcesses),
                       ("disegno", nvml.nvmlDeviceGetGraphicsRunningProcesses)):
        for processo in _prova(lambda leggi=leggi: leggi(maniglia), [], nvml) or []:
            voce = visti.setdefault(int(processo.pid), {"tipi": set(), "mb": None})
            voce["tipi"].add(chi)
            memoria = getattr(processo, "usedGpuMemory", None)
            if isinstance(memoria, int) and memoria >= 0:
                voce["mb"] = max(voce["mb"] or 0, memoria // (1024 * 1024))
    dal = int((time.time() - CAMPIONI_DEGLI_ULTIMI_SECONDI) * 1_000_000)
    for campione in _prova(lambda: nvml.nvmlDeviceGetProcessUtilization(maniglia, dal), [], nvml) or []:
        voce = visti.setdefault(int(campione.pid), {"tipi": set(), "mb": None})
        for nome, campo in (("calcolo_pct", "smUtil"), ("decodifica_pct", "decUtil"),
                            ("codifica_pct", "encUtil")):
            valore = getattr(campione, campo, None)
            if isinstance(valore, int) and 0 <= valore <= 100:
                voce[nome] = max(voce.get(nome, 0), valore)
    return visti


def _dentro_il_programma() -> list[str]:
    from officina.web import lavori, ritocco, seguire_sagome

    chi = lavori.turno._chi
    righe = ["la scheda è prenotata da: " + (getattr(chi, "cosa", None) or "nessuno")]
    aiutante = ritocco.al_clic
    riga = f"aiutante delle sagome: {'acceso' if aiutante.acceso else 'spento'}"
    if aiutante.acceso:
        processo = aiutante._processo
        if processo is not None:
            riga += f" · processo {processo.pid}"
        riga += (f" · fermo da {time.monotonic() - aiutante._ultimo:.0f} s"
                 f" · si spegne dopo {ritocco.SI_LIBERA_DOPO:.0f} s")
    righe.append(riga)
    seguitore = seguire_sagome.seguitore
    righe.append(f"seguito delle sagome: {'al lavoro' if seguitore._chi else 'fermo'}"
                 f" · in fila {len(seguitore._richieste)}")
    return righe


def resoconto() -> str:
    fuori = ["Scheda video adesso"]
    aperto = _nvml()
    if aperto is None:
        fuori.append("non riesco a leggere la scheda")
        return "\n".join(fuori + _dentro_il_programma())
    nvml, maniglia = aperto
    from officina.descrittori import torcia

    stato = torcia.stato_della_scheda()
    pezzi = [f"{nome} {valore}" for nome, valore in stato.items()]
    memoria = _prova(lambda: nvml.nvmlDeviceGetMemoryInfo(maniglia), None, nvml)
    if memoria is not None:
        pezzi.append(f"memoria {memoria.used // (1024 * 1024)} di {memoria.total // (1024 * 1024)} MB")
    for nome, leggi in (("decodifica video", nvml.nvmlDeviceGetDecoderUtilization),
                        ("codifica video", nvml.nvmlDeviceGetEncoderUtilization)):
        valore = _prova(lambda leggi=leggi: leggi(maniglia)[0], None, nvml)
        if valore is not None:
            pezzi.append(f"{nome} {valore}%")
    fuori.append(" · ".join(pezzi) or "nessun numero")
    nostri = _i_nostri()
    visti = _per_processo(nvml, maniglia)
    fuori.append("processo · nome · di chi · tipo · MB · calcolo % · decodifica % · codifica %")
    ordine = sorted(visti.items(), key=lambda v: (-(v[1].get("calcolo_pct") or 0), v[0]))
    for pid, voce in ordine:
        fuori.append(" · ".join([
            str(pid), _nome_del_processo(pid), nostri.get(pid, "altro programma"),
            "+".join(sorted(voce["tipi"])) or "-",
            "-" if voce["mb"] is None else str(voce["mb"]),
            *[str(voce[nome]) if nome in voce else "-"
              for nome in ("calcolo_pct", "decodifica_pct", "codifica_pct")]]))
    if not visti:
        fuori.append("nessun processo dichiarato dal driver")
    return "\n".join(fuori + _dentro_il_programma())
