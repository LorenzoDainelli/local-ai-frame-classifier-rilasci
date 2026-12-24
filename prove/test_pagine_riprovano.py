from __future__ import annotations

import httpx
import pytest

from officina.schermo.collega import FISSO_ZITTO
from prove.test_pagine_nel_browser import _guarda, cliente, navigatore  # noqa: F401

LAVORA = {"cosa": "", "righe": ["Vado avanti"], "sta_lavorando": True, "finito": False,
          "guasto": "", "fatti": 2, "attesi": 100}

PAGINE = {
    "modelli": ("/banco-prove", "/api/modelli-togli", "[data-modelli-togli-stato]",
                {**LAVORA, "in_casa": False, "byte_totali": 100, "byte_mancano": 98, "byte_liberi": 500}),
    "gara": ("/banco-prove", "/api/gara-video", "[data-gara-video-stato]", LAVORA),
    "prova sul video": ("/prova-sul-video", "/api/prova-sul-video", "#pv-stato", None),
    "gara degli oggetti": ("/gara-oggetti", "/api/gara-oggetti", "#go-stato", None),
    "oggetti imparati": ("/prova-oggetti-imparati", "/api/prova-oggetti-imparati", "#oi-stato", None),
}


@pytest.mark.parametrize("quale", PAGINE)
def test_se_il_fisso_tace_una_volta_la_pagina_richiede_da_sola(
        quale, cliente, navigatore, monkeypatch):  # noqa: F811
    pagina_di, indirizzo, scritta, stato = PAGINE[quale]
    if quale == "gara":
        from officina.archivio import accesso
        from officina.web import coda_ritocco

        monkeypatch.setattr(coda_ritocco.la_gara(accesso.aperto()), "pronta", lambda: True)
    chieste = []
    vero = cliente.request

    def finto(metodo, dove, **altro):
        if dove != indirizzo:
            return vero(metodo, dove, **altro)
        chieste.append(dove)
        if len(chieste) == 1:
            return httpx.Response(504, json={"errore": True, "messaggio": FISSO_ZITTO})
        return httpx.Response(200, json=stato) if stato else vero(metodo, dove, **altro)

    monkeypatch.setattr(cliente, "request", finto)
    letti = {}

    def leggi(pagina):
        pagina.wait_for_function(
            f"() => document.querySelector('{scritta}').textContent.includes('non ha risposto')")
        pagina.wait_for_function(
            f"() => !document.querySelector('{scritta}').textContent.includes('non ha risposto')",
            timeout=30000)
        letti["dopo"] = pagina.inner_text(scritta)

    _guarda(navigatore, cliente, pagina_di, leggi)
    assert len(chieste) >= 2
    if stato:
        assert letti["dopo"] == "Vado avanti"
