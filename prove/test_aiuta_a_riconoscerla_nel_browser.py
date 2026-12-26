from __future__ import annotations

import os
import socket
import threading
import time

import uvicorn
from PIL import Image

from officina.corpi import aiuti_persona
from officina.modello import aiuti
from officina.web import in_disparte, origine
from officina.web.strade import comune, persone
from prove.test_aiuti import _Corpi, _Corpo, _Faccia, _file_in, _una_persona, _Volti
from prove.test_pagine_nel_browser import cliente, navigatore  # noqa: F401


def _dal_vero(finestre, dove, poi) -> list[str]:
    from officina.web.server import app

    presa = socket.socket()
    presa.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
    filo = threading.Thread(target=server.run, kwargs={"sockets": [presa]}, daemon=True)
    filo.start()
    while not server.started:
        time.sleep(0.05)
    errori: list[str] = []
    pagina = finestre.new_page(viewport={"width": 1440, "height": 646}, color_scheme="dark")
    pagina.on("pageerror", lambda e: errori.append(f"js: {e}"))
    casa = f"http://127.0.0.1:{presa.getsockname()[1]}"
    pagina.context.add_cookies([{"name": origine.BISCOTTO_DELLA_FINESTRA,
                                 "value": origine.chiave_della_finestra(), "url": casa}])
    try:
        pagina.goto(casa + dove, wait_until="load")
        poi(pagina)
    finally:
        pagina.close()
        server.should_exit = True
        filo.join(10)
        presa.close()
    return errori


def test_si_danno_file_e_cartelle_e_si_vede_cosa_ha_imparato(
        archivio_pieno, cliente, navigatore, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(in_disparte, "A_PARTE", False)
    monkeypatch.setattr(persone, "_manca_per_imparare", lambda archivio: "")
    monkeypatch.setattr(comune.lavoro_riferimento, "numeri", {})
    vera = aiuti_persona.Passata
    monkeypatch.setattr(aiuti_persona, "Passata", lambda archivio, **altro: vera(
        archivio, volti=_Volti([_Faccia()]), rilevatore=_Corpi([_Corpo((0.3, 0.0, 0.4, 0.9))]), **altro))
    monkeypatch.setattr(persone.volti_rilevatore, "cosa_manca", lambda *_: "")
    persona_id = _una_persona(archivio_pieno)
    cartella = tmp_path / "Ritratti"
    cartella.mkdir()
    for quale in range(3):
        Image.new("RGB", (640, 480), (40 * quale, 90, 120)).save(cartella / f"{quale}.jpg", "JPEG")
    (cartella / "note.txt").write_text("non sono una foto", encoding="utf-8")
    sola = tmp_path / "sola.jpg"
    Image.new("RGB", (640, 480), (250, 10, 10)).save(sola, "JPEG")
    letti = {}

    def leggi(pagina):
        pagina.click('[data-apri-finestra="insegna"]')
        if os.environ.get("FOTO_DELLA_PROVA"):
            pagina.screenshot(path=os.environ["FOTO_DELLA_PROVA"] + ".vuota.png")
        letti["vuota"] = pagina.inner_text("#insegna")
        pagina.set_input_files("#im-cartella", str(cartella))
        pagina.wait_for_selector("#im-ha li", timeout=20000)
        pagina.wait_for_selector("#im-ha li:first-child small:has-text('3 volti')", timeout=20000)
        pagina.wait_for_selector("#im-zona", state="visible")
        pagina.set_input_files("#im-file", str(sola))
        pagina.wait_for_selector("#im-ha li:nth-child(2)", timeout=20000)
        pagina.wait_for_selector("#im-ha li:first-child small:has-text('1 volto')", timeout=20000)
        letti["due"] = pagina.inner_text("#im-ha")
        letti["dentro"] = pagina.evaluate(
            "(() => { const f = document.getElementById('insegna'); return f.scrollWidth <= f.clientWidth + 1; })()")
        if os.environ.get("FOTO_DELLA_PROVA"):
            pagina.screenshot(path=os.environ["FOTO_DELLA_PROVA"])
        pagina.click("#im-ha li:first-child [data-togli-imparato]")
        letti["conferma"] = pagina.inner_text(".finestrina")
        pagina.click(".finestrina [data-si]")
        pagina.wait_for_selector("#im-ha li:nth-child(2)", state="detached", timeout=20000)
        letti["una"] = pagina.inner_text("#im-ha")

    assert _dal_vero(navigatore, f"/persone/{persona_id}", leggi) == []
    assert "Trascina qui foto, video o una cartella" in letti["vuota"] and "Imparato finora" not in letti["vuota"]
    assert "Cartella «Ritratti»" in letti["due"] and "sola.jpg" in letti["due"] and letti["dentro"]
    assert "Togliere «sola.jpg»?" in letti["conferma"]
    assert "sola.jpg" not in letti["una"] and "Ritratti" in letti["una"]
    assert len(_file_in(archivio_pieno)) == 3
    with archivio_pieno.lettura() as connessione:
        assert aiuti.lotti(connessione, persona_id)[0]["volti"] == 3
