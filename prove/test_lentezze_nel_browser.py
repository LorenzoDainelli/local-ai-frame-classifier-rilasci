from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sync_api = pytest.importorskip("playwright.sync_api")


def test_passare_col_mouse_sui_nodi_non_ridisegna_l_albero(archivio_pieno):
    from officina.modello import nodi
    from officina.web.server import app

    padre = nodi.crea(archivio_pieno.connessione, "Ramo finto", None)
    figli = [nodi.crea(archivio_pieno.connessione, f"Foglia finta {n}", padre) for n in range(3)]
    archivio_pieno.connessione.commit()
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    with sync_api.sync_playwright() as p:
        pronto = Path("/opt/pw-browsers/chromium")
        try:
            browser = p.chromium.launch(executable_path=str(pronto) if pronto.exists() else None)
        except sync_api.Error as guasto:
            pytest.skip(f"niente browser: {guasto}")
        pagina = browser.new_page(viewport={"width": 1400, "height": 900})

        def passa(rotta):
            richiesta = rotta.request
            risposta = cliente.request(richiesta.method, richiesta.url.replace("http://prova", ""),
                                       content=richiesta.post_data_buffer,
                                       headers={k: v for k, v in richiesta.headers.items() if k != "host"})
            rotta.fulfill(status=risposta.status_code, body=risposta.content,
                          headers={k: v for k, v in risposta.headers.items()
                                   if k.lower() not in ("content-length", "content-encoding")})

        pagina.route("http://prova/**", passa)
        pagina.add_init_script("""document.addEventListener('albero-aperto',
            () => setTimeout(() => { window.__aperto = true; }, 0));""")
        pagina.goto("http://prova/officina?albero=1")
        pagina.wait_for_function("() => window.__aperto")
        pagina.wait_for_selector(f'#albero-mondo [data-nodo="{figli[-1]}"]')
        pagina.evaluate("""() => {
            window.__nodi = [...document.querySelectorAll('#albero-mondo .nodo')];
            window.__fili = document.querySelector('#fili').firstElementChild;
        }""")
        sveglio = f'#albero-mondo .ponte[data-ponte="{figli[0]}"]'
        assert pagina.locator(sveglio).count() == 0
        pagina.hover(f'#albero-mondo [data-nodo="{figli[0]}"] .nome')
        pagina.wait_for_selector(sveglio)
        assert pagina.locator(f'[data-fantasma="{figli[0]}"].dormiente').count() == 0
        assert pagina.locator(f'.quadratino[data-quadratino="{figli[0]}"].dormiente').count() == 0
        pagina.hover(f'#albero-mondo [data-nodo="{figli[1]}"] .nome')
        pagina.wait_for_selector(f'#albero-mondo .ponte[data-ponte="{figli[1]}"]')
        assert pagina.locator(sveglio).count() == 0
        assert pagina.locator(f'[data-fantasma="{figli[0]}"].dormiente').count() == 1
        assert pagina.evaluate("""() => window.__nodi.every((n) => n.isConnected)
            && document.querySelector('#fili').firstElementChild === window.__fili""")
        nomi = pagina.eval_on_selector_all(
            '#albero-mondo .nodo', "(tutti) => tutti.map((n) => n.querySelector('.nome').textContent)")
        assert nomi.index("Foglia finta 0") < nomi.index("Foglia finta 1") < nomi.index("Foglia finta 2")
        browser.close()


def test_le_fotine_aggiunte_dopo_si_montano_una_volta_sola(archivio_pieno):
    from officina.web.server import app

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    with sync_api.sync_playwright() as p:
        pronto = Path("/opt/pw-browsers/chromium")
        try:
            browser = p.chromium.launch(executable_path=str(pronto) if pronto.exists() else None)
        except sync_api.Error as guasto:
            pytest.skip(f"niente browser: {guasto}")
        pagina = browser.new_page(viewport={"width": 1400, "height": 900})

        def passa(rotta):
            richiesta = rotta.request
            risposta = cliente.request(richiesta.method, richiesta.url.replace("http://prova", ""),
                                       content=richiesta.post_data_buffer,
                                       headers={k: v for k, v in richiesta.headers.items() if k != "host"})
            rotta.fulfill(status=risposta.status_code, body=risposta.content,
                          headers={k: v for k, v in risposta.headers.items()
                                   if k.lower() not in ("content-length", "content-encoding")})

        pagina.route("http://prova/**", passa)
        pagina.goto("http://prova/officina")
        pagina.wait_for_function("() => window.FotinaScena && window.movimenti")
        pagina.evaluate("""() => {
            window.__montate = 0;
            const monta = window.FotinaScena.monta;
            window.FotinaScena.monta = (...a) => { window.__montate += 1; return monta(...a); };
            const scatola = document.createElement("div");
            scatola.innerHTML = '<div><span class="fotina-passa"></span></div><span class="fotina-passa"></span>';
            document.body.append(scatola);
            scatola.append(document.createElement("i"));
        }""")
        pagina.wait_for_function(
            "() => document.querySelectorAll('.fotina-passa:not([data-mv-montata])').length === 0")
        pagina.wait_for_timeout(100)
        assert pagina.evaluate("window.__montate") == 2
        browser.close()


def test_la_galleria_aggiunge_le_foto_senza_rifare_le_schede_gia_mostrate(archivio_pieno):
    from officina.web.server import app

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    with sync_api.sync_playwright() as p:
        pronto = Path("/opt/pw-browsers/chromium")
        try:
            browser = p.chromium.launch(executable_path=str(pronto) if pronto.exists() else None)
        except sync_api.Error as guasto:
            pytest.skip(f"niente browser: {guasto}")
        pagina = browser.new_page(viewport={"width": 1400, "height": 900})

        def passa(rotta):
            richiesta = rotta.request
            risposta = cliente.request(richiesta.method, richiesta.url.replace("http://prova", ""),
                                       content=richiesta.post_data_buffer,
                                       headers={k: v for k, v in richiesta.headers.items() if k != "host"})
            rotta.fulfill(status=risposta.status_code, body=risposta.content,
                          headers={k: v for k, v in risposta.headers.items()
                                   if k.lower() not in ("content-length", "content-encoding")})

        pagina.route("http://prova/**", passa)
        pagina.goto("http://prova/officina")
        esito = pagina.evaluate("""async () => {
            const { Griglia } = await import('/statici/js/griglia.js');
            const finti = (da, quanti) => Array.from({ length: quanti }, (_, n) => ({
                id: da + n, file_id: 0, genere: 'foto', proporzione: [0.75, 1.5, 1, 1.33, 0.56][(da + n) % 5],
                etichette: [{ nome: 'una', confermata: true }, { nome: 'due lunga lunga', confermata: false }] }));
            const righe = (dove) => [...dove.querySelectorAll('.riga-griglia')].map((r) =>
                [r.style.height, [...r.children].map((s) => s.dataset.id + ':' + s.style.width).join(',')]);
            const fai = (mosaico) => {
                const dove = document.createElement('div');
                dove.style.cssText = 'width: 1000px; height: 600px; overflow: auto; position: fixed; top: 0; left: 0';
                document.body.append(dove);
                const griglia = new Griglia(dove, { mosaico });
                griglia.aggiungi(finti(0, 47));
                griglia.aggiungi(finti(47, 30));
                const prima = dove.querySelector('.scheda');
                griglia.aggiungi(finti(77, 23));
                const pezzi = righe(dove);
                const restata = dove.querySelector('.scheda') === prima;
                griglia.disegna();
                return { uguali: JSON.stringify(pezzi) === JSON.stringify(righe(dove)),
                         restata, schede: dove.querySelectorAll('.scheda').length };
            };
            return [fai(true), fai(false)];
        }""")
        assert esito == [{"uguali": True, "restata": True, "schede": 100}] * 2
        browser.close()
