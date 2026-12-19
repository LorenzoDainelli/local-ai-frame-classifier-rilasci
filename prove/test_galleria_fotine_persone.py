from __future__ import annotations

import re

from fastapi.testclient import TestClient

from officina.modello import persone

RIQUADRO = "[0.4,0.1,0.1,0.1]"


def _scatto(connessione, giorno: int = 1) -> int:
    connessione.execute(
        "INSERT INTO scatti (genere, origine_data, data_locale, giorno, creato_il) "
        "VALUES ('foto', 'exif', ?, ?, '2026-01-01T00:00:00')",
        (f"2026-01-{giorno:02d}T12:00:00", f"2026-01-{giorno:02d}"))
    return connessione.execute("SELECT max(id) FROM scatti").fetchone()[0]


def _volto(connessione, scatto_id: int, persona_id: int) -> int:
    return connessione.execute(
        "INSERT INTO volti (scatto_id, fotogramma, riquadro, area, nitidezza, sicurezza, "
        "modello, versione, persona_id, trovato_il) "
        "VALUES (?, 0, ?, 0.01, 1, 0.9, 'volti', '1', ?, '2026-01-01T00:00:00')",
        (scatto_id, RIQUADRO, persona_id)).lastrowid


def _cliente():
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _voci_persone(pagina: str) -> list[str]:
    inizio = pagina.index('data-gruppo="persone"')
    fine = pagina.index("</details>", inizio)
    return re.findall(r'<a class="voce-filtro.*?</a>', pagina[inizio:fine], re.DOTALL)


def test_ogni_persona_nei_filtri_ha_la_fotina_o_il_segnaposto(archivio):
    with archivio.scrittura() as connessione:
        con_volto = persone.crea(connessione, "Con volto")
        senza_nome = persone.crea(connessione, None)
        persone.crea(connessione, "Senza volti")
        primo, secondo = _scatto(connessione, 1), _scatto(connessione, 2)
        volto = _volto(connessione, primo, con_volto)
        altro = _volto(connessione, secondo, senza_nome)
        archivio.salva_stato("guida_fatta", True)

    cliente = _cliente()
    pagina = cliente.get("/?ordine=data_giu").text
    voci = _voci_persone(pagina)
    assert len(voci) == 3
    assert all('class="fotina-filtro"' in voce for voce in voci)
    assert all('loading="lazy"' in voce and 'src="/tondo/' in voce for voce in voci)

    def dove_porta(nome: str):
        voce = next(voce for voce in voci if nome in voce)
        indirizzo = re.search(r'src="([^"]+)"', voce).group(1)
        return cliente.get(indirizzo, follow_redirects=False)

    assert dove_porta("Con volto").headers["location"] == f"/volto/{volto}?lato=48"
    senza = next(voce for voce in voci if "Con volto" not in voce and "Senza volti" not in voce)
    indirizzo = re.search(r'src="([^"]+)"', senza).group(1)
    assert cliente.get(indirizzo, follow_redirects=False).headers["location"] == f"/volto/{altro}?lato=48"
    assert dove_porta("Senza volti").status_code == 404


def test_gli_altri_filtri_non_hanno_la_fotina(archivio):
    with archivio.scrittura() as connessione:
        persone.crea(connessione, "Qualcuno")
        archivio.salva_stato("guida_fatta", True)

    pagina = _cliente().get("/").text
    assert pagina.count('class="fotina-filtro"') == len(_voci_persone(pagina))
