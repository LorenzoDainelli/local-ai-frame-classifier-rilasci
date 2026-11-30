from __future__ import annotations

import pytest

from officina.apprendimento import esempi as raccolta
from officina.modello import nodi


@pytest.fixture
def albero_intricato(archivio_pieno):
    quando = "2026-01-01T00:00:00Z"
    with archivio_pieno.scrittura() as connessione:
        scatti = [r["id"] for r in connessione.execute(
            "SELECT id FROM scatti ORDER BY id LIMIT 12").fetchall()]

        vestiti = nodi.crea(connessione, "vestiti")
        magliette = nodi.crea(connessione, "magliette", vestiti)
        tommy = nodi.crea(connessione, "tommy", magliette)

        colore = nodi.crea(connessione, "colore")
        connessione.execute("UPDATE nodi SET scegline_uno = 1 WHERE id = ?", (colore,))
        rosso = nodi.crea(connessione, "rosso", colore)
        blu = nodi.crea(connessione, "blu", colore)
        verde = nodi.crea(connessione, "verde", colore)
        connessione.execute("UPDATE nodi SET stato = 'cestino' WHERE id = ?", (verde,))
        sotto_blu = nodi.crea(connessione, "azzurro", blu)

        nodi.crea(connessione, "mai usato")

        def metti(scatto, nodo, stato="si"):
            connessione.execute(
                "INSERT OR REPLACE INTO etichette (scatto_id, nodo_id, stato, "
                "origine, creata_il) VALUES (?, ?, ?, 'utente', ?)",
                (scatto, nodo, stato, quando))

        metti(scatti[0], tommy)
        metti(scatti[1], tommy)
        metti(scatti[2], magliette)
        metti(scatti[3], vestiti)
        metti(scatti[4], vestiti, "no")
        metti(scatti[5], magliette, "no")

        metti(scatti[6], rosso)
        metti(scatti[7], rosso)
        metti(scatti[8], blu)
        metti(scatti[9], sotto_blu)
        metti(scatti[10], verde)
        metti(scatti[11], rosso, "no")
    return archivio_pieno


def test_le_due_strade_danno_gli_stessi_esempi(albero_intricato):
    with albero_intricato.lettura() as connessione:
        veloce = dict(raccolta.nodi_con_esempi(connessione, minimo=1))
        quali = [r["id"] for r in connessione.execute(
            "SELECT id FROM nodi WHERE stato = 'attivo' ORDER BY id")]
        lenta = {}
        for nodo_id in quali:
            suoi = raccolta.di_nodo(connessione, nodo_id)
            if suoi.quanti >= 1 and suoi.si:
                lenta[nodo_id] = suoi

    assert sorted(veloce) == sorted(lenta), "non sono gli stessi nodi"
    for nodo_id, suoi in lenta.items():
        altro = veloce[nodo_id]
        assert altro.si == suoi.si, f"nodo {nodo_id}: i «si»"
        assert altro.no == suoi.no, f"nodo {nodo_id}: i «no»"
        assert altro.no_regalati == suoi.no_regalati, f"nodo {nodo_id}: i regalati"
        assert altro.no_dedotti == suoi.no_dedotti, f"nodo {nodo_id}: i dedotti"


def test_l_albero_della_prova_contiene_davvero_i_tre_casi(albero_intricato):
    with albero_intricato.lettura() as connessione:
        trovati = dict(raccolta.nodi_con_esempi(connessione, minimo=1))
        nomi = {r["id"]: r["nome"] for r in connessione.execute(
            "SELECT id, nome FROM nodi")}
    per_nome = {nomi[n]: e for n, e in trovati.items()}

    assert len(per_nome["vestiti"].si) == 4
    assert len(per_nome["vestiti"].no) == 5
    assert per_nome["vestiti"].no_dedotti == 4
    assert per_nome["rosso"].no_regalati == 2
    tommy = per_nome["tommy"]
    assert len(tommy.si) == 2 and tommy.no_dedotti == 4
    with albero_intricato.lettura() as connessione:
        primi = [r["id"] for r in connessione.execute(
            "SELECT id FROM scatti ORDER BY id LIMIT 12").fetchall()]
    assert primi[2] not in tommy.no and primi[3] not in tommy.no
    assert primi[10] not in tommy.no and primi[5] not in tommy.no
    assert "mai usato" not in per_nome


def test_un_albero_vuoto_non_e_un_guasto(archivio_pieno):
    with archivio_pieno.lettura() as connessione:
        assert raccolta.nodi_con_esempi(connessione, minimo=1) == []


def test_il_minimo_taglia_come_prima(albero_intricato):
    with albero_intricato.lettura() as connessione:
        pochi = dict(raccolta.nodi_con_esempi(connessione, minimo=1))
        tanti = dict(raccolta.nodi_con_esempi(connessione, minimo=4))
    assert set(tanti) <= set(pochi)
    for nodo_id, suoi in tanti.items():
        assert suoi.quanti >= 4


def _albero_a_caso(connessione, seme: int) -> None:
    import random

    caso = random.Random(seme)
    quando = "2026-01-01T00:00:00Z"
    scatti = [r["id"] for r in connessione.execute("SELECT id FROM scatti ORDER BY id")]
    connessione.execute("DELETE FROM etichette")
    creati: list[int] = []
    for numero in range(caso.randint(3, 18)):
        padre = caso.choice(creati) if creati and caso.random() < 0.7 else None
        nuovo = nodi.crea(connessione, f"nodo {seme} {numero}", padre)
        if caso.random() < 0.3:
            connessione.execute("UPDATE nodi SET scegline_uno = 1 WHERE id = ?", (nuovo,))
        if caso.random() < 0.15:
            connessione.execute("UPDATE nodi SET stato = 'cestino' WHERE id = ?", (nuovo,))
        creati.append(nuovo)
    for scatto in scatti:
        for nodo in caso.sample(creati, k=min(len(creati), caso.choice((0, 0, 1, 1, 2, 3)))):
            connessione.execute(
                "INSERT INTO etichette (scatto_id, nodo_id, stato, origine, creata_il) "
                "VALUES (?, ?, ?, 'utente', ?)",
                (scatto, nodo, "no" if caso.random() < 0.3 else "si", quando))


@pytest.mark.parametrize("seme", range(12))
def test_a_caso_le_due_strade_danno_gli_stessi_esempi(archivio_pieno, seme):
    with archivio_pieno.scrittura() as connessione:
        _albero_a_caso(connessione, seme)
    with archivio_pieno.lettura() as connessione:
        quali = [r["id"] for r in connessione.execute(
            "SELECT id FROM nodi WHERE stato = 'attivo' ORDER BY id")]
        for minimo, con_dedotti in ((1, True), (3, True), (1, False), (4, False)):
            veloce = raccolta.nodi_con_esempi(connessione, minimo=minimo,
                                              con_dedotti=con_dedotti)
            lenta = []
            for nodo_id in quali:
                suoi = raccolta.di_nodo(connessione, nodo_id, con_dedotti=con_dedotti)
                if suoi.quanti >= minimo and suoi.si:
                    lenta.append((nodo_id, suoi))
            assert [n for n, _ in veloce] == [n for n, _ in lenta]
            for (nodo_id, altro), (_, suoi) in zip(veloce, lenta):
                assert altro.si == suoi.si, f"nodo {nodo_id}: i «si»"
                assert altro.no == suoi.no, f"nodo {nodo_id}: i «no»"
                assert altro.no_regalati == suoi.no_regalati
                assert altro.no_dedotti == suoi.no_dedotti
                assert altro.scelti_qui == suoi.scelti_qui
                assert all(type(scatto) is int for scatto in altro.si + altro.no)


@pytest.mark.parametrize("seme", range(8))
def test_a_caso_quanto_manca_conta_come_con_gli_elenchi(archivio_pieno, seme):
    from officina.apprendimento import gruppi as divisione
    from officina.apprendimento.pagella import MINIMO_NO, MINIMO_SI
    from officina.web.strade import misura

    with archivio_pieno.scrittura() as connessione:
        _albero_a_caso(connessione, 100 + seme)
    with archivio_pieno.lettura() as connessione:
        con_esempi = raccolta.nodi_con_esempi(connessione, minimo=1)
        tutti_gli_scatti = sorted({s for _, suoi in con_esempi for s in suoi.si + suoi.no})
        gruppo_di = divisione.per_divisione(connessione, tutti_gli_scatti)
        nomi = {r["id"]: r["nome"] for r in connessione.execute("SELECT id, nome FROM nodi")}
        attesi = []
        for nodo_id, suoi in con_esempi:
            conta = [len({gruppo_di.get(s, ("solo", s)) for s in elenco})
                     for elenco in (suoi.si, suoi.no)]
            attesi.append({
                "nome": nomi[nodo_id], "gruppi_si": conta[0], "gruppi_no": conta[1],
                "manca_si": max(0, MINIMO_SI - conta[0]),
                "manca_no": max(0, MINIMO_NO - conta[1]),
                "pronto": conta[0] >= MINIMO_SI and conta[1] >= MINIMO_NO})
        assert misura._quanto_manca_per_un_voto(connessione) == attesi
