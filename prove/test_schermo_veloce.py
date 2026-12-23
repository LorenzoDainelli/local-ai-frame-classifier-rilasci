from __future__ import annotations

import gzip
import http.client
import time

from officina.schermo import collega
from officina.schermo import porta as porta_mod
from prove.test_schermo import _abbina, _vicino, casa, porta  # noqa: F401


def _ponte(porta):  # noqa: F811
    fisso = _abbina(porta)
    ponte = collega.Ponte(fisso, collega.entra(fisso, "cavallo-batteria"))
    ponte.parti()
    return ponte


def test_il_ponte_risponde_senza_aspettare_il_pacchetto_dopo(porta, archivio_pieno):  # noqa: F811
    ponte = _ponte(porta)
    try:
        vicino, biscotto = _vicino(ponte)
        vicino.request("GET", "/statici/css/telaio.css", headers=biscotto)
        vicino.getresponse().read()
        partito = time.perf_counter()
        for _ in range(20):
            vicino.request("GET", "/statici/css/telaio.css", headers=biscotto)
            vicino.getresponse().read()
        assert (time.perf_counter() - partito) / 20 < 0.03
    finally:
        ponte.ferma()


def test_le_connessioni_cifrate_verso_il_fisso_si_riusano(porta, archivio_pieno, monkeypatch):  # noqa: F811
    ponte = _ponte(porta)
    aperte = []
    vera = collega._connessione
    monkeypatch.setattr(collega, "_connessione",
                        lambda *a, **k: (aperte.append(1), vera(*a, **k))[1])
    try:
        _, biscotto = _vicino(ponte)
        for _ in range(10):
            nuova = http.client.HTTPConnection("127.0.0.1", ponte.porta_locale, timeout=30)
            nuova.request("GET", "/statici/css/telaio.css", headers=biscotto)
            risposta = nuova.getresponse()
            risposta.read()
            assert risposta.status == 200
            nuova.close()
        assert len(aperte) <= 2
    finally:
        ponte.ferma()
    assert ponte._tenute == []


def test_una_connessione_ferma_da_troppo_non_si_riusa(porta, archivio_pieno, monkeypatch):  # noqa: F811
    ponte = _ponte(porta)
    try:
        vicino, biscotto = _vicino(ponte)
        vicino.request("GET", "/statici/css/telaio.css", headers=biscotto)
        vicino.getresponse().read()
        aperte = []
        vera = collega._connessione
        monkeypatch.setattr(collega, "_connessione",
                            lambda *a, **k: (aperte.append(1), vera(*a, **k))[1])
        adesso = time.monotonic()
        monkeypatch.setattr(collega.time, "monotonic",
                            lambda: adesso + collega.RIPOSO_MASSIMO + 1)
        vicino.request("GET", "/statici/css/telaio.css", headers=biscotto)
        risposta = vicino.getresponse()
        risposta.read()
        assert risposta.status == 200
        assert len(aperte) == 1
    finally:
        ponte.ferma()


def test_codice_e_pagine_arrivano_compressi_e_solo_il_codice_si_tiene(porta, archivio_pieno):  # noqa: F811
    ponte = _ponte(porta)
    try:
        vicino, biscotto = _vicino(ponte)
        vicino.request("GET", "/statici/css/telaio.css",
                       headers={"accept-encoding": "gzip", **biscotto})
        risposta = vicino.getresponse()
        risposta.read()
        assert risposta.getheader("content-encoding") == "gzip"
        assert risposta.getheader("cache-control") != "no-store"
        vicino.request("GET", "/lavoro", headers={"accept-encoding": "gzip", **biscotto})
        risposta = vicino.getresponse()
        compressa = risposta.read()
        assert risposta.getheader("content-encoding") == "gzip"
        assert risposta.getheader("cache-control") == "no-store"
        vicino.request("GET", "/lavoro", headers=biscotto)
        risposta = vicino.getresponse()
        intera = risposta.read()
        assert risposta.getheader("content-encoding") is None
        aperta = gzip.decompress(compressa)
        assert aperta.startswith(b"<!doctype") and intera.startswith(b"<!doctype")
        assert aperta.rstrip().endswith(b"</html>") and len(compressa) < len(aperta) / 2
    finally:
        ponte.ferma()


def test_il_fisso_tiene_aperte_le_connessioni_piu_del_riposo_del_portatile():
    assert porta_mod.TIENI_APERTA > collega.RIPOSO_MASSIMO


def _una_miniatura(archivio) -> int:
    with archivio.lettura() as connessione:
        return connessione.execute(
            "SELECT id FROM file_media WHERE scatto_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()[0]


def _chiedi(vicino, biscotto, metodo, percorso):
    vicino.request(metodo, percorso, headers=biscotto)
    risposta = vicino.getresponse()
    return risposta, risposta.read()


def test_le_miniature_restano_solo_nella_memoria_del_ponte(porta, archivio_pieno, monkeypatch):  # noqa: F811
    ponte = _ponte(porta)
    try:
        vicino, biscotto = _vicino(ponte)
        _chiedi(vicino, biscotto, "GET", "/")
        percorso = f"/miniatura/{_una_miniatura(archivio_pieno)}"
        prima, dati = _chiedi(vicino, biscotto, "GET", percorso)
        assert prima.status == 200 and dati
        assert prima.getheader("cache-control") == "no-store"
        chieste = []
        vera = ponte._verso_il_fisso
        monkeypatch.setattr(ponte, "_verso_il_fisso", lambda: (chieste.append(1), vera())[1])
        dopo, di_nuovo = _chiedi(vicino, biscotto, "GET", percorso)
        assert dopo.status == 200 and di_nuovo == dati and chieste == []
        assert dopo.getheader("cache-control") == "no-store"
        assert dopo.getheader("content-type") == prima.getheader("content-type")
    finally:
        ponte.ferma()
    assert ponte._miniature == {} and ponte._peso_miniature == 0


def test_dopo_una_modifica_le_miniature_si_ricontrollano_senza_riscaricarle(porta, archivio_pieno, monkeypatch):  # noqa: F811
    ponte = _ponte(porta)
    try:
        vicino, biscotto = _vicino(ponte)
        _chiedi(vicino, biscotto, "GET", "/")
        percorso = f"/miniatura/{_una_miniatura(archivio_pieno)}"
        _, dati = _chiedi(vicino, biscotto, "GET", percorso)
        assert len(ponte._miniature) == 1
        _chiedi(vicino, biscotto, "POST", "/api/niente-di-niente")
        assert len(ponte._miniature) == 1
        assert ponte._miniatura_tenuta(percorso) is None
        chieste = []
        vera = ponte._verso_il_fisso
        monkeypatch.setattr(ponte, "_verso_il_fisso", lambda: (chieste.append(1), vera())[1])
        dopo, di_nuovo = _chiedi(vicino, biscotto, "GET", percorso)
        assert dopo.status == 200 and di_nuovo == dati and chieste == [1]
        assert ponte._conti.get("miniature ricontrollate col fisso, non cambiate") == 1
        assert ponte._miniatura_tenuta(percorso) is not None
    finally:
        ponte.ferma()


def test_una_miniatura_cambiata_sul_fisso_arriva_nuova(porta, archivio_pieno):  # noqa: F811
    ponte = _ponte(porta)
    try:
        vicino, biscotto = _vicino(ponte)
        _chiedi(vicino, biscotto, "GET", "/")
        percorso = f"/miniatura/{_una_miniatura(archivio_pieno)}"
        _chiedi(vicino, biscotto, "GET", percorso)
        tempo, stato, ragione, intestazioni, corpo = ponte._miniature[percorso]
        intestazioni = [(c, 'W/"vecchio"' if c.lower() == "etag" else v) for c, v in intestazioni]
        ponte._miniature[percorso] = (tempo, stato, ragione, intestazioni, b"vecchia")
        _chiedi(vicino, biscotto, "POST", "/api/niente-di-niente")
        dopo, di_nuovo = _chiedi(vicino, biscotto, "GET", percorso)
        assert dopo.status == 200 and di_nuovo == corpo != b"vecchia"
        assert ponte._miniature[percorso][4] == corpo
    finally:
        ponte.ferma()


def test_dire_che_sei_qui_non_svuota_le_miniature_tenute(request, archivio_pieno):
    ponte = _ponte(request.getfixturevalue("porta"))
    try:
        vicino, biscotto = _vicino(ponte)
        _chiedi(vicino, biscotto, "GET", "/")
        _chiedi(vicino, biscotto, "GET", f"/miniatura/{_una_miniatura(archivio_pieno)}")
        assert len(ponte._miniature) == 1
        risposta, _ = _chiedi(vicino, biscotto, "POST", "/api/sei-qui")
        assert risposta.status == 204
        assert len(ponte._miniature) == 1
        _chiedi(vicino, biscotto, "POST", "/api/sei-qui-o-no")
        assert len(ponte._miniature) == 1
        assert ponte._miniatura_tenuta(f"/miniatura/{_una_miniatura(archivio_pieno)}") is None
    finally:
        ponte.ferma()


def _un_volto(archivio) -> int:
    file_id = _una_miniatura(archivio)
    with archivio.scrittura() as connessione:
        scatto_id = connessione.execute(
            "SELECT scatto_id FROM file_media WHERE id = ?", (file_id,)).fetchone()[0]
        return connessione.execute(
            "INSERT INTO volti (scatto_id, file_id, fotogramma, riquadro, area, nitidezza, "
            "sicurezza, modello, versione, deciso_da, trovato_il) VALUES "
            "(?, ?, 0, '[0.2,0.2,0.4,0.4]', 0.16, 0.7, 0.9, 'm', '1', 'sistema', "
            "'2024-01-01T00:00:00Z')", (scatto_id, file_id)).lastrowid


def test_anche_le_facce_restano_nella_memoria_del_ponte(request, archivio_pieno, monkeypatch):
    ponte = _ponte(request.getfixturevalue("porta"))
    try:
        vicino, biscotto = _vicino(ponte)
        _chiedi(vicino, biscotto, "GET", "/")
        percorso = f"/volto/{_un_volto(archivio_pieno)}?lato=200"
        prima, dati = _chiedi(vicino, biscotto, "GET", percorso)
        assert prima.status == 200 and dati
        assert prima.getheader("content-type").startswith("image/")
        chieste = []
        vera = ponte._verso_il_fisso
        monkeypatch.setattr(ponte, "_verso_il_fisso", lambda: (chieste.append(1), vera())[1])
        dopo, di_nuovo = _chiedi(vicino, biscotto, "GET", percorso)
        assert dopo.status == 200 and di_nuovo == dati and chieste == []
        assert dopo.getheader("cache-control") == "no-store"
        altra, _ = _chiedi(vicino, biscotto, "GET", percorso.replace("200", "120"))
        assert altra.status == 200 and chieste == [1]
        _chiedi(vicino, biscotto, "POST", "/api/niente-di-niente")
        ancora, di_nuovo = _chiedi(vicino, biscotto, "GET", percorso)
        assert ancora.status == 200 and di_nuovo == dati and chieste == [1, 1, 1]
        assert ponte._conti.get("miniature ricontrollate col fisso, non cambiate") == 1
    finally:
        ponte.ferma()
    assert ponte._miniature == {}


def test_si_tengono_miniature_facce_e_foto_da_schermo_ma_non_gli_originali():
    for buono in ("/miniatura/7", "/volto/12", "/volto/12?lato=200", "/corpo/3",
                  "/corpo/3?lato=240", "/immagine/7", "/immagine/7?lato=2560",
                  "/immagine/7?lato=2560&luce=1"):
        assert collega.MINIATURA.fullmatch(buono)
    for cattivo in ("/miniatura/7?x=1", "/volto/12?lato=200&a=1", "/volto/x", "/originale/7",
                    "/volto/12?lato=-1", "/immagine/7?intera=1", "/immagine/7?lato=9&luce=0",
                    "/immagine/7?sotto=1"):
        assert not collega.MINIATURA.fullmatch(cattivo)


def test_la_memoria_del_ponte_si_calcola_dalla_ram_libera(monkeypatch):
    from officina.miglioria import ram

    giga = 1024 ** 3
    for libera, attesa in ((None, collega.MINIATURE_AL_MASSIMO),
                           (512 * 1024 ** 2, collega.MINIATURE_AL_MASSIMO),
                           (4 * giga, 256 * 1024 ** 2),
                           (16 * giga, giga),
                           (20 * giga, 1280 * 1024 ** 2),
                           (64 * giga, collega.MINIATURE_AL_MASSIMO_GRANDE)):
        monkeypatch.setattr(ram, "libera", lambda quanta=libera: quanta)
        assert collega.tetto_della_memoria() == attesa


def test_senza_il_fisso_le_miniature_tenute_non_si_mostrano(porta, archivio_pieno, monkeypatch):  # noqa: F811
    ponte = _ponte(porta)
    try:
        vicino, biscotto = _vicino(ponte)
        _chiedi(vicino, biscotto, "GET", "/")
        percorso = f"/miniatura/{_una_miniatura(archivio_pieno)}"
        _chiedi(vicino, biscotto, "GET", percorso)
        assert ponte._miniatura_tenuta(percorso) is not None
        monkeypatch.setattr(collega.time, "monotonic",
                            lambda vera=time.monotonic: vera() + collega.FISSO_SENTITO_DA + 1)
        assert ponte._miniatura_tenuta(percorso) is None
        ponte._segna_chiuso()
        assert ponte._miniature == {}
    finally:
        ponte.ferma()


def test_la_memoria_delle_miniature_ha_un_tetto(porta, archivio_pieno, monkeypatch):  # noqa: F811
    ponte = _ponte(porta)
    try:
        monkeypatch.setattr(ponte, "_tetto_miniature", 250)
        for numero in range(10):
            ponte._tieni_la_miniatura(f"/miniatura/{numero}", 200, "OK", [], b"x" * 100)
        assert ponte._peso_miniature <= 250
        assert list(ponte._miniature) == ["/miniatura/8", "/miniatura/9"]
    finally:
        ponte.ferma()


def test_il_ponte_conta_le_attese_per_strada_senza_numeri(porta, archivio_pieno):  # noqa: F811
    import json

    ponte = _ponte(porta)
    try:
        vicino, biscotto = _vicino(ponte)
        file_id = _una_miniatura(archivio_pieno)
        for _ in range(2):
            vicino.request("GET", f"/immagine/{file_id}?lato=400&luce=0", headers=biscotto)
            vicino.getresponse().read()
        vicino.request("GET", "/__schermo/tempi", headers=biscotto)
        risposta = vicino.getresponse()
        testo = json.loads(risposta.read())["testo"]
        assert risposta.status == 200
        riga = next(r for r in testo.splitlines() if r.startswith("GET /immagine/{file_id} ·"))
        assert riga.split(" · ")[1] == "2"
        assert f"/immagine/{file_id}" not in testo
        assert "richieste arrivate al fisso: 2" in testo
    finally:
        ponte.ferma()


def test_le_cadute_della_linea_si_contano(porta, archivio_pieno, monkeypatch):  # noqa: F811
    ponte = _ponte(porta)
    try:
        vicino, biscotto = _vicino(ponte)
        vicino.request("GET", "/statici/css/telaio.css", headers=biscotto)
        vicino.getresponse().read()
        connessione = ponte._tenute[-1][0] if ponte._tenute else None
        if connessione is not None:
            connessione.sock.close()
        vicino.request("GET", "/statici/css/telaio.css", headers=biscotto)
        assert vicino.getresponse().read()
        testo = ponte.tempi()
        assert "linee nuove aperte verso il fisso" in testo
        riga = next(r for r in testo.splitlines()
                    if r.startswith("aprire una linea nuova verso il fisso · "))
        volte, media, lenta = (int(pezzo) for pezzo in riga.split(" · ")[1:])
        assert volte >= 1 and 0 <= media <= lenta
    finally:
        ponte.ferma()
