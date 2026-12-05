from __future__ import annotations

import json
import types

import pytest

from officina.archivio.database import adesso
from officina.descrittori import vettori
from officina.modello import persone
from officina.volti import gruppi, motore, specchio
from officina.volti.rilevatore import Faccia

SOGLIA = 0.9


def _impronta(seme: float) -> list[float]:
    return vettori.normalizza([seme] + [0.05 * (i + 1) for i in range(7)])


def _diversa() -> list[float]:
    return vettori.normalizza([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0])


@pytest.fixture
def soglia(monkeypatch):
    monkeypatch.setattr(specchio, "SOGLIA", SOGLIA)


def _volto(fotogramma, area, seme=0.9, id=None, impronta=None):
    return specchio.Volto(fotogramma, area, 1.0,
                          vettori.a_byte(impronta or _impronta(seme)), id)


def test_il_riflesso_e_il_volto_piu_piccolo_della_stessa_persona(soglia):
    volti = [_volto(0, 0.01), _volto(0, 0.05), _volto(0, 0.02, impronta=_diversa())]
    assert specchio.di_chi_e_riflesso(volti) == [1, None, None]


def test_due_fotogrammi_diversi_non_si_riflettono(soglia):
    assert specchio.di_chi_e_riflesso([_volto(0, 0.01), _volto(3, 0.05)]) == [None, None]


def test_senza_soglia_misurata_non_si_toglie_niente():
    assert specchio.SOGLIA > 0
    volti = [_volto(0, 0.01), _volto(0, 0.05)]
    assert specchio.di_chi_e_riflesso(volti, soglia=0.0) == [None, None]


def test_un_volto_gia_salvato_non_diventa_mai_riflesso(soglia):
    volti = [_volto(0, 0.01, id=7), _volto(0, 0.05)]
    assert specchio.di_chi_e_riflesso(volti) == [None, 0]


def _scatto(connessione) -> int:
    return connessione.execute(
        "INSERT INTO scatti (genere, origine_data, creato_il) "
        "VALUES ('foto','assente','2026-01-01T00:00:00')").lastrowid


def _passata(archivio):
    passata = motore.Passata(archivio, rilevatore=types.SimpleNamespace(versione="1"))
    return passata


def test_nel_selfie_allo_specchio_resta_un_volto_e_il_riflesso_si_tiene_a_parte(
        archivio, soglia):
    with archivio.scrittura() as connessione:
        scatto = _scatto(connessione)
    vero = Faccia((0.1, 0.1, 0.3, 0.4), 0.95, 2.0, _impronta(0.9))
    riflesso = Faccia((0.6, 0.2, 0.1, 0.12), 0.8, 1.0, _impronta(0.9))
    altro = Faccia((0.4, 0.5, 0.2, 0.2), 0.9, 1.0, _diversa())
    passata = _passata(archivio)
    passata._salva(scatto, {"id": None}, [(0, riflesso), (0, vero), (0, altro)])
    with archivio.lettura() as connessione:
        volti = connessione.execute(
            "SELECT id, riquadro FROM volti WHERE scatto_id = ? ORDER BY id",
            (scatto,)).fetchall()
        riflessi = connessione.execute(
            "SELECT volto_id, riquadro, impronta FROM volti_riflessi").fetchall()
    assert [json.loads(r[1]) for r in volti] == [[0.1, 0.1, 0.3, 0.4], [0.4, 0.5, 0.2, 0.2]]
    assert len(riflessi) == 1
    assert riflessi[0][0] == volti[0][0]
    assert json.loads(riflessi[0][1]) == [0.6, 0.2, 0.1, 0.12]
    assert riflessi[0][2] == vettori.a_byte(_impronta(0.9))
    assert passata.avanzamento.volti == 2


def _metti(connessione, scatto, area, seme=0.9, deciso_da="sistema", persona=None,
           impronta=None):
    return connessione.execute(
        "INSERT INTO volti (scatto_id, fotogramma, riquadro, area, nitidezza, sicurezza, "
        "impronta, modello, versione, persona_id, deciso_da, trovato_il) "
        "VALUES (?, 0, '[0.1,0.1,0.2,0.2]', ?, 1.0, 0.9, ?, 'volti', '1', ?, ?, ?)",
        (scatto, area, vettori.a_byte(impronta or _impronta(seme)), persona, deciso_da,
         adesso())).lastrowid


def test_le_foto_gia_guardate_si_sistemano_senza_perdere_niente(archivio):
    with archivio.scrittura() as connessione:
        persona = persone.crea(connessione, "Qualcuno")
        uno, due, tre = (_scatto(connessione) for _ in range(3))
        grande = _metti(connessione, uno, 0.05, persona=persona)
        piccolo = _metti(connessione, uno, 0.01, persona=persona)
        scelto = _metti(connessione, due, 0.05)
        dell_utente = _metti(connessione, due, 0.01, deciso_da="utente", persona=persona)
        a = _metti(connessione, tre, 0.05)
        b = _metti(connessione, tre, 0.01, impronta=_diversa())
        spostati = specchio.sistema_gli_scatti(connessione, soglia=SOGLIA)
        rimasti = {r[0] for r in connessione.execute("SELECT id FROM volti")}
        riflessi = connessione.execute(
            "SELECT volto_id, persona_prima, area FROM volti_riflessi").fetchall()
    assert spostati == 2
    assert rimasti == {grande, dell_utente, a, b}
    assert sorted(tuple(r) for r in riflessi) == sorted(
        [(grande, persona, 0.01), (dell_utente, None, 0.05)])
    assert scelto not in rimasti and piccolo not in rimasti


@pytest.mark.parametrize("come", ["copertina", "tolto"])
def test_i_volti_gia_usati_restano_e_si_sposta_l_altro(archivio, come):
    with archivio.scrittura() as connessione:
        uno = _scatto(connessione)
        grande = _metti(connessione, uno, 0.05)
        usato = _metti(connessione, uno, 0.01)
        persona = persone.crea(connessione, "Qualcuno")
        if come == "copertina":
            connessione.execute("UPDATE persone SET volto_copertina = ? WHERE id = ?",
                                (usato, persona))
        else:
            connessione.execute(
                "INSERT INTO persone_tolte (ritocco_id, persona_id, dove, riga_id, scatto_id) "
                "VALUES (1, ?, 'volto', ?, ?)", (persona, usato, uno))
        assert specchio.sistema_gli_scatti(connessione, soglia=SOGLIA) == 1
        rimasti = {r[0] for r in connessione.execute("SELECT id FROM volti")}
    assert rimasti == {usato} and grande not in rimasti


def test_i_riflessi_dei_volti_confermati_insegnano_anche_loro(archivio):
    with archivio.scrittura() as connessione:
        persona = persone.crea(connessione, "Qualcuno")
        uno = _scatto(connessione)
        volto = _metti(connessione, uno, 0.05, deciso_da="utente", persona=persona)
        specchio.salva_riflesso(connessione, volto, uno, None, 0, [0.5, 0.5, 0.1, 0.1],
                                0.01, 1.0, 0.8, vettori.a_byte(_diversa()), "volti", "1",
                                adesso())
        righe = connessione.execute(gruppi._VOLTI_CONFERMATI).fetchall()
    assert sorted(r[1] for r in righe) == sorted(
        [vettori.a_byte(_impronta(0.9)), vettori.a_byte(_diversa())])
