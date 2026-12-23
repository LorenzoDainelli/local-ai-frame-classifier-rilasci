from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from officina.errori import OperazioneNonPermessa
from officina.modello import posti
from prove.test_luoghi_ad_albero import _casa, _scatti


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _giorni(connessione, scatti, giorno):
    for scatto in scatti:
        connessione.execute("UPDATE scatti SET giorno = ? WHERE id = ?", (giorno, scatto))


def test_il_riepilogo_conta_periodo_e_copertina(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        uno_, due, tre = _scatti(c, 3)
        _giorni(c, [uno_], "2019-05-01")
        _giorni(c, [due], "2023-08-15")
        _giorni(c, [tre], "2021-01-02")
        posti.metti(c, uno_, p["cucina"])
        posti.metti(c, due, p["bagno"])
        posti.metti(c, tre, p["piazza"])
        posti.metti_coordinate(c, p["casa"], 43.7, 11.2)
        elenco = {v["id"]: v for v in posti.riepilogo(c)}
    casa = elenco[p["casa"]]
    assert casa["scatti"] == 2 and casa["propri"] == 0
    assert (casa["dal"], casa["al"]) == ("2019-05-01", "2023-08-15")
    assert casa["copertina"] is not None
    assert casa["coordinate"]["da"] == "a_mano"
    assert elenco[p["cucina"]]["coordinate"]["da"] == "padre"
    assert elenco[p["cucina"]]["percorso"] == "Paese finto › Casa finta › Piano terra"
    assert elenco[p["paese"]]["scatti"] == 3 and elenco[p["paese"]]["profondita"] == 0
    assert elenco[p["piazza"]]["coordinate"] is None
    ordine = list(elenco)
    assert ordine.index(p["paese"]) < ordine.index(p["casa"]) < ordine.index(p["cucina"])


def test_unire_due_luoghi_sposta_scatti_e_figli(archivio_pieno):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        doppia = posti.crea(c, "Casa al mare", p["paese"])
        sotto_doppio = posti.crea(c, "piano terra", doppia)
        terrazza = posti.crea(c, "Terrazza", doppia)
        uno_, due, tre = _scatti(c, 3)
        posti.metti(c, uno_, doppia)
        posti.metti(c, due, sotto_doppio)
        posti.metti(c, tre, p["cucina"])
        posti.metti_coordinate(c, doppia, 40.0, 9.0)
        esito = posti.unisci(c, doppia, p["casa"])
        assert esito["scatti"] == 2
        assert posti.per_id(c, doppia)["stato"] == "cestino"
        assert posti.per_id(c, sotto_doppio)["stato"] == "cestino"
        assert posti.per_id(c, terrazza)["genitore_id"] == p["casa"]
        assert [m["posto_id"] for m in posti.di_scatto(c, due)] == [posti.per_id(c, p["cucina"])["genitore_id"]]
        assert [m["posto_id"] for m in posti.di_scatto(c, uno_)] == [p["casa"]]
        assert posti.per_id(c, p["casa"])["latitudine"] == 40.0
        with pytest.raises(OperazioneNonPermessa):
            posti.unisci(c, p["paese"], p["casa"])
        with pytest.raises(OperazioneNonPermessa):
            posti.unisci(c, p["casa"], p["casa"])


def test_la_pagina_nuova_e_le_sue_api(archivio_pieno, cliente):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        scatto = _scatti(c, 1)[0]
        posti.metti(c, scatto, p["cucina"])
        c.execute("UPDATE scatti SET giorno = '2024-02-03' WHERE id = ?", (scatto,))
    pagina = cliente.get("/luoghi")
    assert pagina.status_code == 200
    assert 'id="lu-dati"' in pagina.text and 'id="lu-elenco"' in pagina.text
    elenco = cliente.get("/api/luoghi/elenco").json()
    assert any(v["id"] == p["cucina"] and v["scatti"] == 1 for v in elenco["luoghi"])
    scheda = cliente.get(f"/api/luoghi/luogo/{p['casa']}").json()
    assert scheda["dal"] == "2024-02-03" and scheda["anni"] == [{"anno": "2024", "quanti": 1}]
    assert [f["nome"] for f in scheda["figli"]] == ["Piano terra", "Primo piano"]
    assert [a["nome"] for a in scheda["catena"]] == ["Paese finto"]
    unito = cliente.post("/api/luoghi/unisci", data={"da": p["bagno"], "verso": p["cucina"]}).json()
    assert unito["fatto"] and unito["percorso"].endswith("Cucina")
    assert cliente.post("/api/luoghi/unisci",
                        data={"da": p["casa"], "verso": p["cucina"]}).status_code >= 400


def test_ogni_luogo_ha_la_sua_pagina(archivio_pieno, cliente):
    from urllib.parse import parse_qs, urlsplit

    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        scatto = _scatti(c, 1)[0]
        posti.metti(c, scatto, p["cucina"])
        c.execute("UPDATE scatti SET giorno = '2024-02-03' WHERE id = ?", (scatto,))
    pagina = cliente.get(f"/luoghi/{p['casa']}").text
    assert "pagina pagina-luogo" in pagina and "Casa finta" in pagina
    assert f'href="/luoghi/{p["paese"]}"' in pagina, "la catena porta al luogo sopra"
    assert 'class="lu-tessera"' in pagina and "Primo piano" in pagina
    assert "‹ Tutti i luoghi" in pagina and "1 foto" in pagina
    assert 'data-azione="unisci"' in pagina and 'data-azione="dentro"' in pagina
    assert 'id="lg-dati"' in pagina
    galleria = [pezzo.split('"', 1)[0] for pezzo in pagina.split('href="/?')[1:]]
    assert galleria and all(parse_qs(urlsplit("/?" + g.replace("&amp;", "&")).query)["luogo"] == [str(p["casa"])]
                            for g in galleria)
    assert cliente.get("/luoghi/999999", follow_redirects=False).headers["location"] == "/luoghi"


def test_la_lista_dei_luoghi_ha_solo_gli_album_e_niente_proposte(archivio_pieno, cliente):
    from officina.modello import nodi

    with archivio_pieno.scrittura() as c:
        _casa(c)
        nodi.crea(c, "Ramo finto")
    pagina = cliente.get("/luoghi").text
    assert "<h1 class=\"titolo-pagina\">Luoghi</h1>" in pagina
    assert 'class="lu-tessere" id="lu-elenco"' in pagina and "Nuovo luogo" in pagina
    for sparito in ("lu-senza", "lu-numeri", "lu-giornate", "Il prossimo passo", "Forse",
                    "Ancora senza luogo", "Scatti non ancora finiti"):
        assert sparito not in pagina, sparito
    assert cliente.get("/api/luoghi/senza-luogo").status_code == 404
    altro = pagina.index('id="lu-altro"')
    assert '<details class="lu-altro" id="lu-altro">' in pagina, "«Altro» parte chiuso"
    for frase in ("Collegamenti fatti da questa pagina", "Dov'è questo posto?",
                  "Vista ad albero", "Usa un albero che hai già come Luoghi"):
        assert pagina.index(frase) > altro, frase
    assert pagina.rindex('href="/tempo"') > altro


def test_i_luoghi_senza_punto_sulla_mappa_e_il_punto_da_una_foto(archivio_pieno, cliente):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        scatto = _scatti(c, 1)[0]
        c.execute("UPDATE scatti SET latitudine = 43.1, longitudine = 11.1 WHERE id = ?", (scatto,))
        posti.metti(c, scatto, p["piazza"])
    senza = {v["posto_id"]: v for v in cliente.get("/api/luoghi/senza-coordinate").json()["luoghi"]}
    assert set(senza) == {p["paese"], p["piazza"]}
    assert [f["scatto_id"] for f in senza[p["piazza"]]["foto"]] == [scatto]
    assert senza[p["paese"]]["foto"] == []
    assert cliente.post("/api/luoghi/coordinate", data={
        "nodo_id": p["piazza"], "scatto_id": scatto}).status_code == 200
    with archivio_pieno.lettura() as c:
        riga = posti.per_id(c, p["piazza"])
        assert (riga["latitudine"], riga["coordinate_da"]) == (43.1, "scatto")
    dopo = cliente.get("/api/luoghi/senza-coordinate").json()["luoghi"]
    assert [v["posto_id"] for v in dopo] == [p["paese"]]


def test_le_foto_del_luogo_a_pezzi_dalla_piu_recente(archivio_pieno, cliente):
    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        scatti = _scatti(c, 4)
        for scatto, giorno in zip(scatti, ["2020-01-01", "2024-01-01", None, "2022-01-01"],
                                  strict=True):
            c.execute("UPDATE scatti SET giorno = ? WHERE id = ?", (giorno, scatto))
        posti.metti(c, scatti[0], p["cucina"])
        posti.metti(c, scatti[0], p["camera"])
        for scatto in scatti[1:]:
            posti.metti(c, scatto, p["bagno"])
    indirizzo = f"/api/luoghi/luogo/{p['casa']}/foto"
    prime = cliente.get(indirizzo, params={"quante": 3}).json()
    assert [f["scatto_id"] for f in prime["foto"]] == [scatti[1], scatti[3], scatti[0]]
    assert prime["scatti"] == 4 and all(f["file_id"] for f in prime["foto"])
    assert {v["nome"]: v["scatti"] for v in prime["figli"]} == {"Piano terra": 4, "Primo piano": 1}
    resto = cliente.get(indirizzo, params={"da": 3, "quante": 3}).json()
    assert [f["scatto_id"] for f in resto["foto"]] == [scatti[2]]
    assert "La prima volta" in cliente.get(f"/luoghi/{p['casa']}/riassunto").text


def test_la_pagina_non_fa_una_lettura_per_ogni_luogo(archivio_pieno, cliente, monkeypatch):
    from contextlib import contextmanager

    from officina.archivio import accesso

    domande: list[str] = []
    vera = accesso.Archivio.lettura

    @contextmanager
    def spiata(archivio):
        with vera(archivio) as c:
            c.set_trace_callback(lambda testo: domande.append(testo) if "posti" in testo else None)
            try:
                yield c
            finally:
                c.set_trace_callback(None)

    monkeypatch.setattr(accesso.Archivio, "lettura", spiata)

    def letture(pagina) -> int:
        domande.clear()
        assert cliente.get(pagina).status_code == 200
        return len(domande)

    with archivio_pieno.scrittura() as c:
        p = _casa(c)
        posti.metti(c, _scatti(c, 1)[0], p["cucina"])
    pagine = ["/luoghi", "/api/luoghi/senza-coordinate", f"/luoghi/{p['casa']}",
              f"/api/luoghi/luogo/{p['casa']}/foto"]
    for x in pagine:
        letture(x)
    with archivio_pieno.scrittura() as c:
        posti.rinomina(c, p["cucina"], "Cucina grande")
    prima = [letture(x) for x in pagine]
    with archivio_pieno.scrittura() as c:
        for numero in range(60):
            posti.crea(c, f"Stanza {numero}", p["casa"])
            posti.crea(c, f"Paese {numero}")
    assert [letture(x) for x in pagine] == prima
    assert max(prima) > 0
