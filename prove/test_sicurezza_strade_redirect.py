from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from officina.web.strade import base


def _cliente() -> TestClient:
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


@pytest.mark.parametrize("scritto,atteso", [
    ("/stato", "/stato"),
    ("//evil.example/x", "/"),
    ("/\\evil.example", "/"),
    ("https://evil.example", "/"),
    ("/x\ny", "/"),
    ("x", "/"),
    ("", "/"),
])
def test_percorso_interno(scritto, atteso):
    assert base.percorso_interno(scritto, "/") == atteso


def test_il_ritorno_dal_referer_non_porta_fuori(archivio_pieno):
    class Finta:
        def __init__(self, referer):
            self.headers = {"referer": referer}

    assert base.dove_torna(Finta("http://127.0.0.1:8000//evil.example/x?a=1"), "/qui") == "/qui"
    assert base.dove_torna(Finta("http://127.0.0.1:8000/stato?a=1"), "/qui") == "/stato?a=1"
    assert base.dove_torna(Finta(""), "/qui") == "/qui"
