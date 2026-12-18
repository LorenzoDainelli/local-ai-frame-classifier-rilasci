from __future__ import annotations

import time

from fastapi.testclient import TestClient

from officina.modello import etichette, nodi, oggetti, persone
from officina.modello.scatti import Filtro, conteggi_degli_oggetti, soli_numeri, vicini

RIQUADRO = (0.1, 0.1, 0.2, 0.2)


def _scatto(connessione, genere: str = "foto", fotogrammi: int = 1, giorno: int = 1) -> int:
    connessione.execute(
        "INSERT INTO scatti (genere, origine_data, data_locale, giorno, creato_il) "
        "VALUES (?, 'exif', ?, ?, '2026-01-01T00:00:00')",
        (genere, f"2026-01-{giorno:02d}T12:00:00", f"2026-01-{giorno:02d}"))
    scatto_id = connessione.execute("SELECT max(id) FROM scatti").fetchone()[0]
    for numero in range(fotogrammi):
        connessione.execute(
            "INSERT INTO impronte (scatto_id, descrittore, versione, inquadratura, "
            "metodo, dimensione, valori, calcolata_il, fotogramma, istante_ms) "
            "VALUES (?, 'disegnato', '2', 'intera', 'intera', 2, X'0000', "
            "'2026-01-01T00:00:00Z', ?, ?)", (scatto_id, numero, numero * 100))
    return scatto_id


def _albero(connessione) -> dict[str, int]:
    elettronica = oggetti.aggiungi(connessione, "Elettronica", "electronics")
    telefono = oggetti.aggiungi(connessione, "Telefono", None, elettronica)
    tredici = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
    bici = oggetti.aggiungi(connessione, "Bici", "bicycle")
    return {"elettronica": elettronica, "telefono": telefono, "tredici": tredici,
            "bici": bici}


def _trovato(connessione, scatto_id: int, oggetto_id: int, fotogrammi=(0,),
             sicurezza: float = 0.9) -> list[int]:
    oggetti.salva(connessione, scatto_id, None, oggetto_id,
                  [(numero, RIQUADRO, sicurezza, None) for numero in fotogrammi], "sam3", "1")
    return [voce["id"] for voce in oggetti.di_scatto(connessione, scatto_id)
            if voce["oggetto_id"] == oggetto_id]


def _filtrati(connessione, *quali: int, **altro) -> set[int]:
    return set(soli_numeri(connessione, Filtro(oggetti=list(quali), **altro)))


def test_il_padre_porta_anche_gli_scatti_dei_figli(archivio):
    with archivio.scrittura() as connessione:
        o = _albero(connessione)
        solo_padre = _scatto(connessione)
        col_nipote = _scatto(connessione)
        _trovato(connessione, solo_padre, o["elettronica"])
        voce = _trovato(connessione, col_nipote, o["elettronica"])[0]
        oggetti.scegli_figlio(connessione, voce, o["tredici"])

        assert _filtrati(connessione, o["elettronica"]) == {solo_padre, col_nipote}
        assert _filtrati(connessione, o["telefono"]) == {col_nipote}
        assert _filtrati(connessione, o["tredici"]) == {col_nipote}
        assert _filtrati(connessione, o["bici"]) == set()
        assert conteggi_degli_oggetti(connessione, Filtro()) == {
            o["elettronica"]: 2, o["telefono"]: 1, o["tredici"]: 1, o["bici"]: 0}
        assert conteggi_degli_oggetti(connessione, Filtro(oggetti=[o["telefono"]])) == {
            o["elettronica"]: 1, o["telefono"]: 1, o["tredici"]: 1, o["bici"]: 0}


def test_nel_video_conta_dal_venti_per_cento_dei_fotogrammi(archivio):
    with archivio.scrittura() as connessione:
        o = _albero(connessione)
        video = _scatto(connessione, "video", fotogrammi=10)
        _trovato(connessione, video, o["bici"], fotogrammi=(3,))
        assert _filtrati(connessione, o["bici"]) == set()
        assert conteggi_degli_oggetti(connessione, Filtro())[o["bici"]] == 0

        _trovato(connessione, video, o["bici"], fotogrammi=(3, 7))
        assert _filtrati(connessione, o["bici"]) == {video}
        assert conteggi_degli_oggetti(connessione, Filtro())[o["bici"]] == 1

        live = _scatto(connessione, "live", fotogrammi=10)
        voce = _trovato(connessione, live, o["elettronica"], fotogrammi=(1,))[0]
        assert live not in _filtrati(connessione, o["elettronica"])
        oggetti.decidi(connessione, voce, "si")
        assert live in _filtrati(connessione, o["elettronica"])
        assert conteggi_degli_oggetti(connessione, Filtro())[o["elettronica"]] == 1


def test_i_padri_sommano_i_fotogrammi_dei_figli_nel_video(archivio):
    with archivio.scrittura() as connessione:
        o = _albero(connessione)
        video = _scatto(connessione, "video", fotogrammi=10)
        prima, _ = _trovato(connessione, video, o["elettronica"], fotogrammi=(2, 8))
        oggetti.proponi_figlio(connessione, prima, o["tredici"], 0.8)
        assert _filtrati(connessione, o["elettronica"]) == {video}
        assert _filtrati(connessione, o["telefono"]) == set()
        conti = conteggi_degli_oggetti(connessione, Filtro())
        assert (conti[o["elettronica"]], conti[o["telefono"]], conti[o["tredici"]]) == (1, 0, 0)


def test_quelli_segnati_no_e_i_poco_sicuri_non_contano_mai(archivio):
    with archivio.scrittura() as connessione:
        o = _albero(connessione)
        rifiutato, incerto, sicuro = (_scatto(connessione) for _ in range(3))
        voce = _trovato(connessione, rifiutato, o["bici"])[0]
        oggetti.decidi(connessione, voce, "no")
        _trovato(connessione, incerto, o["bici"], sicurezza=oggetti.SICUREZZA_MOSTRATA - 0.1)
        _trovato(connessione, sicuro, o["bici"], sicurezza=oggetti.SICUREZZA_MOSTRATA)

        assert _filtrati(connessione, o["bici"]) == {sicuro}
        assert conteggi_degli_oggetti(connessione, Filtro())[o["bici"]] == 1

        oggetti.non_c_e(connessione, sicuro, o["bici"])
        assert _filtrati(connessione, o["bici"]) == set()
        assert conteggi_degli_oggetti(connessione, Filtro())[o["bici"]] == 0


def test_si_combina_in_e_con_persone_nodi_e_altri_oggetti(archivio):
    with archivio.scrittura() as connessione:
        o = _albero(connessione)
        mare = nodi.crea(connessione, "Mare")
        chi = persone.crea(connessione, "Uno")
        tutto, senza_persona, senza_nodo, con_bici = (_scatto(connessione) for _ in range(4))
        for scatto_id in (tutto, senza_persona, senza_nodo, con_bici):
            _trovato(connessione, scatto_id, o["elettronica"])
        _trovato(connessione, con_bici, o["bici"])
        for scatto_id in (tutto, senza_nodo, con_bici):
            persone.metti_a_mano(connessione, scatto_id, chi)
        for scatto_id in (tutto, senza_persona, con_bici):
            etichette.metti(connessione, scatto_id, mare)

        assert _filtrati(connessione, o["elettronica"], persone=[chi], nodi_e=[mare]) == {
            tutto, con_bici}
        assert _filtrati(connessione, o["elettronica"], o["bici"], persone=[chi]) == {con_bici}
        conti = conteggi_degli_oggetti(connessione, Filtro(persone=[chi], nodi_e=[mare]))
        assert (conti[o["elettronica"]], conti[o["bici"]]) == (2, 1)


def test_uno_scatto_aperto_dal_filtro_scorre_solo_fra_i_filtrati(archivio):
    with archivio.scrittura() as connessione:
        o = _albero(connessione)
        numeri = [_scatto(connessione, giorno=giorno) for giorno in range(1, 6)]
        for scatto_id in (numeri[0], numeri[2], numeri[4]):
            _trovato(connessione, scatto_id, o["bici"])
        filtro = Filtro(oggetti=[o["bici"]])
        mezzo = vicini(connessione, filtro, numeri[2])
        assert (mezzo["prima"], mezzo["dopo"], mezzo["totale"]) == (numeri[4], numeri[0], 3)
        assert vicini(connessione, filtro, numeri[4])["prima"] is None
        assert vicini(connessione, filtro, numeri[0])["dopo"] is None


def _cliente():
    from officina.web.server import app

    return TestClient(app, client=("127.0.0.1", 51000))


def test_la_galleria_mostra_la_tendina_degli_oggetti_coi_conti(archivio):
    with archivio.scrittura() as connessione:
        o = _albero(connessione)
        primo, secondo = _scatto(connessione, giorno=1), _scatto(connessione, giorno=2)
        voce = _trovato(connessione, primo, o["elettronica"])[0]
        oggetti.scegli_figlio(connessione, voce, o["tredici"])
        _trovato(connessione, secondo, o["elettronica"])
        archivio.salva_stato("guida_fatta", True)

    cliente = _cliente()
    pagina = cliente.get("/?ordine=data_giu").text
    assert 'data-gruppo="oggetti"' in pagina
    assert f"oggetti:{o['tredici']}" in pagina
    assert "Elettronica › Telefono › </span>iPhone 13" in pagina.replace(
        '<span class="tenue">', "")

    conti = cliente.get("/api/conteggi").json()["oggetti"]
    assert conti[str(o["elettronica"])] == 2
    assert conti[str(o["tredici"])] == 1
    stretti = cliente.get(f"/api/conteggi?oggetto={o['tredici']}").json()["oggetti"]
    assert stretti[str(o["elettronica"])] == 1

    scelta = cliente.get(f"/?oggetto={o['elettronica']}").text
    assert "con elettronica" in scelta
    griglia = cliente.get(f"/api/griglia?oggetto={o['telefono']}").json()["scatti"]
    assert [voce["id"] for voce in griglia] == [primo]

    scatto = cliente.get(f"/scatto/{secondo}?oggetto={o['elettronica']}").text
    assert f"/scatto/{primo}?oggetto={o['elettronica']}" in scatto


def test_il_filtro_resta_svelto_su_qualche_migliaio_di_scatti(archivio):
    with archivio.scrittura() as connessione:
        o = _albero(connessione)
        figli = [oggetti.aggiungi(connessione, f"Figlio {n}", None, o["telefono"])
                 for n in range(8)]
        for numero in range(4000):
            genere = "video" if numero % 10 == 0 else "foto"
            scatto_id = _scatto(connessione, genere, fotogrammi=8 if genere == "video" else 1,
                                giorno=1 + numero % 28)
            if numero % 3:
                continue
            quale = o["elettronica"] if numero % 2 else o["bici"]
            voci = _trovato(connessione, scatto_id, quale,
                            fotogrammi=(0, 4) if genere == "video" else (0,),
                            sicurezza=0.4 + (numero % 6) / 10)
            if quale == o["elettronica"] and numero % 5 == 0:
                oggetti.proponi_figlio(connessione, voci[0], figli[numero % 8], 0.7)

        inizio = time.perf_counter()
        conti = conteggi_degli_oggetti(connessione, Filtro())
        quanti = len(soli_numeri(connessione, Filtro(oggetti=[o["elettronica"]])))
        tempo = time.perf_counter() - inizio
    assert conti[o["elettronica"]] == quanti > 0
    assert tempo < 2.0


def test_i_conti_tenuti_cambiano_con_gli_oggetti_scelti():
    from officina.web import conteggi

    assert conteggi.chiave(Filtro(oggetti=[1])) != conteggi.chiave(Filtro(oggetti=[2]))
