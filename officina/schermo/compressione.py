from __future__ import annotations

import zlib

LIVELLO = 6
DA_QUI_IN_SU = 1024
IN_DISPARTE_DA = 128 * 1024
TIPI_DI_TESTO = frozenset({
    "application/javascript", "application/json", "application/manifest+json",
    "application/xml", "image/svg+xml", "text/css", "text/csv", "text/html",
    "text/javascript", "text/plain", "text/xml",
})


def e_testo(tipo: str) -> bool:
    tipo = tipo.partition(";")[0].strip().lower()
    return tipo in TIPI_DI_TESTO or (tipo.startswith("application/") and tipo.endswith("+json"))


def accetta_gzip(scope) -> bool:
    for chiave, valore in scope.get("headers", []):
        if chiave.lower() == b"accept-encoding":
            return any(pezzo.split(b";", 1)[0].strip() == b"gzip" for pezzo in valore.split(b","))
    return False


async def _comprimi(compressore, dati: bytes, fine: bool) -> bytes:
    def fai() -> bytes:
        uscita = compressore.compress(dati)
        return uscita + compressore.flush(zlib.Z_FINISH if fine else zlib.Z_SYNC_FLUSH)

    if len(dati) < IN_DISPARTE_DA:
        return fai()
    import anyio.to_thread

    return await anyio.to_thread.run_sync(fai)


def solo_il_testo_compresso(app):
    async def chiamata(scope, receive, send) -> None:
        if scope["type"] != "http" or not accetta_gzip(scope) or scope.get("method") == "HEAD":
            await app(scope, receive, send)
            return
        stato = {"inizio": None, "compressore": None, "diretto": False}

        async def manda(messaggio):
            if messaggio["type"] == "http.response.start":
                intestazioni = {chiave.lower(): valore for chiave, valore in messaggio.get("headers", [])}
                adatto = (messaggio["status"] == 200 and b"content-encoding" not in intestazioni
                          and b"content-range" not in intestazioni
                          and e_testo(intestazioni.get(b"content-type", b"").decode("latin-1")))
                if adatto:
                    stato["inizio"] = messaggio
                else:
                    stato["diretto"] = True
                    await send(messaggio)
                return
            if messaggio["type"] != "http.response.body" or stato["diretto"]:
                await send(messaggio)
                return
            corpo = messaggio.get("body", b"")
            altro = messaggio.get("more_body", False)
            inizio = stato["inizio"]
            if inizio is not None and not altro and len(corpo) < DA_QUI_IN_SU:
                stato["inizio"] = None
                stato["diretto"] = True
                await send(inizio)
                await send(messaggio)
                return
            if inizio is not None:
                stato["inizio"] = None
                stato["compressore"] = zlib.compressobj(LIVELLO, zlib.DEFLATED, 31)
                intestazioni = [(chiave, valore) for chiave, valore in inizio.get("headers", [])
                                if chiave.lower() not in (b"content-length", b"etag")]
                intestazioni.append((b"content-encoding", b"gzip"))
                intestazioni.append((b"vary", b"Accept-Encoding"))
                await send(dict(inizio, headers=intestazioni))
            compresso = await _comprimi(stato["compressore"], corpo, not altro)
            if compresso or not altro:
                await send({"type": "http.response.body", "body": compresso, "more_body": altro})

        await app(scope, receive, manda)

    return chiamata
