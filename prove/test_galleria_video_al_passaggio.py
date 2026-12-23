from __future__ import annotations

import asyncio

import numpy
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from officina.immagini import compatibile
from officina.importazione.motore import Motore
from officina.sicuro import cache_cifrata
from prove.test_miniature_cifrate import casa, cifrate, costo_leggero
from prove.test_sicuro_dall_archivio import foto_nell_archivio

__all__ = ["casa", "cifrate", "costo_leggero", "foto_nell_archivio"]

VIDEO = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40


def _file(archivio) -> dict[str, bytes]:
    return {p.relative_to(archivio.dove.miniature).as_posix(): p.read_bytes()
            for p in archivio.dove.miniature.rglob("*") if p.is_file()}


def _copia_di(pronta):
    with pronta.archivio.lettura() as connessione:
        impronta = connessione.execute("SELECT impronta FROM file_media WHERE id = ?",
                                       (pronta.file_id,)).fetchone()["impronta"]
    return pronta.archivio.percorso_copia_video(pronta.archivio.nome_copia_video(impronta))


def _niente_si_converte(monkeypatch):
    def vietato(*altro, **parole):
        raise AssertionError("il passaggio del mouse non converte")

    monkeypatch.setattr(compatibile, "fai", vietato)
    monkeypatch.setattr(compatibile, "_ricodifica", vietato)


def test_al_passaggio_arriva_a_pezzi_e_il_browser_non_lo_tiene(cifrate, monkeypatch):
    _niente_si_converte(monkeypatch)
    pronta = cifrate
    dove = f"/originale/{pronta.file_id}"
    intero = pronta.cliente.get(dove).content
    risposta = pronta.cliente.get(f"{dove}?sfiora=1", headers={"range": "bytes=10-29"})
    assert risposta.status_code == 206
    assert risposta.content == intero[10:30]
    assert risposta.headers["content-range"] == f"bytes 10-29/{len(intero)}"
    assert risposta.headers["cache-control"] == "no-store"
    assert "etag" not in risposta.headers


def test_al_passaggio_una_copia_vecchia_non_si_riscrive(cifrate, monkeypatch):
    _niente_si_converte(monkeypatch)
    pronta = cifrate
    copia = _copia_di(pronta)
    copia.parent.mkdir(parents=True, exist_ok=True)
    copia.write_bytes(VIDEO)
    prima = _file(pronta.archivio)
    risposta = pronta.cliente.get(f"/originale/{pronta.file_id}?sfiora=1")
    assert risposta.status_code == 200
    assert risposta.content != VIDEO
    assert _file(pronta.archivio) == prima
    assert copia.read_bytes() == VIDEO
    assert not cache_cifrata.cifrato(copia).exists()


def test_al_passaggio_si_usa_la_copia_cifrata_gia_pronta(cifrate, monkeypatch):
    _niente_si_converte(monkeypatch)
    pronta = cifrate
    copia = _copia_di(pronta)
    fatta = cache_cifrata.copia_da_fare(pronta.archivio.dove, copia)
    fatta.parent.mkdir(parents=True, exist_ok=True)
    fatta.write_bytes(VIDEO)
    cache_cifrata.copia_salva(pronta.archivio.dove, copia, fatta)
    prima = _file(pronta.archivio)
    risposta = pronta.cliente.get(f"/originale/{pronta.file_id}?sfiora=1")
    assert risposta.status_code == 200
    assert risposta.content == VIDEO
    assert risposta.headers["content-type"] == "video/mp4"
    assert risposta.headers["cache-control"] == "no-store"
    assert _file(pronta.archivio) == prima
    assert not copia.exists()


def test_al_passaggio_dall_archivio_non_esce_niente_in_chiaro(foto_nell_archivio, monkeypatch):
    _niente_si_converte(monkeypatch)
    pronta = foto_nell_archivio
    prima = _file(pronta.archivio)
    risposta = pronta.cliente.get(f"/originale/{pronta.file_id}?sfiora=1",
                                  headers={"range": "bytes=0-"})
    assert risposta.status_code == 206
    assert risposta.content == pronta.dati
    assert risposta.headers["cache-control"] == "no-store"
    assert _file(pronta.archivio) == prima
    assert not pronta.originale.exists()


@pytest.mark.parametrize("chiesto, stato", [("bytes=999999999-", 416), ("bytes=0-0", 206)])
def test_al_passaggio_i_pezzi_fuori_misura_si_dicono(cifrate, chiesto, stato):
    risposta = cifrate.cliente.get(f"/originale/{cifrate.file_id}?sfiora=1",
                                   headers={"range": chiesto})
    assert risposta.status_code == stato


@pytest.fixture
def grosso(archivio, tmp_path, monkeypatch):
    from officina.archivio import accesso
    from officina.web.server import app

    cartella = tmp_path / "foto"
    cartella.mkdir()
    rumore = numpy.random.default_rng(5).integers(0, 255, (2000, 2000, 3), dtype=numpy.uint8)
    Image.fromarray(rumore).save(cartella / "grosso.jpg", quality=100, subsampling=0)
    motore = Motore(archivio)
    motore.prepara([cartella])
    motore.esegui()
    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    file_id = archivio.connessione.execute("SELECT id FROM file_media").fetchone()["id"]
    return app, file_id, (cartella / "grosso.jpg").read_bytes()


def test_al_passaggio_anche_dal_disco_arriva_a_pezzi_e_non_si_tiene(grosso, monkeypatch):
    _niente_si_converte(monkeypatch)
    app, file_id, dati = grosso
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    risposta = cliente.get(f"/originale/{file_id}?sfiora=1", headers={"range": "bytes=100-"})
    assert risposta.status_code == 206
    assert risposta.content == dati[100:]
    assert risposta.headers["cache-control"] == "no-store"
    assert "etag" not in risposta.headers
    assert "etag" in cliente.get(f"/originale/{file_id}").headers


def test_quando_il_mouse_se_ne_va_il_server_smette_di_leggere(grosso):
    from officina.web import origine

    app, file_id, dati = grosso
    assert len(dati) > 4 * 1024 * 1024
    mandati: list[int] = []

    async def chiedi_e_stacca():
        primo = asyncio.Event()
        chiesta = [{"type": "http.request", "body": b"", "more_body": False}]

        async def ricevi():
            if chiesta:
                return chiesta.pop()
            await primo.wait()
            return {"type": "http.disconnect"}

        async def manda(messaggio):
            if messaggio["type"] == "http.response.body" and messaggio.get("body"):
                mandati.append(len(messaggio["body"]))
                primo.set()
                await asyncio.sleep(0.05)

        biscotto = f"{origine.BISCOTTO_DELLA_FINESTRA}={origine.chiave_della_finestra()}"
        await app({"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
                   "http_version": "1.1", "method": "GET", "scheme": "http",
                   "path": f"/originale/{file_id}", "raw_path": f"/originale/{file_id}".encode(),
                   "query_string": b"sfiora=1", "root_path": "",
                   "headers": [(b"host", b"testserver"), (b"range", b"bytes=0-"),
                               (b"cookie", biscotto.encode())],
                   "client": ("127.0.0.1", 51000), "server": ("testserver", 80)},
                  ricevi, manda)

    asyncio.run(chiedi_e_stacca())
    assert mandati
    assert sum(mandati) < len(dati) // 2
