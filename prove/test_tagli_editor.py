from __future__ import annotations

import hashlib
import json
import math
import shutil
from pathlib import Path

import pytest

from officina.archivio.database import adesso, inserisci, tutti, uno
from officina.modello import etichette
from officina.ritocco import tagli, taglio
from officina.sicuro.cestino import Mossa
from prove.test_taglio import _importa, _quadri, _video


class CestinoFinto:

    def __init__(self, dove: Path):
        self.dove = dove
        self.buttati: list[str] = []

    def butta(self, percorso: str) -> Mossa:
        self.dove.mkdir(parents=True, exist_ok=True)
        arrivo = self.dove / f"{len(self.buttati)}-{Path(percorso).name}"
        shutil.move(percorso, arrivo)
        self.buttati.append(Path(percorso).name)
        return Mossa(True, str(arrivo))


@pytest.fixture
def originale(archivio, tmp_path):
    cartella = tmp_path / "foto"
    _video(cartella / "IMG_0100.MP4")
    _importa(archivio, cartella)
    with archivio.scrittura() as connessione:
        scatto = uno(connessione, "SELECT id FROM scatti WHERE genere = 'video'")["id"]
        connessione.execute(
            "UPDATE scatti SET data_locale = '2026-08-01T10:00:00', giorno = '2026-08-01', "
            "fuso_minuti = 120, istante_utc = '2026-08-01T08:00:00Z', origine_data = 'exif' "
            "WHERE id = ?", (scatto,))
        nodo = inserisci(connessione, "INSERT INTO nodi (nome, creato_il) VALUES ('Mare', ?)",
                         adesso())
        etichette.metti(connessione, scatto, nodo, "si", "utente")
    return scatto, cartella, nodo


@pytest.fixture
def cestino(monkeypatch, tmp_path):
    finto = CestinoFinto(tmp_path / "cestino")
    monkeypatch.setattr(tagli, "_cestino", lambda: finto)
    return finto


def _sha(percorso: Path) -> str:
    return hashlib.sha256(percorso.read_bytes()).hexdigest()


def _in_galleria(archivio) -> list[int]:
    with archivio.lettura() as connessione:
        return [r["id"] for r in tutti(connessione, "SELECT id FROM scatti "
                                       "ORDER BY per_ordinare DESC, id DESC")]


def _numeri(archivio, scatto: int) -> dict[int, dict]:
    with archivio.lettura() as connessione:
        return {t["numero"]: t for t in tagli.vivi(connessione, scatto)}


TRE = [(1.2, 1.8), (3.1, 3.9), (5.0, 5.5)]


def test_tutti_e_due_fa_i_pezzi_e_l_unico_con_i_numeri_e_l_ordine_giusto(archivio, originale):
    scatto, cartella, _ = originale
    esito = tagli.fai(archivio, scatto, TRE, "entrambi")
    assert esito["nomi"] == ["IMG_0100 (1).MP4", "IMG_0100 (2).MP4", "IMG_0100 (3).MP4",
                             "IMG_0100 (4).MP4"]
    numeri = _numeri(archivio, scatto)
    assert [numeri[n]["genere"] for n in (1, 2, 3, 4)] == ["pezzo", "pezzo", "pezzo", "unico"]
    assert numeri[1]["pezzi"] == [(1.0, 2.0)]
    assert numeri[4]["pezzi"] == [(1.0, 2.0), (3.0, 4.0), (5.0, pytest.approx(6.0, abs=0.15))]
    assert _in_galleria(archivio) == [numeri[n]["scatto"] for n in (1, 2, 3, 4)] + [scatto]
    prima = _quadri(cartella / "IMG_0100.MP4")
    assert _quadri(cartella / "IMG_0100 (2).MP4") == prima[30:40]
    assert _quadri(cartella / "IMG_0100 (4).MP4") == prima[10:20] + prima[30:40] + prima[50:60]
    assert esito["scatto"] == numeri[1]["scatto"]

    mappa = tagli.mappa(archivio, scatto)
    assert mappa["pezzi"] == [[1.0, 2.0], [3.0, 4.0], [5.0, pytest.approx(6.0, abs=0.15)]]
    assert mappa["prossimo"] == 5
    assert mappa["salvataggio"]["nomi"] == esito["nomi"]
    assert [t["numero"] for t in mappa["tagli"]] == [1, 2, 3, 4]


def test_un_pezzo_solo_fa_un_video_solo_anche_se_chiedi_tutti_e_due(archivio, originale):
    scatto, _, _ = originale
    esito = tagli.fai(archivio, scatto, [(2, 3)], "entrambi")
    assert esito["nomi"] == ["IMG_0100 (1).MP4"]
    assert _numeri(archivio, scatto)[1]["genere"] == "pezzo"


def test_i_tagli_gia_fatti_non_si_rifanno(archivio, originale):
    scatto, _, _ = originale
    tagli.fai(archivio, scatto, TRE, "entrambi")
    with pytest.raises(taglio.TaglioFermato, match="ci sono già"):
        tagli.fai(archivio, scatto, TRE, "separati")
    with pytest.raises(taglio.TaglioFermato, match="ci sono già"):
        tagli.fai(archivio, scatto, TRE[:2], "separati")
    domanda = tagli.fai(archivio, scatto, TRE[:2], "entrambi")
    assert [v["numero"] for v in domanda["chiedi"]] == [4]


def test_un_pezzo_in_piu_fa_solo_lui(archivio, originale):
    scatto, _, _ = originale
    tagli.fai(archivio, scatto, TRE[:2], "entrambi")
    esito = tagli.fai(archivio, scatto, TRE, "separati")
    assert esito.get("chiedi") is None
    assert esito["nomi"] == ["IMG_0100 (4).MP4"]
    assert sorted(_numeri(archivio, scatto)) == [1, 2, 3, 4]
    assert esito["gia_fatti"] == ["IMG_0100 (1).MP4", "IMG_0100 (2).MP4"]


def test_un_pezzo_cambiato_chiede_e_sostituisce_tenendo_numeri_e_nodi(archivio, originale,
                                                                      cestino):
    scatto, cartella, nodo = originale
    tagli.fai(archivio, scatto, TRE, "entrambi")
    vecchi = _numeri(archivio, scatto)
    with archivio.scrittura() as connessione:
        altro = inserisci(connessione, "INSERT INTO nodi (nome, creato_il) VALUES ('Onde', ?)",
                          adesso())
        etichette.metti(connessione, vecchi[1]["scatto"], altro, "si", "utente")
        tagli.segna_rivisto(connessione, vecchi[1]["scatto"])
    prima_2 = _sha(cartella / "IMG_0100 (2).MP4")
    nuovi_pezzi = [(0.2, 1.8), (3.1, 3.9), (5.0, 5.5)]

    domanda = tagli.fai(archivio, scatto, nuovi_pezzi, "entrambi")
    assert [(v["numero"], v["genere"]) for v in domanda["chiedi"]] == [(1, "pezzo"), (4, "unico")]
    assert sorted(_numeri(archivio, scatto)) == [1, 2, 3, 4]

    esito = tagli.fai(archivio, scatto, nuovi_pezzi, "entrambi", sostituisci=True)
    assert esito["nomi"] == ["IMG_0100 (1).MP4", "IMG_0100 (4).MP4"]
    assert sorted(cestino.buttati) == ["IMG_0100 (1).MP4", "IMG_0100 (4).MP4"]
    assert esito["avvisi"] == []
    ora = _numeri(archivio, scatto)
    assert sorted(ora) == [1, 2, 3, 4]
    assert ora[1]["pezzi"] == [(0.0, 2.0)] and ora[1]["scatto"] != vecchi[1]["scatto"]
    assert ora[2]["scatto"] == vecchi[2]["scatto"]
    assert _sha(cartella / "IMG_0100 (2).MP4") == prima_2
    assert _quadri(cartella / "IMG_0100 (1).MP4") == _quadri(cartella / "IMG_0100.MP4")[0:20]
    with archivio.lettura() as connessione:
        assert {r["nodo_id"] for r in etichette.di_scatto(connessione, ora[1]["scatto"])} == {
            nodo, altro}
        assert ora[1]["rivisto"] and not ora[4]["rivisto"]
    assert _in_galleria(archivio) == [ora[n]["scatto"] for n in (1, 2, 3, 4)] + [scatto]


def test_tienili_tutti_da_i_numeri_dopo(archivio, originale, cestino):
    scatto, _, _ = originale
    tagli.fai(archivio, scatto, TRE, "entrambi")
    esito = tagli.fai(archivio, scatto, [(0.2, 1.8), (3.1, 3.9), (5.0, 5.5)], "entrambi",
                      sostituisci=False)
    assert esito["nomi"] == ["IMG_0100 (5).MP4", "IMG_0100 (6).MP4"]
    assert cestino.buttati == []
    assert sorted(_numeri(archivio, scatto)) == [1, 2, 3, 4, 5, 6]


def test_senza_cestino_il_vecchio_resta_nella_cartella_e_si_dice(archivio, originale):
    scatto, cartella, _ = originale
    tagli.fai(archivio, scatto, [(1, 2)], "separati")
    esito = tagli.fai(archivio, scatto, [(0.5, 2)], "separati", sostituisci=True)
    assert (cartella / "IMG_0100 (1).MP4").is_file()
    assert esito["nomi"] == ["IMG_0100 (2).MP4"]
    assert "rimasto nella cartella" in esito["avvisi"][0]
    assert sorted(_numeri(archivio, scatto)) == [2]
    _importa(archivio, cartella)
    with archivio.lettura() as connessione:
        assert uno(connessione, "SELECT count(*) AS q FROM scatti")["q"] == 2


def test_annulla_toglie_i_nuovi_e_rimette_i_sostituiti(archivio, originale, cestino):
    scatto, cartella, nodo = originale
    tagli.fai(archivio, scatto, TRE, "entrambi")
    vecchi = _numeri(archivio, scatto)
    vecchio_1 = _quadri(cartella / "IMG_0100 (1).MP4")
    with archivio.scrittura() as connessione:
        altro = inserisci(connessione, "INSERT INTO nodi (nome, creato_il) VALUES ('Onde', ?)",
                          adesso())
        etichette.metti(connessione, vecchi[1]["scatto"], altro, "si", "utente")
    esito = tagli.fai(archivio, scatto, [(0.2, 1.8), (3.1, 3.9), (5.0, 5.5)], "entrambi",
                      sostituisci=True)

    with pytest.raises(taglio.TaglioFermato, match="ultimo salvataggio"):
        with archivio.lettura() as connessione:
            primo = uno(connessione, "SELECT min(id) AS id FROM tagli_salvataggi")["id"]
        tagli.annulla(archivio, primo)

    fatto = tagli.annulla(archivio, esito["salvataggio"])
    assert fatto["tolti"] == 2
    assert sorted(fatto["rimessi"]) == ["IMG_0100 (1).MP4", "IMG_0100 (4).MP4"]
    ora = _numeri(archivio, scatto)
    assert sorted(ora) == [1, 2, 3, 4]
    assert ora[1]["pezzi"] == [(1.0, 2.0)]
    assert _quadri(cartella / "IMG_0100 (1).MP4") == vecchio_1
    with archivio.lettura() as connessione:
        assert {r["nodo_id"] for r in etichette.di_scatto(connessione, ora[1]["scatto"])} == {
            nodo, altro}
    assert tagli.mappa(archivio, scatto)["pezzi"][0] == [0.0, 2.0]
    assert _in_galleria(archivio) == [ora[n]["scatto"] for n in (1, 2, 3, 4)] + [scatto]
    with pytest.raises(taglio.TaglioFermato, match="già annullato"):
        tagli.annulla(archivio, esito["salvataggio"])


def test_annullare_il_primo_salvataggio_toglie_tutto(archivio, originale, cestino):
    scatto, cartella, _ = originale
    esito = tagli.fai(archivio, scatto, TRE, "separati")
    fatto = tagli.annulla(archivio, esito["salvataggio"])
    assert fatto["tolti"] == 3 and fatto["rimessi"] == []
    assert _numeri(archivio, scatto) == {}
    assert sorted(p.name for p in cartella.iterdir()) == ["IMG_0100.MP4"]
    assert len(tagli.mappa(archivio, scatto)["pezzi"]) == len(TRE)


def test_i_tagli_tornano_in_etichettatura_finche_non_li_guardi(archivio, originale):
    from officina.modello import scatti
    from officina.modello.scatti import Filtro

    scatto, _, nodo = originale
    esito = tagli.fai(archivio, scatto, [(1, 2)], "separati")
    nuovo = esito["scatto"]
    with archivio.lettura() as connessione:
        assert {r["nodo_id"] for r in etichette.di_scatto(connessione, nuovo)} == {nodo}
        da_fare = scatti.soli_numeri(connessione, Filtro(senza_etichetta=True))
        assert nuovo in da_fare and scatto not in da_fare
        assert tagli.da_rivedere(connessione, nuovo)
        assert etichette._conta_senza_etichetta(connessione) == 1
    with archivio.scrittura() as connessione:
        assert tagli.segna_rivisto(connessione, nuovo)
    with archivio.lettura() as connessione:
        assert nuovo not in scatti.soli_numeri(connessione, Filtro(senza_etichetta=True))
        assert etichette._conta_senza_etichetta(connessione) == 0


def test_l_onda_del_suono(tmp_path):
    con = _video(tmp_path / "con.mp4")
    senza = _video(tmp_path / "senza.mp4", con_il_suono=False)
    picchi = taglio.onda(con, 60)
    assert len(picchi) == 60
    assert max(picchi) == pytest.approx(0.2 / math.sqrt(2), abs=0.01)
    assert sum(1 for p in picchi if p > 0.1) >= 50
    assert taglio.onda(senza, 60) == []


def test_le_strade_dell_editor(archivio, originale, cestino, monkeypatch):
    from fastapi.testclient import TestClient

    from officina.archivio import accesso
    from officina.web.server import app

    scatto, _, _ = originale
    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    cliente = TestClient(app, client=("127.0.0.1", 51000))

    pagina = cliente.get(f"/taglio/{scatto}")
    assert pagina.status_code == 200
    assert 'id="tg-pagina"' in pagina.text and "editor_tagli.js" in pagina.text
    assert "nav-" in pagina.text and 'class="navigazione' not in pagina.text

    mappa = cliente.get(f"/api/taglio/{scatto}").json()
    assert mappa["passo"] == pytest.approx(0.1, abs=0.001)
    assert mappa["radice"] == "IMG_0100" and mappa["estensione"] == ".MP4"
    assert len(cliente.get(f"/api/taglio/{scatto}/onda?quante=30").json()["picchi"]) == 30

    sbagliato = cliente.post(f"/api/taglio/{scatto}", json={"pezzi": [[1, 2]], "come": "boh"})
    assert sbagliato.status_code == 400
    fatto = cliente.post(f"/api/taglio/{scatto}", json={"pezzi": [[1, 2], [3, 4]],
                                                       "come": "entrambi"}).json()
    assert fatto["nomi"][-1] == "IMG_0100 (3).MP4"
    chiede = cliente.post(f"/api/taglio/{scatto}", json={"pezzi": [[0, 2], [3, 4]],
                                                        "come": "entrambi"}).json()
    assert [v["numero"] for v in chiede["chiedi"]] == [1, 3]
    annullato = cliente.post(f"/api/taglio/salvataggi/{fatto['salvataggio']}/annulla").json()
    assert annullato["tolti"] == 3

    rifatto = cliente.post(f"/api/taglio/{scatto}", json={"pezzi": [[1, 2]]}).json()
    assert cliente.post(f"/api/tagli/{rifatto['scatto']}/rivisto").json() == {"fatto": True}
    with archivio.lettura() as connessione:
        assert not tagli.da_rivedere(connessione, rifatto["scatto"])
        riga = uno(connessione, "SELECT dati FROM tagli_salvataggi ORDER BY id DESC LIMIT 1")
        assert json.loads(riga["dati"])["fatti"] == [rifatto["scatto"]]


def test_le_giunte_scelte_seguono_i_tagli_sul_punto_vero():
    punti = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    pezzi = taglio.sistema([(1.2, 1.8), (3.1, 3.9), (5.0, 5.5)], taglio.Chiavi(6.0, punti[:-1]))
    vere = tagli.giunte_vere(pezzi)
    assert vere == [(2.0, 3.0), (4.0, 5.0)]
    scelte = tagli.scelte_delle_giunte(
        [{"fine": 3.9, "inizio": 5.0, "dissolvenza": True}], vere, punti)
    assert scelte == [False, True]
    assert tagli.scelte_delle_giunte(None, vere, punti) == [False, False]
    assert tagli.scelte_delle_giunte(
        [{"fine": 1.8, "inizio": 2.5, "dissolvenza": True}], vere, punti) == [False, False]


def test_la_dissolvenza_ricomprime_solo_l_unico_e_si_ricorda(archivio, originale, cestino):
    scatto, cartella, _ = originale
    giunte = [{"fine": 2.0, "inizio": 3.0, "dissolvenza": True}]
    esito = tagli.fai(archivio, scatto, [(1.0, 2.0), (3.0, 5.0)], "entrambi", giunte=giunte)
    assert esito["giunte"][0]["dissolvenza"] is True
    assert esito["giunte"][0]["ricompressi"] > 0
    tutti_i_quadri = _quadri(cartella / "IMG_0100.MP4")
    assert _quadri(cartella / "IMG_0100 (1).MP4") == tutti_i_quadri[10:20]
    assert _quadri(cartella / "IMG_0100 (2).MP4") == tutti_i_quadri[30:50]
    unico = _quadri(cartella / "IMG_0100 (3).MP4")
    assert unico[0] == tutti_i_quadri[10] and unico[-1] == tutti_i_quadri[49]
    assert len(unico) < 30
    numeri = _numeri(archivio, scatto)
    assert numeri[3]["dissolvenze"] == [True] and numeri[1]["dissolvenze"] == []
    with archivio.lettura() as connessione:
        assert tagli.giunte_ricordate(connessione, scatto) == [
            {"fine": 2.0, "inizio": 3.0, "dissolvenza": True}]
    with pytest.raises(taglio.TaglioFermato, match="ci sono già"):
        tagli.fai(archivio, scatto, [(1.0, 2.0), (3.0, 5.0)], "unico", giunte=giunte)
    domanda = tagli.fai(archivio, scatto, [(1.0, 2.0), (3.0, 5.0)], "unico")
    assert [v["numero"] for v in domanda["chiedi"]] == [3]
    rifatto = tagli.fai(archivio, scatto, [(1.0, 2.0), (3.0, 5.0)], "unico", True)
    assert _quadri(cartella / "IMG_0100 (3).MP4") == tutti_i_quadri[10:20] + tutti_i_quadri[30:50]
    assert _numeri(archivio, scatto)[3]["dissolvenze"] == []
    tagli.annulla(archivio, rifatto["salvataggio"])
    assert _numeri(archivio, scatto)[3]["dissolvenze"] == [True]
    assert len(_quadri(cartella / "IMG_0100 (3).MP4")) == len(unico)


def test_le_strade_accettano_le_giunte_e_rifiutano_quelle_storte(archivio, originale, cestino,
                                                                monkeypatch):
    from fastapi.testclient import TestClient

    from officina.archivio import accesso
    from officina.web.server import app

    scatto, _, _ = originale
    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    for storte in ([{"fine": 2, "inizio": 3}], [{"fine": "x", "inizio": 3, "dissolvenza": True}],
                   [{"fine": -1, "inizio": 3, "dissolvenza": True}], {"fine": 2}):
        risposta = cliente.post(f"/api/taglio/{scatto}", json={
            "pezzi": [[1, 2], [3, 5]], "come": "unico", "giunte": storte})
        assert risposta.status_code == 400
    fatto = cliente.post(f"/api/taglio/{scatto}", json={
        "pezzi": [[1, 2], [3, 5]], "come": "unico",
        "giunte": [{"fine": 2, "inizio": 3, "dissolvenza": True}]}).json()
    assert fatto["giunte"][0]["dissolvenza"] is True
    assert cliente.get(f"/api/taglio/{scatto}").json()["giunte"] == [
        {"fine": 2.0, "inizio": 3.0, "dissolvenza": True}]
