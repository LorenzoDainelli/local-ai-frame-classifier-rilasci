from __future__ import annotations

import io
from pathlib import Path
from types import SimpleNamespace

import pytest

PIL = pytest.importorskip("PIL")
from PIL import Image

from officina.miglioria import catena, confronto_pezzi, kandinsky, motori
from officina.miglioria import gara_motori_file as gs


def _foto(larghezza=60, altezza=40) -> io.BytesIO:
    dentro = io.BytesIO()
    Image.new("RGB", (larghezza, altezza), (10, 120, 30)).save(dentro, "PNG")
    dentro.seek(0)
    return dentro


@pytest.fixture
def confronto(tmp_path):
    return confronto_pezzi.ConfrontoPezzi(None, tmp_path / "confronto-pezzi")


def test_sovrapponi_mette_il_modo_chiesto_e_poi_torna_quello_solito():
    motore = SimpleNamespace(sovrapposto=kandinsky.SOVRAPPOSTO)
    catena.sovrapponi(motore, {"sovrapposto": 0.75})
    assert motore.sovrapposto == 0.75
    catena.sovrapponi(motore, {})
    assert motore.sovrapposto == kandinsky.SOVRAPPOSTO
    for strano in (1.0, -0.1, True, "0.5", None):
        catena.sovrapponi(motore, {"sovrapposto": strano})
        assert motore.sovrapposto == kandinsky.SOVRAPPOSTO
    senza = SimpleNamespace()
    catena.sovrapponi(senza, {"sovrapposto": 0.5})
    assert not hasattr(senza, "sovrapposto")
    acceso = motori.Acceso.__new__(motori.Acceso)
    acceso.motore = SimpleNamespace(sovrapposto=0.25)
    catena.sovrapponi(acceso, {"sovrapposto": 0.5})
    assert acceso.motore.sovrapposto == 0.5


def test_tre_modi_alla_cieca_e_solo_la_foto_intera(confronto):
    confronto.aggiungi("a.png", _foto())
    assert confronto.DOMANDE == ("intera",)
    assert [modo for _, modo in confronto.da_fare()] == ["quarto", "meta", "tre_quarti"]
    uno = confronto._stato()["foto"][0]
    for colore, modo in enumerate(confronto_pezzi.MODI):
        parziale = confronto.parziale_di(uno, modo)
        parziale.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (120, 80), (colore * 60, 9, 9)).save(parziale)
        confronto.salva(uno, modo, parziale, {"secondi": 80.5 + colore, "carica": 0,
                                              "fasi": {"linea_salto": 1.9, "nome": "x"}})
        assert not parziale.exists()
        assert gs.file_fatto(confronto.cartella_di(uno), modo, gs.NIENTE).is_file()
    assert confronto.da_fare() == []
    pagina = confronto.come_va()["foto"][0]
    assert pagina["fatte"] == {"intera": 3} and pagina["da_fare"] == {"intera": 3}
    assert pagina["senza_volto"] is True
    domande = confronto.domande()
    assert [(d["domanda"], d["lettere"], d["motori"]) for d in domande] == [
        ("intera", list("ABC"), None)]
    for lettera in "ABC":
        assert confronto.immagine(1, "intera", lettera).is_file()
    confronto.segna(1, "intera", "B", "migliore")
    confronto.finisci(1, "intera")
    conto = confronto.conto()
    assert conto["finita"] and set(conto["classifiche"]) == {"intera"}
    nomi = [riga["nome"] for riga in conto["classifiche"]["intera"]]
    assert sorted(nomi) == sorted(["originale", "quarto+niente", "meta+niente",
                                   "tre_quarti+niente"])
    assert confronto.domande()[0]["motori"] is not None


def test_il_resoconto_ha_i_numeri_e_niente_nomi(archivio, tmp_path):
    confronto = confronto_pezzi.ConfrontoPezzi(archivio, tmp_path / "confronto-pezzi")
    confronto.aggiungi("montagna-segreta.png", _foto())
    uno = confronto._stato()["foto"][0]
    parziale = confronto.parziale_di(uno, "meta")
    parziale.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (120, 80)).save(parziale)
    confronto.salva(uno, "meta", parziale, {"secondi": 151.2, "fasi": {"linea_salto": 1.1}})
    confronto.guasto(uno, "tre_quarti", "memoria_scheda")
    testo = confronto.resoconto()
    assert testo.startswith("Confronto pezzi · dettagli tecnici")
    assert "montagna-segreta" not in testo
    assert "meta (0.5)" in testo and "151.2" in testo and "fase_linea_salto" in testo
    assert "memoria_scheda" in testo
    assert [modo for _, modo in confronto.da_fare()] == ["quarto"]
    confronto.riprova()
    assert [modo for _, modo in confronto.da_fare()] == ["quarto", "tre_quarti"]


def test_togli_e_il_massimo(confronto):
    for numero in range(confronto_pezzi.MASSIMO):
        confronto.aggiungi(f"{numero}.png", _foto())
    with pytest.raises(Exception, match="al massimo"):
        confronto.aggiungi("troppe.png", _foto())
    confronto.togli(1)
    assert len(confronto._stato()["foto"]) == confronto_pezzi.MASSIMO - 1
    assert not any(confronto.cartella.joinpath("originali").glob("1-*"))


def test_una_non_foto_si_rifiuta(confronto):
    with pytest.raises(Exception, match="non si apre come foto"):
        confronto.aggiungi("rotta.png", io.BytesIO(b"niente"))
    assert confronto._stato()["foto"] == []
    assert not any(confronto.cartella.joinpath("originali").iterdir())


def _miglioratore(archivio, lanci, foto="kandinsky"):
    from officina.miglioria import lavoro

    def lancia(compito, al_passo, ricorda):
        lanci.append(compito)
        Image.new("RGB", (120, 80), (len(lanci) * 40, 9, 9)).save(compito["uscita"], "PNG")
        return {"fatto": {"secondi": 1.5, "fasi": {"linea_salto": 1.2}}}

    return lavoro.Miglioratore(archivio, lancia=lancia,
                               motori_scelti={"foto": foto, "video": "seedvr2", "volti": None})


def test_il_miglioramento_fa_i_tre_modi_prima_della_coda(archivio):
    confronto = confronto_pezzi.ConfrontoPezzi(archivio)
    confronto.aggiungi("a.png", _foto())
    lanci: list = []
    miglioratore = _miglioratore(archivio, lanci)
    miglioratore._confronti()
    assert [compito["sovrapposto"] for compito in lanci] == [0.25, 0.5, 0.75]
    assert all(compito["genere"] == "immagine" for compito in lanci)
    assert all(Path(compito["originale"]).is_file() for compito in lanci)
    assert confronto.da_fare() == []
    assert len(confronto.domande()[0]["lettere"]) == 3
    miglioratore._confronti()
    assert len(lanci) == 3


def test_senza_kandinsky_il_confronto_non_parte(archivio):
    confronto = confronto_pezzi.ConfrontoPezzi(archivio)
    confronto.aggiungi("a.png", _foto())
    lanci: list = []
    _miglioratore(archivio, lanci, foto="seedvr2")._confronti()
    assert lanci == []
    assert confronto.come_va()["foto"][0]["non_riusciti"] == ["meta", "quarto", "tre_quarti"]


def test_un_guasto_non_ferma_gli_altri_modi(archivio):
    from officina.miglioria import lavoro

    confronto = confronto_pezzi.ConfrontoPezzi(archivio)
    confronto.aggiungi("a.png", _foto())
    lanci: list = []

    def lancia(compito, al_passo, ricorda):
        lanci.append(compito["sovrapposto"])
        if compito["sovrapposto"] == 0.5:
            return {"guasto": "memoria_scheda"}
        Image.new("RGB", (120, 80)).save(compito["uscita"], "PNG")
        return {"fatto": {}}

    lavoro.Miglioratore(archivio, lancia=lancia,
                        motori_scelti={"foto": "kandinsky", "video": "seedvr2",
                                       "volti": None})._confronti()
    assert lanci == [0.25, 0.5, 0.75]
    assert confronto.come_va()["foto"][0]["non_riusciti"] == ["meta"]
    assert confronto.come_va()["foto"][0]["fatte"] == {"intera": 2}


def _cliente(monkeypatch):
    from fastapi.testclient import TestClient

    from officina.web.server import app
    from officina.web.strade import confronto_pezzi as strada

    monkeypatch.setattr(strada, "_confronto", None)
    return TestClient(app, client=("127.0.0.1", 51000)), strada


def test_le_strade_del_confronto(archivio, monkeypatch):
    cliente, strada = _cliente(monkeypatch)
    pagina = cliente.get("/confronto-pezzi")
    assert pagina.status_code == 200
    assert "Confronto pezzi" in pagina.text and 'id="gm-avvia"' in pagina.text
    assert "const CONFRONTO = true" in pagina.text
    assert "gm-classifica-volto" not in pagina.text
    vecchia = cliente.get("/gara-motori")
    assert "const CONFRONTO = false" in vecchia.text and 'id="gm-avvia"' not in vecchia.text
    assert cliente.post("/api/confronto-pezzi/scatti", json={"scatti": []}).status_code == 409
    assert cliente.post("/api/confronto-pezzi/scatti",
                        json={"scatti": [True]}).status_code == 409
    esito = cliente.post("/api/confronto-pezzi/scatti", json={"scatti": [999999]}).json()
    assert esito["aggiunte"] == 0 and esito["sbagliate"]
    assert cliente.post("/api/confronto-pezzi/avvia").status_code == 409
    confronto = strada.il_confronto(archivio)
    confronto.aggiungi("a.png", _foto())
    avviati: list = []
    from officina.web.strade import miglioramento

    monkeypatch.setattr(miglioramento, "avvia_il_miglioramento", avviati.append)
    assert cliente.post("/api/confronto-pezzi/avvia").status_code == 200
    assert avviati == [archivio]
    assert cliente.get("/api/confronto-pezzi").json()["foto"][0]["da_fare"] == {"intera": 3}
    assert cliente.get("/api/confronto-pezzi/domande").json() == {"domande": []}
    assert cliente.get("/api/confronto-pezzi/conto").json()["finita"] is False
    assert cliente.get("/api/confronto-pezzi/1/intera/originale.jpg").status_code == 200
    assert cliente.get("/api/confronto-pezzi/1/volto/originale.jpg").status_code == 404
    assert cliente.post("/api/confronto-pezzi/1/segna",
                        json={"domanda": "volto", "lettera": "A"}).status_code == 409
    resoconto = cliente.get("/api/confronto-pezzi/resoconto")
    assert resoconto.headers["cache-control"] == "no-store"
    assert "a.png" not in resoconto.json()["testo"]
    assert cliente.post("/api/confronto-pezzi/1/togli").json()["foto"] == []
    assert cliente.post("/api/confronto-pezzi/svuota").status_code == 200


def test_banco_prove_e_galleria_portano_al_confronto():
    cartella = Path(__file__).resolve().parents[1] / "officina/web"
    banco = (cartella / "templates/banco-prove.html").read_text(encoding="utf-8")
    assert 'href="/confronto-pezzi">Apri il confronto' in banco
    galleria = (cartella / "templates/galleria.html").read_text(encoding="utf-8")
    assert "data-confronto" in galleria
    js = (cartella / "statici/js/galleria.js").read_text(encoding="utf-8")
    assert '"/api/confronto-pezzi/scatti"' in js
