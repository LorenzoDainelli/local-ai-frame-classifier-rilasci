from __future__ import annotations

import pytest

from officina import forziere
from officina.errori import ErroreOfficina
from officina.sicuro import chiavi
from officina.telefono import cifratura, formato
from prove import test_forziere as base
from prove import test_telefono_schermata as schermata

cassetto = base.cassetto
cliente = schermata.cliente
telefono = schermata.telefono


def test_dodici_caratteri_per_ogni_password_nuova():
    assert forziere.MINIMO_NUOVA == 12
    assert chiavi.MINIMO == 12
    assert cifratura.MINIMO_NUOVA == 12
    with pytest.raises(ErroreOfficina):
        cifratura.password_nuova_valida("undici-cara")
    cifratura.password_nuova_valida("dodici-carat")


def test_un_forziere_vecchio_con_otto_caratteri_si_apre_ancora(cassetto, monkeypatch):
    with pytest.raises(ErroreOfficina):
        cassetto.accendi("otto-car")
    monkeypatch.setattr(forziere, "MINIMO_NUOVA", 8)
    cassetto.accendi("otto-car")
    monkeypatch.undo()
    cassetto.apri("otto-car")
    assert cassetto.aperto
    cassetto.chiudi("otto-car")
    assert cassetto.la_password_e_giusta("otto-car")


def test_il_pacchetto_nuovo_senza_forziere_vuole_dodici_caratteri(cliente, telefono, tmp_path,
                                                                 monkeypatch):
    from officina.web import telefono as telefono_web

    partiti = []
    monkeypatch.setattr(telefono_web.in_corso, "parti",
                        lambda *a, **k: partiti.append(a) or True)
    dove = tmp_path / "Visore-iPhone"
    cliente.post(f"/telefono/{telefono}/dove", data={"cartella": str(dove)})
    corta = "una parola"
    risposta = cliente.post(f"/telefono/{telefono}/parti",
                            data={"password": corta, "ancora": corta},
                            headers={"accept": "application/json"}, follow_redirects=False)
    assert risposta.status_code >= 400
    assert "dodici" in risposta.text
    assert partiti == []

    dove.mkdir(parents=True, exist_ok=True)
    (dove / formato.CARTA).write_text("{}", encoding="utf-8")
    risposta = cliente.post(f"/telefono/{telefono}/parti",
                            data={"password": corta, "ancora": corta}, follow_redirects=False)
    assert risposta.status_code == 303
    assert len(partiti) == 1
