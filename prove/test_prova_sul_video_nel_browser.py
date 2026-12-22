from __future__ import annotations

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
                    "Insieme, contro la sola memoria lunga", "Solo in avanti"):
        assert scritta in letti["tabelle"], scritta
    assert "undefined" not in letti["tabelle"] and letti["largo"]
    assert len(prova_sul_video.MISURE) == 5
