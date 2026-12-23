from __future__ import annotations

import io

import numpy
from PIL import Image

from officina.archivio import accesso
from officina.immagini import consegna
from officina.modello import scatti
from officina.modello.scatti import Filtro
from prove.test_pagine_nel_browser import _guarda, cliente, navigatore  # noqa: F401


def _foto() -> Image.Image:
    caso = numpy.random.default_rng(3)
    piccola = Image.fromarray(caso.integers(0, 255, (24, 32, 3), dtype=numpy.uint8))
    grande = numpy.asarray(piccola.resize((640, 480), Image.Resampling.BICUBIC)).astype(int)
    rumore = caso.normal(0, 5, grande.shape).astype(int)
    return Image.fromarray((grande + rumore).clip(0, 255).astype(numpy.uint8))


def _errore(vera: Image.Image, dati: bytes) -> float:
    letta = numpy.asarray(Image.open(io.BytesIO(dati)).convert("RGB")).astype(float)
    return float(((numpy.asarray(vera).astype(float) - letta) ** 2).mean())


def test_la_foto_per_lo_schermo_e_piu_fedele_di_prima_e_tiene_i_colori():
    foto = _foto()
    foto.info["icc_profile"] = b"profilo finto"
    dati, tipo = consegna.per_lo_schermo(foto)
    assert tipo == "image/jpeg"
    assert Image.open(io.BytesIO(dati)).info["icc_profile"] == b"profilo finto"
    assert _errore(foto, dati) < _errore(foto, consegna.da_immagine(foto)[0])


def test_i_prossimi_seguono_l_ordine_della_galleria(archivio_pieno):
    filtro = Filtro()
    with accesso.aperto().lettura() as connessione:
        fila = [scatti.pagina(connessione, filtro, 0, 1)[0]["id"]]
        while (dopo := scatti.vicini(connessione, filtro, fila[-1])["dopo"]) and len(fila) < 6:
            fila.append(dopo)
        assert scatti.prossimi(connessione, filtro, fila[0], True, 3) == fila[1:4]
        assert scatti.prossimi(connessione, filtro, fila[4], False, 3) == fila[3:0:-1]
        assert scatti.prossimi(connessione, filtro, fila[0], False, 3) == []


def test_la_stella_si_accende_e_si_spegne_dallo_scatto(
        archivio_pieno, cliente, navigatore):  # noqa: F811
    connessione = archivio_pieno.connessione
    scatto = connessione.execute(
        "SELECT id FROM scatti WHERE genere = 'foto' AND evidenziato = 0 AND fuori_archivio = 0 "
        "ORDER BY id LIMIT 1").fetchone()[0]
    visti = []

    def messo() -> int:
        return connessione.execute("SELECT evidenziato FROM scatti WHERE id = ?",
                                   (scatto,)).fetchone()[0]

    def premi(pagina):
        for voluto in ("true", "false"):
            pagina.click("[data-stella]")
            pagina.wait_for_selector(f"[data-stella][aria-pressed='{voluto}']:not([disabled])")
            visti.append(messo())
        assert pagina.locator("#lastra-principale.in-arrivo").count() == 0

    assert _guarda(navigatore, cliente, f"/scatto/{scatto}", premi) == []
    assert visti == [1, 0]


def test_le_foto_in_anticipo_non_ripetono_la_prossima(archivio_pieno, cliente):  # noqa: F811
    cliente.cookies.set("lato_schermo", "1920")
    with accesso.aperto().lettura() as connessione:
        primo = scatti.pagina(connessione, Filtro(), 0, 1)[0]["id"]
    foto = cliente.get(f"/api/scatto/{primo}/in-anticipo?verso=1").json()["foto"]
    assert 1 <= len(foto) <= 2 and all(una.startswith("/immagine/") for una in foto)
