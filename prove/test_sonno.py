from __future__ import annotations

import json

import pytest

from officina import forziere
from officina.errori import ErroreOfficina
from officina.impostazioni import NUMERI_AMMESSI, PREDEFINITE, REALE, posizione
from officina.programma import sigillo, sonno
from officina.web import blocco
from prove import test_programma_finestre as finestre
from prove import test_sigillo_all_avvio as all_avvio

PAROLA = all_avvio.PAROLA
casa = finestre.casa
porte = all_avvio.porte


@pytest.fixture(autouse=True)
def sveglio():
    sonno.finisce()
    sonno.imposta_la_sveglia(None)
    blocco.guardia.dimentica_tutti()
    yield
    sonno.finisce()
    sonno.imposta_la_sveglia(None)
    blocco.guardia.dimentica_tutti()


def test_di_serie_si_blocca_dopo_dieci_minuti_e_si_chiude_dopo_un_ora():
    assert PREDEFINITE["blocco_dopo_minuti"] == 10
    assert PREDEFINITE["chiusura_dopo_minuti"] == 60
    assert NUMERI_AMMESSI["chiusura_dopo_minuti"] == (0, 24 * 60)


def test_i_minuti_di_chiusura_hanno_un_minimo_e_zero_vuol_dire_mai():
    assert sonno.minuti_di_chiusura(0) == 0
    assert sonno.minuti_di_chiusura(None) == 0
    assert sonno.minuti_di_chiusura(3) == sonno.MINIMO_MINUTI
    assert sonno.minuti_di_chiusura(60) == 60
    assert not sonno.e_ora(10 ** 6, 0, 60)
    assert not sonno.e_ora(59 * 60, 10, 60)
    assert sonno.e_ora(60 * 60, 10, 60)


def test_la_guardia_conta_da_quando_tutti_gli_schermi_sono_fermi(monkeypatch):
    guardia = blocco.Guardia()
    adesso = [1000.0]
    monkeypatch.setattr(blocco.time, "monotonic", lambda: adesso[0])
    guardia.visto_qualcuno("qui")
    guardia.visto_qualcuno("portatile")
    adesso[0] += 5 * 60
    guardia.blocca_adesso("qui")
    adesso[0] += 20 * 60
    assert guardia.fermi_da(10) == pytest.approx(15 * 60)
    guardia.blocca_tutti()
    adesso[0] += 60
    assert guardia.fermi_da(10) == pytest.approx(60)
    assert guardia.e_bloccato("portatile")


def _archivio_col_forziere():
    from officina.archivio import accesso

    all_avvio._forziere_acceso()
    return accesso.apri(REALE, password=PAROLA)


def _programma_fermo(monkeypatch):
    programma, _ = finestre._programma()
    monkeypatch.setattr(programma, "lavori_in_corso", list)
    monkeypatch.setattr(programma, "_disco_occupato", lambda: False)
    monkeypatch.setattr(blocco.guardia, "fermi_da", lambda minuti: 10 ** 6)
    return programma


def _niente_in_chiaro(database) -> bool:
    if not database.exists():
        return True
    with open(database, "rb") as dentro:
        return not dentro.read(16).startswith(b"SQLite format 3")


@pytest.mark.parametrize("sempre", [False, True])
def test_dopo_l_ora_di_blocco_il_forziere_si_chiude_davvero_e_si_riapre(casa, monkeypatch,
                                                                        sempre):
    from officina.archivio import accesso

    if not sempre:
        monkeypatch.setattr(forziere, "_cifrato_sempre_possibile", lambda: False)
    archivio = _archivio_col_forziere()
    archivio.salva_stato("prova_sonno", 1)
    programma = _programma_fermo(monkeypatch)
    cassa = forziere.per(posizione(REALE))

    assert programma.addormenta_se_serve()
    assert sonno.dorme()
    assert not cassa.aperto
    if sempre:
        assert _niente_in_chiaro(posizione(REALE).database)
    else:
        assert not posizione(REALE).database.exists()
    with pytest.raises(ErroreOfficina):
        accesso.aperto()

    with pytest.raises(ErroreOfficina):
        programma.rientra("non è la password")
    assert sonno.dorme() and not cassa.aperto

    assert programma.rientra(PAROLA) == {"vai": "/"}
    assert not sonno.dorme()
    assert cassa.aperto
    assert accesso.aperto().stato("prova_sonno") == 1
    accesso.chiudi(con_copia=False)


def test_se_sta_lavorando_la_chiusura_si_rimanda(casa, monkeypatch):
    _archivio_col_forziere()
    programma = _programma_fermo(monkeypatch)
    monkeypatch.setattr(programma, "lavori_in_corso", lambda: ["l'importazione"])
    assert not programma.addormenta_se_serve()
    assert not sonno.dorme()
    assert forziere.per(posizione(REALE)).aperto


def test_se_un_azione_tiene_il_programma_la_chiusura_si_rimanda(casa, monkeypatch):
    import threading

    _archivio_col_forziere()
    programma = _programma_fermo(monkeypatch)
    preso = threading.Event()
    lascia = threading.Event()

    def tieni():
        with programma._lucchetto:
            preso.set()
            lascia.wait(10)

    filo = threading.Thread(target=tieni)
    filo.start()
    preso.wait(5)
    try:
        assert not programma.addormenta_se_serve()
        assert not sonno.dorme()
    finally:
        lascia.set()
        filo.join()


def test_senza_forziere_o_con_mai_non_si_chiude(casa, monkeypatch):
    from officina.archivio import accesso

    archivio = _archivio_col_forziere()
    archivio.imposta("chiusura_dopo_minuti", 0)
    programma = _programma_fermo(monkeypatch)
    assert not programma.addormenta_se_serve()
    archivio.imposta("chiusura_dopo_minuti", 60)
    archivio.imposta("blocco_dopo_minuti", 0)
    assert not programma.addormenta_se_serve()
    accesso.chiudi(con_copia=False)


def test_dopo_la_chiusura_vera_si_rientra_con_windows_hello(porte, monkeypatch):
    _archivio_col_forziere()
    sigillo.sigilla(REALE, PAROLA)
    programma = _programma_fermo(monkeypatch)
    monkeypatch.setattr(programma, "_password_del_mese", lambda: False)
    assert programma.addormenta_se_serve()
    assert programma.rientra_con_windows() == {"vai": "/"}
    assert not sonno.dorme()
    assert forziere.per(posizione(REALE)).aperto


@pytest.mark.parametrize("sempre", [False, True])
def test_le_pagine_mentre_dorme_portano_al_blocco_senza_toccare_l_archivio(casa, monkeypatch,
                                                                         sempre):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    if not sempre:
        monkeypatch.setattr(forziere, "_cifrato_sempre_possibile", lambda: False)
    _archivio_col_forziere()
    programma = _programma_fermo(monkeypatch)
    sonno.imposta_la_sveglia(programma._sveglia)
    assert programma.addormenta_se_serve()
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    risposta = cliente.get("/", follow_redirects=False)
    assert risposta.status_code == 303 and risposta.headers["location"] == "/blocco"
    risposta = cliente.get("/api/lavori", headers={"accept": "application/json"})
    assert risposta.status_code == 403
    pagina = cliente.get("/blocco")
    atteso = "tolto dalla memoria la chiave" if sempre else "cifrato di nuovo"
    assert pagina.status_code == 200 and atteso in pagina.text
    sbagliata = cliente.post("/blocco/apri", data={"password": "non è lei, no"},
                             follow_redirects=False)
    assert "sbagliata" in sbagliata.headers["location"] and sonno.dorme()
    giusta = cliente.post("/blocco/apri", data={"password": PAROLA}, follow_redirects=False)
    assert giusta.headers["location"] == "/"
    assert not sonno.dorme()


def test_il_vecchio_zero_di_serie_diventa_dieci_ma_una_scelta_resta(tmp_path, monkeypatch):
    from officina.archivio import accesso, database

    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(tmp_path / "archivio"))
    accesso.chiudi(con_copia=False)
    archivio = accesso.apri("finto")
    database.scrivi_valore_di_partenza(archivio.connessione, "blocco_dopo_minuti", 0)
    accesso.chiudi(con_copia=False)
    assert accesso.apri("finto").impostazione("blocco_dopo_minuti") == 10
    accesso.chiudi(con_copia=False)

    archivio = accesso.apri("finto")
    database.scrivi_valore_di_partenza(archivio.connessione, "blocco_dopo_minuti", 0)
    archivio.imposta("blocco_dopo_minuti", 0)
    accesso.chiudi(con_copia=False)
    archivio = accesso.apri("finto")
    assert archivio.impostazione("blocco_dopo_minuti") == 0
    riga = database.uno(archivio.connessione,
                        "SELECT valore FROM impostazioni WHERE chiave = 'blocco_dopo_minuti'")
    assert json.loads(riga["valore"]) == 0
    accesso.chiudi(con_copia=False)


def test_la_pagina_delle_impostazioni_offre_le_due_voci():
    from pathlib import Path

    testo = (Path(__file__).resolve().parent.parent / "officina" / "web" / "templates"
             / "impostazioni.html").read_text(encoding="utf-8")
    assert 'scelte("chiusura_dopo_minuti"' in testo
    assert '(10, "10 minuti")' in testo
