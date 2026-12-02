from __future__ import annotations

import socket
from types import SimpleNamespace

import pytest

from officina.web import origine


@pytest.fixture
def casa(tmp_path, monkeypatch):
    from officina import modelli_in_casa
    from officina.archivio import accesso
    from officina.programma import avvio, carta, librerie
    from officina.programma import segreti as custode

    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path / "casa"))
    monkeypatch.delenv("OFFICINA_ARCHIVIO", raising=False)
    monkeypatch.setattr(carta, "cartella_della_versione_1", lambda: tmp_path / "nessuna")
    monkeypatch.setattr(avvio, "PORTA_PREFERITA", 0)
    monkeypatch.setattr(librerie, "cosa_manca", lambda richieste=None: [])
    monkeypatch.setattr(modelli_in_casa, "mancano_gli_obbligatori", lambda dove=None: [])
    monkeypatch.setattr(custode, "si_puo_custodire", lambda: False)
    accesso.chiudi(con_copia=False)
    yield tmp_path
    accesso.chiudi(con_copia=False)
    from officina.web import sfoglia

    sfoglia.imposta_chi_sceglie(None)


def test_anche_con_la_vecchia_scelta_accesa_si_ascolta_solo_su_questo_computer(casa):
    from officina.archivio import accesso
    from officina.impostazioni import REALE
    from officina.programma import avvio, carta, scheda

    carta.comincia_da_zero()
    carta.aggiorna(obblighi_sospesi=True, chiave_chiesta=True)
    accesso.apri(REALE).imposta("accesso_dalla_rete", True)
    accesso.chiudi(con_copia=False)
    programma = avvio.Programma(webview=SimpleNamespace(), esamina=scheda.Esame)
    try:
        indirizzo = programma.accendi()
        assert indirizzo.startswith("http://127.0.0.1:")
        assert "/entra?t=" + origine.chiave_della_finestra() in indirizzo
        assert programma.servitore.host == "127.0.0.1"
        assert not hasattr(programma, "servitore_di_rete")
        assert not (carta.casa() / "rete").exists()
    finally:
        programma.spegni()


def test_se_la_porta_della_finestra_e_presa_all_ultimo_si_apre_su_un_altra(casa, monkeypatch):
    from officina.programma import avvio, carta, scheda

    carta.comincia_da_zero()
    carta.aggiorna(obblighi_sospesi=True, chiave_chiesta=True)
    occupata = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    occupata.bind(("127.0.0.1", 0))
    occupata.listen(1)
    presa = occupata.getsockname()[1]
    vera = avvio.porta_libera
    monkeypatch.setattr(avvio, "PORTA_PREFERITA", presa)
    monkeypatch.setattr(avvio, "porta_libera",
                        lambda preferita=0, host="127.0.0.1":
                        presa if preferita == presa else vera(preferita, host))
    programma = avvio.Programma(webview=SimpleNamespace(), esamina=scheda.Esame)
    try:
        indirizzo = programma.accendi()
        assert programma.servitore.gira and programma.servitore.porta != presa
        assert f":{programma.servitore.porta}/" in indirizzo
    finally:
        programma.spegni()
        occupata.close()
