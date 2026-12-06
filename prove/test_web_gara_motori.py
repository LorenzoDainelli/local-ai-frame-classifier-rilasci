from __future__ import annotations

import io
from pathlib import Path

import pytest

PIL = pytest.importorskip("PIL")
from PIL import Image

from officina.miglioria import gara_motori
from officina.miglioria import gara_motori_stanza as gs


def _jpeg(larghezza, altezza, colore=(200, 30, 30)):
    fuori = io.BytesIO()
    Image.new("RGB", (larghezza, altezza), colore).save(fuori, "JPEG")
    return fuori.getvalue()


def _cliente(monkeypatch):
    from fastapi.testclient import TestClient

    from officina.web.server import app
    from officina.web.strade import gara_motori as strada

    monkeypatch.setattr(strada, "_gara", None)
    return TestClient(app, client=("127.0.0.1", 51000)), strada


def _fai_le_versioni(gara, uno, misura):
    for numero, base in enumerate(gs.BASI):
        posto = gs.file_fatto(gara.cartella_di({"id": uno["id"]}), base, gs.NIENTE)
        posto.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", misura, (numero * 40, 90, 200)).save(posto)


def test_pagina_e_caricamento(archivio, monkeypatch):
    cliente, strada = _cliente(monkeypatch)
    pagina = cliente.get("/gara-motori")
    assert pagina.status_code == 200
    assert "Gara dei motori" in pagina.text and "Poi voti alla cieca" in pagina.text
    risposta = cliente.post("/api/gara-motori/aggiungi",
                            files=[("foto", ("a.jpg", _jpeg(600, 400), "image/jpeg")),
                                   ("foto", ("b.jpg", b"niente", "image/jpeg"))])
    assert risposta.status_code == 200
    assert risposta.json()["aggiunte"] == 1 and len(risposta.json()["sbagliate"]) == 1
    stato = cliente.get("/api/gara-motori").json()
    uno = stato["foto"][0]
    assert uno["arrivo"] and uno["da_fare"] == {"intera": 5, "volto": 15}
    assert stato["voto"] == {"domande": 0, "votate": 0}
    resoconto = cliente.get("/api/gara-motori/resoconto")
    assert resoconto.status_code == 200 and resoconto.headers["cache-control"] == "no-store"
    assert resoconto.json()["testo"].startswith("Gara dei motori · dettagli tecnici")
    assert "Foto 1: 600×400" in resoconto.json()["testo"]
    assert "a.jpg" not in resoconto.json()["testo"]
    vista = cliente.get(f"/api/gara-motori/{uno['id']}/intera/originale.jpg")
    assert vista.status_code == 200 and vista.headers["content-type"] == "image/jpeg"
    assert cliente.get(f"/api/gara-motori/{uno['id']}/intera/A.jpg").status_code == 404
    assert cliente.get(f"/api/gara-motori/{uno['id']}/storta/originale.jpg").status_code == 404
    assert cliente.get(f"/api/gara-motori/{uno['id']}/intera/Z.jpg").status_code == 404
    assert cliente.get("/api/gara-motori/999/intera/originale.jpg").status_code == 404
    assert cliente.get("/api/gara-motori/domande").json() == {"domande": []}
    assert cliente.get("/api/gara-motori/conto").json()["finita"] is False
    assert cliente.post(f"/api/gara-motori/{uno['id']}/togli").status_code == 200
    assert cliente.get("/api/gara-motori").json()["foto"] == []
    assert cliente.post("/api/gara-motori/svuota").status_code == 200
    strada.la_gara(archivio).ferma()


def test_senza_motori_non_parte(archivio, monkeypatch):
    cliente, strada = _cliente(monkeypatch)
    risposta = cliente.post("/api/gara-motori/avvia")
    assert risposta.status_code == 409
    assert risposta.json()["messaggio"] == gara_motori.SENZA_MOTORI
    assert cliente.post("/api/gara-motori/ferma").status_code == 200
    strada.la_gara(archivio).ferma()


def test_voto_alla_cieca_e_classifica(archivio, monkeypatch):
    cliente, strada = _cliente(monkeypatch)
    cliente.post("/api/gara-motori/aggiungi",
                 files=[("foto", ("a.jpg", _jpeg(600, 400), "image/jpeg"))])
    gara = strada.la_gara(archivio)
    uno = gara.come_va()["foto"][0]
    _fai_le_versioni(gara, uno, tuple(uno["arrivo"]))
    domande = cliente.get("/api/gara-motori/domande").json()["domande"]
    assert len(domande) == 1
    domanda = domande[0]
    assert domanda["domanda"] == "intera" and domanda["lettere"] == list("ABCDE")
    assert domanda["livelli"] == {} and domanda["fatta"] is False
    assert "7b" not in str(domande) and "kandinsky" not in str(domande)
    assert cliente.get("/api/gara-motori/conto").json()["classifiche"] is None
    vista = cliente.get(f"/api/gara-motori/{uno['id']}/intera/C.jpg")
    assert vista.status_code == 200 and vista.headers["content-type"] == "image/jpeg"
    for corpo in ({"domanda": "intera", "lettera": "Z", "livello": "buona"},
                  {"domanda": "storta", "lettera": "A", "livello": "buona"},
                  {"domanda": "volto", "lettera": "A", "livello": "buona"},
                  {"domanda": "intera", "lettera": "A", "livello": "stupenda"},
                  {"domanda": 3, "lettera": None}):
        assert cliente.post(f"/api/gara-motori/{uno['id']}/segna", json=corpo).status_code == 409
    for corpo in ({"domanda": "volto"}, {"domanda": "intera", "fatta": "si"}, []):
        assert cliente.post(f"/api/gara-motori/{uno['id']}/finita", json=corpo).status_code == 409
    assert cliente.post(f"/api/gara-motori/{uno['id']}/segna", content="non json",
                        headers={"content-type": "application/json"}).status_code == 409
    risposta = cliente.post(f"/api/gara-motori/{uno['id']}/segna",
                            json={"domanda": "intera", "lettera": "B", "livello": "migliore"})
    assert risposta.status_code == 200 and risposta.json() == {
        "domande": 1, "votate": 0, "livelli": {"B": "migliore"}, "fatta": False}
    assert cliente.post(f"/api/gara-motori/{uno['id']}/segna", json={
        "domanda": "intera", "lettera": "originale", "livello": "buona"}).status_code == 200
    assert cliente.post(f"/api/gara-motori/{uno['id']}/segna", json={
        "domanda": "intera", "lettera": "originale", "livello": ""}).json()["livelli"] == {
        "B": "migliore"}
    assert cliente.get("/api/gara-motori/conto").json()["finita"] is False
    risposta = cliente.post(f"/api/gara-motori/{uno['id']}/finita", json={"domanda": "intera"})
    assert risposta.status_code == 200 and risposta.json()["votate"] == 1
    assert cliente.get("/api/gara-motori/domande").json()["domande"][0]["fatta"] is True
    conto = cliente.get("/api/gara-motori/conto").json()
    assert conto["finita"] is True
    scelto = gara.voto()["lettere"][f"{uno['id']}|intera"]["B"]
    assert conto["classifiche"]["intera"][0]["nome"] == scelto
    assert conto["classifiche"]["intera"][0]["punti"] == 3
    assert cliente.post("/api/gara-motori/svuota").status_code == 200
    gara.ferma()


def test_il_miglioramento_porta_alla_gara_dal_banco_prove():
    cartella = Path(__file__).resolve().parents[1] / "officina/web/templates"
    assert 'href="/banco-prove#gare"' in (cartella / "miglioramento.html").read_text(encoding="utf-8")
    assert 'href="/gara-motori"' in (cartella / "banco-prove.html").read_text(encoding="utf-8")


def test_pagina_nel_browser(archivio, monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    cliente, strada = _cliente(monkeypatch)
    cliente.post("/api/gara-motori/aggiungi",
                 files=[("foto", ("a.jpg", _jpeg(600, 400), "image/jpeg"))])
    gara = strada.la_gara(archivio)
    uno = gara.come_va()["foto"][0]
    _fai_le_versioni(gara, uno, tuple(uno["arrivo"]))
    errori = []

    def passa(rotta):
        richiesta = rotta.request
        risposta = cliente.request(richiesta.method,
                                   richiesta.url.replace("http://prova", ""),
                                   content=richiesta.post_data_buffer,
                                   headers={k: v.replace("http://prova", "http://testserver")
                                            for k, v in richiesta.headers.items()
                                            if k != "host"})
        rotta.fulfill(status=risposta.status_code, body=risposta.content,
                      headers={k: v for k, v in risposta.headers.items()
                               if k.lower() not in ("content-length",
                                                    "content-encoding")})

    with sync_api.sync_playwright() as p:
        pronto = Path("/opt/pw-browsers/chromium")
        try:
            browser = p.chromium.launch(
                executable_path=str(pronto) if pronto.exists() else None)
        except sync_api.Error as guasto:
            pytest.skip(f"niente browser: {guasto}")
        pagina = browser.new_page(viewport={"width": 1440, "height": 900})
        pagina.on("pageerror", lambda e: errori.append(str(e)))
        pagina.route("http://prova/**", passa)
        pagina.goto("http://prova/gara-motori", wait_until="load")
        pagina.locator(".gm-lettera img").nth(4).wait_for(state="attached", timeout=10000)
        assert pagina.locator("#gm-contatore").inner_text() == "domanda 1 di 1"
        assert pagina.locator("#gm-domanda").inner_text() == "Foto intera: quale è la migliore?"
        assert pagina.locator(".gm-lettera").count() == 5
        assert "7B" not in pagina.locator("#gm-voto").inner_text()
        assert not pagina.locator("#gm-classifiche").is_visible()
        assert "foto intera: 5 di 5" in pagina.locator("#gm-elenco").inner_text()
        visibili = "() => [...document.querySelectorAll('.gm-lettera')].filter((x) => !x.hidden).map((x) => x.dataset.lettera).join('')"
        pagina.locator(".gm-lettera[data-lettera='C']").hover()
        pagina.keyboard.press("Delete")
        pagina.locator(".gm-lettera[data-lettera='D']").hover()
        pagina.keyboard.press("Delete")
        assert pagina.evaluate(visibili) == "ABE"
        pagina.keyboard.press("Control+z")
        assert pagina.evaluate(visibili) == "ABDE"
        pagina.keyboard.press("Control+y")
        assert pagina.evaluate(visibili) == "ABE"
        pagina.keyboard.press("Control+z")
        pagina.keyboard.press("Control+z")
        assert pagina.evaluate(visibili) == "ABCDE"
        pagina.click("#gm-svuota")
        assert pagina.locator("#gm-sicuro").is_visible()
        pagina.click("#gm-svuota-no")
        assert not pagina.locator("#gm-sicuro").is_visible()
        pagina.locator(".gm-lettera img").first.click(position={"x": 200, "y": 100})
        assert pagina.locator("#gm-guarda").is_visible()
        pagina.wait_for_function(
            "() => document.getElementById('gm-grande').naturalWidth > 0")
        larga = pagina.evaluate("() => document.getElementById('gm-grande').naturalWidth")
        assert larga == uno["arrivo"][0]
        vetro = pagina.locator("#gm-vetro").bounding_box()
        intera = pagina.locator("#gm-grande").bounding_box()
        assert intera["width"] <= vetro["width"] + 1 and intera["height"] <= vetro["height"] + 1
        assert max(intera["width"] / vetro["width"], intera["height"] / vetro["height"]) > 0.97
        assert pagina.locator("#gm-guarda-lettera").inner_text() == "A"
        assert pagina.locator("#gm-guarda-scala").inner_text().startswith("foto intera")
        assert not pagina.locator("#gm-guarda-volto").is_visible()
        pagina.mouse.click(intera["x"] + intera["width"] * 0.75, intera["y"] + intera["height"] * 0.5)
        assert round(pagina.locator("#gm-grande").bounding_box()["width"]) == larga
        assert pagina.locator("#gm-guarda-scala").inner_text() == "100%, pixel per pixel"
        prima = pagina.evaluate("() => document.getElementById('gm-vetro').scrollLeft")
        centro = (prima + vetro["width"] / 2) / larga
        assert abs(centro - 0.75) < 0.02
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function(
            "() => document.getElementById('gm-guarda-lettera').textContent === 'B'")
        pagina.wait_for_timeout(300)
        assert pagina.evaluate("() => document.getElementById('gm-vetro').scrollLeft") == prima
        pagina.keyboard.press("ArrowLeft")
        pagina.keyboard.press("ArrowLeft")
        pagina.wait_for_function(
            "() => document.getElementById('gm-guarda-lettera').textContent === 'Originale'")
        pagina.keyboard.press("2")
        pagina.wait_for_function(
            "() => document.getElementById('gm-guarda-lettera').textContent === 'Originale · Buona'")
        assert pagina.locator("#gm-guarda-livelli [data-livello='buona']").inner_text() == "✓ Buona"
        assert round(pagina.locator("#gm-grande").bounding_box()["width"]) == larga
        pagina.mouse.click(vetro["x"] + 50, vetro["y"] + 50)
        assert pagina.locator("#gm-guarda-scala").inner_text().startswith("foto intera")
        assert pagina.locator("#gm-grande").bounding_box()["width"] <= vetro["width"] + 1
        pagina.click("#gm-guarda-zoom")
        assert round(pagina.locator("#gm-grande").bounding_box()["width"]) == larga
        pagina.click("#gm-guarda-zoom")
        assert pagina.locator("#gm-grande").bounding_box()["width"] <= vetro["width"] + 1
        pagina.keyboard.press("Escape")
        assert not pagina.locator("#gm-guarda").is_visible()
        assert pagina.locator("#gm-originale-livelli [data-livello='buona']").inner_text() == "✓ Buona"
        pagina.locator(".gm-lettera[data-lettera='A'] [data-livello='migliore']").click()
        pagina.wait_for_function(
            "() => document.querySelector(\".gm-lettera[data-lettera='A']\").classList.contains('migliore')")
        pagina.locator(".gm-lettera[data-lettera='C']").hover()
        pagina.keyboard.press("3")
        pagina.wait_for_function(
            "() => document.querySelector(\".gm-lettera[data-lettera='C']\").classList.contains('decente')")
        pagina.keyboard.press("1")
        pagina.wait_for_function(
            "() => document.querySelector(\".gm-lettera[data-lettera='C']\").classList.contains('migliore')")
        pagina.keyboard.press("0")
        pagina.wait_for_function(
            "() => !document.querySelector(\".gm-lettera[data-lettera='C']\").className.match(/migliore|buona|decente/)")
        pagina.keyboard.press("3")
        pagina.wait_for_function(
            "() => document.querySelector(\".gm-lettera[data-lettera='C']\").classList.contains('decente')")
        assert "3 segnate" in pagina.locator("#gm-finita-nota").inner_text()
        assert not pagina.locator("#gm-classifiche").is_visible()
        pagina.click("#gm-finita")
        pagina.locator("#gm-classifiche").wait_for(state="visible", timeout=10000)
        assert pagina.locator("#gm-finita").inner_text().startswith("✓ Finita")
        testo = pagina.locator("#gm-classifica-intera").inner_text()
        righe = testo.splitlines()
        assert righe[0].endswith("3 punti · migliore 1 · buona 0 · decente 0 · niente 0")
        assert righe[1] == "Originale — 2 punti · migliore 0 · buona 1 · decente 0 · niente 0"
        assert righe[2].endswith("1 punto · migliore 0 · buona 0 · decente 1 · niente 0")
        assert pagina.locator("#gm-sorprese-intera").inner_text() == (
            "nessuna decente: 0 volte · originale meglio di tutte: 0 volte")
        assert all(nome in testo for nome in ("SeedVR2 7B", "SeedVR2 3B", "Ibrido 7B+3B",
                                              "LucidFlux", "Kandinsky"))
        assert "+" not in testo.replace("7B+3B", "")
        assert pagina.locator("#gm-resoconto").text_content() == ""
        pagina.click("#gm-copia")
        pagina.wait_for_function(
            "() => document.getElementById('gm-copia').textContent !== 'Copia i dettagli tecnici'")
        resoconto = pagina.locator("#gm-resoconto").text_content()
        assert resoconto.startswith("Gara dei motori · dettagli tecnici")
        assert "Foto 1:" in resoconto and "a.jpg" not in resoconto
        detto = pagina.locator("#gm-copia").inner_text()
        if detto == "Copiato":
            assert pagina.evaluate("() => navigator.clipboard.readText()") == resoconto
        else:
            assert detto == "Selezionato: premi Ctrl+C"
            assert pagina.evaluate("() => String(window.getSelection())") == resoconto
        browser.close()
    gara.ferma()
    assert errori == []


def test_il_volto_si_apre_sulla_foto_intera_e_va_al_volto(archivio, monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    import json

    cliente, strada = _cliente(monkeypatch)
    cliente.post("/api/gara-motori/aggiungi",
                 files=[("foto", ("a.jpg", _jpeg(600, 400), "image/jpeg"))])
    gara = strada.la_gara(archivio)
    uno = gara.come_va()["foto"][0]
    misura = tuple(uno["arrivo"])
    cartella = gara.cartella_di({"id": uno["id"]})
    lato = misura[1] // 4
    riquadro = [misura[0] // 5, misura[1] // 2, misura[0] // 5 + lato, misura[1] // 2 + lato]
    (cartella / gs.RIQUADRO).parent.mkdir(parents=True, exist_ok=True)
    (cartella / gs.RIQUADRO).write_text(json.dumps(riquadro), encoding="utf-8")
    for numero, base in enumerate(gs.BASI):
        for volti in gs.VOLTI:
            Image.new("RGB", misura, (numero * 40, 90, 200)).save(
                gs.file_fatto(cartella, base, volti))
            posto = gs.file_volto(cartella, base, volti)
            posto.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (lato, lato), (numero * 40, 90, 200)).save(posto)
    Image.new("RGB", (lato, lato)).save(gs.file_volto(cartella, None, None))
    domande = cliente.get("/api/gara-motori/domande").json()["domande"]
    volto = next(d for d in domande if d["domanda"] == "volto")
    assert volto["riquadro"] == pytest.approx([r / m for r, m in zip(
        riquadro, misura * 2, strict=True)])
    tutta = cliente.get(f"/api/gara-motori/{uno['id']}/volto/A.jpg?tutta=1")
    assert tutta.status_code == 200
    assert Image.open(io.BytesIO(tutta.content)).size == misura
    assert Image.open(io.BytesIO(cliente.get(
        f"/api/gara-motori/{uno['id']}/volto/A.jpg").content)).size == (lato, lato)
    errori = []

    def passa(rotta):
        richiesta = rotta.request
        risposta = cliente.request(richiesta.method,
                                   richiesta.url.replace("http://prova", ""),
                                   content=richiesta.post_data_buffer,
                                   headers={k: v.replace("http://prova", "http://testserver")
                                            for k, v in richiesta.headers.items()
                                            if k != "host"})
        rotta.fulfill(status=risposta.status_code, body=risposta.content,
                      headers={k: v for k, v in risposta.headers.items()
                               if k.lower() not in ("content-length",
                                                    "content-encoding")})

    with sync_api.sync_playwright() as p:
        pronto = Path("/opt/pw-browsers/chromium")
        try:
            browser = p.chromium.launch(
                executable_path=str(pronto) if pronto.exists() else None)
        except sync_api.Error as guasto:
            pytest.skip(f"niente browser: {guasto}")
        pagina = browser.new_page(viewport={"width": 1440, "height": 900})
        pagina.on("pageerror", lambda e: errori.append(str(e)))
        pagina.route("http://prova/**", passa)
        pagina.goto("http://prova/gara-motori", wait_until="load")
        pagina.locator(".gm-lettera img").first.wait_for(state="attached", timeout=10000)
        pagina.click("#gm-dopo")
        pagina.wait_for_function(
            "() => document.getElementById('gm-domanda').textContent.startsWith('Volto')")
        assert pagina.locator(".gm-lettera").count() == 15
        visibili = "() => [...document.querySelectorAll('.gm-lettera')].filter((x) => !x.hidden).map((x) => x.dataset.lettera).join('')"
        pagina.locator(".gm-lettera").nth(1).hover()
        pagina.keyboard.press("Delete")
        assert pagina.evaluate(visibili) == "ACDEFGHIJKLMNO"
        assert not pagina.locator(".gm-lettera").nth(1).is_visible()
        for lettera in "FGHIJKLMN":
            pagina.locator(f".gm-lettera[data-lettera='{lettera}']").hover()
            pagina.keyboard.press("Delete")
        assert pagina.evaluate(visibili) == "ACDEO"
        assert "scartate 10" in pagina.locator("#gm-scartate").inner_text()
        pagina.keyboard.press("Control+z")
        pagina.keyboard.press("Control+z")
        assert pagina.evaluate(visibili) == "ACDEMNO"
        pagina.keyboard.press("Control+y")
        assert pagina.evaluate(visibili) == "ACDENO"
        pagina.reload(wait_until="load")
        pagina.locator(".gm-lettera img").first.wait_for(state="attached", timeout=10000)
        pagina.click("#gm-dopo")
        pagina.wait_for_function(
            "() => document.getElementById('gm-domanda').textContent.startsWith('Volto')")
        assert pagina.evaluate(visibili) == "ACDENO"
        pagina.locator(".gm-lettera[data-lettera='D']").locator("img").click()
        pagina.wait_for_function(
            "() => document.getElementById('gm-guarda-lettera').textContent === 'D'")
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function(
            "() => document.getElementById('gm-guarda-lettera').textContent === 'E'")
        pagina.keyboard.press("ArrowRight")
        pagina.wait_for_function(
            "() => document.getElementById('gm-guarda-lettera').textContent === 'N'")
        pagina.keyboard.press("Delete")
        pagina.wait_for_function(
            "() => document.getElementById('gm-guarda-lettera').textContent === 'O'")
        assert pagina.evaluate(visibili) == "ACDEO"
        pagina.keyboard.press("Control+z")
        pagina.keyboard.press("ArrowLeft")
        pagina.wait_for_function(
            "() => document.getElementById('gm-guarda-lettera').textContent === 'N'")
        for _ in range(20):
            pagina.keyboard.press("Control+z")
        assert len(pagina.evaluate(visibili)) == 15
        pagina.keyboard.press("Escape")
        pagina.locator(".gm-lettera img").first.click()
        pagina.wait_for_function(
            "() => document.getElementById('gm-grande').naturalWidth > 0")
        assert pagina.evaluate(
            "() => document.getElementById('gm-grande').naturalWidth") == misura[0]
        vetro = pagina.locator("#gm-vetro").bounding_box()
        assert pagina.locator("#gm-grande").bounding_box()["width"] <= vetro["width"] + 1
        assert pagina.locator("#gm-guarda-volto").is_visible()
        pagina.click("#gm-guarda-volto")
        assert round(pagina.locator("#gm-grande").bounding_box()["width"]) == misura[0]
        dove = pagina.evaluate(
            "() => { const v = document.getElementById('gm-vetro');"
            " return [v.scrollLeft + v.clientWidth / 2, v.scrollTop + v.clientHeight / 2]; }")
        assert abs(dove[0] - (riquadro[0] + riquadro[2]) / 2) < 2
        assert abs(dove[1] - (riquadro[1] + riquadro[3]) / 2) < 2
        pagina.keyboard.press("ArrowLeft")
        pagina.wait_for_function(
            "() => document.getElementById('gm-guarda-lettera').textContent === 'Originale'")
        pagina.wait_for_timeout(300)
        assert pagina.evaluate(
            "() => document.getElementById('gm-grande').naturalWidth") == 600
        assert round(pagina.locator("#gm-grande").bounding_box()["width"]) == misura[0]
        browser.close()
    gara.ferma()
    assert errori == []
