from __future__ import annotations

import json

import pytest

from officina.errori import ErroreOfficina
from officina.modello import telefoni
from officina.telefono import cavo, costruzione, formato, lettore, pulizia, segreto
from prove.conftest import tutto_pronto_per_il_telefono

pytest.importorskip("cryptography")

PAROLA = "tre parole che ricordi"
PER_APRIRE = {"archivio", "sale", "prova", "segno_telefono", "versione_formato", "stato",
              "kdf", "n", "r", "p", "blocco", "cifra", "note"}


@pytest.fixture
def pronto(archivio_pieno, tmp_path):
    tutto_pronto_per_il_telefono(archivio_pieno)
    with archivio_pieno.scrittura() as connessione:
        telefono = telefoni.crea(connessione, "iPhone di Ada", "ios")
    dove = tmp_path / "Visore-iPhone"
    esito = costruzione.Travaso(archivio_pieno, telefono, dove, PAROLA).esegui()
    assert esito.completo
    return archivio_pieno, telefono, dove


def _segreto(archivio) -> bytes:
    with archivio.lettura() as connessione:
        return segreto.se_c_e(connessione)


def _in_chiaro(dove) -> dict:
    return json.loads((dove / formato.CARTA).read_text(encoding="utf-8"))


def test_in_chiaro_resta_solo_quello_che_serve_per_aprire(pronto):
    archivio, _, dove = pronto
    carta = _in_chiaro(dove)
    assert set(carta) <= PER_APRIRE | set(formato.SEGNAPOSTO)
    assert {c: carta[c] for c in formato.SEGNAPOSTO} == formato.SEGNAPOSTO
    testo = (dove / formato.CARTA).read_text(encoding="utf-8")
    assert "Ada" not in testo and "iPhone" not in testo
    for via in ("fatto_il", "finito_il", "peso", "versione_officina"):
        assert via not in carta
    assert carta["segno_telefono"] == formato.segno_del_telefono(
        _segreto(archivio), "iPhone di Ada")


def test_con_la_password_il_riassunto_torna_dal_database_cifrato(pronto):
    _, _, dove = pronto
    with lettore.apri(dove, PAROLA) as pacchetto:
        dentro = {r["chiave"]: r["valore"] for r in pacchetto.dentro.execute(
            "SELECT chiave, valore FROM informazioni")}
        quanti = pacchetto.quanti()
        video = pacchetto.dentro.execute(
            "SELECT count(*) FROM scatti WHERE genere = 'video'").fetchone()[0]
        giorni = [g["giorno"] for g in pacchetto.giorni() if g["giorno"]]
    assert dentro["telefono"] == "iPhone di Ada"
    assert int(dentro["quanti_scatti"]) == quanti > 0
    assert int(dentro["quanti_video"]) == video
    assert dentro["dal_giorno"] == min(giorni)
    assert dentro["al_giorno"] == max(giorni)


def test_il_segno_non_si_ricava_dal_nome_senza_il_segreto(pronto):
    _, _, dove = pronto
    segno = _in_chiaro(dove)["segno_telefono"]
    assert len(segno) == 64
    for chiave in (b"", b"\x00" * 32, b"iPhone di Ada"):
        assert segno != formato.segno_del_telefono(chiave, "iPhone di Ada")


def test_il_telefono_si_riconosce_ancora_senza_il_nome(pronto, tmp_path):
    archivio, telefono, dove = pronto
    assert costruzione.Travaso(archivio, telefono, dove, PAROLA).esegui().completo
    with archivio.scrittura() as connessione:
        altro = telefoni.crea(connessione, "iPhone di Bruno", "ios")
    with pytest.raises(ErroreOfficina) as guaio:
        costruzione.Travaso(archivio, altro, dove, PAROLA).esegui()
    assert guaio.value.codice == "telefono_diverso"
    assert "Ada" not in guaio.value.messaggio


def test_un_pacchetto_vecchio_col_nome_in_chiaro_si_riconosce(pronto):
    archivio, telefono, dove = pronto
    vecchia = _in_chiaro(dove)
    vecchia.pop("segno_telefono")
    vecchia["telefono"] = "iPhone di Ada"
    (dove / formato.CARTA).write_text(json.dumps(vecchia), encoding="utf-8")
    assert costruzione.Travaso(archivio, telefono, dove, PAROLA).esegui().completo
    assert _in_chiaro(dove)["telefono"] == ""


def test_il_cavo_riconosce_il_telefono_nuovo_e_quello_vecchio(pronto, tmp_path):
    archivio, _, dove = pronto
    radice = tmp_path / "iphone"
    (radice / cavo.PACCHETTO).mkdir(parents=True)
    chiave = _segreto(archivio)
    cavo.manda(cavo.FintoTelefono(radice), dove, segreto=chiave)
    lassu = radice / cavo.PACCHETTO / formato.CARTA

    vecchia = json.loads(lassu.read_text(encoding="utf-8"))
    vecchia.pop("segno_telefono")
    vecchia["telefono"] = "iPhone di Ada"
    vecchia["sale"] = "00" * 16
    lassu.write_text(json.dumps(vecchia), encoding="utf-8")
    assert cavo.controlla(cavo.FintoTelefono(radice), dove, chiave) is not None

    vecchia["telefono"] = "iPhone di Bruno"
    lassu.write_text(json.dumps(vecchia), encoding="utf-8")
    with pytest.raises(ErroreOfficina) as guaio:
        cavo.controlla(cavo.FintoTelefono(radice), dove, chiave)
    assert guaio.value.codice == "cavo_altro_telefono"

    altra = _in_chiaro(dove)
    altra["segno_telefono"] = formato.segno_del_telefono(chiave, "iPhone di Bruno")
    lassu.write_text(json.dumps(altra), encoding="utf-8")
    with pytest.raises(ErroreOfficina) as guaio:
        cavo.controlla(cavo.FintoTelefono(radice), dove, chiave)
    assert guaio.value.codice == "cavo_altro_telefono"


def test_senza_segreto_il_cavo_si_fida_solo_dello_stesso_sale(pronto, tmp_path):
    _, _, dove = pronto
    radice = tmp_path / "iphone"
    (radice / cavo.PACCHETTO).mkdir(parents=True)
    lassu = radice / cavo.PACCHETTO / formato.CARTA
    vecchia = _in_chiaro(dove)
    vecchia.pop("segno_telefono")
    vecchia["telefono"] = "iPhone di Ada"
    lassu.write_text(json.dumps(vecchia), encoding="utf-8")
    assert cavo.controlla(cavo.FintoTelefono(radice), dove) is not None
    vecchia["sale"] = "00" * 16
    lassu.write_text(json.dumps(vecchia), encoding="utf-8")
    with pytest.raises(ErroreOfficina):
        cavo.controlla(cavo.FintoTelefono(radice), dove)


def test_la_pulizia_riconosce_il_telefono_dal_segno(pronto):
    archivio, _, dove = pronto
    chiave = _segreto(archivio)
    esito = pulizia.togli_il_pacchetto(dove, _in_chiaro(dove)["archivio"],
                                       "iPhone di Bruno", chiave)
    assert esito.non_toccata
    esito = pulizia.togli_il_pacchetto(dove, _in_chiaro(dove)["archivio"],
                                       "iPhone di Ada", None)
    assert esito.non_toccata
    esito = pulizia.togli_il_pacchetto(dove, _in_chiaro(dove)["archivio"],
                                       "iPhone di Ada", chiave)
    assert not esito.non_toccata and esito.tolti


def test_il_segreto_resta_lo_stesso(pronto):
    archivio, _, _ = pronto
    with archivio.scrittura() as connessione:
        primo = segreto.del_archivio(connessione)
        assert segreto.del_archivio(connessione) == primo
    assert len(primo) == segreto.LUNGHEZZA
