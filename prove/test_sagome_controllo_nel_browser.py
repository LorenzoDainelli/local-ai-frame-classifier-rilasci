from __future__ import annotations

from collections import Counter

import pytest

from officina.archivio.database import tutti
from officina.modello import sagome
from prove import test_ritocco_video as video_di_prova
from prove import test_sagome_video_nel_browser as pagina_di_prova
from prove.test_sagome_nel_browser import SCHERMI, _apri, _punto

sync_api = pytest.importorskip("playwright.sync_api")

cartella = video_di_prova.cartella
importato = video_di_prova.importato
sam3 = video_di_prova.sam3
apri = video_di_prova.apri
turno_pulito = video_di_prova.turno_pulito
pronto = pagina_di_prova.pronto
seguitore_nuovo = pagina_di_prova.seguitore_nuovo


def _qui(pagina) -> int:
    return int(pagina.locator(".sg-fg.qui").get_attribute("data-fg"))


def _aspetta_mostrato(pagina, fotogramma: int) -> None:
    pagina.wait_for_function(
        f"() => document.querySelector('#sg-quadro').dataset.mostrato === '{fotogramma}'")


def _aspetta_conta(pagina, fatti: int, quanti: int) -> None:
    pagina.wait_for_function(
        "() => document.querySelector('#sg-conta').textContent === "
        f"'Controllati {fatti} di {quanti}'")


def _chiesto_prima(pagina, chieste, fotogramma: int) -> bool:
    for _ in range(100):
        if any(f"numero={fotogramma}&" in u for u in chieste):
            return True
        pagina.wait_for_timeout(50)
    return False


def test_il_controllo_veloce_vota_coi_tasti_e_va_avanti_da_solo(apri, pronto):
    cliente = apri()
    larga, alta = SCHERMI[0]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        chieste = []
        tutte = []
        pagina.on("request", lambda r: (chieste.append(r.url), tutte.append(r.url))
                  if "/fotogramma/" in r.url or "/maschera" in r.url else None)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        quanti = pagina.locator(".sg-fg").count()
        assert not pagina.locator("#sg-veloce").is_visible()
        scelta = _qui(pagina)
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        pagina.wait_for_function("() => !document.querySelector('#sg-segui').disabled")
        assert pagina.locator("#sg-veloce").is_visible()
        assert scelta == 0
        seguite = quanti - 1
        da_fare = list(range(1, quanti))
        del chieste[:]
        pagina.keyboard.press("v")
        _aspetta_conta(pagina, 0, seguite)
        assert _qui(pagina) == da_fare[0]
        _aspetta_mostrato(pagina, da_fare[0])
        assert _chiesto_prima(pagina, tutte, da_fare[1])
        pagina.keyboard.press("s")
        _aspetta_conta(pagina, 1, seguite)
        assert _qui(pagina) == da_fare[1]
        _aspetta_mostrato(pagina, da_fare[1])
        pagina.keyboard.press("Enter")
        _aspetta_conta(pagina, 2, seguite)
        assert _qui(pagina) == da_fare[2]
        _aspetta_mostrato(pagina, da_fare[2])
        pagina.keyboard.press("n")
        _aspetta_conta(pagina, 3, seguite)
        assert _qui(pagina) == da_fare[2]
        assert pagina.locator(f'.sg-fg[data-fg="{da_fare[2]}"].nonbuona').count() == 1
        assert "Correggila qui" in pagina.locator("#sg-stato").text_content()
        pagina.keyboard.press("ArrowDown")
        pagina.wait_for_function(
            f"() => document.querySelector('.sg-fg.qui').dataset.fg === '{da_fare[3]}'")
        _aspetta_mostrato(pagina, da_fare[3])
        doppie = [u for u, q in Counter(chieste).items() if q > 1]
        assert not doppie, doppie
        assert any(f"numero={da_fare[3]}&" in u for u in chieste)
        pagina.keyboard.press("ArrowUp")
        pagina.wait_for_function(
            f"() => document.querySelector('.sg-fg.qui').dataset.fg === '{da_fare[-1]}'")
        pagina.keyboard.press("ArrowDown")
        _aspetta_mostrato(pagina, da_fare[3])
        del chieste[:]
        for fatti, fotogramma in enumerate(da_fare[3:], start=3):
            assert _qui(pagina) == fotogramma
            _aspetta_mostrato(pagina, fotogramma)
            pagina.keyboard.press("s")
            _aspetta_conta(pagina, fatti + 1, seguite)
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent"
            ".startsWith('Hai controllato tutti')")
        assert pagina.locator(".sg-fg.controllata").count() == seguite
        doppie = [u for u, q in Counter(chieste).items() if q > 1]
        assert not doppie, doppie
        pagina.keyboard.press("v")
        assert not pagina.locator("#sg-veloce").evaluate("el => el.classList.contains('acceso')")
        pagina.keyboard.press("Escape")
        pagina.wait_for_selector(".sg-velo", state="detached")
        assert not errori, errori
        browser.close()
    with pronto["archivio"].lettura() as connessione:
        righe = {r["fotogramma"]: dict(r) for r in tutti(
            connessione, "SELECT fotogramma, come, buona, controllata FROM sagome")}
    assert righe[scelta]["come"] != sagome.SEGUITA and not righe[scelta]["controllata"]
    assert all(righe[f]["controllata"] for f in da_fare)
    assert [f for f in da_fare if not righe[f]["buona"]] == [da_fare[2]]


def test_nel_controllo_veloce_tenere_premuto_non_vota_alla_cieca(apri, pronto):
    cliente = apri()
    larga, alta = SCHERMI[1]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        quanti = pagina.locator(".sg-fg").count()
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        pagina.wait_for_function("() => !document.querySelector('#sg-segui').disabled")
        pagina.locator("#sg-veloce").click()
        _aspetta_conta(pagina, 0, quanti - 1)
        primo = _qui(pagina)
        _aspetta_mostrato(pagina, primo)
        premi = """(ripetuto) => {
            for (let i = 0; i < 3; i += 1) document.dispatchEvent(new KeyboardEvent("keydown",
                { key: "s", repeat: ripetuto, bubbles: true, cancelable: true }));
        }"""
        pagina.evaluate(premi, False)
        _aspetta_conta(pagina, 1, quanti - 1)
        secondo = _qui(pagina)
        assert secondo != primo
        _aspetta_mostrato(pagina, secondo)
        pagina.evaluate(premi, True)
        pagina.wait_for_timeout(300)
        assert pagina.locator("#sg-conta").text_content() == f"Controllati 1 di {quanti - 1}"
        assert _qui(pagina) == secondo
        x0, y0 = _punto(pagina, 0.6, 0.6)
        pagina.keyboard.press("b")
        pagina.mouse.move(x0, y0)
        pagina.mouse.down()
        pagina.mouse.move(x0 + 20, y0 + 10, steps=5)
        pagina.mouse.up()
        pagina.keyboard.press("s")
        assert "Hai già cominciato a correggere" in pagina.locator("#sg-stato").text_content()
        assert pagina.locator("#sg-conta").text_content() == f"Controllati 1 di {quanti - 1}"
        assert not errori, errori
        browser.close()


def test_tenendo_premuto_scorre_senza_saltare_e_le_ultime_viste_restano_da_controllare(
        apri, pronto):
    cliente = apri()
    larga, alta = SCHERMI[0]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        quanti = pagina.locator(".sg-fg").count()
        pagina.mouse.click(*_punto(pagina, 0.3, 0.4))
        pagina.wait_for_function(
            "() => document.querySelector('#sg-stato').textContent.startsWith('Fatto')")
        pagina.keyboard.press("Enter")
        pagina.wait_for_function(
            f"() => document.querySelectorAll('.sg-fg.sicura').length === {quanti - 1}",
            timeout=30000)
        pagina.wait_for_function("() => !document.querySelector('#sg-segui').disabled")
        assert _qui(pagina) == 0
        _aspetta_mostrato(pagina, 0)
        pagina.evaluate("""() => {
            window.mostrati = [];
            new MutationObserver((cambi) => cambi.forEach((cambio) => window.mostrati.push(
                [Number(cambio.oldValue), Number(cambio.target.dataset.mostrato)])))
                .observe(document.querySelector('#sg-quadro'), { attributes: true,
                         attributeOldValue: true, attributeFilter: ['data-mostrato'] });
        }""")
        dopo = pagina.locator('[data-sg="dopo"]')
        scatola = dopo.bounding_box()
        pagina.mouse.move(scatola["x"] + scatola["width"] / 2, scatola["y"] + scatola["height"] / 2)
        pagina.mouse.down()
        pagina.wait_for_function(
            f"() => document.querySelector('#sg-quadro').dataset.mostrato === '{quanti - 1}'",
            timeout=20000)
        pagina.mouse.up()
        pagina.wait_for_timeout(1500)
        mostrati = pagina.evaluate("() => window.mostrati")
        passi = [vecchio for vecchio, _ in mostrati[1:]] + [mostrati[-1][1]]
        assert [mostrati[0][0], *passi] == list(range(quanti)), mostrati
        assert _qui(pagina) == quanti - 1
        pagina.wait_for_function("() => document.querySelectorAll('.sg-fg.controllata').length > 0")
        controllati = pagina.locator(".sg-fg.controllata").count()
        assert 0 < controllati < quanti - 1
        assert not errori, errori
        browser.close()
    with pronto["archivio"].lettura() as connessione:
        righe = {r["fotogramma"]: dict(r) for r in tutti(
            connessione, "SELECT fotogramma, come, buona, controllata FROM sagome")}
    fatti = [f for f in range(1, quanti) if righe[f]["controllata"]]
    assert fatti == list(range(1, len(fatti) + 1)), fatti
    assert all(righe[f]["buona"] for f in fatti)
    assert not righe[quanti - 1]["controllata"] and not righe[quanti - 2]["controllata"]


@pytest.mark.parametrize("tasto", ["ArrowLeft", "mouse"])
def test_tenendo_premuto_un_tasto_scorre_e_lasciandolo_si_ferma(apri, pronto, tasto):
    cliente = apri()
    larga, alta = SCHERMI[0]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente, larga, alta)
        pagina.goto(f"http://prova/officina?scatto={pronto['scatto_id']}")
        pagina.locator('#pallino-sagome').click()
        pagina.wait_for_selector("#sg-video:not([hidden]) .sg-fg")
        pagina.wait_for_function("() => document.querySelector('#sg-vista').width > 0")
        quanti = pagina.locator(".sg-fg").count()
        ultima = quanti - 1
        pagina.locator(f'.sg-fg[data-fg="{ultima}"]').click()
        _aspetta_mostrato(pagina, ultima)
        if tasto == "mouse":
            pagina.evaluate("() => window.dispatchEvent(new MouseEvent('mousedown', { button: 3 }))")
        else:
            pagina.keyboard.down(tasto)
        pagina.wait_for_function(
            f"() => Number(document.querySelector('#sg-quadro').dataset.mostrato) <= {ultima - 4}",
            timeout=20000)
        if tasto == "mouse":
            pagina.evaluate("() => window.dispatchEvent(new MouseEvent('mouseup', { button: 3 }))")
        else:
            pagina.keyboard.up(tasto)
        pagina.wait_for_timeout(300)
        fermo = _qui(pagina)
        pagina.wait_for_timeout(800)
        assert _qui(pagina) == fermo and 0 < fermo <= ultima - 4
        pagina.keyboard.press(tasto if tasto != "mouse" else "ArrowLeft")
        pagina.wait_for_timeout(600)
        assert _qui(pagina) == fermo - 1
        assert not errori, errori
        browser.close()
