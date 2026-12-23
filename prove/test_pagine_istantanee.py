from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from prove.test_ritocca_nel_browser import _apri

sync_api = pytest.importorskip("playwright.sync_api")

STRUMENTI = Path(__file__).resolve().parent.parent / "strumenti"

SPIA = """(() => {
    window.__letture = 0;
    window.__inUscita = false;
    const conta = (proto, nome) => {
        const d = Object.getOwnPropertyDescriptor(proto, nome);
        if (!d) return;
        if (d.get) Object.defineProperty(proto, nome, { ...d, get() { if (window.__inUscita) window.__letture += 1; return d.get.call(this); } });
        else if (typeof d.value === "function") proto[nome] = function (...a) { if (window.__inUscita) window.__letture += 1; return d.value.apply(this, a); };
    };
    for (const nome of ["scrollTop", "scrollLeft", "offsetParent", "offsetWidth", "offsetHeight", "clientWidth", "clientHeight"]) {
        conta(Element.prototype, nome);
        conta(HTMLElement.prototype, nome);
    }
    conta(Element.prototype, "getBoundingClientRect");
    for (const nome of ["scrollX", "scrollY", "innerHeight", "innerWidth"]) {
        const d = Object.getOwnPropertyDescriptor(window, nome);
        if (d && d.get) Object.defineProperty(window, nome, { ...d, get() { if (window.__inUscita) window.__letture += 1; return d.get.call(this); } });
    }
    addEventListener("pagehide", () => { window.__inUscita = true; }, true);
    addEventListener("load", () => setTimeout(() => addEventListener("pagehide", () => {
        sessionStorage.setItem("letture-in-uscita", String(window.__letture));
        sessionStorage.setItem("linea-in-uscita", sessionStorage.getItem("officina-linea") || "0");
    })), { once: true });
    addEventListener("pagereveal", (e) => {
        sessionStorage.setItem("passaggio", e.viewTransition ? "si" : "no");
    });
})();"""


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


@pytest.fixture
def cliente_con_dati(tmp_path, monkeypatch):
    from officina.archivio import accesso

    sys.path.insert(0, str(STRUMENTI))
    import cronometro

    dove = tmp_path / "archivio"
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(dove))
    archivio = cronometro.costruisci(dove, 400)
    from officina.web.server import app

    yield TestClient(app, client=("127.0.0.1", 51000)), archivio
    accesso.chiudi(con_copia=False)


def _regole(html: str) -> dict:
    trovate = re.findall(r'<script type="speculationrules">(.*?)</script>', html, re.DOTALL)
    assert len(trovate) == 1
    return json.loads(trovate[0])


def _si_prepara(indirizzo: str, regola: dict) -> bool:
    condizioni = regola["where"]["and"]
    sono = [c["href_matches"] for c in condizioni if "href_matches" in c]
    no = [p for c in condizioni if "not" in c and "href_matches" in c["not"] for p in c["not"]["href_matches"]]

    def combacia(modello):
        return indirizzo.startswith(modello[:-1]) if modello.endswith("*") else indirizzo == modello

    return all(combacia(m) for m in sono) and not any(combacia(m) for m in no)


def _cambi(archivio) -> int:
    return archivio.connessione.total_changes - archivio._di_servizio


def test_le_pagine_si_preparano_prima_scaricandole_e_poi_per_intero(cliente_con_dati):
    cliente, _ = cliente_con_dati
    regole = _regole(cliente.get("/").text)
    assert set(regole) == {"prefetch", "prerender"}
    assert regole["prefetch"] == regole["prerender"]
    assert regole["prefetch"][0]["eagerness"] in {"moderate", "conservative"}


def test_preparare_una_pagina_non_cambia_niente_nell_archivio(cliente_con_dati):
    cliente, archivio = cliente_con_dati
    casa = cliente.get("/")
    regola = _regole(casa.text)["prerender"][0]
    menu = re.findall(r'<a [^>]*class="[^"]*\bvoce\b[^"]*"[^>]*href="(/[^"#]*)"', casa.text)
    menu += re.findall(r'<a [^>]*href="(/[^"#]*)"[^>]*class="[^"]*\bvoce\b', casa.text)
    da_vedere = ["/"] + sorted(set(menu))
    assert len(da_vedere) >= 8
    visti, provati = set(), []
    while da_vedere and len(provati) < 120:
        indirizzo = da_vedere.pop(0)
        if indirizzo in visti or not _si_prepara(indirizzo, regola):
            continue
        visti.add(indirizzo)
        prima = _cambi(archivio)
        risposta = cliente.get(indirizzo, headers={"accept": "text/html", "sec-purpose": "prefetch"},
                               follow_redirects=False)
        assert _cambi(archivio) == prima, indirizzo
        provati.append(indirizzo)
        if risposta.status_code == 200 and "text/html" in risposta.headers.get("content-type", ""):
            for altro in re.findall(r'href="(/[^"#]*)"', risposta.text):
                altro = altro.replace("&amp;", "&")
                if altro not in visti and urlsplit(altro).path.count("/") <= 3:
                    da_vedere.append(altro)
    assert len(provati) >= 10


def _rispondi(rotta, cliente):
    richiesta = rotta.request
    risposta = cliente.request(richiesta.method, richiesta.url.replace("http://prova", ""),
                               content=richiesta.post_data_buffer,
                               headers={k: v.replace("http://prova", "http://testserver")
                                        for k, v in richiesta.headers.items() if k != "host"})
    rotta.fulfill(status=risposta.status_code, body=risposta.content,
                  headers={k: v for k, v in risposta.headers.items()
                           if k.lower() not in ("content-length", "content-encoding")})


def _trattieni(pagina, cliente, strada: str) -> list:
    trattenute = []

    def passa(rotta):
        richiesta = rotta.request
        if urlsplit(richiesta.url).path == strada and richiesta.resource_type == "document":
            trattenute.append(rotta)
            return
        _rispondi(rotta, cliente)

    pagina.unroute("http://prova/**")
    pagina.route("http://prova/**", passa)
    return trattenute


def test_fra_le_pagine_niente_dissolvenza_e_uscita_senza_ricalcoli(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.add_init_script(SPIA)
        trattenute = _trattieni(pagina, cliente, "/persone")
        pagina.goto("http://prova/miglioramento")
        pagina.wait_for_selector(".zona-principale")
        pagina.wait_for_load_state("load")
        pagina.wait_for_timeout(100)
        alto = pagina.evaluate("() => { const m = document.querySelector('.zona-principale');"
                               " m.scrollTop = 140; return m.scrollTop; }")
        assert alto > 0
        pagina.wait_for_timeout(100)
        attenuati = pagina.evaluate("""() => new Promise((fatto) => {
            document.querySelector('aside.nav-a a.voce[href="/persone"]').click();
            setTimeout(() => fatto([document.querySelectorAll('#contenuto > .sta-andando').length,
                                    document.body.classList.contains('sta-andando'),
                                    document.getElementById('linea-caricamento').classList.contains('parte')]), 400);
        })""")
        assert attenuati[0] >= 1 and attenuati[1] is False and attenuati[2] is True
        assert len(trattenute) == 1
        _rispondi(trattenute[0], cliente)
        pagina.wait_for_url("**/persone")
        pagina.wait_for_load_state("load")
        assert pagina.evaluate("sessionStorage.getItem('letture-in-uscita')") == "0"
        assert pagina.evaluate("sessionStorage.getItem('passaggio')") == "no"
        posti = pagina.evaluate("JSON.parse(sessionStorage.getItem('torna.posti'))")
        scorrono = posti["/miglioramento"]["scorrono"]
        assert [s[1] for s in scorrono] == [alto]
        linea = float(pagina.evaluate("sessionStorage.getItem('linea-in-uscita')"))
        assert 0.05 < linea < 0.82
        assert not errori, errori
        browser.close()


def test_la_foto_aperta_dalla_griglia_conserva_il_suo_passaggio(cliente):
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _apri(p, cliente)
        pagina.add_init_script(SPIA)
        pagina.goto("http://prova/")
        pagina.wait_for_selector(".scheda .immagine img")
        pagina.wait_for_load_state("load")
        pagina.wait_for_function("() => [...document.querySelectorAll('.scheda .immagine img')].some((i) => i.complete && i.naturalWidth)")
        scheda = pagina.locator(".scheda:has(.immagine img)").first
        scheda.locator(".immagine img").click()
        pagina.wait_for_url("**/scatto/**")
        pagina.wait_for_load_state("load")
        assert pagina.evaluate("sessionStorage.getItem('passaggio')") == "si"
        assert not errori, errori
        browser.close()


def test_il_carattere_arriva_da_un_indirizzo_che_non_si_richiede_ogni_volta(cliente_con_dati):
    cliente, _ = cliente_con_dati
    html = cliente.get("/lavoro").text
    caricato = re.search(r'<link rel="preload" href="(/statici/caratteri/figtree\.woff2\?v=[0-9a-f]+)" as="font"', html)
    assert caricato
    assert f'src: url("{caricato.group(1)}")' in html
    risposta = cliente.get(caricato.group(1))
    assert risposta.status_code == 200
    assert "immutable" in risposta.headers["cache-control"]
