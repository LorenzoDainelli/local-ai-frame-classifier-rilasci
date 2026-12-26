from __future__ import annotations

import json
import os

from officina.web import prova_sul_video
from prove.test_pagine_nel_browser import _guarda, cliente, navigatore  # noqa: F401
from prove.test_prova_sul_video import _bravi, _prova, pronto, solo_facili  # noqa: F401

INDIRIZZO = "/api/prova-sul-video"


def test_la_pagina_mostra_i_confronti_e_quando_finisce_la_coda(
        pronto, cliente, navigatore, monkeypatch):  # noqa: F811
    prova, _ = _prova(pronto, _bravi(futuro=solo_facili, lontane_futuro=lambda f: True),
                      monkeypatch)
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    stato = prova.come_va()
    stato.update(sta_lavorando=True, tutto=12, manca=3600, in_pausa=False, prova_n=2, prova_di=5,
                 prova_cosa="modo", dove="modo 2 di 5")
    stato["coda"].update(numero=1, totale=3, attesa=["1:1", "1:2"], manca=7200)
    vero = cliente.request

    def finto(metodo, indirizzo, **altro):
        risposta = vero(metodo, indirizzo, **altro)
        if indirizzo == INDIRIZZO:
            import httpx

            return httpx.Response(200, json=stato)
        return risposta

    monkeypatch.setattr(cliente, "request", finto)
    letti = {}

    def leggi(pagina):
        pagina.wait_for_function("document.querySelectorAll('#pv-tabelle table').length > 0")
        letti["tabelle"] = pagina.inner_text("#pv-tabelle")
        letti["dove"] = pagina.inner_text("#pv-dove")
        letti["largo"] = pagina.evaluate(
            "document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        if os.environ.get("FOTO_DELLA_PROVA"):
            pagina.screenshot(path=os.environ["FOTO_DELLA_PROVA"], full_page=True)

    assert _guarda(navigatore, cliente, "/prova-sul-video", leggi) == []
    assert "tutta la coda finisce" in letti["dove"] and "circa 2 h" in letti["dove"]
    for scritta in ("Memoria lunga e guida dal futuro insieme: fa meglio.",
                    "Insieme, contro la sola memoria lunga", "Solo in avanti",
                    "Correttore prudente, con memoria lunga e guida dal futuro",
                    "Correttore prudente, contro i due aiuti senza",
                    "Correttore che avvisa SAM, contro quello che non avvisa"):
        assert scritta in letti["tabelle"], scritta
    assert "undefined" not in letti["tabelle"] and letti["largo"]
    assert len(prova_sul_video.MISURE) == 13


def test_la_pagina_dice_da_dove_viene_l_errore(
        pronto, cliente, navigatore, monkeypatch):  # noqa: F811
    monkeypatch.setattr(prova_sul_video, "ogni_quanti", lambda: 20)
    prova, _ = _prova(pronto, _bravi(), monkeypatch, causa=True)
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    monkeypatch.setattr(prova_sul_video, "la_prova", lambda archivio: prova)
    letti = {}

    def leggi(pagina):
        pagina.wait_for_function("document.querySelectorAll('#pv-tabelle table').length > 0")
        letti["tabelle"] = pagina.inner_text("#pv-tabelle")
        letti["largo"] = pagina.evaluate(
            "document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        if os.environ.get("FOTO_DELLA_CAUSA"):
            pagina.locator("#pv-tabelle h4").first.scroll_into_view_if_needed()
            pagina.screenshot(path=os.environ["FOTO_DELLA_CAUSA"])

    assert _guarda(navigatore, cliente, "/prova-sul-video", leggi) == []
    for scritta in ("Da dove viene l'errore", "Il doppio, dove SAM è incerto",
                    "Ancora di più", "I fotogrammi dove SAM sbaglia di più"):
        assert scritta in letti["tabelle"], scritta
    assert "undefined" not in letti["tabelle"] and "NaN" not in letti["tabelle"]
    assert letti["largo"]


def test_la_fila_salvata_si_riprende_e_si_svuota(
        pronto, cliente, navigatore, monkeypatch):  # noqa: F811
    prova, _ = _prova(pronto, _bravi(), monkeypatch)
    monkeypatch.setattr(prova_sul_video, "la_prova", lambda archivio: prova)
    voce = {"file_id": pronto["file_id"], "chiave": pronto["chiave"]}
    prova._ferme = [(voce["file_id"], voce["chiave"])]
    chieste = []
    vero = cliente.request

    def finto(metodo, indirizzo, **altro):
        if indirizzo == f"{INDIRIZZO}/avvia":
            import httpx

            chieste.append(altro["content"])
            return httpx.Response(200, json=prova.come_va())
        return vero(metodo, indirizzo, **altro)

    monkeypatch.setattr(cliente, "request", finto)

    def premi(pagina):
        pagina.wait_for_selector("#pv-riprendi:not([hidden])")
        assert pagina.inner_text("#pv-riprendi") == "Riprendi (1)"
        assert "In fila, ferma." in pagina.inner_text("#pv-righe")
        if os.environ.get("FOTO_DELLA_FILA"):
            pagina.screenshot(path=os.environ["FOTO_DELLA_FILA"], full_page=True)
        pagina.click("#pv-riprendi")
        pagina.wait_for_function("() => !document.querySelector('#pv-riprendi').disabled")
        pagina.click("#pv-svuota")
        pagina.wait_for_selector("#pv-riprendi", state="hidden")

    assert _guarda(navigatore, cliente, "/prova-sul-video", premi) == []
    assert [json.loads(c) for c in chieste] == [{"voci": [voce]}]
    assert prova_sul_video.fila_salvata(pronto["archivio"]) == []
