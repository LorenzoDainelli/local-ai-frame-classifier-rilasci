from __future__ import annotations

import io
import json

import pytest
from PIL import Image

from officina.archivio.database import tutti, uno
from officina.errori import OperazioneNonPermessa
from officina.modello import non_volti, persone
from officina.volti.rilevatore import Faccia
from prove.test_scegli_il_volto import _volto
from prove.test_volti_specchio import _diversa, _metti, _passata, _scatto


@pytest.fixture
def cliente(archivio_pieno):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _riga(connessione, volto):
    return {k: v for k, v in dict(uno(connessione, "SELECT * FROM volti WHERE id = ?",
                                      volto)).items() if k != "id"}


def test_tolto_e_rimesso_torna_uguale(archivio):
    with archivio.scrittura() as c:
        anna = persone.crea(c, "Anna")
        volto = _metti(c, _scatto(c), 0.05, deciso_da="utente", persona=anna)
        prima = _riga(c, volto)
        assert non_volti.segna(c, [volto, volto]) == 1
        assert tutti(c, "SELECT id FROM volti") == []
        assert persone.per_id(c, anna)["nome"] == "Anna"
        tolto, = non_volti.elenco(c)
        assert _riga(c, non_volti.rimetti(c, tolto["id"])) == prima
        assert non_volti.elenco(c) == []
        with pytest.raises(OperazioneNonPermessa):
            non_volti.rimetti(c, tolto["id"])


def test_un_gruppo_senza_nome_svuotato_sparisce_e_al_ritorno_rinasce(archivio):
    with archivio.scrittura() as c:
        gruppo = persone.crea(c)
        volto = _metti(c, _scatto(c), 0.05, persona=gruppo)
        non_volti.segna(c, [volto])
        assert persone.per_id(c, gruppo) is None
        nuovo = non_volti.rimetti(c, non_volti.elenco(c)[0]["id"])
        persona = _riga(c, nuovo)["persona_id"]
        assert persone.per_id(c, persona)["nome"] is None


def test_un_gruppo_con_altri_volti_resta(archivio):
    with archivio.scrittura() as c:
        gruppo = persone.crea(c)
        scatto = _scatto(c)
        resta = _metti(c, scatto, 0.05, persona=gruppo)
        non_volti.segna(c, [_metti(c, scatto, 0.01, persona=gruppo)])
        assert [r["id"] for r in tutti(c, "SELECT id FROM volti")] == [resta]
        assert persone.per_id(c, gruppo) is not None


def test_dopo_un_unione_torna_alla_persona_rimasta(archivio):
    with archivio.scrittura() as c:
        una, altra = persone.crea(c, "Anna"), persone.crea(c, "Bea")
        non_volti.segna(c, [_metti(c, _scatto(c), 0.05, persona=una)])
        persone.unisci(c, una, altra)
        volto = non_volti.rimetti(c, non_volti.elenco(c)[0]["id"])
        assert _riga(c, volto)["persona_id"] == altra


@pytest.mark.parametrize("fotogramma, resta", [(0, 1), (30, 2)])
def test_il_ricalcolo_non_lo_ripropone(archivio, fotogramma, resta):
    with archivio.scrittura() as c:
        scatto = _scatto(c)
        non_volti.segna(c, [_metti(c, scatto, 0.05)])
    macchia = Faccia((0.11, 0.1, 0.2, 0.2), 0.9, 1.0, _diversa())
    vera = Faccia((0.6, 0.6, 0.2, 0.2), 0.9, 1.0, None)
    _passata(archivio)._salva(scatto, {"id": None}, [(fotogramma, macchia), (0, vera)])
    with archivio.lettura() as c:
        riquadri = [json.loads(r["riquadro"]) for r in tutti(c, "SELECT riquadro FROM volti")]
    assert len(riquadri) == resta
    assert [0.6, 0.6, 0.2, 0.2] in riquadri


def test_niente_scelto_non_tocca_niente(archivio):
    with archivio.scrittura() as c, pytest.raises(OperazioneNonPermessa):
        non_volti.segna(c, [999])


def test_dalle_pagine(cliente, archivio_pieno):
    with archivio_pieno.scrittura() as c:
        file = uno(c, "SELECT id, scatto_id FROM file_media WHERE scatto_id IS NOT NULL "
                   "AND genere != 'video' ORDER BY id LIMIT 1")
        gruppo = persone.crea(c)
        volto = _volto(c, file["scatto_id"], gruppo)
        c.execute("UPDATE volti SET file_id = ? WHERE id = ?", (file["id"], volto))
    pagina = cliente.get("/persone/mazzo").text
    assert f'data-volto-intero="{volto}" data-riquadro="[0.1, 0.1, 0.2, 0.2]"' in pagina
    assert 'id="non-e-un-volto"' in cliente.get(f"/persone/{gruppo}").text
    intera = cliente.get(f"/volto/{volto}/intera")
    assert intera.headers["cache-control"] == "no-store"
    grande = Image.open(io.BytesIO(intera.content)).size
    piccola = Image.open(io.BytesIO(cliente.get(f"/volto/{volto}?lato=1600").content)).size
    assert grande[0] > piccola[0] and grande[1] > piccola[1]
    fatto = cliente.post("/api/persone/non-e-un-volto",
                         data={"volti": str(volto), "persona": str(gruppo)}).json()
    assert fatto == {"tolti": 1, "persona_vuota": True}
    with archivio_pieno.lettura() as c:
        tolto, = non_volti.elenco(c)
    assert f'data-rimetti-volto="{tolto["id"]}"' in cliente.get("/persone").text
    assert cliente.get(f"/non-volto/{tolto['id']}?lato=180").status_code == 200
    assert cliente.post(f"/api/persone/non-volti/{tolto['id']}/rimetti").status_code == 200
    assert "data-rimetti-volto" not in cliente.get("/persone").text
