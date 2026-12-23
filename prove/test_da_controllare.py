from __future__ import annotations

import html
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ORA = "2026-09-28 10:00:00"
SANO = {"senza_copia": False, "mancano": [], "liberi": 50_000_000_000}


@pytest.fixture
def computer(monkeypatch):
    from officina.web import da_sistemare

    stato = dict(SANO)
    monkeypatch.setattr(da_sistemare, "_guarda_il_computer", lambda archivio: dict(stato))
    da_sistemare.scorda()
    yield stato
    da_sistemare.scorda()


@pytest.fixture
def cliente(archivio, computer):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _scatto(archivio, numero: int, genere: str = "foto", data: str | None = "2024-05-12T10:00:00",
            origine: str = "exif", schermata: int = 0, presente: int = 1) -> int:
    with archivio.scrittura() as c:
        c.execute("INSERT INTO scatti (id, genere, data_locale, giorno, origine_data, larghezza, altezza, "
                  "sembra_schermata, creato_il) VALUES (?, ?, ?, ?, ?, 400, 300, ?, ?)",
                  (numero, genere, data, data and data[:10], origine if data else "assente", schermata, ORA))
        c.execute("INSERT INTO file_media (id, impronta, dimensione, genere, scatto_id, ruolo, aggiunto_il, "
                  "impronta_occhio) VALUES (?, ?, 1000, ?, ?, 'principale', ?, 'x')",
                  (numero, f"{numero:064x}", "video" if genere == "video" else "immagine", numero, ORA))
        c.execute("INSERT INTO percorsi (id, file_id, percorso, nome, presente, visto_il) "
                  "VALUES (?, ?, ?, ?, ?, ?)",
                  (numero, numero, f"/finto/a/IMG_{numero}.jpg", f"IMG_{numero}.jpg", presente, ORA))
    return numero


def _segnala(archivio, tipo: str, numero: int, dettaglio: str = "") -> None:
    with archivio.scrittura() as c:
        c.execute("INSERT INTO segnalazioni (tipo, scatto_id, file_id, dettaglio, creata_il) "
                  "VALUES (?, ?, ?, ?, ?)", (tipo, numero, numero, dettaglio, ORA))


def _altro_percorso(archivio, numero: int) -> None:
    with archivio.scrittura() as c:
        c.execute("INSERT INTO percorsi (id, file_id, percorso, nome, visto_il) VALUES (?, ?, ?, ?, ?)",
                  (1000 + numero, numero, f"/finto/b/IMG_{numero}.jpg", f"IMG_{numero}.jpg", ORA))


def _salute(archivio, numero: int, esito: str) -> None:
    with archivio.scrittura() as c:
        c.execute("INSERT INTO salute_file (percorso_id, file_id, percorso, esito, controllato_il) "
                  "VALUES (?, ?, ?, ?, ?)", (numero, numero, f"/finto/a/IMG_{numero}.jpg", esito, ORA))


def _doppioni(archivio, *numeri: int) -> str:
    firma = "-".join(str(numero) for numero in numeri)
    with archivio.scrittura() as c:
        for posto, numero in enumerate(numeri):
            c.execute("INSERT INTO doppioni_gruppi VALUES (?, ?, ?, 2, ?)", (firma, numero, posto, ORA))
    return firma


def _metti(archivio, caso: str, quanti: int = 1) -> None:
    for numero in range(1, quanti + 1):
        if caso == "senza-data":
            _scatto(archivio, numero, data=None)
            _segnala(archivio, "senza_data", numero)
        elif caso == "data-indovinata":
            _scatto(archivio, numero, origine="nome")
        elif caso == "schermate":
            _scatto(archivio, numero, schermata=1)
            _segnala(archivio, "schermata", numero)
        elif caso == "messi-da-parte":
            _scatto(archivio, numero)
            _segnala(archivio, "non_si_apre", numero, "corrotto")
        elif caso == "non-trovati":
            _scatto(archivio, numero, presente=0)
        elif caso == "rovinati":
            _scatto(archivio, numero)
            _salute(archivio, numero, "rovinato")
        elif caso == "coppie":
            _scatto(archivio, numero, genere="video")
            _segnala(archivio, "coppia_incerta", numero, "un solo indizio in comune")
        elif caso == "stesso-file":
            _scatto(archivio, numero)
            _altro_percorso(archivio, numero)
            _segnala(archivio, "doppione_percorso", numero)
        elif caso == "non-importati":
            with archivio.scrittura() as c:
                c.execute("INSERT INTO non_importati (percorso, motivo, dettaglio, tentato_il) "
                          "VALUES (?, 'corrotto', 'si interrompe a metà', ?)",
                          (f"/finto/rotto_{numero}.jpg", ORA))
        elif caso == "doppioni":
            _scatto(archivio, numero * 2 - 1)
            _scatto(archivio, numero * 2)
            _doppioni(archivio, numero * 2 - 1, numero * 2)


def _riquadri(pagina: str) -> list[str]:
    return re.findall(r'<section class="ds-carta[^"]*" id="([^"]+)" data-riquadro>', pagina)


def _riquadro(pagina: str, caso: str) -> str:
    trovato = re.search(rf'<section class="ds-carta[^"]*" id="{caso}" data-riquadro>(.*?)</section>',
                        pagina, re.DOTALL)
    assert trovato, caso
    return html.unescape(trovato.group(1))


def _numero_del_menu(pagina: str) -> int:
    voce = re.search(r'<a[^>]*href="/sistemare"[^>]*>(.*?)</a>', pagina, re.DOTALL)
    assert voce
    numero = re.search(r">\s*(\d+)\s*<", voce.group(1))
    return int(numero.group(1)) if numero else 0


UNO = {
    "doppioni": ("Queste due foto sembrano uguali. Quale tieni?", ['data-tieni="1"', 'data-tieni="2"', 'data-tieni=""']),
    "senza-data": ("Quando hai fatto questa foto?", ['data-rispondi="lascia_senza_data"', 'data-elenco="senza-data"',
                                                     'href="/senza-data"', 'href="/?senza_data=1"']),
    "data-indovinata": ("Questa foto è del", ['data-rispondi="data_giusta"', 'data-elenco="data-indovinata"']),
    "schermate": ("Questa foto sembra una schermata. La tieni?",
                  ['action="/elenchi/schermate-tienile"', 'data-rispondi="fuori_archivio"',
                   'data-annulla="rimetti_in_archivio"', 'data-elenco="schermate"', 'href="/?schermate=1"']),
    "rovinati": ("Questo file si è rovinato. Ne hai una copia buona?", ['action="/elenchi/salute/controlla"']),
    "non-trovati": ("Dov'è finita questa foto?", ['action="/elenchi/controlla-i-file"', 'data-elenco="non-trovati"']),
    "messi-da-parte": ("Questa foto non si apre. Riprovo?", ['action="/elenchi/riprova-i-messi-da-parte"',
                                                             'action="/elenchi/togli-messo-da-parte/1"']),
    "non-importati": ("Un file non è entrato in Galleria. Riprovo?", ['action="/elenchi/riprova-tutti"',
                                                                      'data-elenco="non-importati"']),
    "coppie": ("Questo video sembra andare insieme a una foto. Li lascio separati?",
               ['action="/elenchi/visto/coppie"', 'data-elenco="coppie"']),
    "stesso-file": ("Hai questo file in più cartelle. Va bene così?",
                    ['action="/elenchi/visto/stesso-file"', 'data-elenco="stesso-file"']),
}

TANTI = {
    "doppioni": ("Queste due foto sembrano uguali.", "gli altri 5 gruppi"),
    "senza-data": ("Quando hai fatto queste 6 foto?", 'data-elenco="senza-data">Non lo so'),
    "data-indovinata": ("Le date di queste 6 foto sono giuste?", "Guarda le date e rispondi"),
    "schermate": ("Queste 6 foto sembrano schermate. Le tieni?", 'data-caso="schermate"'),
    "rovinati": ("6 file non sono più come prima.", 'data-elenco="rovinati"'),
    "non-trovati": ("Dove sono finite queste 6 foto?", 'data-elenco="non-trovati"'),
    "messi-da-parte": ("Questi 6 scatti non si aprono. Riprovo?", 'data-elenco="messi-da-parte"'),
    "non-importati": ("6 file non sono entrati in Galleria. Riprovo?", 'data-elenco="non-importati"'),
    "coppie": ("6 video sembrano andare insieme a una foto.", 'data-elenco="coppie"'),
    "stesso-file": ("Hai 6 file in più cartelle.", 'data-elenco="stesso-file"'),
}


def test_quando_non_c_e_niente_dice_tutto_a_posto_e_nel_menu_non_c_e_un_numero(archivio, cliente):
    _scatto(archivio, 1)
    pagina = cliente.get("/sistemare").text
    assert "Tutto a posto" in pagina
    assert "Quando serve una tua risposta, nel menu compare un numero." in pagina
    assert _riquadri(pagina) == []
    assert _numero_del_menu(pagina) == 0
    assert _numero_del_menu(cliente.get("/persone").text) == 0
    fondo = pagina[pagina.index('id="controlli"'):]
    assert "Cerca doppioni adesso" in fondo and 'action="/doppioni/guarda"' in fondo
    assert "Controlla i file adesso" in fondo and 'action="/elenchi/controlla-i-file"' in fondo
    assert 'action="/elenchi/salute/controlla"' in fondo


@pytest.mark.parametrize("caso", UNO)
def test_un_caso_solo_ha_la_sua_domanda_e_i_suoi_tasti(archivio, cliente, caso):
    _metti(archivio, caso)
    pagina = cliente.get("/sistemare").text
    assert _riquadri(pagina) == [caso]
    assert "Una cosa aspetta una tua risposta" in pagina
    assert _numero_del_menu(pagina) == 1
    riquadro = _riquadro(pagina, caso)
    domanda, tasti = UNO[caso]
    assert domanda in riquadro
    for tasto in tasti:
        assert tasto in riquadro, tasto
    if caso != "non-importati":
        assert 'src="/miniatura/1"' in riquadro


@pytest.mark.parametrize("caso", TANTI)
def test_quando_sono_molti_si_vede_il_conto_e_come_vederli_tutti(archivio, cliente, caso):
    _metti(archivio, caso, 6)
    riquadro = _riquadro(cliente.get("/sistemare").text, caso)
    for pezzo in TANTI[caso]:
        assert pezzo in riquadro, pezzo
    assert riquadro.count("/miniatura/") <= 4


def test_il_numero_del_menu_e_uguale_ai_riquadri_in_ogni_pagina(archivio, cliente, computer):
    _metti(archivio, "senza-data", 5)
    with archivio.scrittura() as c:
        c.execute("INSERT INTO non_importati (percorso, motivo, dettaglio, tentato_il) "
                  "VALUES ('/finto/x.jpg', 'corrotto', '', ?)", (ORA,))
    computer["senza_copia"] = True
    pagina = cliente.get("/sistemare").text
    assert _riquadri(pagina) == ["senza-data", "copia", "non-importati"]
    assert "3 cose aspettano una tua risposta" in pagina
    for dove in ("/sistemare", "/persone", "/lavoro"):
        assert _numero_del_menu(cliente.get(dove).text) == 3, dove
    assert "3 cose aspettano una tua risposta." in cliente.get("/lavoro").text


def test_nessuna_copia_chiede_di_farla_e_dice_che_le_foto_non_ci_sono(archivio, cliente, computer):
    _scatto(archivio, 1)
    computer["senza_copia"] = True
    riquadro = _riquadro(cliente.get("/sistemare").text, "copia")
    assert "Non hai ancora una copia di riserva. La faccio adesso?" in riquadro
    assert "Le foto no" in riquadro
    assert 'action="/impostazioni/copia"' in riquadro and 'value="/sistemare"' in riquadro
    risposta = cliente.post("/impostazioni/copia", data={"dove_torno": "/sistemare"}, follow_redirects=False)
    assert risposta.headers["location"] == "/sistemare"
    assert archivio.copie_esistenti()


def test_i_modelli_che_mancano_si_scaricano_da_qui_col_loro_peso(archivio, cliente, computer):
    _scatto(archivio, 1)
    computer["mancano"] = [{"quale": "volti", "titolo": "I due modelli dei volti", "solo_librerie": False}]
    riquadro = _riquadro(cliente.get("/sistemare").text, "modelli")
    assert "Manca un modello. Lo scarico?" in riquadro
    assert "Sono 266,0 MB da scaricare" in riquadro
    assert 'action="/modelli/scarica-quel-che-manca"' in riquadro


def test_il_poco_spazio_usa_la_soglia_del_programma(archivio, cliente, computer):
    from officina.prova import SPAZIO_CHE_SERVE
    from officina.web import da_sistemare

    _scatto(archivio, 1)
    computer["liberi"] = SPAZIO_CHE_SERVE
    assert "Il disco è quasi pieno." in _riquadro(cliente.get("/sistemare").text, "spazio")
    computer["liberi"] = SPAZIO_CHE_SERVE + 1
    da_sistemare.scorda()
    assert _riquadri(cliente.get("/sistemare").text) == []


def test_senza_foto_non_si_chiede_niente_del_computer(cliente, computer):
    computer.update(senza_copia=True, liberi=1,
                    mancano=[{"quale": "volti", "titolo": "x", "solo_librerie": False}])
    assert "Tutto a posto" in cliente.get("/sistemare").text


def test_non_lo_so_toglie_la_domanda_ma_la_foto_resta_raggiungibile(archivio, cliente):
    _metti(archivio, "senza-data", 2)
    fatto = cliente.post("/scatti/in-blocco", json={"azione": "lascia_senza_data", "scatti": [1, 2]})
    assert fatto.status_code == 200
    pagina = cliente.get("/sistemare").text
    assert _riquadri(pagina) == []
    assert "2 in tutto" in pagina and 'href="/senza-data"' in pagina


def test_la_risposta_vale_anche_per_gli_scatti_arrivati_da_un_altro_computer(archivio, cliente):
    _scatto(archivio, 1, data=None)
    _scatto(archivio, 2, schermata=1)
    assert _riquadri(cliente.get("/sistemare").text) == ["senza-data", "schermate"]
    cliente.post("/scatti/in-blocco", json={"azione": "lascia_senza_data", "scatti": [1]})
    cliente.post("/elenchi/schermate-tienile")
    assert _riquadri(cliente.get("/sistemare").text) == []


def test_togliere_le_schermate_tocca_solo_quelle_chieste_e_si_annulla(archivio, cliente):
    _metti(archivio, "schermate", 3)
    with archivio.scrittura() as c:
        c.execute("UPDATE segnalazioni SET risolta = 1 WHERE scatto_id = 3")
    quali = cliente.get("/api/sistemare/scatti/schermate").json()["scatti"]
    assert sorted(quali) == [1, 2]
    cliente.post("/scatti/in-blocco", json={"azione": "fuori_archivio", "scatti": quali})
    assert _riquadri(cliente.get("/sistemare").text) == []
    cliente.post("/scatti/in-blocco", json={"azione": "rimetti_in_archivio", "scatti": quali})
    assert _riquadri(cliente.get("/sistemare").text) == ["schermate"]


@pytest.mark.parametrize("caso", ["coppie", "stesso-file"])
def test_va_bene_cosi_chiude_la_domanda_e_non_tocca_i_file(archivio, cliente, caso):
    _metti(archivio, caso, 2)
    conta = "SELECT (SELECT count(*) FROM percorsi), (SELECT count(*) FROM scatti WHERE fuori_archivio = 0)"
    with archivio.lettura() as c:
        prima = tuple(c.execute(conta).fetchone())
    risposta = cliente.post(f"/elenchi/visto/{caso}", follow_redirects=False)
    assert (risposta.status_code, risposta.headers["location"]) == (303, "/sistemare")
    pagina = cliente.get("/sistemare").text
    assert _riquadri(pagina) == [] and "non te lo chiedo più" in pagina
    with archivio.lettura() as c:
        assert tuple(c.execute(conta).fetchone()) == prima
    assert cliente.post("/elenchi/visto/doppioni").status_code == 404


def test_un_file_rovinato_con_un_altra_copia_si_puo_rimettere(archivio, cliente):
    _metti(archivio, "rovinati")
    _altro_percorso(archivio, 1)
    riquadro = _riquadro(cliente.get("/sistemare").text, "rovinati")
    assert "Lo rimetto com'era?" in riquadro and "cartella «rovinati»" in riquadro
    assert 'action="/elenchi/salute/ripara/1"' in riquadro


def test_un_file_cambiato_chiede_se_va_bene(archivio, cliente):
    _scatto(archivio, 1)
    _salute(archivio, 1, "cambiato")
    riquadro = _riquadro(cliente.get("/sistemare").text, "rovinati")
    assert "Va bene così?" in riquadro and 'action="/elenchi/salute/va-bene/1"' in riquadro


@pytest.mark.parametrize(("caso", "pezzi"), [
    ("non-importati", ("rotto_1.jpg", "si interrompe a metà", 'action="/elenchi/riprova/')),
    ("coppie", ("un solo indizio in comune", 'href="/scatto/1"')),
    ("stesso-file", ("IMG_1.jpg", "finto/a", "finto/b", "in 2 cartelle")),
    ("non-trovati", ("IMG_1.jpg",)),
    ("rovinati", ("IMG_1.jpg", "Si è rovinato sul disco.")),
    ("messi-da-parte", ("IMG_1.jpg", 'action="/elenchi/togli-messo-da-parte/1"')),
    ("senza-data", ('data-scatto="1"', 'data-azione="data"', 'data-azione="lascia_senza_data"', "data-tutte")),
    ("data-indovinata", ('data-azione="data_giusta"', "12 maggio 2024")),
    ("schermate", ('data-azione="non_schermata"', 'data-azione="fuori_archivio"')),
])
def test_ogni_elenco_mostra_tutto_con_le_sue_azioni(archivio, cliente, caso, pezzi):
    _metti(archivio, caso, 2)
    elenco = html.unescape(cliente.get(f"/sistemare/elenco/{caso}").text)
    for pezzo in pezzi:
        assert pezzo in elenco, pezzo


def test_un_elenco_lungo_si_carica_a_pezzi(archivio, cliente, monkeypatch):
    from officina.web import riquadri

    monkeypatch.setattr(riquadri, "PER_VOLTA", 4)
    _metti(archivio, "senza-data", 6)
    primo = cliente.get("/sistemare/elenco/senza-data").text
    secondo = cliente.get("/sistemare/elenco/senza-data?da=4").text
    numeri = re.findall(r'data-scatto="(\d+)"', primo) + re.findall(r'data-scatto="(\d+)"', secondo)
    assert sorted(numeri) == ["1", "2", "3", "4", "5", "6"]
    assert 'data-altre="4"' in primo and "data-altre" not in secondo
    assert "data-barra" in primo and "data-barra" not in secondo
    assert cliente.get("/sistemare/elenco/inventato").status_code == 404


def test_la_vecchia_pagina_porta_a_quella_nuova(cliente):
    risposta = cliente.get("/elenchi", follow_redirects=False)
    assert risposta.status_code == 303
    assert risposta.headers["location"] == "/sistemare"


sync_api = pytest.importorskip("playwright.sync_api")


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
def pagina(navigatore, cliente):
    aperta = navigatore.new_page(viewport={"width": 1440, "height": 900})
    errori: list[str] = []
    aperta.on("pageerror", lambda e: errori.append(str(e)))

    def passa(rotta):
        richiesta = rotta.request
        risposta = cliente.request(
            richiesta.method, richiesta.url.replace("http://prova", ""), content=richiesta.post_data_buffer,
            follow_redirects=False,
            headers={k: v.replace("http://prova", "http://testserver")
                     for k, v in richiesta.headers.items() if k != "host"})
        rotta.fulfill(status=risposta.status_code, body=risposta.content,
                      headers={k: v for k, v in risposta.headers.items()
                               if k.lower() not in ("content-length", "content-encoding")})

    aperta.route("http://prova/**", lambda rotta: passa(rotta))
    yield aperta
    aperta.close()
    assert errori == []


def test_nel_browser_si_sceglie_un_doppione_e_si_annulla(archivio, pagina):
    _metti(archivio, "doppioni")
    pagina.goto("http://prova/sistemare")
    pagina.get_by_role("button", name="La seconda").click()
    sync_api.expect(pagina.get_by_role("heading", name="Tutto a posto")).to_be_visible()
    with archivio.lettura() as c:
        assert [r[0] for r in c.execute("SELECT fuori_archivio FROM scatti ORDER BY id")] == [1, 0]
    pagina.get_by_role("button", name="Annulla").click()
    sync_api.expect(pagina.locator("#doppioni")).to_be_visible()
    with archivio.lettura() as c:
        assert [r[0] for r in c.execute("SELECT fuori_archivio FROM scatti ORDER BY id")] == [0, 0]


def test_nel_browser_si_scrive_la_data_dalla_finestra(archivio, pagina):
    _metti(archivio, "senza-data", 2)
    pagina.goto("http://prova/sistemare")
    pagina.get_by_role("button", name="Scrivi la data").click()
    finestra = pagina.locator("#ds-elenco")
    sync_api.expect(finestra.locator("[data-scelti]")).to_have_text("2 scelte")
    metti = finestra.get_by_role("button", name="Scrivi questa data")
    sync_api.expect(metti).to_be_disabled()
    finestra.locator("[data-giorno]").fill("2020-08-15")
    metti.click()
    sync_api.expect(pagina.get_by_role("heading", name="Tutto a posto")).to_be_visible()
    with archivio.lettura() as c:
        assert {r[0] for r in c.execute("SELECT giorno FROM scatti")} == {"2020-08-15"}


def test_nel_browser_scegli_tutte_prende_anche_quelle_non_ancora_caricate(archivio, pagina, monkeypatch):
    from officina.web import riquadri

    monkeypatch.setattr(riquadri, "PER_VOLTA", 3)
    _metti(archivio, "senza-data", 7)
    pagina.goto("http://prova/sistemare")
    pagina.get_by_role("button", name="Non lo so").click()
    finestra = pagina.locator("#ds-elenco")
    sync_api.expect(finestra.locator("[data-scatto]")).to_have_count(3)
    finestra.get_by_role("button", name="Scegli tutte").click()
    sync_api.expect(finestra.locator("[data-scelti]")).to_have_text("7 scelte")
    finestra.get_by_role("button", name="Mostra altri").click()
    sync_api.expect(finestra.locator('[data-scatto][aria-pressed="true"]')).to_have_count(6)


def test_nel_browser_togliere_le_schermate_si_annulla(archivio, pagina):
    _metti(archivio, "schermate", 6)
    pagina.goto("http://prova/sistemare")
    pagina.get_by_role("button", name="Toglile dalla Galleria").click()
    sync_api.expect(pagina.get_by_role("heading", name="Tutto a posto")).to_be_visible()
    pagina.get_by_role("button", name="Annulla").click()
    sync_api.expect(pagina.locator("#schermate")).to_be_visible()


@pytest.mark.parametrize(("ancora", "pannello"), [("", "#st-albero"), ("#salute", "#salute"),
                                                  ("#archivio", "#st-archivio"), ("#pagella", "#pagella")])
def test_nel_browser_stato_porta_ai_dettagli_aperti(archivio, pagina, ancora, pannello):
    _scatto(archivio, 1)
    pagina.goto(f"http://prova/impostazioni?dettagli=1{ancora}")
    sync_api.expect(pagina.locator(pannello)).to_be_visible()
    sync_api.expect(pagina.locator("#dettagli")).to_be_visible()
    sync_api.expect(pagina.locator('#indice a[href="#dettagli"]')).to_have_class("qui")


def test_nel_browser_i_dettagli_si_caricano_solo_aprendoli(archivio, pagina):
    chieste = []
    pagina.on("request", lambda richiesta: chieste.append(richiesta.url))
    pagina.goto("http://prova/impostazioni")
    sync_api.expect(pagina.locator("#aspetto")).to_be_visible()
    assert not any("/impostazioni/dettagli" in url for url in chieste)
    pagina.locator('#indice a[href="#dettagli"]').click()
    sync_api.expect(pagina.locator("#st-tab-modelli")).to_be_visible()
    pagina.locator("#st-tab-modelli").click()
    sync_api.expect(pagina.locator("#salute")).to_be_visible()
    assert sum("/impostazioni/dettagli" in url for url in chieste) == 1
