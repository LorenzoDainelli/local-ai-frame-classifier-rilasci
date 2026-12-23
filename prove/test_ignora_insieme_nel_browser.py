from __future__ import annotations

import os

from officina.modello import persone
from prove.test_ignora_insieme import _gruppi
from prove.test_pagine_nel_browser import _guarda, cliente, navigatore  # noqa: F401


def test_si_spuntano_i_gruppi_e_diventano_un_solo_ignorato(
        archivio_pieno, cliente, navigatore):  # noqa: F811
    connessione = archivio_pieno.connessione
    scelti = _gruppi(connessione, 3)
    persone.chiama(connessione, scelti[2], "Persona A")
    gia = _gruppi(connessione, 1)[0]
    persone.ignora(connessione, gia)
    connessione.commit()
    foto = os.environ.get("FOTO_DELLA_PROVA")
    prima = len(persone.elenco(connessione, "ignora"))

    def usa(pagina):
        via = pagina.locator("[data-ignora-scelti]")
        pagina.locator("[data-unisci-via]").first.click()
        pagina.click(f"[data-gruppo='{scelti[2]}']")
        assert via.is_disabled()
        pagina.click(f"[data-gruppo='{scelti[2]}']")
        pagina.click(f"[data-gruppo='{scelti[0]}']")
        pagina.click(f"[data-gruppo='{scelti[1]}']")
        if foto:
            pagina.screenshot(path=foto + "-scelta.png", full_page=True)
        via.click()
        assert "una persona sola" in pagina.inner_text("dialog.finestrina")
        with pagina.expect_navigation():
            pagina.click("dialog.finestrina [data-si]")
        pagina.click("#pe-linguetta-ignorati")
        assert pagina.locator(".pe-ignorata").count() == prima + 1
        pagina.locator("#pe-ignorati [data-unisci-via]").click()
        for numero in range(2):
            pagina.locator(".pe-ignorata .pe-faccia").nth(numero).click()
        assert via.inner_text() == "Sono la stessa persona"
        if foto:
            pagina.screenshot(path=foto + "-ignorati.png", full_page=True)
        via.click()
        with pagina.expect_navigation():
            pagina.click("dialog.finestrina [data-si]")

    errori = _guarda(navigatore, cliente, "/persone", usa)
    assert [e for e in errori if "status of 40" not in e] == []
    assert len(persone.elenco(connessione, "ignora")) == prima
    assert scelti[2] in {voce["id"] for voce in persone.elenco(connessione)}
