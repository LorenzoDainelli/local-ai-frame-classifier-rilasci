from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sync_api = pytest.importorskip("playwright.sync_api")

SCHERMI = ({"width": 1280, "height": 720}, {"width": 1536, "height": 864}, {"width": 1920, "height": 1080})


@pytest.fixture(scope="module")
def navigatore():
    with sync_api.sync_playwright() as p:
        pronto = Path("/opt/pw-browsers/chromium")
        try:
            browser = p.chromium.launch(executable_path=str(pronto) if pronto.exists() else None)
        except sync_api.Error as guasto:
            pytest.skip(f"niente browser: {guasto}")
        yield browser
        browser.close()


@pytest.fixture
def cliente(archivio_pieno):
    from officina.importazione import gruppi
    from officina.modello import nodi
    from officina.web.server import app

    with archivio_pieno.scrittura() as connessione:
        gruppi.trova_o_crea(connessione, "Gruppo di prova")
        cucina = nodi.crea(connessione, "Cucina")
        nodi.crea(connessione, "Pentola", cucina)
    return TestClient(app, client=("127.0.0.1", 51000))


def _apri(navigatore, cliente, schermo):
    pagina = navigatore.new_page(viewport=schermo)
    errori: list[str] = []
    pagina.on("pageerror", lambda e: errori.append(f"js: {e}"))
    pagina.on("console", lambda m: errori.append(f"console: {m.text}") if m.type == "error" else None)

    def passa(rotta):
        richiesta = rotta.request
        indirizzo = richiesta.url.replace("http://prova", "")
        risposta = cliente.request(richiesta.method, indirizzo, content=richiesta.post_data_buffer,
                                   headers={k: v.replace("http://prova", "http://testserver")
                                            for k, v in richiesta.headers.items() if k != "host"})
        if risposta.status_code >= 500:
            errori.append(f"{risposta.status_code} {richiesta.method} {indirizzo}")
        rotta.fulfill(status=risposta.status_code, body=risposta.content,
                      headers={k: v for k, v in risposta.headers.items()
                               if k.lower() not in ("content-length", "content-encoding")})

    pagina.route("http://prova/**", passa)
    pagina.route(lambda indirizzo: not indirizzo.startswith(("http://prova", "data:", "blob:")),
                 lambda rotta: (errori.append(f"fuori: {rotta.request.url}"), rotta.abort()))
    pagina.goto("http://prova/officina", wait_until="load")
    pagina.wait_for_selector(".ambito-bottone")
    pagina.wait_for_timeout(400)
    return pagina, errori


def _scelta(pagina) -> str:
    return pagina.eval_on_selector("#schede [aria-selected='true']", "b => b.dataset.parte")


@pytest.mark.parametrize("schermo", SCHERMI, ids=lambda s: f"{s['width']}")
def test_la_riga_in_alto_sta_su_una_riga_sola_e_dentro_la_colonna(navigatore, cliente, schermo):
    pagina, errori = _apri(navigatore, cliente, schermo)
    try:
        misure = pagina.evaluate("""() => {
            const riga = document.getElementById("schede-riga").getBoundingClientRect();
            const pezzi = [...document.querySelectorAll("#schede-riga > *")]
                .filter((e) => !e.hidden && e.getClientRects().length)
                .map((e) => { const r = e.getBoundingClientRect(); return {nome: e.className || e.id, alto: r.top, basso: r.bottom, destra: r.right, largo: r.width}; });
            return {riga: {sinistra: riga.left, destra: riga.right, alto: riga.top, basso: riga.bottom}, pezzi};
        }""")
        nomi = [p["nome"] for p in misure["pezzi"]]
        for atteso in ("torna-tondo et-indietro", "torna-titolo", "ambito", "et-schede", "et-cerca", "et-salvato"):
            assert any(atteso in n for n in nomi), (atteso, nomi)
        for pezzo in misure["pezzi"]:
            assert pezzo["alto"] >= misure["riga"]["alto"] - 0.5 and pezzo["basso"] <= misure["riga"]["basso"] + 0.5, pezzo
            assert pezzo["destra"] <= misure["riga"]["destra"] + 0.5, pezzo
            assert pezzo["largo"] > 0, pezzo
        cerca = next(p for p in misure["pezzi"] if "et-cerca" in p["nome"])
        assert cerca["largo"] >= 100
        assert not pagina.query_selector(".et-guida, #non-finiti")
        assert pagina.get_attribute(".et-indietro", "href") == "/lavoro"
        assert pagina.inner_text(".torna-titolo .et-titolo") == "Etichetta"
        assert errori == []
    finally:
        pagina.close()


def test_ogni_comando_della_riga_in_alto_funziona(navigatore, cliente):
    pagina, errori = _apri(navigatore, cliente, {"width": 1280, "height": 720})
    try:
        assert _scelta(pagina) == "0"
        for parte in ("1", "2", "0"):
            pagina.click(f"#schede [data-parte='{parte}']")
            assert _scelta(pagina) == parte
        pagina.click(".et-tela")
        for tasto, parte in (("w", "1"), ("e", "2"), ("q", "0")):
            pagina.keyboard.press(tasto)
            assert _scelta(pagina) == parte

        pagina.click(".et-tela")
        pagina.keyboard.press("Control+f")
        assert pagina.evaluate("document.activeElement.id") == "cerca"
        pagina.keyboard.press("Escape")
        pagina.click(".et-tela")
        pagina.keyboard.press("/")
        assert pagina.evaluate("document.activeElement.id") == "cerca"

        pagina.fill("#cerca", "pent")
        pagina.wait_for_selector("#risultati:not([hidden]) [data-ris]")
        sopra = pagina.evaluate("""() => {
            const voce = document.querySelector("#risultati [data-ris]").getBoundingClientRect();
            const campo = document.getElementById("cerca").getBoundingClientRect();
            const x = voce.left + voce.width / 2, y = voce.top + voce.height / 2;
            const qui = document.elementFromPoint(x, y);
            return {sotto: voce.top >= campo.bottom, dentro: voce.right <= innerWidth && voce.bottom <= innerHeight,
                    visibile: !!qui && !!qui.closest("#risultati")};
        }""")
        assert sopra == {"sotto": True, "dentro": True, "visibile": True}
        pagina.keyboard.press("Enter")
        pagina.wait_for_function("() => document.getElementById('risultati').hidden")
        assert pagina.input_value("#cerca") == ""

        pagina.click("#schede [data-parte='1']")
        pagina.fill("#cerca", "zz")
        assert pagina.get_attribute("#cerca", "placeholder") == "Cerca una persona…"
        pagina.fill("#cerca", "")
        pagina.click("#schede [data-parte='0']")

        pagina.click(".ambito-bottone")
        assert pagina.get_attribute(".ambito-bottone", "aria-expanded") == "true"
        voce = pagina.query_selector(".ambito-lista .ambito-voce:not(.scelta)")
        riquadro = voce.bounding_box()
        assert pagina.evaluate("([x, y]) => !!document.elementFromPoint(x, y).closest('.ambito-lista')",
                               [riquadro["x"] + riquadro["width"] / 2, riquadro["y"] + riquadro["height"] / 2])
        with pagina.expect_navigation():
            voce.click()
        pagina.wait_for_selector(".ambito-bottone")
        assert "Gruppo di prova" in pagina.inner_text(".ambito-bottone")

        assert pagina.is_visible("#salvato")
        assert errori == []
    finally:
        pagina.close()


def test_l_avviso_del_taglio_non_si_vede_su_uno_scatto_normale(navigatore, cliente):
    pagina, errori = _apri(navigatore, cliente, {"width": 1280, "height": 720})
    try:
        pagina.wait_for_function("() => document.getElementById('dal-taglio').hidden")
        assert not pagina.is_visible("#dal-taglio")
        nascosti = pagina.evaluate("""() => [...document.querySelectorAll('[hidden]')]
            .filter((e) => e.getClientRects().length).map((e) => e.id || e.className)""")
        assert nascosti == []
        assert errori == []
    finally:
        pagina.close()


def test_accanto_a_senza_volto_si_sceglie_la_faccia(navigatore, cliente, archivio_pieno):
    from officina.archivio.database import adesso, tutti, uno
    from officina.modello import persone

    c = archivio_pieno.connessione
    anna = persone.crea(c, "Anna")
    for riga in tutti(c, "SELECT id FROM scatti"):
        c.execute("INSERT INTO volti (scatto_id, riquadro, area, nitidezza, sicurezza, modello, "
                  "versione, trovato_il) VALUES (?, '[0.1,0.1,0.2,0.2]', 0.04, 1.0, 0.9, "
                  "'volti', '1', ?)", (riga["id"], adesso()))
        persone.metti_a_mano(c, riga["id"], anna)
    c.commit()
    pagina, errori = _apri(navigatore, cliente, {"width": 1280, "height": 720})
    try:
        pagina.click("#schede [data-parte='1']")
        pagina.wait_for_selector(".et-scegli-volto [data-suo-volto]")
        assert "senza volto" in pagina.inner_text(".et-pillola.et-mio")
        volto = int(pagina.get_attribute("[data-suo-volto]", "data-suo-volto"))
        pagina.click("[data-suo-volto]")
        pagina.wait_for_function("() => !document.querySelector('.et-scegli-volto')")
        assert "senza volto" not in pagina.inner_text(".et-pillola.et-mio")
        riga = uno(c, "SELECT persona_id, deciso_da FROM volti WHERE id = ?", volto)
        assert (riga["persona_id"], riga["deciso_da"]) == (anna, "utente")
        assert [e for e in errori if "/volto/" not in e and "Failed to load resource" not in e] == []
    finally:
        pagina.close()


def test_nessuna_persona_e_non_so_dove_spariscono_se_ce_ne_e_una(navigatore, archivio_pieno):
    from officina.archivio.database import tutti
    from officina.importazione import gruppi
    from officina.modello import persone, posti
    from officina.web.server import app

    with archivio_pieno.scrittura() as connessione:
        gruppi.trova_o_crea(connessione, "Gruppo di prova")
        chi = persone.crea(connessione, "Qualcuno")
        dove = posti.crea(connessione, "Da qualche parte")
        for riga in tutti(connessione, "SELECT id FROM scatti"):
            persone.metti_a_mano(connessione, riga["id"], chi)
            posti.metti(connessione, riga["id"], dove)
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    pagina, errori = _apri(navigatore, cliente, {"width": 1280, "height": 720})
    try:
        pagina.wait_for_selector(f"#pillole-persone [data-gente='{chi}']")
        pagina.wait_for_selector(f"#pillole-luogo [data-pmio='{dove}']")
        assert not pagina.query_selector("#pillole-persone [data-nessuna]")
        assert not pagina.query_selector("#pillole-luogo [data-nonso]")
        pagina.click(f"#pillole-persone [data-gente='{chi}']")
        pagina.wait_for_selector("#pillole-persone [data-nessuna]")
        pagina.click(f"#pillole-luogo [data-pmio='{dove}']")
        pagina.wait_for_selector("#pillole-luogo [data-nonso]")
        assert errori == []
    finally:
        pagina.close()
