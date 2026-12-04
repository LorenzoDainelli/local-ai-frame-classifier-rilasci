import threading
import time

from officina.apprendimento import proposte
from officina.web import in_disparte


def test_restano_due_core_alle_pagine():
    assert in_disparte.fili_per_i_lavori(12) == 10
    assert in_disparte.fili_per_i_lavori(4) == 2
    assert in_disparte.fili_per_i_lavori(2) == 1
    assert in_disparte.fili_per_i_lavori(1) == 1


def test_le_proposte_aspettano_una_pausa_fra_i_clic():
    bottega = proposte.Bottega()
    bottega.quiete = 0.3
    bottega._ultima_richiesta = time.monotonic()

    def clicca():
        for _ in range(3):
            time.sleep(0.1)
            with bottega._lucchetto_del_filo:
                bottega._ultima_richiesta = time.monotonic()

    filo = threading.Thread(target=clicca)
    inizio = time.monotonic()
    filo.start()
    bottega._aspetta_la_quiete()
    filo.join()
    assert time.monotonic() - inizio >= 0.3 + 0.3 - 0.05
