from __future__ import annotations

import os

import httpx

from prove.test_pagine_nel_browser import _guarda, cliente, navigatore  # noqa: F401


def _voto(**altro) -> dict:
    return {"quante": 8, "resta": 0.125, "tremola": 0.0, "uguale": 31.24, "resto": 60.0,
            "ombre": 0.914, "bordo": 0.0, "secondi": 212.4, **altro}


def test_i_voti_dicono_i_soli_difficili_e_chi_e_rimasto_fuori(
        cliente, navigatore, monkeypatch):  # noqa: F811
    from officina.ritocco import gara_video

    stato = {"sta_lavorando": False, "righe": [], "guasto": "", "classifica": [], "primi": {
        "foto": ["OSOR"], "video": ["SVOR"]}, "live": ["OSOR + SVOR"], "voti": {
        "live": [{"titolo": "OSOR + SVOR", "resta": 0.3, "salto": 9.0,
                  "difficili": {"resta": 0.25, "salto": 6.24}}],
        "foto": [{"titolo": "OSOR", **_voto(), "difficili": _voto(uguale=28.06, ombre=None)}],
        "video": [{"titolo": "SVOR", **_voto(), "difficili": _voto(uguale=27.41)},
                  {"titolo": "EffectErase", "fuori": "I pesi non combaciano."}]}}
    vero = cliente.request

    def finto(metodo, indirizzo, **altro):
        if indirizzo == "/api/gara-video":
            return httpx.Response(200, json=stato)
        return vero(metodo, indirizzo, **altro)

    monkeypatch.setattr(cliente, "request", finto)
    monkeypatch.setattr(gara_video.Gara, "pronta", lambda _gara: True)
    letti = {}

    def leggi(pagina):
        pagina.click("[data-gara-video-voti] summary")
        letti["testo"] = pagina.inner_text("[data-gara-video-tabelle]")
        letti["stato"] = pagina.inner_text("[data-gara-video-stato]")
        letti["largo"] = pagina.evaluate(
            "document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        if os.environ.get("FOTO_DELLA_PROVA"):
            pagina.screenshot(path=os.environ["FOTO_DELLA_PROVA"])

    assert _guarda(navigatore, cliente, "/banco-prove", leggi) == []
    for scritta in ("Foto difficili", "Video difficili", "28,1", "27,4", "91%", "13%", "—", "Foto live difficili", "6,2", "25%",
                    "I pesi non combaciano."):
        assert scritta in letti["testo"], scritta
    assert letti["stato"].endswith("Foto live: OSOR + SVOR.")
    assert "31,2" not in letti["testo"] and "undefined" not in letti["testo"] and letti["largo"]
