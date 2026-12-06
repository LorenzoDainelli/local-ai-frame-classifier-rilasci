from __future__ import annotations

import time

import pytest

from officina.archivio.database import tutti
from officina.modello import etichette, frasi, nodi
from officina.parole import a_parole
from prove import test_sagome_insieme_nel_browser as insieme
from prove.test_sagome_nel_browser import SCHERMI, _apri, _pennellata

sync_api = pytest.importorskip("playwright.sync_api")

apri = insieme.apri
cartella = insieme.cartella
importato = insieme.importato
pronto = insieme.pronto
sam3 = insieme.sam3
seguitore_nuovo = insieme.seguitore_nuovo
turno_pulito = insieme.turno_pulito

ISTANTI = [300, 900, 1500]


@pytest.fixture
def idea(pronto):
    with pronto["archivio"].scrittura() as connessione:
        idea_id = nodi.crea(connessione, "nodo_idea")
        frasi.aggiungi(connessione, idea_id, "frase finta")
        frasi.conta_le_volte(connessione, idea_id, True)
        figli = {}
        for nome, volte in (("nodo_due", "2"), ("nodo_tre", "3"), ("nodo_tanti", "4 o più")):
            figli[volte] = nodi.crea(connessione, nome, idea_id)
            frasi.metti_le_volte(connessione, figli[volte], volte)
        etichette.metti(connessione, pronto["scatto_id"], idea_id)
        proposto = nodi.crea(connessione, "nodo_proposto")
        frasi.aggiungi(connessione, proposto, "altra frase finta")
    return {"id": idea_id, "figli": figli, "proposto": proposto}


@pytest.fixture
def finta_ia(idea, monkeypatch):
    def proposta(connessione, cartella, scatto_id, nodo_id, file_id=None, video=False):
        dati = frasi.del_nodo(connessione, nodo_id)
        fuori = {"nodo_id": nodo_id, "frasi": len(dati["si"]), "frasi_contro": len(dati["no"]),
                 "conta_le_volte": dati["conta_le_volte"], "figli": dati["figli"],
                 "risposta": None, "stato": "pronta", "propone": True, "incerta": True,
                 "simile": 0.08, "soglia": 0.055, "imparata": False, "risposte": 0,
                 "frase": "frase finta", "frase_contro": None, "contro": None}
        if dati["conta_le_volte"] and video:
            fuori["persone"] = 2
            fuori["volte"] = {"stato": "contate", "volte": 3, "istanti_ms": ISTANTI,
                              "sicuro": False, "dubbi": ["quasi_salti"],
                              "figlio": idea["figli"]["3"], "salto": 0.04}
        return fuori

    def dello_scatto(connessione, cartella, scatto_id, escludi):
        if idea["proposto"] in escludi:
            return []
        return [{"nodo_id": idea["proposto"], "nome": "nodo_proposto", "propone": True,
                 "incerta": True, "imparata": False, "frase": "altra frase finta",
                 "simile": 0.07, "soglia": 0.055, "risposte": 0, "frase_contro": None,
                 "contro": None}]

    monkeypatch.setattr(a_parole, "mancanti", lambda *a, **k: {"nome": None, "versione": "", "frasi": []})
    monkeypatch.setattr(a_parole, "proposta", proposta)
    monkeypatch.setattr(a_parole, "proposte_dello_scatto", dello_scatto)


def _risposte(pronto):
    with pronto["archivio"].lettura() as connessione:
        return [dict(r) for r in tutti(connessione, "SELECT * FROM risposte_a_parole ORDER BY id")]


@pytest.mark.parametrize("larga,alta", SCHERMI)
def test_sagome_e_parole_nel_video(apri, pronto, idea, finta_ia, larga, alta):
    cliente = apri("Lentissimo")
    primo, secondo = pronto["nodi"]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pallino = pagina.locator("#pallino-sagome")
        pallino.wait_for()
        riquadro = pagina.locator('.et-parte[data-parte="0"]').bounding_box()
        punto = pallino.bounding_box()
        assert punto["x"] + punto["width"] > riquadro["x"] + riquadro["width"] - 30
        assert punto["y"] < riquadro["y"] + 20
        pagina.keyboard.press("i")
        pagina.wait_for_selector(".sg-pannello #sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")

        scheda = pagina.locator(".sg-scheda").bounding_box()
        sinistra = pagina.locator(".sg-sinistra").bounding_box()
        assert scheda["width"] <= larga and scheda["height"] <= alta
        assert 0.6 < sinistra["width"] / scheda["width"] < 0.7
        assert pagina.locator(".sg-riga-nodo").count() == 3
        assert pagina.locator(f'[data-sg="modo"][data-sg-nodo="{idea["id"]}"][data-modo="parole"]'
                              ).get_attribute("aria-pressed") == "true"
        assert pagina.locator(f'[data-sg="modo"][data-sg-nodo="{primo}"][data-modo="sagoma"]'
                              ).get_attribute("aria-pressed") == "true"

        pagina.locator(f'[data-sg="attiva-nodo"][data-sg-nodo="{idea["id"]}"]').click()
        pagina.wait_for_selector("#sg-parole:not([hidden]) .sg-proposta")
        assert pagina.locator("#sg-disegno").is_hidden()
        proposta = pagina.locator(".sg-proposta").text_content()
        assert "nodo_idea › nodo_tre" in proposta and "3 volte contate" in proposta
        testo = pagina.locator("#sg-parole").text_content()
        assert "Nel video ci sono 2 persone" in testo
        assert "1 frase, 0 «Non è…» · si cambiano nell'Albero" in testo
        assert pagina.locator(".sg-fg.segno").count() == 3
        assert pagina.locator(".sg-segno").all_text_contents() == ["1ª · 0:00", "2ª · 0:01", "3ª · 0:02"]
        assert [b.text_content() for b in pagina.locator(".sg-risposte button").all()] == [
            "Sì 3", "Sono 2", "Sono 4"]
        alto = pagina.locator(".sg-lato").evaluate("el => el.scrollHeight <= el.clientHeight + 1")
        assert alto

        segni_prima = pagina.evaluate(
            "() => [...document.querySelectorAll('.sg-fg.segno')].map((c) => Number(c.dataset.fg))")
        cella = pagina.locator(f'.sg-fg[data-fg="{segni_prima[1]}"]').bounding_box()
        dopo = pagina.locator(f'.sg-fg[data-fg="{segni_prima[1] + 2}"]').bounding_box()
        pagina.mouse.move(cella["x"] + cella["width"] / 2, cella["y"] + cella["height"] / 2)
        pagina.mouse.down()
        pagina.mouse.move(dopo["x"] + dopo["width"] / 2, dopo["y"] + dopo["height"] / 2, steps=6)
        pagina.mouse.up()
        pagina.wait_for_function(
            "f => document.querySelector(`.sg-fg[data-fg='${f}']`).classList.contains('segno')",
            arg=segni_prima[1] + 2)
        assert pagina.locator(".sg-fg.segno").count() == 3

        pagina.locator(".sg-risposte button", has_text="Sì 3").click()
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Grazie')")
        pagina.wait_for_selector(".sg-proposti .sg-proposto")
        pagina.locator('[data-sg="proposto"][data-giusta="0"]').click()
        pagina.locator(f"#sg-perche-p{idea['proposto']}").fill("perche finto")
        pagina.locator('[data-sg="proposto"][data-giusta="0"]').click()
        pagina.wait_for_selector(".sg-proposto", state="detached")

        pagina.locator(f'[data-sg="modo"][data-sg-nodo="{secondo}"][data-modo="sagoma"]').click()
        pagina.wait_for_selector("#sg-disegno:not([hidden])")
        assert pagina.locator("#sg-nome").text_content() == "altra_finta"
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        pagina.wait_for_selector(f'[data-pmio="{idea["figli"]["3"]}"]', state="attached")
        assert not errori, errori
        browser.close()

    giusta, contro = _risposte(pronto)
    assert giusta["nodo_id"] == idea["id"] and giusta["giusta"] == 1
    assert giusta["volte_ia"] == 3 and giusta["volte_giuste"] == 3
    segni = sorted(int(t) for t in giusta["segni"].strip("[]").split(","))
    assert len(segni) == 3 and segni[0] < 400 and 1000 < segni[1] < 1300
    assert contro["nodo_id"] == idea["proposto"] and contro["giusta"] == 0
    with pronto["archivio"].lettura() as connessione:
        assert [f["testo"] for f in frasi.del_nodo(connessione, idea["proposto"])["no"]] == ["perche finto"]
    assert idea["figli"]["3"] in _messi(pronto)


def _messi(pronto) -> set[int]:
    fine = time.monotonic() + 10
    while True:
        with pronto["archivio"].lettura() as connessione:
            messi = {r["nodo_id"] for r in tutti(connessione,
                                                 "SELECT nodo_id FROM etichette WHERE scatto_id = ?",
                                                 pronto["scatto_id"])}
        if len(messi) > 3 or time.monotonic() > fine:
            return messi
        time.sleep(0.1)


def _qualcosa_sulla_tela(pagina) -> bool:
    return pagina.evaluate(
        "() => { const v = document.querySelector('#sg-vista');"
        " return v.getContext('2d').getImageData(0, 0, v.width, v.height).data"
        ".some((x, i) => i % 4 === 3 && x > 0); }")


def test_a_parole_la_tela_e_ferma_con_la_sagoma_si_disegna(apri, pronto, idea, finta_ia):
    cliente = apri("Lentissimo")
    primo, _ = pronto["nodi"]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, 1920, 1080)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator("#pallino-sagome").click()
        pagina.wait_for_selector(".sg-pannello #sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        pagina.locator(f'[data-sg="modo"][data-sg-nodo="{primo}"][data-modo="parole"]').click()
        pagina.wait_for_selector("#sg-parole:not([hidden]) .sg-proposta")
        assert pagina.locator("#sg-salva").is_hidden()
        assert pagina.locator(".sg-risposte button").all_text_contents() == ["Sì, c'è"]
        pagina.keyboard.press("b")
        _pennellata(pagina, (0.3, 0.3), (0.4, 0.4))
        assert not _qualcosa_sulla_tela(pagina)
        pagina.locator(f'[data-sg="modo"][data-sg-nodo="{primo}"][data-modo="sagoma"]').click()
        pagina.wait_for_selector("#sg-disegno:not([hidden])")
        assert pagina.locator("#sg-salva").is_visible()
        pagina.keyboard.press("b")
        _pennellata(pagina, (0.3, 0.3), (0.4, 0.4))
        assert _qualcosa_sulla_tela(pagina)
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        assert not errori, errori
        browser.close()
