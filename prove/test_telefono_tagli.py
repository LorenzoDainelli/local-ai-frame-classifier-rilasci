from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from prove.conftest import tutto_pronto_per_il_telefono
from officina.archivio.database import adesso
from officina.modello import telefoni
from officina.telefono import selezione
from officina.web import telefono as telefono_web


@pytest.fixture
def partenze(monkeypatch):
    fatte = []

    class Finto(telefono_web.InCorso):
        def parti(self, archivio, telefono_id, cartella, parola, **altro):
            fatte.append(telefono_id)
            return True

    monkeypatch.setattr(telefono_web, "in_corso", Finto())
    return fatte


@pytest.fixture
def cliente(archivio_pieno, partenze):
    from officina.web.server import app

    tutto_pronto_per_il_telefono(archivio_pieno)
    return TestClient(app, client=("127.0.0.1", 51000))


@pytest.fixture
def telefono(archivio_pieno, tmp_path):
    with archivio_pieno.scrittura() as connessione:
        numero = telefoni.crea(connessione, "iPhone", "ios")
        telefoni.dichiara_spazio(connessione, numero, 50_000_000_000)
        telefoni.ricorda_cartella(connessione, numero, str(tmp_path / "pacchetto"))
    return numero


@pytest.fixture
def tagliato(archivio_pieno, cliente):
    with archivio_pieno.scrittura() as connessione:
        dentro = selezione.numeri(connessione, selezione.Selezione())
        originale, taglio, altro = dentro[:3]
        for scatto in (taglio, altro):
            file_id = connessione.execute("SELECT id FROM file_media WHERE scatto_id = ? "
                                          "LIMIT 1", (scatto,)).fetchone()[0]
            connessione.execute(
                "INSERT INTO tagli (scatto_id, file_id, da_scatto_id, da_impronta, pezzi, "
                "fatto_il) VALUES (?, ?, ?, 'x', '[[0, 1]]', ?)",
                (scatto, file_id, originale, adesso()))
    return originale, taglio, altro


def _dentro(archivio, scelta: selezione.Selezione) -> set[int]:
    with archivio.lettura() as connessione:
        return set(selezione.numeri(connessione, scelta))


def test_ogni_scelta_manda_quello_che_dice(archivio_pieno, tagliato):
    originale, taglio, altro = tagliato
    tutti = _dentro(archivio_pieno, selezione.Selezione())
    assert {originale, taglio, altro} <= tutti
    with archivio_pieno.lettura() as connessione:
        assert [(v["id"], v["tagli"]) for v in selezione.da_decidere(
            connessione, selezione.Selezione())] == [(originale, 2)]
    assert _dentro(archivio_pieno, selezione.Selezione(tagli="entrambi")) == tutti
    assert _dentro(archivio_pieno, selezione.Selezione(tagli="solo_tagli")) == \
        tutti - {originale}
    assert _dentro(archivio_pieno, selezione.Selezione(tagli="solo_originale")) == \
        tutti - {taglio, altro}
    per_video = selezione.Selezione(tagli="solo_tagli",
                                    tagli_per_scatto={str(originale): "solo_originale"})
    assert _dentro(archivio_pieno, per_video) == tutti - {taglio, altro}
    with archivio_pieno.lettura() as connessione:
        assert selezione.da_decidere(connessione, selezione.Selezione(tagli="entrambi")) == []


def test_solo_i_tagli_non_perde_l_originale_se_i_tagli_non_ci_vanno(archivio_pieno, tagliato):
    originale, taglio, altro = tagliato
    scelta = selezione.Selezione(tagli="solo_tagli", scatti_tolti=[taglio, altro])
    dentro = _dentro(archivio_pieno, scelta)
    assert originale in dentro and taglio not in dentro and altro not in dentro


def test_la_scelta_si_legge_male_e_torna_da_decidere():
    letta = selezione.Selezione.da_json(
        '{"tagli": "tutto", "tagli_per_scatto": {"3": "solo_tagli", "x": "entrambi", "4": "boh"}}')
    assert letta.tagli == "" and letta.tagli_per_scatto == {"3": "solo_tagli"}
    assert letta.tagli_di(3) == "solo_tagli" and letta.tagli_di(4) is None


def _parti(cliente, telefono: int, **campi):
    return cliente.post(f"/telefono/{telefono}/parti",
                        data={"password": "una parola lunga", "ancora": "una parola lunga", **campi},
                        follow_redirects=False)


def test_chiede_una_volta_prima_di_preparare(cliente, telefono, tagliato, partenze,
                                            archivio_pieno):
    originale, taglio, _ = tagliato
    pagina = cliente.get(f"/telefono?quale={telefono}").text
    assert "data-fu-tagli" in pagina and f'name="tagli_{originale}"' in pagina
    rifiutato = _parti(cliente, telefono)
    assert rifiutato.status_code >= 400 and partenze == []
    assert "scegli cosa mandare" in rifiutato.text
    a_meta = _parti(cliente, telefono, tagli="video")
    assert a_meta.status_code >= 400 and partenze == []
    assert _parti(cliente, telefono, tagli="solo_tagli").status_code == 303
    assert partenze == [telefono]
    with archivio_pieno.lettura() as connessione:
        scelta = telefono_web.scelta_di(telefoni.per_id(connessione, telefono))
    assert scelta.tagli == "solo_tagli"
    pagina = cliente.get(f"/telefono?quale={telefono}").text
    assert "data-fu-tagli" not in pagina and "chiedimi di nuovo" in pagina
    assert "dei video tagliati solo i tagli" in pagina.lower()
    conto = cliente.post(f"/telefono/{telefono}/selezione", data={"non_etichettate": "1",
                                                                 "senza_data": "1"},
                         headers={"accept": "application/json"}).json()
    assert "dei video tagliati solo i tagli" in conto["scelta_a_parole"]
    assert _parti(cliente, telefono).status_code == 303 and len(partenze) == 2
    cliente.post(f"/telefono/{telefono}/tagli/di-nuovo", follow_redirects=False)
    assert "data-fu-tagli" in cliente.get(f"/telefono?quale={telefono}").text


def test_video_per_video(cliente, telefono, tagliato, partenze, archivio_pieno):
    originale, _, _ = tagliato
    assert _parti(cliente, telefono, tagli="video",
                  **{f"tagli_{originale}": "solo_originale"}).status_code == 303
    with archivio_pieno.lettura() as connessione:
        scelta = telefono_web.scelta_di(telefoni.per_id(connessione, telefono))
    assert scelta.tagli == "" and scelta.tagli_per_scatto == {str(originale): "solo_originale"}
