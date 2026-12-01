from __future__ import annotations

import pytest

from officina.immagini import consegna, fotogrammi
from officina.importazione import miniature
from prove.test_ritocco_lavoro import _file_di
from prove.test_ritocco_strumento import _scatto_di
from prove.test_ritocco_video import (  # noqa: F401
    apri, cartella, importato, sam3, turno_pulito)


def _impronta(archivio, file_id: int) -> str:
    with archivio.lettura() as connessione:
        return connessione.execute("SELECT impronta FROM file_media WHERE id = ?",
                                   (file_id,)).fetchone()["impronta"]


def test_la_copertina_grande_nasce_quando_il_video_entra(importato):  # noqa: F811
    file_id = _file_di(importato, "giro.mp4")
    nome = miniature.nome_copertina_grande(importato, _impronta(importato, file_id))
    assert importato.c_e_miniatura(nome)


def test_la_copertina_tenuta_non_si_rifa(apri, importato, monkeypatch):  # noqa: F811
    cliente = apri()
    file_id = _file_di(importato, "giro.mp4")
    consegna.gia_pronte.svuota()
    prima = cliente.get(f"/immagine/{file_id}")
    assert prima.status_code == 200

    def mai(*argomenti, **altro):
        raise AssertionError("rifatta")

    monkeypatch.setattr(fotogrammi, "uno", mai)
    consegna.gia_pronte.svuota()
    dopo = cliente.get(f"/immagine/{file_id}")
    assert dopo.status_code == 200 and dopo.content == prima.content


def test_la_copertina_mancante_si_fa_una_volta_e_si_tiene(
        apri, importato, monkeypatch):  # noqa: F811
    cliente = apri()
    file_id = _file_di(importato, "giro.mp4")
    nome = miniature.nome_copertina_grande(importato, _impronta(importato, file_id))
    importato.butta_miniatura(nome)
    consegna.gia_pronte.svuota()
    fatte = []
    vera = fotogrammi.uno
    monkeypatch.setattr(fotogrammi, "uno",
                        lambda *a, **k: fatte.append(1) or vera(*a, **k))
    for _ in range(2):
        consegna.gia_pronte.svuota()
        assert cliente.get(f"/immagine/{file_id}").status_code == 200
    assert len(fatte) == 1
    assert importato.c_e_miniatura(nome)


def test_la_pagina_del_video_parte_dalla_miniatura(apri, importato):  # noqa: F811
    cliente = apri()
    file_id = _file_di(importato, "giro.mp4")
    pagina = cliente.get(f"/scatto/{_scatto_di(importato, file_id)}").text
    assert f'poster="/miniatura/{file_id}"' in pagina
    assert f'data-copertina="/immagine/{file_id}"' in pagina
    assert f'src="/miniatura/{file_id}"' in pagina


sync_api = pytest.importorskip("playwright.sync_api")


def test_arrivata_la_copertina_grande_prende_il_posto_della_miniatura(
        apri, importato):  # noqa: F811
    from prove.test_ritocca_nel_browser import _apri

    cliente = apri()
    file_id = _file_di(importato, "giro.mp4")
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.route("http://prova/originale/**", lambda rotta: None)
        pagina.goto(f"http://prova/scatto/{_scatto_di(importato, file_id)}",
                    wait_until="domcontentloaded")
        pagina.wait_for_function(
            "() => document.getElementById('lastra-video').poster.endsWith("
            f"'/immagine/{file_id}')")
        assert not errori, errori
        browser.close()
