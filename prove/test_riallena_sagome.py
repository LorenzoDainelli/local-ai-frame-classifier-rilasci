from __future__ import annotations

import threading

from officina.corpi import imparate
from officina.web import lavori, riallena_sagome


class Archivio:

    def __init__(self, acceso: bool = True):
        self.acceso = acceso


class Fatti:

    def __init__(self, turno, blocca: threading.Event | None = None, rompi=None):
        self.turno = turno
        self.blocca = blocca
        self.rompi = rompi
        self.oggetti: list[int] = []
        self.parti = 0
        self.col_turno: list[bool] = []

    def oggetto(self, archivio, oggetto_id, controlla):
        self.col_turno.append(self.turno.chi is not None)
        if self.blocca is not None:
            self.blocca.wait(5.0)
        if self.rompi is not None:
            raise self.rompi
        controlla()
        self.oggetti.append(oggetto_id)

    def parti_(self, archivio, controlla):
        self.col_turno.append(self.turno.chi is not None)
        controlla()
        self.parti += 1


def _riallenatore(turno, fatti, acceso=True):
    archivio = Archivio(acceso)
    return riallena_sagome.Riallenatore(
        archivio=lambda: archivio, turno=turno, allena_oggetto=fatti.oggetto,
        allena_parti=fatti.parti_, acceso=lambda archivio, file_id: archivio.acceso)


def test_ogni_quante_viene_dal_minimo_di_sagome_per_imparare():
    assert riallena_sagome.ogni_quante() == imparate.MINIMO_SAGOME == 8


def test_si_riallena_dopo_8_correzioni_in_sottofondo_e_col_turno_della_scheda():
    turno = lavori.TurnoDellaScheda()
    fatti = Fatti(turno)
    chi = _riallenatore(turno, fatti)
    for _ in range(7):
        assert not chi.conta(5, -3)
    assert chi.in_attesa() == []
    assert chi.conta(5, -3)
    assert chi.aspetta(5.0)
    assert fatti.oggetti == [3] and fatti.col_turno == [True]
    assert chi.fatti == 1 and turno.chi is None
    for _ in range(8):
        chi.conta(5, 12)
    assert chi.aspetta(5.0)
    assert fatti.parti == 1 and chi.fatti == 2


def test_i_conti_sono_per_oggetto_e_spento_non_conta():
    turno = lavori.TurnoDellaScheda()
    fatti = Fatti(turno)
    chi = _riallenatore(turno, fatti)
    for _ in range(4):
        chi.conta(5, -1)
        chi.conta(5, -2)
    assert chi.in_attesa() == [] and fatti.oggetti == []
    spento = _riallenatore(turno, Fatti(turno), acceso=False)
    for _ in range(20):
        assert not spento.conta(5, -1)
    assert spento.in_attesa() == [] and spento.fatti == 0


def test_aspetta_il_suo_turno_e_cede_la_scheda_a_chi_aspetta():
    turno = lavori.TurnoDellaScheda()
    altro = lavori.Lavoro("altro")
    assert turno.prendi(altro, "altro")
    fatti = Fatti(turno)
    chi = _riallenatore(turno, fatti)
    for _ in range(8):
        chi.conta(5, -4)
    assert not chi.aspetta(0.3)
    assert fatti.oggetti == []
    turno.lascia(altro)
    assert chi.aspetta(5.0)
    assert fatti.oggetti == [4]

    blocca = threading.Event()
    fatti2 = Fatti(turno, blocca)
    chi2 = _riallenatore(turno, fatti2)
    for _ in range(8):
        chi2.conta(5, -6)
    attende = threading.Thread(target=lambda: turno.prendi(altro, "altro"))
    attende.start()
    for _ in range(100):
        if turno.qualcuno_aspetta:
            break
        threading.Event().wait(0.02)
    blocca.set()
    attende.join(5.0)
    assert turno.chi is altro
    for _ in range(100):
        if chi2.ceduti:
            break
        threading.Event().wait(0.02)
    assert fatti2.oggetti == [] and chi2.ceduti == 1
    assert chi2.in_attesa() == [-6]
    turno.lascia(altro)
    assert chi2.aspetta(5.0)
    assert fatti2.oggetti == [6] and chi2.in_attesa() == [] and turno.chi is None


def test_un_guasto_salta_quel_riallenamento_senza_fermare_gli_altri():
    turno = lavori.TurnoDellaScheda()
    fatti = Fatti(turno, rompi=OSError("x"))
    chi = _riallenatore(turno, fatti)
    for _ in range(8):
        chi.conta(5, -7)
    assert chi.aspetta(5.0)
    assert chi.in_attesa() == [] and chi.fatti == 0 and turno.chi is None
