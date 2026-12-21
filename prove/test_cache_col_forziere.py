from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.responses import Response

from officina import forziere
from officina.programma import sonno

STRADE = Path(__file__).resolve().parent.parent / "officina" / "web" / "strade"


def _richiesta(percorso: str):
    return SimpleNamespace(url=SimpleNamespace(path=percorso),
                           client=SimpleNamespace(host="127.0.0.1"), headers={})


@pytest.mark.parametrize("tipo", ["image/avif", "image/jpeg", "application/octet-stream",
                                  "video/mp4"])
def test_con_il_forziere_niente_dati_nella_cache_della_finestra(tipo, monkeypatch):
    from officina.web import server

    monkeypatch.setattr(server, "_c_e_un_forziere", lambda: True)
    risposta = Response(b"x", media_type=tipo,
                        headers={"Cache-Control": "private, max-age=86400"})
    server._con_le_intestazioni_di_sicurezza(_richiesta("/aiuti/3/miniatura"), risposta)
    assert risposta.headers["cache-control"] == "no-store"

    statico = Response(b"x", media_type="text/css", headers={"Cache-Control": "no-cache"})
    server._con_le_intestazioni_di_sicurezza(_richiesta("/statici/css/a.css"), statico)
    assert statico.headers["cache-control"] == "no-cache"


def test_senza_forziere_le_miniature_restano_come_prima(monkeypatch):
    from officina.web import server
    from officina.web.strade import base

    monkeypatch.setattr(server, "_c_e_un_forziere", lambda: False)
    monkeypatch.setattr(base, "e_questo_computer", lambda richiesta: True)
    risposta = Response(b"x", media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=86400"})
    server._con_le_intestazioni_di_sicurezza(_richiesta("/aiuti/3/miniatura"), risposta)
    assert risposta.headers["cache-control"] == "private, max-age=86400"


def test_mentre_dorme_conta_come_forziere_acceso():
    from officina.web import server

    sonno.comincia()
    try:
        assert server._c_e_un_forziere()
    finally:
        sonno.finisce()


def test_le_scene_in_3d_non_si_tengono_col_forziere(archivio_pieno, monkeypatch):
    from officina.sicuro import cache_cifrata
    from officina.web.strade import in3d

    assert in3d._cosa_tenere(cache_cifrata.STANZE, "private, max-age=86400") != "no-store"
    monkeypatch.setattr(forziere.Forziere, "acceso", property(lambda self: True))
    assert in3d._cosa_tenere(cache_cifrata.STANZE, "private, max-age=86400") == "no-store"


def test_ogni_max_age_delle_strade_guarda_il_forziere():
    con_max_age = sorted(file.name for file in STRADE.glob("*.py")
                         if "max-age" in file.read_text(encoding="utf-8"))
    assert con_max_age == ["in3d.py", "luoghi.py"]
    for nome in con_max_age:
        assert "forziere.per(" in (STRADE / nome).read_text(encoding="utf-8")
