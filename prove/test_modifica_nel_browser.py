from __future__ import annotations

import json
from pathlib import Path

import numpy
import pytest

from officina.archivio.database import tutti, uno
from officina.ritocco import taglio
from officina.web.strade import taglio as taglio_web
from prove import test_ritocco_video as nel_video
from prove.test_modifica import (
    ALTA,
    IN_ALTO,
    LARGA,
    LATO,
    _pronte,
    _quadri,
    _video,
    _x,
    cestino,
)
from prove.test_modifica_web import _scatto, _tutti_da_rivedere
from prove.test_ritocca_nel_browser import _apri
from prove.test_ritocco_video import _aspetta
from prove.test_video_specchiati import MATRICI, _atteso, _gira

sync_api = pytest.importorskip("playwright.sync_api")

apri = nel_video.apri
importato = nel_video.importato
sam3 = nel_video.sam3
turno_pulito = nel_video.turno_pulito
__all__ = ["cestino"]

STATO = "[data-rv-stato]"


@pytest.fixture
def verso() -> str:
    return "dritto"


@pytest.fixture
def cartella(tmp_path, verso) -> Path:
    dove = tmp_path / "foto"
    _gira(_video(dove / "IMG_0200.MP4", codec="libvpx-vp9"), MATRICI[verso])
    return dove


def _entra(p, cliente, archivio, larghezza: int = 1440):
    browser, pagina, errori = _apri(p, cliente, larghezza)
    pagina.finestrelle = []
    pagina.chieste = []

    def chiusa(finestrella):
        pagina.finestrelle.append(finestrella.type)
        finestrella.dismiss()

    pagina.on("dialog", chiusa)
    pagina.on("request", lambda r: pagina.chieste.append((r.method, r.url, r.post_data)))
    pagina.goto(f"http://prova/scatto/{_scatto(archivio)}")
    pagina.locator("[data-apri-taglia]").click()
    pagina.wait_for_url("**/taglio/*")
    sync_api.expect(pagina.locator("#tg-stato")).to_be_hidden()
    pagina.wait_for_function("() => document.getElementById('tg-video').readyState >= 2")
    return browser, pagina, errori


def _vai(pagina, secondi: float) -> None:
    pagina.evaluate("""(s) => new Promise((fatto) => {
        const video = document.getElementById('tg-video');
        video.addEventListener('seeked', () => fatto(), { once: true });
        video.currentTime = s;
    })""", secondi)


def _pezzo(pagina, da: float, a: float) -> None:
    _vai(pagina, da)
    pagina.keyboard.press("i")
    _vai(pagina, a)
    pagina.keyboard.press("o")


def _clic(pagina, x: float, y: float, **come) -> None:
    pagina.locator("[data-rv-mano]").click(**come, position=_dove(pagina, x, y))


def _dove(pagina, x: float, y: float) -> dict:
    scatola = pagina.locator("[data-rv-mano]").bounding_box()
    return {"x": scatola["width"] * x, "y": scatola["height"] * y}


def _nel_quadrato(numero: int) -> tuple[float, float]:
    return (_x(numero) + LATO / 2) / LARGA, (IN_ALTO + LATO / 2) / ALTA


def _seguita(pagina, quante: int = 1) -> None:
    righe = pagina.locator(".rtv-parte .rtv-come")
    sync_api.expect(righe).to_have_count(quante, timeout=30000)
    for i in range(quante):
        sync_api.expect(righe.nth(i)).to_contain_text("Seguita", timeout=30000)


def _al_ritocco(pagina) -> list:
    return [voce for voce in pagina.chieste if "/api/ritocco-video/" in voce[1]]


def _fine(browser, pagina, errori) -> None:
    assert not errori, errori
    assert pagina.finestrelle == []
    browser.close()


def test_chi_taglia_soltanto_non_chiede_niente_al_ritocco(apri, importato, sam3, cartella):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        sync_api.expect(pagina.locator("#tg-coperte")).to_be_hidden()
        _pezzo(pagina, 1.2, 1.8)
        pagina.locator("#tg-apri-salva").click()
        sync_api.expect(pagina.locator("#tg-attento")).to_be_hidden()
        sync_api.expect(pagina.locator("#tg-scelte-come")).to_be_hidden()
        pagina.locator("#tg-salva").click()
        sync_api.expect(pagina.locator("#tg-ultimo")).to_be_visible()
        assert _al_ritocco(pagina) == []
        [corpo] = [json.loads(dati) for metodo, indirizzo, dati in pagina.chieste
                   if metodo == "POST" and "/api/taglio/" in indirizzo]
        assert sorted(corpo) == ["come", "giunte", "pezzi", "sostituisci"]
        pagina.locator("#tg-indietro").click()
        pagina.wait_for_url("**/scatto/*")
        _fine(browser, pagina, errori)
    assert list(sam3.iterdir()) == []


def test_si_copre_e_si_taglia_con_un_salvataggio_e_si_annulla(apri, importato, cartella,
                                                              cestino):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        _pezzo(pagina, 1.2, 1.8)
        _pezzo(pagina, 3.2, 3.8)
        _vai(pagina, 0.05)
        _clic(pagina, *_nel_quadrato(0))
        _seguita(pagina)
        assert pagina.locator("#tg-coperte .tg-coperto").count() == 2
        pagina.locator("#tg-apri-salva").click()
        sync_api.expect(pagina.locator("#tg-attento-titolo")).to_have_text(
            "Finché non li approvi, i video tagliati si vedono scoperti")
        pagina.locator("#tg-salva").click()
        sync_api.expect(pagina.locator("#tg-errore")).to_contain_text("3 ritocchi sono in coda")
        with importato.lettura() as connessione:
            lavori = [r["id"] for r in tutti(connessione, "SELECT id FROM ritocchi_lavori")]
        assert len(lavori) == 3
        assert _aspetta(lambda: _tutti_da_rivedere(importato, lavori), 60)
        assert sorted(len(_quadri(cartella / nome)) for nome in _pronte(importato, lavori)) \
            == [10, 10, 20]
        pagina.locator("#tg-annulla-salvataggio").click()
        sync_api.expect(pagina.locator("#tg-errore")).to_contain_text("Annullato")
        sync_api.expect(pagina.locator("#tg-errore")).to_contain_text("anche i loro ritocchi")
        _fine(browser, pagina, errori)
    assert sorted(f.name for f in cartella.iterdir() if f.is_file()) == ["IMG_0200.MP4"]
    with importato.lettura() as connessione:
        assert not tutti(connessione, "SELECT 1 FROM ritocchi_lavori")


def test_solo_coperte_va_nella_coda_di_sempre(apri, importato, cartella):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        _clic(pagina, *_nel_quadrato(0))
        _seguita(pagina)
        pagina.locator("#tg-apri-salva").click()
        sync_api.expect(pagina.locator("#tg-scelte-come")).to_be_hidden()
        sync_api.expect(pagina.locator("#tg-attento-titolo")).to_contain_text("si vede scoperto")
        pagina.locator("#tg-salva").click()
        sync_api.expect(pagina.locator("#tg-errore")).to_contain_text("In coda")
        assert [v for v in _al_ritocco(pagina) if v[1].endswith("/salva")]
        assert not [v for v in pagina.chieste if v[0] == "POST" and "/api/taglio/" in v[1]]
        pagina.locator("#tg-indietro").click()
        pagina.wait_for_url("**/scatto/*")
        _fine(browser, pagina, errori)
    with importato.lettura() as connessione:
        assert uno(connessione, "SELECT count(*) AS n FROM ritocchi_lavori")["n"] == 1
        assert uno(connessione, "SELECT count(*) AS n FROM tagli")["n"] == 0


def test_annulla_e_rifai_valgono_per_pezzi_e_parti(apri, importato):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        pezzi, parti = pagina.locator("#tg-elenco .tg-pz"), pagina.locator(".rtv-parte")
        _pezzo(pagina, 1.2, 1.8)
        _clic(pagina, *_nel_quadrato(18))
        _seguita(pagina)
        pagina.locator("[data-rv-genere=togli]").click()
        pagina.keyboard.press("Control+z")
        sync_api.expect(pagina.locator("[data-rv-genere=pixela]")).to_have_attribute(
            "aria-pressed", "true")
        pagina.keyboard.press("Control+z")
        sync_api.expect(parti).to_have_count(0)
        sync_api.expect(pezzi).to_have_count(1)
        pagina.keyboard.press("Control+z")
        sync_api.expect(pezzi).to_have_count(0)
        pagina.keyboard.press("Control+y")
        pagina.keyboard.press("Control+y")
        sync_api.expect(pezzi).to_have_count(1)
        _seguita(pagina)
        _fine(browser, pagina, errori)


def test_un_clic_a_vuoto_non_lascia_un_passo_da_annullare(apri, importato):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        _clic(pagina, 0.9, 0.9, modifiers=["Shift"])
        sync_api.expect(pagina.locator(STATO)).not_to_be_empty()
        sync_api.expect(pagina.locator(".rtv-parte")).to_have_count(0, timeout=20000)
        sync_api.expect(pagina.locator("#tg-annulla-mossa")).to_be_disabled(timeout=20000)
        sync_api.expect(pagina.locator("#tg-apri-salva")).to_be_disabled()
        _fine(browser, pagina, errori)


@pytest.mark.parametrize("verso", ["90", "270", "180"])
@pytest.mark.parametrize("larghezza", [1440, 1920])
def test_nel_video_girato_il_clic_cade_dove_si_vede(apri, importato, verso, larghezza):
    cliente = apri()
    piena = numpy.zeros((ALTA, LARGA, 3), dtype=numpy.uint8)
    piena[IN_ALTO:IN_ALTO + LATO, _x(20):_x(20) + LATO] = 1
    girata = _atteso(piena, MATRICI[verso])[:, :, 0]
    righe, colonne = numpy.nonzero(girata)
    x, y = (colonne.mean() + 0.5) / girata.shape[1], (righe.mean() + 0.5) / girata.shape[0]
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato, larghezza)
        _vai(pagina, 2.05)
        foglio = pagina.locator("[data-rv-foglio]").bounding_box()
        palco = pagina.locator(".tg-palco").bounding_box()
        assert foglio["width"] / foglio["height"] == pytest.approx(
            girata.shape[1] / girata.shape[0], rel=0.02)
        assert foglio["x"] + foglio["width"] / 2 == pytest.approx(
            palco["x"] + palco["width"] / 2, abs=1.5)
        assert foglio["y"] + foglio["height"] / 2 == pytest.approx(
            palco["y"] + palco["height"] / 2, abs=1.5)
        _clic(pagina, x, y)
        _seguita(pagina)
        [scelta] = [json.loads(dati) for _, indirizzo, dati in _al_ritocco(pagina)
                    if indirizzo.endswith("/scegli")]
        _fine(browser, pagina, errori)
    [punto] = scelta["punti"]
    assert scelta["fotogramma"] == 20 and punto["dentro"]
    assert punto["x"] == pytest.approx(x, abs=0.01)
    assert punto["y"] == pytest.approx(y, abs=0.01)


def test_invio_v_e_spazio_fanno_quello_scritto(apri, importato):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        _clic(pagina, *_nel_quadrato(0))
        _seguita(pagina)
        foglio = pagina.locator("[data-rv-foglio]")
        pagina.keyboard.down("v")
        sync_api.expect(foglio).to_have_class("rt-foglio sotto")
        pagina.keyboard.up("v")
        sync_api.expect(foglio).to_have_class("rt-foglio")
        pagina.keyboard.press("Enter")
        sync_api.expect(pagina.locator(".rtv-parte.qui")).to_have_count(0)
        pagina.keyboard.press("Space")
        pagina.wait_for_function("() => !document.getElementById('tg-video').paused")
        pagina.keyboard.press("Space")
        pagina.wait_for_function("() => document.getElementById('tg-video').paused")
        _fine(browser, pagina, errori)


USCITE = {
    "freccia": lambda pagina: pagina.locator("#tg-indietro").click(),
    "esc": lambda pagina: pagina.keyboard.press("Escape"),
    "collegamento": lambda pagina: pagina.evaluate("""() => {
        const link = document.createElement('a');
        link.href = '/galleria';
        document.body.append(link);
        link.click();
    }"""),
    "indietro": lambda pagina: pagina.evaluate("() => history.back()"),
    "f5": lambda pagina: pagina.keyboard.press("F5"),
    "ricarica": lambda pagina: pagina.evaluate("() => { location.reload(); }"),
    "programma": lambda pagina: pagina.evaluate("() => { location.href = '/galleria'; }"),
}


@pytest.mark.parametrize("uscita", USCITE)
def test_uscendo_chiede_il_programma_e_non_il_browser(apri, importato, uscita):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        qui = pagina.url
        _pezzo(pagina, 1.2, 1.8)
        velo = pagina.locator("#tg-velo-esci")
        USCITE[uscita](pagina)
        sync_api.expect(velo).to_be_visible()
        sync_api.expect(pagina.locator("#tg-esci-testo")).to_have_text(
            "Perdi i pezzi che hai scelto e non hai salvato.")
        sync_api.expect(pagina.locator("#tg-resta")).to_be_focused()
        pagina.keyboard.press("Escape")
        sync_api.expect(velo).to_be_hidden()
        assert pagina.url == qui
        assert pagina.locator("#tg-elenco .tg-pz").count() == 1
        USCITE[uscita](pagina)
        sync_api.expect(velo).to_be_visible()
        pagina.evaluate("() => { window.ancoraQui = true; }")
        pagina.locator("#tg-esci-davvero").click()
        if uscita in ("ricarica", "f5"):
            pagina.wait_for_function("() => !window.ancoraQui")
            sync_api.expect(pagina.locator("#tg-elenco .tg-pz")).to_have_count(0)
        else:
            pagina.wait_for_url(lambda dove: "/taglio/" not in dove)
        _fine(browser, pagina, errori)


def test_uscendo_le_parti_scelte_si_buttano(apri, importato):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        _clic(pagina, *_nel_quadrato(0))
        _seguita(pagina)
        pagina.locator("#tg-indietro").click()
        sync_api.expect(pagina.locator("#tg-esci-testo")).to_contain_text(
            "la parte da coprire che hai scelto")
        pagina.locator("#tg-esci-davvero").click()
        pagina.wait_for_url("**/scatto/*")

        def buttate() -> bool:
            with importato.lettura() as connessione:
                return not tutti(connessione, "SELECT 1 FROM seguiti")

        assert _aspetta(buttate, 10)
        _fine(browser, pagina, errori)


def test_se_l_ia_non_la_vede_in_un_pezzo_si_chiede_prima(apri, importato, cartella):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        _pezzo(pagina, 1.2, 1.8)
        _vai(pagina, 3.05)
        _clic(pagina, *_nel_quadrato(30))
        _seguita(pagina)
        with importato.scrittura() as connessione:
            connessione.execute("UPDATE seguiti_fotogrammi SET maschera = NULL "
                                "WHERE fotogramma BETWEEN 10 AND 19")
        pagina.locator("#tg-apri-salva").click()
        pagina.locator("#tg-salva").click()
        sync_api.expect(pagina.locator("#tg-velo-manca")).to_be_visible()
        assert "Pezzo 1" in pagina.locator("#tg-mancano").inner_text()
        assert [f.name for f in cartella.iterdir()] == ["IMG_0200.MP4"]
        pagina.locator("#tg-salva-senza").click()
        sync_api.expect(pagina.locator("#tg-ultimo")).to_be_visible()
        _fine(browser, pagina, errori)


def test_un_video_che_non_si_taglia_si_copre_e_dice_perche(apri, importato, monkeypatch):
    cliente = apri()
    monkeypatch.setattr(taglio, "si_puo_tagliare", lambda riga: False)
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        assert taglio_web.NON_SI_TAGLIA_QUESTO in pagina.locator("#tg-perche").inner_text()
        assert pagina.locator("#tg-inizio").is_disabled()
        pagina.keyboard.press("i")
        _clic(pagina, *_nel_quadrato(0))
        _seguita(pagina)
        pagina.locator("#tg-apri-salva").click()
        pagina.locator("#tg-salva").click()
        sync_api.expect(pagina.locator("#tg-errore")).to_contain_text("In coda")
        _fine(browser, pagina, errori)


def test_col_video_che_va_il_clic_lo_ferma_e_non_sceglie(apri, importato):
    cliente = apri()
    with sync_api.sync_playwright() as p:
        browser, pagina, errori = _entra(p, cliente, importato)
        pagina.keyboard.press("Space")
        pagina.wait_for_function("() => !document.getElementById('tg-video').paused")
        _clic(pagina, 0.5, 0.5)
        pagina.wait_for_function("() => document.getElementById('tg-video').paused")
        assert _al_ritocco(pagina) == []
        _fine(browser, pagina, errori)
