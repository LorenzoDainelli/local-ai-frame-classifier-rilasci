from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from officina.ritocco import compatibili, tagli
from prove.test_ritocca_nel_browser import _apri
from prove.test_unione import _importa, _originali, _video

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def tre_video(archivio, tmp_path, monkeypatch):
    from officina.archivio import accesso
    from officina.web.server import app

    cartella = tmp_path / "foto"
    _video(cartella / "IMG_0001.MP4")
    _video(cartella / "IMG_0002.MP4", tinta=50)
    _video(cartella / "IMG_0003.MP4", larga=128)
    _importa(archivio, cartella)
    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    nomi = _originali(archivio)
    fatti = {}
    for nome in ("IMG_0001.MP4", "IMG_0002.MP4", "IMG_0003.MP4"):
        fatti[nome] = tagli.fai(archivio, nomi[nome], [(0, 1), (2, 3)], "separati")["fatti"]
    return TestClient(app, client=("127.0.0.1", 51000)), fatti, cartella


def test_dalla_galleria_dei_tagli_si_sceglie_in_ordine_e_si_unisce(tre_video):
    cliente, fatti, cartella = tre_video
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/ritocco")
        pagina.locator("a[href='/ritocco/tagli']").click()
        pagina.wait_for_url("**/ritocco/tagli")
        assert pagina.locator("[data-gruppo]").count() == 3
        assert pagina.locator(".tt-mattonella").count() == 6
        assert pagina.locator("#tt-unisci").is_disabled()

        secondo_di_due = pagina.locator(f".tt-mattonella[data-scatto='{fatti['IMG_0002.MP4'][1]}']")
        primo_di_uno = pagina.locator(f".tt-mattonella[data-scatto='{fatti['IMG_0001.MP4'][0]}']")
        di_tre = pagina.locator(f".tt-mattonella[data-scatto='{fatti['IMG_0003.MP4'][0]}']")
        secondo_di_due.click()
        pagina.wait_for_function("() => document.querySelectorAll('.tt-mattonella.non-va').length === 2")
        assert "misure diverse" in di_tre.get_attribute("title")
        di_tre.click(force=True)
        assert di_tre.get_attribute("aria-pressed") == "false"
        assert pagina.locator("#tt-presi").inner_text().startswith("1 taglio")

        primo_di_uno.click()
        assert secondo_di_due.locator(".tt-spunta").inner_text() == "1"
        assert primo_di_uno.locator(".tt-spunta").inner_text() == "2"
        assert "senza perdite" in pagina.locator("#tt-va").inner_text()
        assert not pagina.locator("#tt-unisci").is_disabled()

        pagina.locator("#tt-unisci").click()
        pagina.wait_for_url("**/scatto/*")
        assert "Unione di tagli" in pagina.content()
        assert errori == []
        browser.close()
    assert (cartella / "IMG_0002 (3).MP4").is_file()


def test_togliere_il_primo_scelto_rifa_il_controllo(tre_video):
    cliente, fatti, _ = tre_video
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/ritocco/tagli")
        di_tre = pagina.locator(f".tt-mattonella[data-scatto='{fatti['IMG_0003.MP4'][0]}']")
        di_uno = pagina.locator(f".tt-mattonella[data-scatto='{fatti['IMG_0001.MP4'][0]}']")
        di_tre.click()
        pagina.wait_for_function("() => document.querySelectorAll('.tt-mattonella.non-va').length === 4")
        assert compatibili.DIVERSE_IMMAGINI.format(motivo="misure diverse") in di_uno.get_attribute("title")
        di_tre.click()
        pagina.wait_for_function("() => document.querySelectorAll('.tt-mattonella.non-va').length === 0")
        assert pagina.locator("#tt-presi").inner_text() == "Scegli due o più tagli."
        assert errori == []
        browser.close()


def test_senza_tagli_la_galleria_lo_dice(archivio, monkeypatch):
    from officina.archivio import accesso
    from officina.web.server import app

    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    risposta = cliente.get("/ritocco/tagli")
    assert risposta.status_code == 200
    assert "Non hai ancora tagliato" in risposta.text


def test_l_anteprima_dell_unione_si_taglia_e_salva_solo_alla_fine(tre_video):
    from prove.test_unione import _quadri

    cliente, fatti, cartella = tre_video
    primo, secondo = fatti["IMG_0002.MP4"][0], fatti["IMG_0001.MP4"][1]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto("http://prova/ritocco/tagli")
        pagina.locator(f".tt-mattonella[data-scatto='{primo}']").click()
        pagina.locator(f".tt-mattonella[data-scatto='{secondo}']").click()
        pagina.locator("#tt-editor").click()
        pagina.wait_for_url(f"**/ritocco/tagli/anteprima?scatti={primo},{secondo}")
        pagina.wait_for_function(
            "() => document.getElementById('tg-video').readyState >= 1 "
            "&& document.getElementById('tg-stato').hidden")
        assert "Anteprima dell'unione" in pagina.locator(".torna-titolo").inner_text()
        assert pagina.locator("#tg-elenco .tg-pz").count() == 2
        prima = sorted(x.name for x in cartella.iterdir())
        sorgenti = pagina.eval_on_selector_all("#tg-fotogrammi img", "(l) => l.map((i) => i.getAttribute('src'))")
        assert len({s.split("?")[0] for s in sorgenti}) == 2

        pagina.keyboard.press("Delete")
        assert pagina.locator("#tg-elenco .tg-pz").count() == 1
        pagina.locator("#tg-apri-salva").click()
        assert pagina.locator("#tg-scelte-come").is_hidden()
        assert "unione" in pagina.locator("#tg-nomi").inner_text()
        assert sorted(x.name for x in cartella.iterdir()) == prima
        pagina.locator("#tg-salva").click()
        pagina.wait_for_url("**/scatto/*")
        assert errori == []
        browser.close()
    nuovo = cartella / "IMG_0001 (3).MP4"
    assert _quadri(nuovo) == _quadri(cartella / "IMG_0001 (2).MP4")


def test_esc_dall_anteprima_torna_ai_tagli_senza_lasciare_niente(tre_video):
    cliente, fatti, cartella = tre_video
    prima = sorted(x.name for x in cartella.iterdir())
    scelti = f"{fatti['IMG_0001.MP4'][0]},{fatti['IMG_0002.MP4'][0]}"
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.goto(f"http://prova/ritocco/tagli/anteprima?scatti={scelti}")
        pagina.wait_for_function("() => document.getElementById('tg-stato').hidden")
        pagina.keyboard.press("Escape")
        pagina.wait_for_url("**/ritocco/tagli")
        assert errori == []
        browser.close()
    assert sorted(x.name for x in cartella.iterdir()) == prima
