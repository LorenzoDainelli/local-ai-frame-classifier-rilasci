from __future__ import annotations

import json
import random
import threading

import pytest

from officina.archivio.database import adesso
from officina.descrittori import vettori
from officina.modello import persone
from officina.volti import gruppi


def _impronta(caso: random.Random, centro: list[float], rumore: float) -> bytes:
    return vettori.a_byte(vettori.normalizza(
        [valore + caso.gauss(0, rumore) for valore in centro]))


def _metti_volto(connessione, scatto_id: int, impronta: bytes,
                 persona_id: int | None = None, deciso_da: str = "sistema") -> int:
    connessione.execute(
        "INSERT INTO volti (scatto_id, fotogramma, riquadro, area, nitidezza, sicurezza, "
        "impronta, modello, versione, persona_id, deciso_da, trovato_il) "
        "VALUES (?, 0, ?, 0.05, 1.0, 0.9, ?, 'volti', '1', ?, ?, ?)",
        (scatto_id, json.dumps([0.1, 0.1, 0.2, 0.3]), impronta, persona_id, deciso_da,
         adesso()))
    return connessione.execute("SELECT max(id) FROM volti").fetchone()[0]


def _riempi(archivio, seme: int) -> None:
    caso = random.Random(seme)
    connessione = archivio.connessione
    for _ in range(60):
        connessione.execute(
            "INSERT INTO scatti (genere, origine_data, creato_il) "
            "VALUES ('foto','assente','2026-01-01T00:00:00')")
    scatti = [r[0] for r in connessione.execute("SELECT id FROM scatti ORDER BY id")]
    centri = [[caso.gauss(0, 1) for _ in range(16)] for _ in range(7)]
    for numero, centro in enumerate(centri[:3]):
        persona = persone.crea(connessione, f"Persona {numero}")
        for scatto_id in caso.sample(scatti, 3):
            _metti_volto(connessione, scatto_id, _impronta(caso, centro, 0.05),
                         persona_id=persona, deciso_da="utente")
    for _ in range(90):
        centro = caso.choice(centri)
        _metti_volto(connessione, caso.choice(scatti),
                     _impronta(caso, centro, caso.choice([0.05, 0.2, 0.5])))
    connessione.commit()


def _fotografia(archivio) -> tuple:
    with archivio.lettura() as connessione:
        volti = [tuple(r) for r in connessione.execute(
            "SELECT id, persona_id FROM volti ORDER BY id")]
        tutte = [tuple(r) for r in connessione.execute(
            "SELECT id, nome, stato FROM persone ORDER BY id")]
    return volti, tutte


def _apri(tmp_path, monkeypatch, nome: str):
    from officina.archivio import accesso

    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(tmp_path / nome))
    accesso.chiudi(con_copia=False)
    return accesso.apri("finto")


@pytest.mark.parametrize("seme", range(6))
def test_senza_fermare_esce_uguale_a_prima(tmp_path, monkeypatch, seme):
    from officina.archivio import accesso

    try:
        prima = _apri(tmp_path, monkeypatch, "prima")
        _riempi(prima, seme)
        with prima.scrittura() as connessione:
            vecchio = gruppi.raggruppa(connessione)
        come_prima = _fotografia(prima)

        dopo = _apri(tmp_path, monkeypatch, "dopo")
        _riempi(dopo, seme)
        nuovo = gruppi.raggruppa_nell_archivio(dopo)
        come_dopo = _fotografia(dopo)
    finally:
        accesso.chiudi(con_copia=False)

    assert vecchio.gruppi_nuovi + vecchio.assegnati_in_silenzio > 0
    assert nuovo == vecchio
    assert come_dopo == come_prima


def _volto_in_piu(connessione) -> None:
    scatto = connessione.execute("SELECT min(id) FROM scatti").fetchone()[0]
    impronta = connessione.execute(
        "SELECT impronta FROM volti WHERE persona_id IS NULL ORDER BY id LIMIT 1"
    ).fetchone()[0]
    _metti_volto(connessione, scatto, impronta)


def test_se_l_archivio_cambia_mentre_pensa_ricomincia(tmp_path, monkeypatch):
    from officina.archivio import accesso

    vero = gruppi._prepara
    try:
        prima = _apri(tmp_path, monkeypatch, "prima")
        _riempi(prima, 11)
        with prima.scrittura() as connessione:
            _volto_in_piu(connessione)
        with prima.scrittura() as connessione:
            vecchio = gruppi.raggruppa(connessione)
        come_prima = _fotografia(prima)

        dopo = _apri(tmp_path, monkeypatch, "dopo")
        _riempi(dopo, 11)
        chiamate = []

        def prepara_e_intanto_cambia(connessione, insieme, sicuro):
            piano = vero(connessione, insieme, sicuro)
            chiamate.append(1)
            if len(chiamate) == 1:
                with dopo.scrittura() as altra:
                    _volto_in_piu(altra)
            return piano

        monkeypatch.setattr(gruppi, "_prepara", prepara_e_intanto_cambia)
        nuovo = gruppi.raggruppa_nell_archivio(dopo)
        come_dopo = _fotografia(dopo)
    finally:
        accesso.chiudi(con_copia=False)

    assert len(chiamate) == 2
    assert nuovo == vecchio
    assert come_dopo == come_prima


def test_se_cambia_sempre_alla_fine_lo_fa_con_la_porta_chiusa(archivio, monkeypatch):
    _riempi(archivio, 12)
    vero = gruppi._prepara
    chiamate = []

    def prepara_e_cambia_sempre(connessione, insieme, sicuro):
        piano = vero(connessione, insieme, sicuro)
        chiamate.append(1)
        if len(chiamate) > gruppi.TENTATIVI_SENZA_FERMARE:
            return piano
        with archivio.scrittura() as altra:
            altra.execute("UPDATE scatti SET creato_il = ? WHERE id = "
                          "(SELECT min(id) FROM scatti)", (f"2026-01-0{len(chiamate)}",))
        return piano

    monkeypatch.setattr(gruppi, "_prepara", prepara_e_cambia_sempre)
    fatto = gruppi.raggruppa_nell_archivio(archivio)

    assert len(chiamate) == gruppi.TENTATIVI_SENZA_FERMARE + 1
    assert fatto.gruppi_nuovi + fatto.assegnati_in_silenzio > 0


def test_mentre_pensa_gli_altri_possono_scrivere(archivio, monkeypatch):
    _riempi(archivio, 13)
    vero = gruppi._prepara
    scritto = threading.Event()

    def prepara_e_lascia_scrivere(connessione, insieme, sicuro):
        def scrivi():
            with archivio.scrittura() as altra:
                altra.execute("UPDATE scatti SET creato_il = ? WHERE id = "
                              "(SELECT min(id) FROM scatti)", (adesso(),))
            scritto.set()

        filo = threading.Thread(target=scrivi, daemon=True)
        filo.start()
        filo.join(timeout=10)
        return vero(connessione, insieme, sicuro)

    monkeypatch.setattr(gruppi, "_prepara", prepara_e_lascia_scrivere)
    gruppi.raggruppa_nell_archivio(archivio)
    assert scritto.is_set()


@pytest.mark.parametrize("seme", range(4))
def test_le_impronte_lette_insieme_sono_quelle_di_una_persona_alla_volta(
        tmp_path, monkeypatch, seme):
    from officina.archivio import accesso

    try:
        archivio = _apri(tmp_path, monkeypatch, "insieme")
        _riempi(archivio, seme)
        caso = random.Random(seme)
        connessione = archivio.connessione
        persone_qui = [r[0] for r in connessione.execute("SELECT id FROM persone")]
        for volto_id, in list(connessione.execute("SELECT id FROM volti")):
            connessione.execute(
                "UPDATE volti SET area = ?, persona_id = coalesce(persona_id, ?) "
                "WHERE id = ?",
                (caso.choice([0.01, 0.05, 0.05, 0.2]),
                 caso.choice([*persone_qui, None]), volto_id))
        connessione.commit()
        with archivio.lettura() as lettura:
            insieme = gruppi._impronte_per_persona(lettura)
            una_alla_volta = {}
            for persona_id in persone_qui:
                righe = [r["impronta"] for r in lettura.execute(
                    "SELECT impronta FROM volti WHERE persona_id = ? "
                    "AND impronta IS NOT NULL", (persona_id,))]
                if righe:
                    una_alla_volta[persona_id] = righe
    finally:
        accesso.chiudi(con_copia=False)

    assert insieme == una_alla_volta
    assert sum(len(v) for v in insieme.values()) > len(persone_qui)
