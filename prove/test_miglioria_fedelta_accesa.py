from pathlib import Path

import officina.volti as volti_mod
from officina.miglioria import fedelta
from officina.miglioria import lavoro as lavoro_mod


class _Lavoro:
    def di(self, _testo):
        pass


class _Rilevatore:
    def __init__(self):
        self.spento = 0

    def spegni(self):
        self.spento += 1


def test_il_riconoscitore_della_fedelta_si_accende_una_volta_e_solo_sul_processore(monkeypatch):
    aperti, visti = [], []

    def apri(archivio, solo_processore=False):
        aperti.append(solo_processore)
        return _Rilevatore()

    monkeypatch.setattr(volti_mod, "apri", apri)
    monkeypatch.setattr(fedelta, "controlla",
                        lambda genere, prima, dopo, rilevatore: visti.append(rilevatore) or {})
    miglioratore = object.__new__(lavoro_mod.Miglioratore)
    miglioratore.archivio = object()
    miglioratore.lavoro = _Lavoro()
    miglioratore._volti_della_fedelta = None
    for nome in ("a.jpg", "b.jpg", "c.jpg"):
        miglioratore._fedelta("immagine", Path(nome), Path("fatto-" + nome))
    assert aperti == [True]
    assert len(visti) == 3 and visti[0] is visti[1] is visti[2]
    miglioratore._spegni_i_volti_della_fedelta()
    assert visti[0].spento == 1 and miglioratore._volti_della_fedelta is None

