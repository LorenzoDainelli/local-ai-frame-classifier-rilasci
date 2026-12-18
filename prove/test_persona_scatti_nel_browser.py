from __future__ import annotations

import os

import pytest

from prove.test_luoghi_nel_browser import apri
from prove.test_persona_i_suoi_scatti import _senza_nome_in

sync_api = pytest.importorskip("playwright.sync_api")


def _foto(pagina, nome: str) -> None:
    dove = os.environ.get("OFFICINA_FOTO_PROVA")
    if dove:
        pagina.screenshot(path=os.path.join(dove, nome))


def test_la_tendina_degli_scatti_si_apre_e_si_torna_alla_persona(archivio_pieno):
    connessione = archivio_pieno.connessione
    chi, scelti = _senza_nome_in(connessione, 4)
    connessione.execute("UPDATE scatti SET fuori_archivio = 1 WHERE id = ?", (scelti[0],))
    connessione.commit()
    gestore, browser, pagina, errori = apri(archivio_pieno, 1440, 900)
    try:
        pagina.goto(f"http://prova/persone/{chi}")
        _foto(pagina, "persona.png")
        pagina.click("#mostra-scatti-persona")
        pagina.wait_for_selector("#scatti-persona .ms-tessera")
        assert pagina.locator("#scatti-persona .ms-tessera").count() == len(scelti)
        assert pagina.locator("#scatti-persona .ms-fuori").count() == 1
        assert pagina.url.endswith(f"/persone/{chi}")
        pagina.wait_for_function("document.querySelectorAll('#scatti-persona img.ms-foto[src]').length > 0")
        _foto(pagina, "tendina.png")

        pagina.locator(f'#scatti-persona .ms-tessera[data-id="{scelti[2]}"]').click()
        pagina.wait_for_url(f"**/scatto/{scelti[2]}?**")
        assert pagina.get_attribute(".torna-tondo", "href") == f"/persone/{chi}"
        _foto(pagina, "scatto.png")

        pagina.keyboard.press("Escape")
        pagina.wait_for_url(f"**/persone/{chi}")
        pagina.wait_for_selector(f'#scatti-persona .ms-tessera[data-id="{scelti[2]}"].fuoco')
        _foto(pagina, "tornato.png")

        pagina.keyboard.press("Escape")
        pagina.wait_for_selector("#scatti-persona", state="detached")
        assert pagina.url.endswith(f"/persone/{chi}")

        pagina.click("#ps-in-galleria")
        pagina.wait_for_selector("#torna-a-persona")
        pagina.wait_for_selector(".griglia .scheda")
        assert pagina.locator(".griglia .scheda").count() == len(scelti) - 1
        _foto(pagina, "galleria.png")
        pagina.click("#torna-a-persona")
        pagina.wait_for_url(f"**/persone/{chi}")
        assert errori == []
    finally:
        browser.close()
        gestore.stop()
