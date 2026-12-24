from __future__ import annotations

import asyncio
import os

import httpx
from fastapi import FastAPI

from officina.ritocco import elenco
from officina.web import origine
from prove.test_ritocco_lavoro import _file_di
from prove.test_ritocco_video import SUL_QUADRATO, _pronto, apri, cartella, importato, sam3, turno_pulito  # noqa: F401

SEDIE = min(32, (os.cpu_count() or 1) + 4)
JSON = {"accept": "application/json"}
CLIC = {"fotogramma": 5, "riquadro": SUL_QUADRATO, "cosa": elenco.VOLTO}


def test_chi_aspetta_sam_non_toglie_il_posto_alle_altre_pagine(apri, importato):  # noqa: F811
    cliente_di_prova = apri()
    from officina.web import ritocco as ritocco_web
    from officina.web.server import app

    assert isinstance(app, FastAPI)
    foto = _file_di(importato, "giro.mp4")
    _pronto(cliente_di_prova, foto)
    al_clic = ritocco_web.al_clic

    async def prova() -> tuple[int, list[int]]:
        porta = httpx.ASGITransport(app=app, client=("127.0.0.1", 51000))
        async with httpx.AsyncClient(transport=porta, base_url="http://testserver",
                                     cookies={origine.BISCOTTO_DELLA_FINESTRA:
                                              origine.chiave_della_finestra()},
                                     timeout=60) as cliente:
            al_clic._lucchetto.acquire()
            try:
                in_attesa = [asyncio.create_task(
                    cliente.post(f"/api/ritocco-video/{foto}/scegli", headers=JSON, json=CLIC))
                    for _ in range(SEDIE + 4)]
                await asyncio.sleep(1.0)
                risposta = await asyncio.wait_for(
                    cliente.get("/api/sagome/scatto/1", headers=JSON), 5.0)
            finally:
                al_clic._lucchetto.release()
            return risposta.status_code, [r.status_code for r in
                                          await asyncio.gather(*in_attesa)]

    altra, guardate = asyncio.run(prova())
    assert altra == 200
    assert set(guardate) == {200}
