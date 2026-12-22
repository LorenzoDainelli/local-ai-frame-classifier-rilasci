from __future__ import annotations

import os
from types import SimpleNamespace

from officina import riga_di_comando


def test_la_password_della_variabile_si_usa_e_sparisce_subito(monkeypatch):
    monkeypatch.setenv("OFFICINA_PASSWORD", "cavallo-batteria-finta")
    viste = []

    def funzione(_scelte) -> int:
        viste.append(os.environ.get("OFFICINA_PASSWORD"))
        viste.append(riga_di_comando._password_della_variabile())
        viste.append(riga_di_comando._password_della_variabile())
        return 0

    monkeypatch.setattr(riga_di_comando, "costruisci_parser", lambda: SimpleNamespace(
        parse_args=lambda _argomenti: SimpleNamespace(funzione=funzione)))
    assert riga_di_comando.principale([]) == 0
    assert viste == [None, "cavallo-batteria-finta", "cavallo-batteria-finta"]
    assert riga_di_comando._password_della_variabile() is None
    assert "OFFICINA_PASSWORD" not in os.environ
