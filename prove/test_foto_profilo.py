from __future__ import annotations

import html
import io
import sqlite3

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from officina import VERSIONE_SCHEMA
from officina.archivio.database import adesso, tutti, uno
from officina.errori import OperazioneNonPermessa
from officina.modello import foto_profilo, persone
from officina.sicuro import cache_cifrata

CHIAVE = bytes(range(32))


@pytest.fixture
def cliente(archivio_pieno):
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def _con_volti(archivio, quanti: int = 2, nome: str | None = "Prova") -> tuple[int, list[int]]:
    connessione = archivio.connessione
    chi = persone.crea(connessione, nome)
    scatti = [r["id"] for r in tutti(
        connessione,
        "SELECT s.id FROM scatti s JOIN file_media f ON f.scatto_id = s.id "
        "AND f.ruolo = 'principale' AND f.genere = 'immagine' ORDER BY s.id LIMIT ?", quanti)]
    volti = []
    for posto, scatto_id in enumerate(scatti):
        cursore = connessione.execute(
            "INSERT INTO volti (scatto_id, file_id, riquadro, area, nitidezza, sicurezza, "
            "modello, versione, persona_id, trovato_il) VALUES (?, (SELECT id FROM file_media "
            "WHERE scatto_id = ? AND ruolo = 'principale'), '[0.3,0.3,0.2,0.2]', 0.04, ?, 1, "
            "'m', 'v', ?, ?)", (scatto_id, scatto_id, 10 - posto, chi, adesso()))
        volti.append(cursore.lastrowid)
    connessione.commit()
    return chi, volti


def _scegli_il_volto(archivio, chi: int, volto_id: int, lato: float = 0.5) -> dict:
    return foto_profilo.scegli(archivio, chi, foto_profilo.VOLTO,
                               {"cx": 0.4, "cy": 0.4, "lato": lato}, volto_id=volto_id)


def _jpeg(larghezza: int, altezza: int, colore=(200, 40, 40)) -> bytes:
    appoggio = io.BytesIO()
    Image.new("RGB", (larghezza, altezza), colore).save(appoggio, "JPEG", quality=95)
    return appoggio.getvalue()


def test_la_migrazione_113_fa_la_tabella_con_i_suoi_controlli(archivio):
    connessione = archivio.connessione
    assert VERSIONE_SCHEMA >= 113
    assert connessione.execute("PRAGMA user_version").fetchone()[0] == VERSIONE_SCHEMA
    chi = persone.crea(connessione, "Prova")
    with pytest.raises(sqlite3.IntegrityError):
        connessione.execute("INSERT INTO foto_profilo (persona_id, come, ritaglio, scelta_il) "
                            "VALUES (?, 'volto', '{}', 'x')", (chi,))
    with pytest.raises(sqlite3.IntegrityError):
        connessione.execute("INSERT INTO foto_profilo (persona_id, come, sorgente, ritaglio, "
                            "scelta_il, perche) VALUES (?, 'importata', 'a', '{}', 'x', 'boh')",
                            (chi,))
    connessione.execute("INSERT INTO foto_profilo (persona_id, come, sorgente, ritaglio, "
                        "scelta_il, perche) VALUES (?, 'importata', 'a', '{}', 'x', 'ritoccato')",
                        (chi,))
    connessione.execute("DELETE FROM persone WHERE id = ?", (chi,))
    assert uno(connessione, "SELECT count(*) AS n FROM foto_profilo")["n"] == 0


def test_il_ritaglio_in_punti_resta_dentro_e_quadrato():
    assert foto_profilo.in_pixel({"cx": 0.5, "cy": 0.5, "lato": 1}, 4000, 3000) == (
        500, 0, 3500, 3000)
    assert foto_profilo.in_pixel({"cx": 0.0, "cy": 1.0, "lato": 0.5}, 4000, 3000) == (
        0, 1500, 1500, 3000)
    x1, y1, x2, y2 = foto_profilo.in_pixel({"cx": 0.5, "cy": 0.5, "lato": 0.0001}, 1000, 800)
    assert x2 - x1 == y2 - y1 == foto_profilo.LATO_MINIMO_DEL_RITAGLIO
    with pytest.raises(OperazioneNonPermessa):
        foto_profilo.ritaglio_da({"cx": "x", "cy": 0, "lato": 1})
    with pytest.raises(OperazioneNonPermessa):
        foto_profilo.ritaglio_da({"cx": 0.5, "cy": 0.5, "lato": float("nan")})


def test_il_ritaglio_esce_768_jpeg_senza_ingrandire_i_piccoli():
    immagine = Image.new("RGB", (3000, 2000), (0, 0, 255))
    immagine.paste((255, 0, 0), (1000, 0, 3000, 2000))
    grande = Image.open(io.BytesIO(foto_profilo.ritaglia(
        immagine, {"cx": 0.5, "cy": 0.5, "lato": 1})))
    assert grande.format == "JPEG" and grande.size == (768, 768)
    sinistra, destra = grande.getpixel((40, 384)), grande.getpixel((728, 384))
    assert sinistra[2] > 200 and sinistra[0] < 40
    assert destra[0] > 200 and destra[2] < 40
    piccolo = Image.open(io.BytesIO(foto_profilo.ritaglia(
        immagine, {"cx": 0.5, "cy": 0.5, "lato": 0.1})))
    assert piccolo.size == (200, 200)


def test_la_foto_scelta_si_salva_cifrata_e_si_rilegge(archivio_pieno, monkeypatch):
    monkeypatch.setattr(cache_cifrata, "stato", lambda dove, uso=None: (cache_cifrata.APERTA,
                                                                       CHIAVE))
    chi, volti = _con_volti(archivio_pieno)
    fatto = _scegli_il_volto(archivio_pieno, chi, volti[0])
    nomi = [p.name for p in archivio_pieno.dove.profili.iterdir()]
    assert len(nomi) == 1 and nomi[0].endswith(cache_cifrata.CODA)
    sul_disco = next(archivio_pieno.dove.profili.iterdir()).read_bytes()
    assert not sul_disco.startswith(b"\xff\xd8")
    dati = foto_profilo.leggi(archivio_pieno, chi, fatto["indirizzo"].rsplit("/", 1)[1])
    assert dati.startswith(b"\xff\xd8")
    letta = Image.open(io.BytesIO(dati))
    assert letta.width == letta.height <= foto_profilo.LATO


def test_ad_archivio_sicuro_chiuso_non_si_salva(archivio_pieno, monkeypatch):
    monkeypatch.setattr(cache_cifrata, "stato", lambda dove, uso=None: (cache_cifrata.CHIUSA,
                                                                       None))
    chi, volti = _con_volti(archivio_pieno)
    with pytest.raises(Exception) as errore:
        _scegli_il_volto(archivio_pieno, chi, volti[0])
    assert getattr(errore.value, "codice", "") == "sicuro_chiuso"
    assert not list(archivio_pieno.dove.profili.iterdir())


def test_la_foto_scelta_vince_sulla_copertina_dappertutto(archivio_pieno, cliente):
    chi, volti = _con_volti(archivio_pieno)
    connessione = archivio_pieno.connessione
    assert persone.copertina(connessione, chi)["indirizzo"] == f"/volto/{volti[0]}"
    fatto = _scegli_il_volto(archivio_pieno, chi, volti[1])
    with archivio_pieno.lettura() as lettura:
        copertina = persone.copertina(lettura, chi)
        assert copertina["indirizzo"] == fatto["indirizzo"]
        assert copertina["id"] == volti[1]
        assert persone.copertina_automatica(lettura, chi)["id"] == volti[0]
    risposta = cliente.get(f"{fatto['indirizzo']}?lato=120")
    assert risposta.status_code == 200
    assert Image.open(io.BytesIO(risposta.content)).size == (120, 120)
    assert fatto["indirizzo"] in cliente.get("/persone").text
    assert fatto["indirizzo"] in cliente.get(f"/persone/{chi}").text


def test_importata_si_ritaglia_e_torna_automatica_a_comando(archivio_pieno, cliente):
    chi, volti = _con_volti(archivio_pieno)
    risposta = cliente.post(f"/api/persone/{chi}/profilo/importa", content=_jpeg(1200, 900))
    assert risposta.status_code == 200, risposta.text
    sorgente = risposta.json()["sorgente"]
    assert cliente.get(f"/api/persone/{chi}/profilo/importata/{sorgente}").status_code == 200
    scelta = cliente.post(f"/api/persone/{chi}/profilo", json={
        "come": "importata", "sorgente": sorgente,
        "ritaglio": {"cx": 0.5, "cy": 0.5, "lato": 1}})
    assert scelta.status_code == 200, scelta.text
    indirizzo = scelta.json()["indirizzo"]
    foto = Image.open(io.BytesIO(cliente.get(f"{indirizzo}?lato=768").content))
    assert foto.size == (768, 768) and foto.getpixel((384, 384))[0] > 180
    stato = cliente.get(f"/api/persone/{chi}/profilo").json()
    assert stato["scelta"]["come"] == "importata" and stato["avviso"] is None
    assert cliente.post(f"/api/persone/{chi}/profilo/automatica").json() == {"tornata": True}
    with archivio_pieno.lettura() as lettura:
        assert persone.copertina(lettura, chi)["indirizzo"] == f"/volto/{volti[0]}"
    assert not list(archivio_pieno.dove.profili.iterdir())


def test_un_file_che_non_e_una_foto_non_entra(archivio_pieno, cliente):
    chi, _ = _con_volti(archivio_pieno)
    risposta = cliente.post(f"/api/persone/{chi}/profilo/importa", content=b"non sono una foto")
    assert risposta.status_code >= 400
    piccola = cliente.post(f"/api/persone/{chi}/profilo/importa", content=_jpeg(60, 60))
    assert piccola.status_code >= 400
    assert not list(archivio_pieno.dove.profili.iterdir())


@pytest.mark.parametrize("come", ["nascosto", "tolto", "spostato"])
def test_se_il_volto_sparisce_torna_automatica_e_avvisa(archivio_pieno, cliente, come):
    chi, volti = _con_volti(archivio_pieno)
    _scegli_il_volto(archivio_pieno, chi, volti[1])
    connessione = archivio_pieno.connessione
    if come == "nascosto":
        connessione.execute("UPDATE scatti SET fuori_archivio = 1 WHERE id = "
                            "(SELECT scatto_id FROM volti WHERE id = ?)", (volti[1],))
    elif come == "tolto":
        connessione.execute("UPDATE volti SET persona_id = NULL WHERE id = ?", (volti[1],))
    else:
        altra = persone.crea(connessione, "Altra")
        connessione.execute("UPDATE volti SET persona_id = ? WHERE id = ?", (altra, volti[1]))
    connessione.commit()
    with archivio_pieno.lettura() as lettura:
        assert persone.copertina(lettura, chi)["indirizzo"] == f"/volto/{volti[0]}"
    pagina = html.unescape(cliente.get(f"/persone/{chi}").text)
    assert "Scegli di nuovo la foto profilo" in pagina
    assert foto_profilo.PERCHE[come] in pagina
    riga = uno(archivio_pieno.connessione, "SELECT * FROM foto_profilo WHERE persona_id = ?", chi)
    assert riga["persa_il"] and riga["perche"] == come and riga["file"] is None
    assert not [p for p in archivio_pieno.dove.profili.iterdir()
                if p.name.startswith("profilo-")]
    assert cliente.post(f"/api/persone/{chi}/profilo/va-bene").json() == {"tornata": True}
    assert "Scegli di nuovo la foto profilo" not in cliente.get(f"/persone/{chi}").text


def _ritocco(connessione, volto_id: int, dove: tuple[int, int, int, int], quando: str,
             genere: str = "pixela") -> None:
    import numpy

    from officina.ritocco import maschere

    riga = uno(connessione, "SELECT v.scatto_id, v.file_id, f.larghezza, f.altezza "
               "FROM volti v JOIN file_media f ON f.id = v.file_id WHERE v.id = ?", volto_id)
    x1, y1, x2, y2 = dove
    maschera = numpy.ones((y2 - y1, x2 - x1), dtype=bool)
    connessione.execute(
        "INSERT INTO ritocchi (file_id, scatto_id, genere, cosa, larghezza, altezza, maschera, "
        "misura, stato, messo_il, fatto_il) VALUES (?,?,?,?,?,?,?,1,'fatto',?,?)",
        (riga["file_id"], riga["scatto_id"], genere, "oggetto", riga["larghezza"],
         riga["altezza"],
         maschere.comprimi(maschera, (x1, y1), riga["larghezza"], riga["altezza"]),
         quando, quando))
    connessione.commit()


def _scelta_a_sinistra(archivio, chi: int, volto_id: int) -> tuple[int, int]:
    foto_profilo.scegli(archivio, chi, foto_profilo.VOLTO,
                        {"cx": 0.0, "cy": 0.5, "lato": 0.5}, volto_id=volto_id)
    riga = uno(archivio.connessione, "SELECT f.larghezza, f.altezza FROM volti v "
               "JOIN file_media f ON f.id = v.file_id WHERE v.id = ?", volto_id)
    return riga["larghezza"], riga["altezza"]


def test_un_ritocco_fuori_dal_ritaglio_non_la_fa_perdere(archivio_pieno):
    chi, volti = _con_volti(archivio_pieno)
    larghezza, altezza = _scelta_a_sinistra(archivio_pieno, chi, volti[1])
    _ritocco(archivio_pieno.connessione, volti[1],
             (larghezza - 4, altezza - 4, larghezza, altezza), "2999-01-01T00:00:00Z", "togli")
    with archivio_pieno.lettura() as lettura:
        assert persone.copertina(lettura, chi)["scelta"] == foto_profilo.VOLTO


def test_un_ritocco_dentro_il_ritaglio_dopo_la_scelta_la_fa_tornare_automatica(
        archivio_pieno, cliente):
    chi, volti = _con_volti(archivio_pieno)
    _, altezza = _scelta_a_sinistra(archivio_pieno, chi, volti[1])
    mezzo = altezza // 2
    _ritocco(archivio_pieno.connessione, volti[1], (0, mezzo - 2, 4, mezzo + 2),
             "2000-01-01T00:00:00Z", "togli")
    with archivio_pieno.lettura() as lettura:
        assert persone.copertina(lettura, chi)["scelta"] == foto_profilo.VOLTO
    _ritocco(archivio_pieno.connessione, volti[1], (2, mezzo, 6, mezzo + 4),
             "2999-01-01T00:00:00Z", "togli")
    with archivio_pieno.lettura() as lettura:
        assert persone.copertina(lettura, chi)["indirizzo"] == f"/volto/{volti[0]}"
    pagina = html.unescape(cliente.get(f"/persone/{chi}").text)
    assert "Scegli di nuovo la foto profilo" in pagina
    assert foto_profilo.PERCHE[foto_profilo.RITOCCATO] in pagina


def test_il_pacchetto_del_visore_porta_la_foto_scelta(archivio_pieno, tmp_path):
    from officina.telefono import costruzione

    chi, volti = _con_volti(archivio_pieno)
    fatto = _scegli_il_volto(archivio_pieno, chi, volti[1])
    scatto_id = uno(archivio_pieno.connessione, "SELECT scatto_id FROM volti WHERE id = ?",
                    volti[0])["scatto_id"]
    travaso = costruzione.Travaso(archivio_pieno, 0, tmp_path / "telefono", "parola")
    with archivio_pieno.lettura() as lettura:
        assert set(foto_profilo.per_il_pacchetto(lettura)) == {chi}
        compiti = [c for c in travaso._volti(lettura, {scatto_id}, {}, set())
                   if c.persona_id == chi]
    assert len(compiti) == 1 and compiti[0].profilo
    assert costruzione._persona_del_volto(compiti[0].impronta) == chi
    assert fatto["indirizzo"].rsplit("/", 1)[1] in compiti[0].profilo
    foto = Image.open(io.BytesIO(travaso._volto(compiti[0])))
    assert foto.format == "JPEG" and foto.size == (costruzione.LATO_VOLTO,) * 2
    archivio_pieno.connessione.execute(
        "UPDATE scatti SET fuori_archivio = 1 WHERE id = (SELECT scatto_id FROM volti "
        "WHERE id = ?)", (volti[1],))
    archivio_pieno.connessione.commit()
    with archivio_pieno.lettura() as lettura:
        assert foto_profilo.per_il_pacchetto(lettura) == {}
        compiti = [c for c in travaso._volti(lettura, {scatto_id}, {}, set())
                   if c.persona_id == chi]
    assert compiti and not compiti[0].profilo


def test_la_pagina_della_persona_ha_l_editor(archivio_pieno, cliente):
    chi, _ = _con_volti(archivio_pieno)
    pagina = cliente.get(f"/persone/{chi}").text
    assert 'id="fp-finestra"' in pagina and 'id="fp-cornice"' in pagina
    assert "/statici/js/foto_profilo.js" in pagina
    assert cliente.get("/statici/js/foto_profilo.js").status_code == 200
    stato = cliente.get(f"/api/persone/{chi}/profilo").json()
    assert stato["volti"] and stato["scatti"] and stato["lato"] == 768
