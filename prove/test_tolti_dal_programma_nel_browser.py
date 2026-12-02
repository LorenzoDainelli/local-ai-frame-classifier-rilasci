from __future__ import annotations

import pytest

from prove.test_impronte_giusto_nel_browser import _servito, navigatore  # noqa: F401
from prove.test_tolti_dal_programma import _c_e, rotto  # noqa: F401

sync_api = pytest.importorskip("playwright.sync_api")


def test_togli_chiede_conferma_poi_toglie_e_si_rimette(navigatore, rotto):  # noqa: F811
    from officina.web import origine
    from officina.web.server import app

    archivio, scatto, posto = rotto
    errori: list[str] = []
    with _servito(app) as indirizzo:
        pagina = navigatore.new_page(viewport={"width": 1280, "height": 900})
        pagina.on("pageerror", lambda e: errori.append(str(e)))
        pagina.goto(origine.indirizzo_per_entrare(indirizzo, "/intelligenza/perche-mancano"),
                    wait_until="load")
        via = pagina.locator(f"[data-pm-via='{scatto}']")
        conferma = via.locator("[data-pm-via-conferma]")
        assert conferma.is_hidden()
        via.locator("[data-pm-via-chiedi]").click()
        assert conferma.is_visible()
        assert "Il file sul disco resta" in conferma.inner_text()
        via.locator("[data-pm-via-no]").click()
        assert conferma.is_hidden() and _c_e(archivio, scatto)
        via.locator("[data-pm-via-chiedi]").click()
        via.locator("[data-pm-via-si]").click()
        sync_api.expect(via.locator("[data-pm-via-detto]")).to_contain_text("Tolto")
        assert not _c_e(archivio, scatto)
        assert posto.exists()
        for larga in (1440, 1024):
            pagina.set_viewport_size({"width": larga, "height": 900})
            assert pagina.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth")
        pagina.reload(wait_until="load")
        tolto = pagina.locator("#tolti-dal-programma [data-pm-tolto]")
        sync_api.expect(tolto).to_have_count(1)
        assert posto.name in tolto.inner_text()
        tolto.locator("[data-pm-rimetti]").click()
        sync_api.expect(tolto.locator("[data-pm-rimetti-detto]")).to_contain_text("Rimesso")
        assert not errori, errori
        pagina.close()
    with archivio.lettura() as connessione:
        assert connessione.execute(
            "SELECT count(*) FROM tolti_dal_programma WHERE rimesso_il IS NULL").fetchone()[0] == 0


def test_se_ha_avuto_l_impronta_dice_che_si_e_sistemato(navigatore, rotto):  # noqa: F811
    from officina.web import origine
    from officina.web.server import app

    archivio, scatto, posto = rotto
    with _servito(app) as indirizzo:
        pagina = navigatore.new_page(viewport={"width": 1280, "height": 900})
        pagina.goto(origine.indirizzo_per_entrare(indirizzo, "/intelligenza/perche-mancano"),
                    wait_until="load")
        with archivio.scrittura() as connessione:
            colonne = [r[1] for r in connessione.execute("PRAGMA table_info(impronte)")
                       if r[1] not in ("id", "scatto_id")]
            elenco = ", ".join(colonne)
            connessione.execute(
                f"INSERT INTO impronte (scatto_id, {elenco}) SELECT ?, {elenco} "
                "FROM impronte WHERE scatto_id = (SELECT min(scatto_id) FROM impronte "
                "WHERE scatto_id != ?)", (scatto, scatto))
        via = pagina.locator(f"[data-pm-via='{scatto}']")
        via.locator("[data-pm-via-chiedi]").click()
        via.locator("[data-pm-via-si]").click()
        sync_api.expect(via.locator("[data-pm-via-detto]")).to_contain_text("sistemato")
        assert via.locator("[data-pm-via-chiedi]").is_hidden()
        riga = pagina.locator("li", has=via)
        assert "pm-sistemato" in (riga.get_attribute("class") or "")
        assert _c_e(archivio, scatto)
        pagina.close()


@pytest.mark.parametrize("scelta, resta", [("tieni", True), ("togli", False)])
def test_se_ha_dei_tagli_chiede_se_togliere_anche_loro(navigatore, rotto, scelta,  # noqa: F811
                                                        resta):
    from officina.archivio.database import adesso
    from officina.web import origine
    from officina.web.server import app

    archivio, scatto, _ = rotto
    with archivio.scrittura() as connessione:
        taglio = connessione.execute("INSERT INTO scatti (genere, creato_il) VALUES ('video', ?)",
                                     (adesso(),)).lastrowid
        file_id = connessione.execute(
            "INSERT INTO file_media (impronta, dimensione, genere, scatto_id, ruolo, aggiunto_il) "
            "VALUES ('taglio', 1, 'video', ?, 'principale', ?)", (taglio, adesso())).lastrowid
        connessione.execute(
            "INSERT INTO percorsi (file_id, percorso, nome, visto_il) VALUES (?, ?, ?, ?)",
            (file_id, "/altrove/v (1).mov", "v (1).mov", adesso()))
        connessione.execute(
            "INSERT INTO tagli (scatto_id, file_id, da_scatto_id, da_impronta, pezzi, fatto_il) "
            "VALUES (?, ?, ?, 'x', '[[0, 1]]', ?)", (taglio, file_id, scatto, adesso()))
    errori: list[str] = []
    with _servito(app) as indirizzo:
        pagina = navigatore.new_page(viewport={"width": 1280, "height": 900})
        pagina.on("pageerror", lambda e: errori.append(str(e)))
        pagina.goto(origine.indirizzo_per_entrare(indirizzo, "/intelligenza/perche-mancano"),
                    wait_until="load")
        via = pagina.locator(f"[data-pm-via='{scatto}']")
        via.locator("[data-pm-via-chiedi]").click()
        via.locator("[data-pm-via-si]").click()
        domanda = via.locator("[data-pm-via-tagli]")
        sync_api.expect(domanda).to_be_visible()
        assert "1 taglio" in domanda.inner_text()
        assert _c_e(archivio, scatto) and _c_e(archivio, taglio)
        via.locator("[data-pm-via-tagli-no]").click()
        assert domanda.is_hidden() and via.locator("[data-pm-via-chiedi]").is_visible()
        via.locator("[data-pm-via-chiedi]").click()
        via.locator("[data-pm-via-si]").click()
        via.locator(f"[data-pm-via-tagli-scelta='{scelta}']").click()
        sync_api.expect(via.locator("[data-pm-via-detto]")).to_contain_text("Tolto")
        assert not _c_e(archivio, scatto)
        assert _c_e(archivio, taglio) is resta
        assert not errori, errori
        pagina.close()
