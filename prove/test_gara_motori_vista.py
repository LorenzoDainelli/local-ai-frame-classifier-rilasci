from __future__ import annotations

import json
from pathlib import Path

import pytest

PIL = pytest.importorskip("PIL")
from PIL import Image

from officina.errori import ErroreOfficina
from officina.miglioria import gara_motori
from officina.miglioria import gara_motori_file as gs


def _cliente(monkeypatch):
    from fastapi.testclient import TestClient

    from officina.web.server import app
    from officina.web.strade import gara_motori as strada

    monkeypatch.setattr(strada, "_gara", None)
    return TestClient(app, client=("127.0.0.1", 51000)), strada


def _gara_finita(cartella: Path, con_volto: bool = False, uguali=None) -> dict:
    uno = {"id": 1, "nome": "a.jpg", "file": "1.png", "larghezza": 60, "altezza": 40,
           "arrivo": [120, 80], "nell_archivio": True, "persone": []}
    (cartella / gara_motori.ORIGINALI).mkdir(parents=True)
    Image.new("RGB", (60, 40), (10, 20, 30)).save(cartella / gara_motori.ORIGINALI / "1.png")
    (cartella / gara_motori.STATO).write_text(json.dumps({"foto": [uno], "prossimo": 2}))
    fatte = cartella / gara_motori.FATTE / "1"
    for numero, base in enumerate(gs.BASI):
        posto = gs.file_fatto(fatte, base, gs.NIENTE)
        posto.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (120, 80), (numero * 40, 90, 200)).save(posto)
        if con_volto:
            for altro, volti in enumerate(gs.VOLTI):
                volto = gs.file_volto(fatte, base, volti)
                volto.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (32, 32), (numero * 40, altro * 60, 9)).save(volto)
    if con_volto:
        (fatte / gs.RIQUADRO).write_text(json.dumps([0.1, 0.1, 0.5, 0.5]))
        Image.new("RGB", (32, 32), (1, 2, 3)).save(gs.file_volto(fatte, None, None))
    if uguali is not None:
        (fatte / gs.UGUALI).write_text(json.dumps(uguali))
    return uno


@pytest.fixture
def gara(tmp_path):
    cartella = tmp_path / "gara-motori"
    _gara_finita(cartella)
    return gara_motori.GaraMotori(None, cartella)


def test_le_domande_sono_alla_cieca_finche_non_hai_votato_tutto(gara):
    domande = gara.domande()
    assert [(d["foto_id"], d["domanda"], d["lettere"]) for d in domande] == [
        (1, "intera", list("ABCDE"))]
    assert domande[0]["motori"] is None
    assert "kandinsky" not in json.dumps(domande)
    gara.segna(1, "intera", "B", "migliore")
    assert gara.domande()[0]["motori"] is None
    gara.finisci(1, "intera")
    svelati = gara.domande()[0]["motori"]
    lettere = gara.voto()["lettere"]["1|intera"]
    assert svelati == {lettera: [nome] for lettera, nome in lettere.items()}
    assert sorted(n for nomi in svelati.values() for n in nomi) == sorted(
        gs.nome_di(base, gs.NIENTE) for base in gs.BASI)


def test_il_conto_mette_in_cima_la_versione_scelta(gara):
    gara.domande()
    assert gara.conto()["finita"] is False
    gara.segna(1, "intera", "C", "migliore")
    gara.segna(1, "intera", gara_motori.ORIGINALE, "buona")
    gara.finisci(1, "intera")
    conto = gara.conto()
    assert conto["finita"] is True
    primo = conto["classifiche"]["intera"][0]
    assert primo["nome"] == gara.voto()["lettere"]["1|intera"]["C"] and primo["punti"] == 3


def test_le_lettere_restano_le_stesse_a_ogni_apertura(tmp_path):
    cartella = tmp_path / "gara-motori"
    _gara_finita(cartella)
    prima = gara_motori.GaraMotori(None, cartella).voto()
    gara_motori.GaraMotori(None, cartella).domande()
    lettere = gara_motori.GaraMotori(None, cartella).voto()["lettere"]
    assert prima["lettere"] == {} and lettere == gara_motori.GaraMotori(None, cartella).voto()["lettere"]
    assert lettere["1|intera"] == gara_motori.lettere_di(
        "1|intera", sorted(gs.nome_di(b, gs.NIENTE) for b in gs.BASI))


def test_i_volti_identici_diventano_una_lettera(tmp_path):
    cartella = tmp_path / "gara-motori"
    uniti = [gs.nome_di(gs.KANDINSKY, v) for v in gs.VOLTI]
    _gara_finita(cartella, con_volto=True, uguali=[uniti])
    gara = gara_motori.GaraMotori(None, cartella)
    volto = next(d for d in gara.domande() if d["domanda"] == gara_motori.VOLTO)
    assert len(volto["lettere"]) == len(gs.BASI) * len(gs.VOLTI) - len(uniti) + 1
    assert volto["riquadro"] is not None


def test_un_segno_sbagliato_si_rifiuta(gara):
    gara.domande()
    for argomenti in ((1, "intera", "Z", "buona"), (1, "volto", "A", "buona"),
                      (1, "intera", "A", "stupenda"), (9, "intera", "A", "buona")):
        with pytest.raises(ErroreOfficina):
            gara.segna(*argomenti)


def test_dati_illeggibili_non_si_toccano(tmp_path):
    cartella = tmp_path / "gara-motori"
    _gara_finita(cartella)
    (cartella / gara_motori.VOTO).write_text("{rotto")
    gara = gara_motori.GaraMotori(None, cartella)
    with pytest.raises(ErroreOfficina):
        gara.domande()
    assert (cartella / gara_motori.VOTO).read_text() == "{rotto"


def test_svuota_toglie_la_gara(gara):
    gara.svuota()
    assert not gara.cartella.exists()
    assert gara.come_va()["foto"] == []


def test_il_resoconto_non_dice_nomi(archivio, tmp_path):
    cartella = tmp_path / "gara-motori"
    _gara_finita(cartella)
    testo = gara_motori.GaraMotori(archivio, cartella).resoconto()
    assert testo.startswith("Gara dei motori · dettagli tecnici")
    assert "a.jpg" not in testo


def test_la_pagina_si_riguarda_ma_non_si_rifa(archivio, monkeypatch):
    cliente, strada = _cliente(monkeypatch)
    _gara_finita(Path(archivio.dove.modelli) / gara_motori.CARTELLA)
    pagina = cliente.get("/gara-motori")
    assert pagina.status_code == 200 and "La gara è finita e ha vinto Kandinsky" in pagina.text
    for via in ("aggiungi", "avvia", "ferma", "aggiungi-scatti", "1/togli"):
        assert cliente.post(f"/api/gara-motori/{via}").status_code in (404, 405)
    stato = cliente.get("/api/gara-motori").json()
    assert stato["foto"][0]["fatte"] == {"intera": 5, "volto": 0}
    domande = cliente.get("/api/gara-motori/domande").json()["domande"]
    assert domande[0]["lettere"] == list("ABCDE")
    vista = cliente.get("/api/gara-motori/1/intera/C.jpg")
    assert vista.status_code == 200 and vista.headers["content-type"] == "image/jpeg"
    assert cliente.get("/api/gara-motori/1/intera/originale.jpg").status_code == 200
    assert cliente.get("/api/gara-motori/1/intera/Z.jpg").status_code == 404
    assert cliente.get("/api/gara-motori/9/intera/originale.jpg").status_code == 404
    risposta = cliente.post("/api/gara-motori/1/segna",
                            json={"domanda": "intera", "lettera": "B", "livello": "migliore"})
    assert risposta.status_code == 200 and risposta.json()["livelli"] == {"B": "migliore"}
    assert cliente.post("/api/gara-motori/1/segna",
                        json={"domanda": "intera", "lettera": "Z"}).status_code == 409
    assert cliente.post("/api/gara-motori/1/finita",
                        json={"domanda": "intera"}).json()["votate"] == 1
    assert cliente.get("/api/gara-motori/conto").json()["finita"] is True
    resoconto = cliente.get("/api/gara-motori/resoconto")
    assert resoconto.headers["cache-control"] == "no-store"
    assert cliente.post("/api/gara-motori/svuota").status_code == 200
    assert cliente.get("/api/gara-motori").json()["foto"] == []
    strada.la_gara(archivio)


def test_il_banco_prove_porta_a_riguardare_la_gara():
    cartella = Path(__file__).resolve().parents[1] / "officina/web/templates"
    testo = (cartella / "banco-prove.html").read_text(encoding="utf-8")
    assert 'href="/gara-motori">Riguarda la gara' in testo
    assert "{% if gara_motori_c_e %}" in testo


def test_pagina_nel_browser(archivio, monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    cliente, _ = _cliente(monkeypatch)
    _gara_finita(Path(archivio.dove.modelli) / gara_motori.CARTELLA)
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
                               if k.lower() not in ("content-length", "content-encoding")})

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
        assert pagina.locator(".gm-lettera").count() == 5
        assert "Kandinsky" not in pagina.locator("#gm-voto").inner_text()
        browser.close()
    assert errori == []
