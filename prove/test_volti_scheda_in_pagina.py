from __future__ import annotations

import html
import json

from fastapi.testclient import TestClient


def _carta_dei_volti(pagina: str) -> str:
    return pagina.split('data-lavoro="volti"', 1)[1].split("</section>", 1)[0]


def test_la_carta_dei_volti_dice_chi_ha_vinto(archivio):
    from officina.volti import scheda
    from officina.web.server import app

    posto = scheda.nei_modelli(archivio.dove.modelli)
    posto.parent.mkdir(parents=True, exist_ok=True)
    posto.write_text(json.dumps(
        {"esito": "scheda", "motivo": "uguali_e_piu_veloce",
         "secondi_processore": 8.0, "secondi_scheda": 2.0}), encoding="utf-8")
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    carta = _carta_dei_volti(cliente.get("/intelligenza").text)
    assert "Sulla scheda video: stessi volti del processore, 4,0 volte più veloce." in carta


def test_prima_della_prova_la_carta_non_dice_niente(archivio):
    from officina.web.server import app

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    carta = _carta_dei_volti(cliente.get("/intelligenza").text)
    assert "data-volti-dove hidden></p>" in carta


def test_la_riga_si_aggiorna_senza_ricaricare(archivio):
    from officina.volti import scheda
    from officina.web.server import app

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    assert cliente.get("/api/intelligenza?solo_fila=1").json()["volti_dove"] is None
    scheda.Prova(scheda.nei_modelli(archivio.dove.modelli), "k").comincia()
    assert cliente.get("/api/intelligenza?solo_fila=1").json()["volti_dove"].startswith(
        "Prova della scheda video: 0 di 30")


def test_la_pagina_legge_dove_scrive_il_rilevatore(archivio):
    from officina import volti
    from officina.volti import scheda

    rilevatore = volti.apri(archivio)
    assert rilevatore.casa / scheda.FILE == scheda.nei_modelli(archivio.dove.modelli)


def test_la_carta_dice_dove_va_il_tempo(archivio):
    from officina.volti import motore
    from officina.volti import rilevatore as rilevatore_mod
    from officina.web.server import app

    posto = rilevatore_mod.dove_stanno(archivio.dove.modelli) / motore.FILE_DEI_TEMPI
    posto.parent.mkdir(parents=True, exist_ok=True)
    posto.write_text(json.dumps({"scatti": 10, "totale": 5.0,
                                 "secondi": {"trovare": 3.0, "aprire": 2.0}}), encoding="utf-8")
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    carta = html.unescape(_carta_dei_volti(cliente.get("/intelligenza").text))
    attesa = ("Dove va il tempo, sugli ultimi 10 scatti (0,50 secondi l'uno): "
              "trovare i volti 60% · aprire le foto 40%.")
    assert attesa in carta
    assert cliente.get("/api/intelligenza?solo_fila=1").json()["tempi"]["volti"] == attesa
