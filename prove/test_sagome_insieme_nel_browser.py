from __future__ import annotations

import pytest

from officina.archivio.database import tutti, uno
from officina.modello import etichette, nodi, sagome
from officina.web import seguire_sagome
from prove import sceglitore_finto
from prove import test_ritocco_video as nel_video
from prove.test_ritocco_lavoro import _file_di
from prove.test_sagome_nel_browser import SCHERMI, _apri, _punto

sync_api = pytest.importorskip("playwright.sync_api")

apri = nel_video.apri
cartella = nel_video.cartella
importato = nel_video.importato
sam3 = nel_video.sam3
turno_pulito = nel_video.turno_pulito


@pytest.fixture(autouse=True)
def seguitore_nuovo(monkeypatch):
    nuovo = seguire_sagome.SeguitoreDelleSagome()
    monkeypatch.setattr(seguire_sagome, "seguitore", nuovo)
    yield nuovo
    nuovo.lascia_tutto()
    nuovo.lavoro.aspetta_che_finisca(5.0)


@pytest.fixture
def pronto(importato):
    file_id = _file_di(importato, "giro.mp4")
    with importato.scrittura() as connessione:
        scatto_id = uno(connessione, "SELECT scatto_id FROM file_media WHERE id = ?",
                        file_id)["scatto_id"]
        coppia = []
        for nome in ("cosa_finta", "altra_finta"):
            nodo_id = nodi.crea(connessione, nome)
            etichette.metti(connessione, scatto_id, nodo_id)
            coppia.append(nodo_id)
    return {"archivio": importato, "file_id": file_id, "scatto_id": scatto_id, "nodi": coppia}


def _tinta(pagina, selettore: str) -> str:
    return pagina.locator(selettore).evaluate(
        "el => getComputedStyle(el).getPropertyValue('--sg-tinta').trim()")


def _tono(pagina, nome: str) -> str:
    return pagina.evaluate(
        "n => getComputedStyle(document.documentElement).getPropertyValue(n).trim()", nome)


def _nome_della_tinta(pagina, nodo: int) -> str:
    scritta = pagina.locator(f'.sg-riga-nodo:has([data-sg-nodo="{nodo}"])').evaluate(
        "el => el.style.getPropertyValue('--sg-tinta')")
    return scritta.strip()[4:-1]


def _vista_ha_il_colore(pagina, nome: str) -> bool:
    return pagina.evaluate(
        """nome => {
            const v = document.querySelector('#sg-vista');
            const voluto = getComputedStyle(document.documentElement).getPropertyValue(nome).trim();
            const [r, g, b] = [1, 3, 5].map((i) => parseInt(voluto.slice(i, i + 2), 16));
            const d = v.getContext('2d').getImageData(0, 0, v.width, v.height).data;
            for (let i = 0; i < d.length; i += 4) {
                if (d[i + 3] < 20) continue;
                if (Math.abs(d[i] - r) < 24 && Math.abs(d[i + 1] - g) < 24
                    && Math.abs(d[i + 2] - b) < 24) return true;
            }
            return false;
        }""", nome)


@pytest.mark.parametrize("larga,alta", SCHERMI)
def test_piu_nodi_si_disegnano_e_segui_segue_solo_quello_scelto(apri, pronto, sam3, larga, alta):
    cliente = apri("Lentissimo")
    primo, secondo = pronto["nodi"]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        quanti = pagina.locator(".sg-fg").count()
        pagina.locator(f'[data-sg="attiva-nodo"][data-sg-nodo="{primo}"]').click()
        pagina.wait_for_selector(f'.sg-riga-nodo.attivo [data-sg-nodo="{primo}"]')
        assert pagina.locator("#sg-piu").count() == 0
        assert pagina.locator(".sg-riga-nodo").count() == 2
        assert pagina.locator("#sg-segui").text_content() == "Segui"
        assert pagina.locator("#sg-segui").is_disabled()
        assert pagina.locator(".sg-scheda").bounding_box()["height"] <= alta
        tinta_primo = _nome_della_tinta(pagina, primo)
        tinta_secondo = _nome_della_tinta(pagina, secondo)

        pagina.mouse.click(*_punto(pagina, 0.2, 0.45))
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        assert _vista_ha_il_colore(pagina, tinta_primo)

        assert not pagina.locator("#sg-segui").is_disabled()
        pagina.locator(f'[data-sg="attiva-nodo"][data-sg-nodo="{secondo}"]').click()
        pagina.wait_for_selector(f'.sg-riga-nodo.attivo [data-sg-nodo="{secondo}"]')
        assert pagina.locator("#sg-nome").text_content() == "altra_finta"
        assert "Ora disegni la sagoma di altra_finta" in pagina.locator("#sg-stato").text_content()
        tinte = {_tinta(pagina, f'.sg-riga-nodo:has([data-sg-nodo="{n}"])') for n in (primo, secondo)}
        assert tinte == {_tono(pagina, "--sagoma"), _tono(pagina, "--sagoma-2")}
        assert _tinta(pagina, "#sg-video") == _tono(pagina, tinta_secondo)
        assert pagina.locator("#sg-video").get_attribute("data-insieme") is not None
        assert _vista_ha_il_colore(pagina, tinta_primo)

        pagina.mouse.click(*_punto(pagina, 0.75, 0.45))
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        assert _vista_ha_il_colore(pagina, tinta_secondo)
        assert "altra_finta" in pagina.locator("#sg-segui").get_attribute("title")
        assert pagina.locator(f'[data-sg-stato="{secondo}"]').text_content() == "disegnata"
        assert pagina.locator(f'[data-sg-stato="{primo}"]').text_content() == "disegnata"
        with pronto["archivio"].lettura() as connessione:
            salvate = [dict(r) for r in tutti(connessione, "SELECT nodo_id, come FROM sagome")]
        assert [r["nodo_id"] for r in salvate] == [primo]
        assert salvate[0]["come"] != sagome.SEGUITA

        pagina.locator("#sg-segui").click()
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=60000)
        assert pagina.locator(".sg-fg.utente").count() == 1
        pagina.wait_for_function(
            f"() => document.querySelector('[data-sg-stato=\"{secondo}\"]').textContent === 'seguita'")
        assert pagina.locator(f'[data-sg-stato="{primo}"]').text_content() == "disegnata"
        assert len(_fotogrammi_di(pronto, primo)) == 1
        assert len(_fotogrammi_di(pronto, secondo)) == quanti

        pagina.locator(f'[data-sg="attiva-nodo"][data-sg-nodo="{primo}"]').click()
        pagina.wait_for_selector(f'.sg-riga-nodo.attivo [data-sg-nodo="{primo}"]')
        pagina.wait_for_function("() => !document.querySelector('#sg-segui').disabled")
        pagina.locator("#sg-segui").click()
        pagina.wait_for_function(
            "() => [...document.querySelectorAll('[data-sg-stato]')]"
            ".every((v) => v.textContent === 'seguita')", timeout=60000)

        pagina.locator(f'[data-sg="attiva-nodo"][data-sg-nodo="{primo}"]').click()
        pagina.wait_for_selector(f'.sg-riga-nodo.attivo [data-sg-nodo="{primo}"]')
        assert pagina.locator("#sg-nome").text_content() == "cosa_finta"
        assert pagina.locator("#sg-qui").text_content().startswith("cosa_finta · ")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}")
        pagina.locator(".sg-fg.sicura").last.click()
        pagina.wait_for_selector("#sg-non-buona:not([hidden])")
        pagina.locator("#sg-non-buona").click()
        pagina.wait_for_selector(".sg-fg.nonbuona.qui")
        assert _vista_ha_il_colore(pagina, tinta_secondo)
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        pagina.wait_for_selector('#pallino-sagome.con')
        assert not errori, errori
        browser.close()
    with pronto["archivio"].lettura() as connessione:
        righe = [dict(r) for r in tutti(
            connessione, "SELECT nodo_id, come, buona FROM sagome ORDER BY nodo_id, fotogramma")]
    for nodo in (primo, secondo):
        sue = [r for r in righe if r["nodo_id"] == nodo]
        assert len(sue) == quanti
        assert len([r for r in sue if r["come"] != sagome.SEGUITA]) == 1
    assert [r["nodo_id"] for r in righe if not r["buona"]] == [primo]
    giri = sceglitore_finto.seguiti(sam3)
    assert len(giri) == 2 and not any(giro.get("insieme") for giro in giri)


def _fotogrammi_di(pronto, nodo: int) -> set[int]:
    with pronto["archivio"].lettura() as connessione:
        return {r["fotogramma"] for r in tutti(
            connessione, "SELECT fotogramma FROM sagome WHERE nodo_id = ?", nodo)}


def test_con_piu_nodi_il_blocco_da_solo_segue_solo_quello_scelto(apri, pronto, monkeypatch):
    from officina.ritocco import segui

    monkeypatch.setattr(segui, "BLOCCO", 1)
    cliente = apri()
    primo, secondo = pronto["nodi"]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        assert pagina.locator(".sg-fg").count() >= 4
        for nodo, dove in ((primo, 0.2), (secondo, 0.75)):
            pagina.locator(f'[data-sg="attiva-nodo"][data-sg-nodo="{nodo}"]').click()
            pagina.wait_for_selector(f'.sg-riga-nodo.attivo [data-sg-nodo="{nodo}"]')
            pagina.mouse.click(*_punto(pagina, dove, 0.45))
            pagina.wait_for_function(
                "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        pagina.locator("#sg-segui").click()
        pagina.wait_for_function(
            "() => document.querySelectorAll('.sg-fg')[1].classList.contains('sicura')",
            timeout=30000)
        pagina.wait_for_function(
            "() => !/sta seguendo|In fila/.test(document.querySelector('#sg-seguita').textContent)",
            timeout=30000)
        assert 1 in _fotogrammi_di(pronto, secondo) and 1 not in _fotogrammi_di(pronto, primo)
        assert 2 not in _fotogrammi_di(pronto, primo) | _fotogrammi_di(pronto, secondo)
        pagina.locator(".sg-fg").nth(2).click()
        pagina.wait_for_function(
            "() => document.querySelectorAll('.sg-fg')[2].classList.contains('sicura')",
            timeout=30000)
        pagina.wait_for_timeout(1500)
        assert 2 in _fotogrammi_di(pronto, secondo)
        assert 2 not in _fotogrammi_di(pronto, primo)
        assert not errori, errori
        browser.close()


def _aree_di(pronto, nodo: int) -> dict[int, tuple]:
    with pronto["archivio"].lettura() as connessione:
        return {r["fotogramma"]: (r["area"], r["maschera"]) for r in tutti(
            connessione, "SELECT fotogramma, area, maschera FROM sagome WHERE nodo_id = ?",
            nodo)}


def test_con_piu_nodi_aggiungi_un_altro_uguale_tocca_solo_il_nodo_scelto(apri, pronto):
    cliente = apri()
    primo, secondo = pronto["nodi"]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        quanti = pagina.locator(".sg-fg").count()
        for nodo, dove in ((primo, 0.2), (secondo, 0.75)):
            pagina.locator(f'[data-sg="attiva-nodo"][data-sg-nodo="{nodo}"]').click()
            pagina.wait_for_selector(f'.sg-riga-nodo.attivo [data-sg-nodo="{nodo}"]')
            pagina.mouse.click(*_punto(pagina, dove, 0.45))
            pagina.wait_for_function(
                "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        pagina.locator("#sg-segui").click()
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=60000)
        prima_primo = _aree_di(pronto, primo)
        prima_secondo = _aree_di(pronto, secondo)
        tasto = pagina.locator("#sg-aggiungi")
        pagina.wait_for_function("() => !document.querySelector('#sg-aggiungi').hidden")
        assert tasto.text_content() == "Aggiungi un altro uguale a altra_finta"
        tasto.click()
        pagina.mouse.click(*_punto(pagina, 0.5, 0.85))
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            "() => document.getElementById('sg-seguita').textContent.startsWith('Altro uguale aggiunto')",
            timeout=60000)
        assert not errori, errori
        browser.close()
    assert _aree_di(pronto, primo) == prima_primo
    dopo_secondo = _aree_di(pronto, secondo)
    assert set(dopo_secondo) == set(prima_secondo)
    assert all(dopo_secondo[f][0] > prima_secondo[f][0] for f in dopo_secondo)


def test_scorrendo_le_sagome_di_tutti_i_nodi_arrivano_col_fotogramma(apri, pronto):
    cliente = apri()
    primo, secondo = pronto["nodi"]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, *SCHERMI[0])
        indirizzo = f"http://prova/officina?scatto={pronto['scatto_id']}"
        pagina.goto(indirizzo)
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        quanti = pagina.locator(".sg-fg").count()
        for nodo, dove in ((primo, 0.2), (secondo, 0.75)):
            pagina.locator(f'[data-sg="attiva-nodo"][data-sg-nodo="{nodo}"]').click()
            pagina.wait_for_selector(f'.sg-riga-nodo.attivo [data-sg-nodo="{nodo}"]')
            pagina.mouse.click(*_punto(pagina, dove, 0.45))
            pagina.wait_for_function(
                "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
            pagina.locator("#sg-segui").click()
            pagina.wait_for_function(
                f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
                timeout=60000)
        tinte = [_nome_della_tinta(pagina, nodo) for nodo in (primo, secondo)]
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        pagina.add_init_script("""
            const vero = window.fetch;
            window.fetch = async (...cosa) => {
                const dove = String(cosa[0].url || cosa[0]);
                if (/maschera/.test(dove)) await new Promise((r) => setTimeout(r, 400));
                return vero(...cosa);
            };
            const src = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, "src");
            Object.defineProperty(HTMLImageElement.prototype, "src", { ...src, set(dove) {
                if (/maschera/.test(dove)) setTimeout(() => src.set.call(this, dove), 400);
                else src.set.call(this, dove);
            } });
        """)
        pagina.goto(indirizzo)
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        for f in range(1, quanti):
            prima = pagina.locator("#sg-foto").get_attribute("src")
            pagina.keyboard.press("ArrowRight")
            pagina.wait_for_function(
                "prima => document.querySelector('#sg-foto').getAttribute('src') !== prima", arg=prima)
            pagina.evaluate("() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))")
            assert all(_vista_ha_il_colore(pagina, tinta) for tinta in tinte), f
        assert not errori, errori
        browser.close()
