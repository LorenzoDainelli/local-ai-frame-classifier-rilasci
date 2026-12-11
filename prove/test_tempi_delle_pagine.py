from __future__ import annotations

import pytest


@pytest.fixture
def cliente(archivio_pieno):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def test_i_tempi_contano_le_strade_senza_i_numeri_degli_scatti(cliente, archivio_pieno):
    from officina.archivio.database import uno

    scatto = uno(archivio_pieno.connessione, "SELECT id FROM scatti ORDER BY id LIMIT 1")["id"]
    assert cliente.post("/api/tempi/azzera").status_code == 200
    for _ in range(3):
        cliente.get(f"/scatto/{scatto}", headers={"accept": "text/html"})
    testo = cliente.get("/api/tempi").json()["testo"]
    riga = next(r for r in testo.splitlines() if r.startswith("GET /scatto/{scatto_id} ·"))
    assert riga.split(" · ")[1] == "3"
    assert f"/scatto/{scatto}" not in testo


def test_le_lente_si_vedono_e_ricomincia_le_toglie():
    from officina.web import tempi

    tempi.azzera()
    tempi.segna("GET", "/immagine/{file_id}", 2.5, 200)
    tempi.segna("GET", "/miniatura/{file_id}", 0.01, 200)
    testo = tempi.resoconto("prova")
    assert "GET /immagine/{file_id} · 1 · 2500 · 2500 · 1" in testo
    assert "Le ultime lente" in testo
    tempi.azzera()
    dopo = tempi.resoconto("prova")
    assert "immagine" not in dopo.split("\n\n")[0]
    assert "Le ultime lente" not in dopo


def test_il_banco_prove_ha_il_pulsante(cliente):
    pagina = cliente.get("/banco-prove", headers={"accept": "text/html"}).text
    assert 'id="tempi-copia"' in pagina and "tempi.js" in pagina
