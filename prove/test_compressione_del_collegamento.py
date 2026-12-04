from __future__ import annotations

import asyncio
import gzip

from officina.schermo.compressione import e_testo, solo_il_testo_compresso


def _app(stato: int, tipo: bytes, pezzi: list[bytes], altre=()):
    async def app(scope, receive, send):
        intestazioni = [(b"content-type", tipo), *altre]
        if len(pezzi) == 1:
            intestazioni.append((b"content-length", str(len(pezzi[0])).encode()))
        await send({"type": "http.response.start", "status": stato, "headers": intestazioni})
        for numero, pezzo in enumerate(pezzi):
            await send({"type": "http.response.body", "body": pezzo,
                        "more_body": numero < len(pezzi) - 1})
    return app


def _chiedi(app, gzip_si=True, metodo="GET"):
    arrivati = []

    async def manda(messaggio):
        arrivati.append(messaggio)

    async def ricevi():
        return {"type": "http.request", "body": b""}

    intestazioni = [(b"accept-encoding", b"gzip, deflate, br")] if gzip_si else []
    scope = {"type": "http", "method": metodo, "path": "/", "headers": intestazioni}
    asyncio.run(solo_il_testo_compresso(app)(scope, ricevi, manda))
    inizio = arrivati[0]
    corpo = b"".join(m.get("body", b"") for m in arrivati[1:])
    return inizio["status"], dict(inizio["headers"]), corpo


TESTO = ("{\"nodi\": [" + ", ".join(f"{{\"id\": {n}, \"nome\": \"nodo\"}}" for n in range(400)) + "]}").encode()


def test_il_json_grande_arriva_compresso_e_uguale():
    stato, intestazioni, corpo = _chiedi(_app(200, b"application/json", [TESTO]))
    assert stato == 200 and intestazioni[b"content-encoding"] == b"gzip"
    assert b"content-length" not in intestazioni
    assert gzip.decompress(corpo) == TESTO and len(corpo) < len(TESTO) / 4


def test_una_pagina_a_pezzi_arriva_compressa_e_uguale():
    pezzi = [TESTO[:5000], TESTO[5000:9000], TESTO[9000:]]
    _, intestazioni, corpo = _chiedi(_app(200, b"text/html; charset=utf-8", pezzi))
    assert intestazioni[b"content-encoding"] == b"gzip"
    assert gzip.decompress(corpo) == TESTO


def test_le_immagini_e_gli_originali_non_si_toccano():
    dati = bytes(range(256)) * 40
    for tipo in (b"image/jpeg", b"image/heic", b"video/mp4", b"application/octet-stream",
                 b"image/x-adobe-dng"):
        _, intestazioni, corpo = _chiedi(_app(200, tipo, [dati]))
        assert b"content-encoding" not in intestazioni and corpo == dati
        assert intestazioni[b"content-length"] == str(len(dati)).encode()


def test_pezzi_di_file_risposte_piccole_e_senza_gzip_non_si_toccano():
    _, intestazioni, corpo = _chiedi(_app(206, b"text/plain", [TESTO],
                                          [(b"content-range", b"bytes 0-9/99")]))
    assert b"content-encoding" not in intestazioni and corpo == TESTO
    _, intestazioni, corpo = _chiedi(_app(200, b"application/json", [b"{\"si\": true}"]))
    assert b"content-encoding" not in intestazioni and corpo == b"{\"si\": true}"
    _, intestazioni, corpo = _chiedi(_app(200, b"application/json", [TESTO]), gzip_si=False)
    assert b"content-encoding" not in intestazioni and corpo == TESTO
    _, intestazioni, _ = _chiedi(_app(200, b"application/json", [TESTO],
                                      [(b"content-encoding", b"br")]))
    assert intestazioni[b"content-encoding"] == b"br"


def test_quali_tipi_sono_testo():
    assert e_testo("text/html; charset=utf-8") and e_testo("application/problem+json")
    assert e_testo("image/svg+xml")
    assert not e_testo("image/png") and not e_testo("application/zip") and not e_testo("")
