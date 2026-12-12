from __future__ import annotations

import os
import types

from officina.descrittori import torcia
from officina.programma import scheda_adesso


class _NvmlFinto:
    NVML_TEMPERATURE_GPU = 0
    NVML_CLOCK_SM = 1

    class NVMLError(Exception):
        pass

    def __init__(self, nostro: int):
        self.nostro = nostro

    def nvmlDeviceGetUtilizationRates(self, _m):
        return types.SimpleNamespace(gpu=99)

    def nvmlDeviceGetTemperature(self, _m, _t):
        return 60

    def nvmlDeviceGetClockInfo(self, _m, _c):
        return 1800

    def nvmlDeviceGetPowerUsage(self, _m):
        return 150000

    def nvmlDeviceGetCurrentClocksThrottleReasons(self, _m):
        return 0

    def nvmlDeviceGetPcieThroughput(self, _m, _c):
        return 0

    def nvmlDeviceGetMemoryInfo(self, _m):
        return types.SimpleNamespace(used=3 * 1024 ** 3, total=12 * 1024 ** 3)

    def nvmlDeviceGetDecoderUtilization(self, _m):
        return (0, 1000)

    def nvmlDeviceGetEncoderUtilization(self, _m):
        raise self.NVMLError("non c'è")

    def nvmlDeviceGetComputeRunningProcesses(self, _m):
        return [types.SimpleNamespace(pid=self.nostro, usedGpuMemory=2 * 1024 ** 3),
                types.SimpleNamespace(pid=999_999, usedGpuMemory=None)]

    def nvmlDeviceGetGraphicsRunningProcesses(self, _m):
        return [types.SimpleNamespace(pid=999_999, usedGpuMemory=None)]

    def nvmlDeviceGetProcessUtilization(self, _m, _dal):
        return [types.SimpleNamespace(pid=999_999, smUtil=97, decUtil=0, encUtil=0),
                types.SimpleNamespace(pid=self.nostro, smUtil=1, decUtil=0, encUtil=0)]


def test_dice_chi_usa_la_scheda_e_quanto(monkeypatch):
    finto = _NvmlFinto(os.getpid())
    monkeypatch.setattr(torcia, "_maniglia_del_termometro", lambda: (finto, object()))
    testo = scheda_adesso.resoconto()
    righe = testo.splitlines()
    assert righe[0] == "Scheda video adesso"
    assert "uso 99" in righe[1] and "memoria 3072 di 12288 MB" in righe[1]
    assert "decodifica video 0%" in righe[1] and " · codifica video" not in righe[1]
    primo = righe[3].split(" · ")
    assert primo[0] == "999999" and primo[2] == "altro programma"
    assert primo[3] == "calcolo+disegno" and primo[4] == "-" and primo[5] == "97"
    nostro = righe[4].split(" · ")
    assert nostro[0] == str(os.getpid()) and nostro[2] == "programma" and nostro[4] == "2048"
    assert any(r.startswith("la scheda è prenotata da: ") for r in righe)
    assert any(r.startswith("aiutante delle sagome: spento") for r in righe)


def test_senza_scheda_lo_dice_e_non_si_rompe(monkeypatch):
    monkeypatch.setattr(torcia, "_maniglia_del_termometro", lambda: None)
    testo = scheda_adesso.resoconto()
    assert testo.splitlines()[:2] == ["Scheda video adesso", "non riesco a leggere la scheda"]
