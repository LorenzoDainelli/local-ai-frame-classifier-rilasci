from __future__ import annotations

import os

import pytest

from officina.archivio.database import tutti, uno
from officina.modello import etichette, nodi, sagome
from officina.web import seguire_sagome
from prove.test_ritocco_lavoro import _file_di
from prove.test_ritocco_video import apri, cartella, importato, sam3, turno_pulito  # noqa: F401
from prove.test_sagome_nel_browser import SCHERMI, _apri, _punto

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(autouse=True)
def seguitore_nuovo(monkeypatch):
    nuovo = seguire_sagome.SeguitoreDelleSagome()
    monkeypatch.setattr(seguire_sagome, "seguitore", nuovo)
    yield nuovo
    nuovo.lascia_tutto()
    nuovo.lavoro.aspetta_che_finisca(5.0)


@pytest.fixture
def pronto(importato):  # noqa: F811
    file_id = _file_di(importato, "giro.mp4")
    with importato.scrittura() as connessione:
        scatto_id = uno(connessione, "SELECT scatto_id FROM file_media WHERE id = ?",
                        file_id)["scatto_id"]
        nodo_id = nodi.crea(connessione, "cosa_finta")
        etichette.metti(connessione, scatto_id, nodo_id)
    return {"archivio": importato, "file_id": file_id, "scatto_id": scatto_id, "nodo": nodo_id}


def _righe(pronto) -> list[dict]:
    with pronto["archivio"].lettura() as connessione:
        return [dict(r) for r in tutti(
            connessione, "SELECT id, fotogramma, come, buona FROM sagome ORDER BY fotogramma")]


@pytest.mark.parametrize("larga,alta", SCHERMI)
def test_nel_video_un_clic_poi_l_ia_la_segue_e_si_corregge(apri, pronto, larga,  # noqa: F811
                                                           alta):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        tasto = pagina.locator('#apri-sagome')
        tasto.click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function(
            "() => document.querySelector('#sg-vista').width > 0")
        quanti = pagina.locator(".sg-fg").count()
        assert quanti >= 4
        assert pagina.locator(".sg-scheda").bounding_box()["height"] <= alta
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        assert pagina.locator(".sg-fg.utente").count() == 1
        pagina.locator(".sg-fg.sicura").last.click()
        pagina.wait_for_selector("#sg-non-buona:not([hidden])")
        assert not pagina.locator("#sg-togli").is_visible()
        pagina.locator("#sg-non-buona").click()
        pagina.wait_for_selector(".sg-fg.nonbuona.qui")
        pagina.keyboard.press("ArrowLeft")
        pagina.wait_for_selector(".sg-fg.qui.sicura")
        pagina.keyboard.press("b")
        x0, y0 = _punto(pagina, 0.6, 0.6)
        pagina.mouse.move(x0, y0)
        pagina.mouse.down()
        pagina.mouse.move(x0 + 20, y0 + 10, steps=5)
        pagina.mouse.up()
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            "() => document.querySelectorAll('.sg-fg.utente').length === 2")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 2}",
            timeout=30000)
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        pagina.wait_for_selector('#apri-sagome.con')
        assert not errori, errori
        browser.close()
    righe = _righe(pronto)
    assert len(righe) == quanti
    fatte = [r for r in righe if r["come"] != sagome.SEGUITA]
    assert len(fatte) == 2 and {r["come"] for r in fatte} <= {"clic", "misto"}


def test_se_il_seguito_si_rompe_la_pagina_fa_copiare_i_dettagli(apri, pronto):  # noqa: F811
    cliente = apri("Rotta")
    larga, alta = SCHERMI[0]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#apri-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        pagina.keyboard.press("b")
        x0, y0 = _punto(pagina, 0.4, 0.4)
        pagina.mouse.move(x0, y0)
        pagina.mouse.down()
        pagina.mouse.move(x0 + 30, y0 + 20, steps=5)
        pagina.mouse.up()
        pagina.keyboard.press("Enter")
        pagina.wait_for_selector("#sg-dettaglio:not([hidden])", timeout=30000)
        assert "Non sono riuscito a seguire" in pagina.locator("#sg-seguita").text_content()
        pagina.locator("#sg-dettaglio summary").click()
        passi = pagina.locator("#sg-passi").text_content()
        assert passi.startswith("Sagome nel video\nNon sono riuscito a seguire")
        assert "Guasto: ValueError" in passi and "segreta" not in passi
        assert pagina.locator("#sg-copia").is_visible()
        assert errori == []
        browser.close()


def test_a_video_pronto_non_resta_scritto_che_lo_sto_preparando(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        for _volta in range(2):
            pagina.locator('#apri-sagome').click()
            pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
            pagina.wait_for_timeout(300)
            assert "Preparo" not in pagina.locator("#sg-stato").text_content()
            pagina.keyboard.press("Escape")
            pagina.wait_for_selector("#sg-video", state="detached")
        assert not errori
        browser.close()


def test_la_rotella_ingrandisce_e_l_ingrandimento_resta_al_fotogramma_dopo(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#apri-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        prima = pagina.locator("#sg-foto").bounding_box()
        palco = pagina.locator("#sg-palco").bounding_box()
        pagina.mouse.move(prima["x"] + prima["width"] * 0.25, prima["y"] + prima["height"] * 0.5)
        for _volta in range(6):
            pagina.mouse.wheel(0, -120)
            pagina.wait_for_timeout(50)
        dopo = pagina.locator("#sg-foto").bounding_box()
        assert dopo["width"] > prima["width"] * 2
        sotto = pagina.evaluate("""([x, y]) => {
            const q = document.getElementById('sg-quadro').getBoundingClientRect();
            return [(x - q.left) / q.width, (y - q.top) / q.height];
        }""", [prima["x"] + prima["width"] * 0.25, prima["y"] + prima["height"] * 0.5])
        assert abs(sotto[0] - 0.25) < 0.02 and abs(sotto[1] - 0.5) < 0.02
        scorri = pagina.evaluate("() => [document.getElementById('sg-palco').scrollLeft, document.getElementById('sg-palco').scrollTop]")
        assert scorri[0] > 0
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_timeout(400)
        assert abs(pagina.locator("#sg-foto").bounding_box()["width"] - dopo["width"]) < 2
        ancora = pagina.evaluate("() => [document.getElementById('sg-palco').scrollLeft, document.getElementById('sg-palco').scrollTop]")
        assert abs(ancora[0] - scorri[0]) < 2 and abs(ancora[1] - scorri[1]) < 2
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector("#sg-video", state="detached")
        pagina.locator('#apri-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_timeout(300)
        assert abs(pagina.locator("#sg-foto").bounding_box()["width"] - dopo["width"]) < 2
        pagina.mouse.move(prima["x"] + prima["width"] * 0.3, prima["y"] + prima["height"] * 0.5)
        for _volta in range(30):
            pagina.mouse.wheel(0, 240)
            pagina.wait_for_timeout(20)
        assert abs(pagina.locator("#sg-foto").bounding_box()["width"] - prima["width"]) < 2
        assert palco["width"] > 0
        assert not errori
        browser.close()


def test_i_tasti_laterali_del_mouse_scorrono_i_fotogrammi(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#apri-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.getElementById('sg-quadro').dataset.mostrato !== undefined")
        partenza = int(pagina.locator("#sg-quadro").get_attribute("data-mostrato"))
        laterale = """(quale) => {
            for (const tipo of ["mousedown", "mouseup"]) {
                const evento = new MouseEvent(tipo, { button: quale, bubbles: true, cancelable: true });
                document.body.dispatchEvent(evento);
                if (!evento.defaultPrevented) return false;
            }
            return true;
        }"""
        assert pagina.evaluate(laterale, 4)
        pagina.wait_for_function(f"() => document.getElementById('sg-quadro').dataset.mostrato === '{partenza + 1}'")
        assert pagina.evaluate(laterale, 3)
        pagina.wait_for_function(f"() => document.getElementById('sg-quadro').dataset.mostrato === '{partenza}'")
        assert pagina.url.startswith("http://prova/officina")
        assert not errori
        browser.close()


def test_il_riquadro_ha_la_forma_del_video_prima_del_fotogramma_e_i_vicini_arrivano_prima(
        apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        fermi = []
        chieste = []
        pagina.on("request", lambda r: chieste.append(r.url) if "/fotogramma/" in r.url else None)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.route("**/fotogramma/**", lambda route: fermi.append(route))
        pagina.locator('#apri-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        dati = pagina.evaluate(
            f"() => fetch('/api/sagome/video/{pronto['file_id']}/pronto').then((r) => r.json())")
        pagina.wait_for_function("() => document.getElementById('sg-foto').clientWidth > 0")
        riquadro = pagina.evaluate(
            "() => { const f = document.getElementById('sg-foto');"
            " return [f.clientWidth, f.clientHeight, f.naturalWidth]; }")
        assert riquadro[2] == 0
        assert abs(riquadro[0] / riquadro[1] - dati["larghezza"] / dati["altezza"]) < 0.02
        pagina.unroute("**/fotogramma/**")
        for route in fermi:
            route.fallback()
        pagina.wait_for_function(
            "() => document.getElementById('sg-quadro').dataset.mostrato !== undefined")
        qui = int(pagina.locator("#sg-quadro").get_attribute("data-mostrato"))
        pagina.wait_for_function(
            f"() => performance.getEntriesByType('resource').some((e) =>"
            f" e.name.includes('numero={qui + 1}&'))", timeout=5000)
        assert any(f"numero={qui + 1}&" in u for u in chieste)
        assert not errori
        browser.close()


def test_si_segue_a_blocchi_e_il_resto_parte_da_solo(apri, pronto, monkeypatch):  # noqa: F811
    from officina.ritocco import segui

    monkeypatch.setattr(segui, "BLOCCO", 1)
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#apri-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        quanti = pagina.locator(".sg-fg").count()
        assert quanti >= 4
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        pagina.keyboard.press("Enter")
        pagina.wait_for_selector("#sg-segui-tutto:not([hidden]):not([disabled])", timeout=30000)
        assert "sicura" in pagina.locator(".sg-fg").nth(1).get_attribute("class")
        assert "sicura" not in pagina.locator(".sg-fg").nth(quanti - 1).get_attribute("class")
        assert pagina.locator("#sg-segui").text_content() == "Segui ancora"
        assert "partono da soli" in pagina.locator("#sg-seguita").text_content()
        pagina.locator(".sg-fg").nth(2).click()
        pagina.wait_for_function(
            "() => document.querySelectorAll('.sg-fg')[2].classList.contains('sicura')",
            timeout=30000)
        pagina.wait_for_selector("#sg-segui-tutto:not([disabled])")
        pagina.locator("#sg-segui-tutto").click()
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        pagina.wait_for_selector("#sg-segui-tutto", state="hidden")
        assert pagina.locator("#sg-segui").text_content() == "Segui di nuovo"
        assert errori == []
        browser.close()


def _apri_le_sagome(pagina, pronto):
    pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
    pagina.locator('#apri-sagome').click()
    pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
    pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
    pagina.wait_for_function("() => document.getElementById('sg-quadro').dataset.mostrato !== undefined")
    return int(pagina.locator("#sg-quadro").get_attribute("data-mostrato"))


def _aspetta_fatto(pagina):
    pagina.wait_for_function(
        "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")


def test_shift_clic_fa_un_pezzo_staccato_e_cambiando_fotogramma_si_salva_da_sola(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        partenza = _apri_le_sagome(pagina, pronto)
        pagina.mouse.click(*_punto(pagina, 0.15, 0.3))
        _aspetta_fatto(pagina)
        pagina.evaluate("() => { document.querySelector('#sg-stato').textContent = ''; }")
        pagina.keyboard.down("Shift")
        pagina.mouse.click(*_punto(pagina, 0.85, 0.3))
        pagina.keyboard.up("Shift")
        _aspetta_fatto(pagina)
        pagina.keyboard.press("b")
        x0, y0 = _punto(pagina, 0.5, 0.85)
        pagina.mouse.move(x0, y0)
        pagina.mouse.down()
        pagina.mouse.move(x0 + 20, y0 + 5, steps=5)
        pagina.mouse.up()
        assert not _righe(pronto)
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function(
            f"() => document.getElementById('sg-quadro').dataset.mostrato === '{partenza + 1}'")
        pagina.wait_for_selector(".sg-fg.utente")
        assert pagina.locator(".sg-fg.utente").count() == 1
        assert not errori, errori
        browser.close()
    with pronto["archivio"].lettura() as connessione:
        riga = dict(uno(connessione, "SELECT fotogramma, x, y, w, h, come FROM sagome WHERE come != ?",
                        sagome.SEGUITA))
    assert riga["fotogramma"] == partenza
    assert riga["come"] == "misto"
    assert riga["x"] < 0.25
    assert riga["x"] + riga["w"] > 0.75
    assert riga["y"] + riga["h"] > 0.8


def test_salva_subito_dopo_il_clic_aspetta_sam(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        _apri_le_sagome(pagina, pronto)
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.keyboard.press("Enter")
        pagina.wait_for_selector(".sg-fg.utente")
        assert "vuota" not in pagina.locator("#sg-stato").text_content()
        assert not errori, errori
        browser.close()
    fatte = [r for r in _righe(pronto) if r["come"] != sagome.SEGUITA]
    assert [r["come"] for r in fatte] == ["clic"]


def test_chiudendo_la_sagoma_si_salva_da_sola(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        _apri_le_sagome(pagina, pronto)
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        assert not errori, errori
        browser.close()
    fatte = [r for r in _righe(pronto) if r["come"] != sagome.SEGUITA]
    assert [r["come"] for r in fatte] == ["clic"]


def _controllate(pronto) -> dict[int, tuple[int, int]]:
    with pronto["archivio"].lettura() as connessione:
        return {r["fotogramma"]: (r["controllata"], r["buona"]) for r in tutti(
            connessione, "SELECT fotogramma, controllata, buona FROM sagome WHERE come = ?",
            sagome.SEGUITA)}


def test_andando_avanti_senza_toccare_anche_quella_vista_di_corsa_diventa_buona(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        _apri_le_sagome(pagina, pronto)
        quanti = pagina.locator(".sg-fg").count()
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        _aspetta_fatto(pagina)
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        pagina.locator(".sg-fg.sicura").first.click()
        pagina.wait_for_function("() => document.getElementById('sg-quadro').dataset.mostrato === '1'")
        pagina.wait_for_timeout(400)
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function("() => document.getElementById('sg-quadro').dataset.mostrato === '2'")
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function("() => document.getElementById('sg-quadro').dataset.mostrato === '3'")
        pagina.wait_for_timeout(400)
        pagina.mouse.click(*_punto(pagina, 0.6, 0.6))
        pagina.keyboard.press("ArrowLeft")
        pagina.wait_for_function("() => document.getElementById('sg-quadro').dataset.mostrato === '2'")
        pagina.wait_for_function("() => document.querySelectorAll('.sg-fg.utente').length === 2")
        assert not errori, errori
        browser.close()
    controllate = _controllate(pronto)
    assert controllate[1] == (1, 1)
    assert controllate[2] == (1, 1)
    assert 3 not in controllate


@pytest.mark.parametrize("larga,alta", [(1280, 720), (1100, 560), (960, 540)])
def test_sul_portatile_niente_si_schiaccia_e_i_tasti_non_vanno_a_capo(apri, pronto, larga,  # noqa: F811
                                                                      alta):
    with pronto["archivio"].scrittura() as connessione:
        for nome in ("seconda_cosa_dal_nome_lungo", "terza_cosa_dal_nome_lungo"):
            etichette.metti(connessione, pronto["scatto_id"], nodi.crea(connessione, nome))
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        _apri_le_sagome(pagina, pronto)
        pagina.locator('button[data-strumento="contorno"]').click()
        misure = pagina.evaluate("""() => ({
            schiacciati: [...document.querySelectorAll('.sg-lato > *, .sg-disegno > *')]
                .filter(e => e.getBoundingClientRect().height + 1 < e.scrollHeight).length,
            a_capo: [...document.querySelectorAll('.sg-video-riga button')]
                .filter(b => b.offsetParent && b.scrollHeight > b.clientHeight + 1).map(b => b.textContent),
            aiuto: document.getElementById('sg-aiuto').textContent.length})""")
        assert misure["aiuto"] > 0
        assert misure["schiacciati"] == 0
        assert misure["a_capo"] == []
        assert not errori
        browser.close()


def test_mentre_l_ia_segue_la_striscia_resta_dove_l_hai_scorsa(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        _apri_le_sagome(pagina, pronto)
        quanti = pagina.locator(".sg-fg").count()
        pagina.add_style_tag(content=".sg-fg { flex: 0 0 600px; }")
        striscia = "document.getElementById('sg-striscia')"
        pagina.wait_for_function(f"() => {striscia}.scrollWidth > {striscia}.clientWidth + 600")
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        _aspetta_fatto(pagina)
        fine = pagina.evaluate(f"() => {{ const s = {striscia}; s.scrollLeft = s.scrollWidth; return s.scrollLeft; }}")
        assert fine > 600
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        assert pagina.evaluate(f"() => {striscia}.scrollLeft") == fine
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function("() => document.getElementById('sg-quadro').dataset.mostrato === '1'")
        assert pagina.evaluate(f"() => {striscia}.scrollLeft") < fine
        assert not errori, errori
        browser.close()


def test_aggiungi_un_altro_uguale_dalla_pagina(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        _apri_le_sagome(pagina, pronto)
        quanti = pagina.locator(".sg-fg").count()
        pagina.mouse.click(*_punto(pagina, 0.2, 0.3))
        _aspetta_fatto(pagina)
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        prima = _aree(pronto)
        tasto = pagina.locator("#sg-aggiungi")
        tasto.click()
        assert tasto.text_content() == "Annulla l'aggiunta"
        pagina.keyboard.press("Escape")
        assert tasto.text_content() == "Aggiungi un altro uguale"
        assert pagina.locator(".sg-velo").count() == 1
        tasto.click()
        pagina.mouse.click(*_punto(pagina, 0.7, 0.7))
        _aspetta_fatto(pagina)
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            "() => document.getElementById('sg-seguita').textContent.startsWith('Altro uguale aggiunto')",
            timeout=30000)
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.dubbia').length === {quanti - 1}")
        assert pagina.locator(".sg-fg.utente").count() == 1
        assert tasto.text_content() == "Aggiungi un altro uguale"
        assert not errori, errori
        browser.close()
    dopo = _aree(pronto)
    assert set(dopo) == set(prima)
    assert all(dopo[f] > prima[f] for f in dopo)


@pytest.mark.parametrize("larga,alta", SCHERMI)
def test_l_altro_uguale_lascia_i_non_c_e_e_dice_dove_guardare(
        apri, pronto, larga, alta):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        _apri_le_sagome(pagina, pronto)
        quanti = pagina.locator(".sg-fg").count()
        pagina.mouse.click(*_punto(pagina, 0.2, 0.3))
        _aspetta_fatto(pagina)
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        with pronto["archivio"].scrittura() as connessione:
            for f in (quanti - 2, quanti - 1):
                sagome.segna_assente(connessione, scatto_id=pronto["scatto_id"],
                                     file_id=pronto["file_id"], nodo_id=pronto["nodo"],
                                     fotogramma=f)
        avviso = pagina.locator("#sg-riga-guarda")
        assert not avviso.is_visible()
        pagina.locator("#sg-aggiungi").click()
        pagina.mouse.click(*_punto(pagina, 0.7, 0.7))
        _aspetta_fatto(pagina)
        pagina.keyboard.press("Enter")
        avviso.wait_for(state="visible", timeout=30000)
        assert (f"in 2 fotogrammi: {quanti - 1}, {quanti}." in
                pagina.locator("#sg-da-guardare").text_content())
        if os.environ.get("FOTO_DELLA_PROVA"):
            pagina.screenshot(path=f"{os.environ['FOTO_DELLA_PROVA']}_{larga}.png")
        pagina.locator("#sg-guarda").click()
        pagina.wait_for_function(
            f"() => document.getElementById('sg-qui').textContent.includes('{quanti - 1} di')")
        assert pagina.locator("#sg-non-ce").text_content() == "C'è"
        assert f"nel fotogramma {quanti}." in pagina.locator("#sg-da-guardare").text_content()
        pagina.locator("#sg-guarda").click()
        avviso.wait_for(state="hidden")
        assert not errori, errori
        browser.close()
    with pronto["archivio"].lettura() as connessione:
        assert set(sagome.assenti(connessione, pronto["file_id"], pronto["nodo"])) == {
            quanti - 2, quanti - 1}


def _aree(pronto) -> dict[int, float]:
    with pronto["archivio"].lettura() as connessione:
        return {r["fotogramma"]: r["area"] for r in tutti(
            connessione, "SELECT fotogramma, area FROM sagome")}


DECODIFICA_LENTA = """
const vera = HTMLImageElement.prototype.decode;
HTMLImageElement.prototype.decode = function () {
    return vera.call(this).then(() => new Promise((via) => setTimeout(via, 400)));
};
"""


def test_chi_chiude_o_si_sposta_in_fretta_non_legge_immagini_buttate(apri, pronto):  # noqa: F811
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, 1440, 900)
        pagina.add_init_script(DECODIFICA_LENTA)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#apri-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        pagina.keyboard.press("Enter")
        quanti = pagina.locator(".sg-fg").count()
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        for attesa in (30, 120, 250, 60):
            pagina.keyboard.press("ArrowRight")
            pagina.wait_for_timeout(attesa)
        for attesa in (50, 150, 250, 350, 450, 600):
            pagina.keyboard.press("Escape")
            pagina.wait_for_selector(".sg-velo", state="detached")
            pagina.wait_for_timeout(500)
            pagina.locator('#apri-sagome.con').click()
            pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
            pagina.wait_for_timeout(attesa)
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        pagina.wait_for_timeout(900)
        assert not errori, errori
        browser.close()
