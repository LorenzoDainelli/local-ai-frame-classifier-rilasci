from __future__ import annotations

import re

from fastapi.testclient import TestClient


def test_i_lavori_del_corpo_piu_degli_scatti_non_danno_numeri_negativi(archivio_pieno, monkeypatch):
    from officina.web.server import app
    from officina.web.strade import intelligenza

    vero = intelligenza.quanti_mancano_ia

    def gonfiato(archivio):
        conti = vero(archivio)
        conti["corpi"] = conti["totale"] * 2 + 2
        return conti

    monkeypatch.setattr(intelligenza, "quanti_mancano_ia", gonfiato)
    monkeypatch.setattr(intelligenza.corpi_rilevatore, "cosa_manca", lambda dove: [])
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    pagina = cliente.get("/intelligenza").text
    totale = vero(intelligenza.accesso.aperto())["totale"]
    assert totale > 0
    carta = pagina.split('data-lavoro="corpi"', 1)[1].split("</section>", 1)[0]
    assert not re.search(r"ia-num numeri\">\s*-", carta)
    numeri = re.search(r'ia-num numeri">\s*([\d.]+) <small>di ([\d.]+)', carta)
    assert numeri and numeri.group(1) == "0"
    trovato = re.search(r"Mancano ([\d.]+) scatt", carta)
    assert not trovato or int(trovato.group(1).replace(".", "")) <= totale


def _carta_dei_corpi(archivio_pieno, monkeypatch, stanze: int, altri: int) -> tuple[str, int]:
    from officina.web.server import app
    from officina.web.strade import intelligenza

    vero = intelligenza.quanti_mancano_ia

    def con_le_stanze(archivio):
        conti = vero(archivio)
        conti["corpi"] = altri + stanze
        conti["stanze"] = stanze
        return conti

    monkeypatch.setattr(intelligenza, "quanti_mancano_ia", con_le_stanze)
    monkeypatch.setattr(intelligenza.corpi_rilevatore, "cosa_manca", lambda dove: [])
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    pagina = cliente.get("/intelligenza").text
    totale = vero(intelligenza.accesso.aperto())["totale"]
    return pagina.split('data-lavoro="corpi"', 1)[1].split("</section>", 1)[0], totale


def test_le_stanze_da_aggiornare_non_si_contano_come_scatti(archivio_pieno, monkeypatch):
    carta, totale = _carta_dei_corpi(archivio_pieno, monkeypatch, stanze=3, altri=0)
    numeri = re.search(r'ia-num numeri">\s*([\d.]+) <small>di ([\d.]+)', carta)
    assert numeri and numeri.group(1) == numeri.group(2) == str(totale)
    assert "3 stanze in 3D da aggiornare" in carta
    assert "Mancano" not in carta
    assert re.search(r'value="corpi"\s+checked', carta)


def test_una_stanza_sola_si_dice_al_singolare(archivio_pieno, monkeypatch):
    carta, _ = _carta_dei_corpi(archivio_pieno, monkeypatch, stanze=1, altri=0)
    assert "1 stanza in 3D da aggiornare" in carta


def test_con_scatti_e_stanze_da_fare_si_contano_solo_gli_scatti(archivio_pieno, monkeypatch):
    carta, totale = _carta_dei_corpi(archivio_pieno, monkeypatch, stanze=3, altri=2)
    numeri = re.search(r'ia-num numeri">\s*([\d.]+) <small>di ([\d.]+)', carta)
    assert numeri and int(numeri.group(1).replace(".", "")) == totale - 2
    assert "Mancano 2 scatti" in carta


def test_i_conti_dicono_le_stanze_a_parte_ma_dentro_ai_corpi(archivio_pieno, monkeypatch):
    from officina.stanza import costruzione
    from officina.web.strade import intelligenza

    monkeypatch.setattr(costruzione, "ci_sono", lambda dove: True)
    monkeypatch.setattr(costruzione, "da_fare", lambda connessione: [(1, "costruisci"), (2, "metti")])
    conti = intelligenza.quanti_mancano_ia(intelligenza.accesso.aperto())
    assert conti["stanze"] == 2
    assert conti["corpi"] >= 2
