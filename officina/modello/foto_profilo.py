from __future__ import annotations

import hashlib
import io
import json
import math
import re
import secrets
import sqlite3
from pathlib import Path

from officina import registro
from officina.archivio.database import adesso, tutti, uno
from officina.errori import ErroreOfficina, OperazioneNonPermessa

LATO = 768
QUALITA = 95
LATO_PER_SCEGLIERE = 2048
QUALITA_PER_SCEGLIERE = 90
PESO_MASSIMO = 64 * 1024 * 1024
LATO_MINIMO = 128
LATO_MINIMO_DEL_RITAGLIO = 48
QUANTI_DA_SCEGLIERE = 60
ATTORNO_AL_VOLTO = 1.6
ATTORNO_NELLO_SCATTO = 3.2

VOLTO = "volto"
IMPORTATA = "importata"
NASCOSTO = "nascosto"
PIXELATO = "pixelato"
TOLTO = "tolto"
SPOSTATO = "spostato"
RITOCCATO = "ritoccato"

PERCHE = {
    NASCOSTO: "lo scatto con il volto che avevi scelto è stato messo fuori archivio",
    PIXELATO: "il volto che avevi scelto è stato pixelato",
    TOLTO: "il volto che avevi scelto è stato tolto",
    SPOSTATO: "il volto che avevi scelto ora è di un'altra persona",
    RITOCCATO: "la foto da cui l'avevi presa è stata ritoccata proprio nel ritaglio",
}

FORMATI = {"JPEG": ".jpg", "MPO": ".jpg", "PNG": ".png", "HEIF": ".heic"}
NON_SI_USA = "Si possono usare foto JPEG, PNG o HEIC."
APRI_L_ARCHIVIO = ("L'Archivio sicuro è chiuso: aprilo, così la foto profilo si salva "
                   "cifrata.")
NOME_IMPORTATA = re.compile(r"importata-(\d+)-([0-9a-f]{64})\.(jpg|png|heic)")
NOME_RITAGLIO = re.compile(r"profilo-(\d+)-([0-9a-f]{16})\.jpg")


def _uso() -> str:
    from officina.sicuro import cache_cifrata

    return cache_cifrata.PROFILI


def cifratura(archivio) -> str:
    from officina.sicuro import cache_cifrata

    return cache_cifrata.stato(archivio.dove, _uso())[0]


def _controlla_che_si_scriva(archivio) -> None:
    from officina.sicuro import cache_cifrata

    if cifratura(archivio) == cache_cifrata.CHIUSA:
        raise ErroreOfficina(APRI_L_ARCHIVIO, codice="sicuro_chiuso")


def _scrivi(archivio, nome: str, dati: bytes) -> None:
    from officina.sicuro import cache_cifrata

    cache_cifrata.scrivi_file(archivio.dove, _uso(), archivio.dove.profili / nome, dati)


def _leggi(archivio, nome: str) -> bytes | None:
    from officina.sicuro import cache_cifrata

    try:
        return cache_cifrata.leggi_file(archivio.dove, _uso(), archivio.dove.profili / nome)
    except OSError:
        return None


def _butta(archivio, nomi) -> None:
    from officina.sicuro import cache_cifrata

    for nome in nomi:
        if nome:
            cache_cifrata.butta(archivio.dove.profili / nome)


def _riga(connessione: sqlite3.Connection, persona_id: int):
    return uno(connessione, "SELECT * FROM foto_profilo WHERE persona_id = ?", persona_id)


def _controlla_la_persona(connessione: sqlite3.Connection, persona_id: int) -> None:
    riga = uno(connessione, "SELECT stato FROM persone WHERE id = ?", persona_id)
    if riga is None or riga["stato"] in ("cestino", "congelata"):
        raise OperazioneNonPermessa("Questa persona non c'è più.")


def perche_non_vale(connessione: sqlite3.Connection, persona_id: int,
                    volto_id: int) -> str | None:
    from officina.ritocco import volti as volti_ritoccati

    volto = uno(connessione,
                "SELECT v.id, v.scatto_id, v.file_id, v.fotogramma, v.riquadro, v.persona_id, "
                "s.fuori_archivio FROM volti v JOIN scatti s ON s.id = v.scatto_id "
                "WHERE v.id = ?", volto_id)
    if volto is None or volto["persona_id"] is None or volto["file_id"] is None:
        return TOLTO
    if volto["persona_id"] != persona_id:
        return SPOSTATO
    if volto["fuori_archivio"]:
        return NASCOSTO
    if volti_ritoccati.pixelato(connessione, volto):
        return PIXELATO
    return None


def _ritoccata_nel_ritaglio(connessione: sqlite3.Connection, volto_id: int,
                            ritaglio: dict, dal: str) -> bool:
    from officina.ritocco import elenco, maschere

    volto = uno(connessione, "SELECT file_id FROM volti WHERE id = ?", volto_id)
    if volto is None or volto["file_id"] is None:
        return False
    for ritocco in tutti(
            connessione,
            "SELECT r.maschera, f.genere FROM ritocchi r JOIN file_media f ON f.id = r.file_id "
            "WHERE r.file_id = ? AND ((r.stato = ? AND r.fatto_il >= ?) "
            "OR (r.stato = ? AND r.tolto_il >= ?)) ORDER BY r.id",
            volto["file_id"], elenco.FATTO, dal, elenco.TOLTO, dal):
        if ritocco["genere"] != "immagine":
            return True
        pezzo = maschere.apri(ritocco["maschera"])
        if pezzo is None or _tocca(pezzo, ritaglio):
            return True
    return False


def _tocca(pezzo, ritaglio: dict) -> bool:
    x1, y1, x2, y2 = in_pixel(ritaglio, pezzo.larghezza, pezzo.altezza)
    alta, larga = pezzo.maschera.shape[:2]
    dx1, dy1 = max(x1, pezzo.x), max(y1, pezzo.y)
    dx2, dy2 = min(x2, pezzo.x + larga), min(y2, pezzo.y + alta)
    if dx1 >= dx2 or dy1 >= dy2:
        return False
    return bool(pezzo.maschera[dy1 - pezzo.y:dy2 - pezzo.y, dx1 - pezzo.x:dx2 - pezzo.x].any())


def perche_persa(connessione: sqlite3.Connection, riga) -> str | None:
    if riga["come"] != VOLTO:
        return None
    perche = perche_non_vale(connessione, riga["persona_id"], riga["volto_id"])
    if perche is not None:
        return perche
    if _ritoccata_nel_ritaglio(connessione, riga["volto_id"], json.loads(riga["ritaglio"]),
                               riga["scelta_il"]):
        return RITOCCATO
    return None


def _segno(nome: str) -> str:
    trovato = NOME_RITAGLIO.fullmatch(nome or "")
    return trovato.group(2) if trovato else ""


def valida(connessione: sqlite3.Connection, persona_id: int) -> dict | None:
    riga = _riga(connessione, persona_id)
    if riga is None or riga["persa_il"] or not riga["file"]:
        return None
    if perche_persa(connessione, riga):
        return None
    return {"come": riga["come"], "volto_id": riga["volto_id"], "file": riga["file"],
            "indirizzo": f"/profilo/{persona_id}/{_segno(riga['file'])}"}


def per_la_pagina(connessione: sqlite3.Connection, persona_id: int) -> dict:
    riga = _riga(connessione, persona_id)
    if riga is None:
        return {"scelta": None, "avviso": None}
    perche = riga["perche"] if riga["persa_il"] else None
    if perche is None:
        perche = perche_persa(connessione, riga)
    if perche is not None:
        return {"scelta": None, "avviso": PERCHE.get(perche, PERCHE[TOLTO])}
    return {"scelta": {"come": riga["come"], "volto_id": riga["volto_id"],
                       "sorgente": riga["sorgente"], "ritaglio": json.loads(riga["ritaglio"])},
            "avviso": None}


def sistema(archivio, persona_id: int | None = None) -> int:
    with archivio.lettura() as connessione:
        domanda = "SELECT 1 FROM foto_profilo WHERE come = 'volto' AND persa_il IS NULL"
        if persona_id is None:
            ce_n_e = uno(connessione, domanda + " LIMIT 1") is not None
        else:
            ce_n_e = uno(connessione, domanda + " AND persona_id = ?", persona_id) is not None
    if not ce_n_e:
        return 0
    buttare = []
    with archivio.scrittura() as connessione:
        if persona_id is None:
            righe = tutti(connessione, "SELECT * FROM foto_profilo "
                          "WHERE come = 'volto' AND persa_il IS NULL")
        else:
            righe = [r for r in [_riga(connessione, persona_id)]
                     if r is not None and r["come"] == VOLTO and r["persa_il"] is None]
        for riga in righe:
            perche = perche_persa(connessione, riga)
            if perche is None:
                continue
            connessione.execute(
                "UPDATE foto_profilo SET persa_il = ?, perche = ?, file = NULL "
                "WHERE persona_id = ?", (adesso(), perche, riga["persona_id"]))
            connessione.execute(
                "UPDATE persone SET volto_copertina = NULL WHERE id = ? AND volto_copertina = ?",
                (riga["persona_id"], riga["volto_id"]))
            buttare.append(riga["file"])
    _butta(archivio, buttare)
    if buttare:
        registro.evento("foto_profilo.tornate_automatiche", quante=len(buttare))
    return len(buttare)


def ritaglio_da(dati) -> dict:
    if not isinstance(dati, dict):
        raise OperazioneNonPermessa("Il ritaglio non si capisce.")
    try:
        cx, cy, lato = (float(dati[chiave]) for chiave in ("cx", "cy", "lato"))
    except (KeyError, TypeError, ValueError) as errore:
        raise OperazioneNonPermessa("Il ritaglio non si capisce.") from errore
    if not all(math.isfinite(v) for v in (cx, cy, lato)) or lato <= 0:
        raise OperazioneNonPermessa("Il ritaglio non si capisce.")
    return {"cx": min(max(cx, 0.0), 1.0), "cy": min(max(cy, 0.0), 1.0),
            "lato": min(lato, 1.0)}


def in_pixel(ritaglio: dict, larghezza: int, altezza: int) -> tuple[int, int, int, int]:
    corto = min(larghezza, altezza)
    lato = round(min(max(ritaglio["lato"] * corto, min(LATO_MINIMO_DEL_RITAGLIO, corto)), corto))
    lato = max(1, lato)
    sinistra = round(ritaglio["cx"] * larghezza - lato / 2)
    alto = round(ritaglio["cy"] * altezza - lato / 2)
    sinistra = min(max(sinistra, 0), larghezza - lato)
    alto = min(max(alto, 0), altezza - lato)
    return sinistra, alto, sinistra + lato, alto + lato


def attorno_al_volto(riquadro, larghezza: int, altezza: int,
                     quanto: float = ATTORNO_AL_VOLTO) -> dict:
    x, y, larga, alta = (float(v) for v in riquadro)
    corto = min(larghezza, altezza)
    lato = max(larga * larghezza, alta * altezza) * quanto / corto
    return {"cx": x + larga / 2, "cy": y + alta / 2, "lato": min(lato, 1.0)}


def _in_srgb(immagine):
    from officina.miglioria.stampa import in_srgb

    icc = immagine.info.get("icc_profile")
    fuori = in_srgb(immagine, icc) if icc else immagine
    if fuori.mode != "RGB":
        fuori = fuori.convert("RGB")
    return fuori


def ritaglia(immagine, ritaglio: dict) -> bytes:
    from PIL import Image

    pezzo = _in_srgb(immagine.crop(in_pixel(ritaglio, *immagine.size)))
    if pezzo.width > LATO:
        pezzo = pezzo.resize((LATO, LATO), Image.Resampling.LANCZOS)
    appoggio = io.BytesIO()
    pezzo.save(appoggio, "JPEG", quality=QUALITA, subsampling=0, optimize=True)
    return appoggio.getvalue()


def per_scegliere(immagine) -> bytes:
    from PIL import Image

    copia = _in_srgb(immagine)
    if max(copia.size) > LATO_PER_SCEGLIERE:
        copia = copia.copy()
        copia.thumbnail((LATO_PER_SCEGLIERE, LATO_PER_SCEGLIERE), Image.Resampling.LANCZOS)
    appoggio = io.BytesIO()
    copia.save(appoggio, "JPEG", quality=QUALITA_PER_SCEGLIERE, optimize=True)
    return appoggio.getvalue()


def _dove_e_il_volto(connessione: sqlite3.Connection, volto_id: int):
    from officina.modello import file_media

    riga = uno(connessione,
               "SELECT v.id, v.scatto_id, v.file_id, v.fotogramma, v.riquadro, v.persona_id, "
               "f.genere FROM volti v JOIN file_media f ON f.id = v.file_id WHERE v.id = ?",
               volto_id)
    if riga is None:
        raise OperazioneNonPermessa("Questo volto non c'è più.")
    percorso, _ = file_media.da_mostrare(connessione, riga["file_id"], anche_dall_archivio=True)
    if percorso is None:
        raise ErroreOfficina("Il file di questo volto non è sul disco.")
    istante = None
    if riga["genere"] == "video":
        trovato = uno(connessione,
                      "SELECT istante_ms FROM impronte WHERE scatto_id = ? "
                      "AND fotogramma = ? AND istante_ms IS NOT NULL LIMIT 1",
                      riga["scatto_id"], riga["fotogramma"] or 0)
        istante = trovato["istante_ms"] if trovato else None
    return dict(riga), percorso, istante


def _apri_il_volto(riga: dict, percorso, istante, lato: int | None = None):
    from officina.immagini import fotogrammi, lettura

    if riga["genere"] == "video":
        immagine = fotogrammi.uno(percorso, riga["fotogramma"] or 0, istante, lato)
    else:
        immagine = lettura.copia_di_lavoro(percorso, lato)
    if immagine is None:
        raise ErroreOfficina("Questo scatto non si è lasciato aprire.")
    return immagine


def _il_suo_volto(archivio, persona_id: int, volto_id: int):
    with archivio.lettura() as connessione:
        _controlla_la_persona(connessione, persona_id)
        perche = perche_non_vale(connessione, persona_id, volto_id)
        if perche is not None:
            raise OperazioneNonPermessa(
                "Questo volto non si può usare: " + PERCHE[perche] + ".")
        return _dove_e_il_volto(connessione, volto_id)


def foto_del_volto(archivio, persona_id: int, volto_id: int) -> bytes:
    riga, percorso, istante = _il_suo_volto(archivio, persona_id, volto_id)
    return per_scegliere(_apri_il_volto(riga, percorso, istante, LATO_PER_SCEGLIERE))


def _in_memoria(dati: bytes, nome: str):
    from officina.sicuro.dall_archivio import DallArchivio

    return DallArchivio(numero="profilo", nome=nome, dimensione=len(dati), blake2b="",
                        intero=True, diversa=False, _prendi=lambda _: io.BytesIO(dati))


def _apri_i_byte(dati: bytes, nome: str, lato: int | None = None):
    from officina.immagini import lettura

    return lettura.copia_di_lavoro(_in_memoria(dati, nome), lato)


def importa(archivio, persona_id: int, dati: bytes) -> dict:
    from officina.errori import FileNonLeggibile
    from officina.immagini import lettura

    _controlla_che_si_scriva(archivio)
    with archivio.lettura() as connessione:
        _controlla_la_persona(connessione, persona_id)
    if not dati:
        raise OperazioneNonPermessa("Il file è vuoto.")
    if len(dati) > PESO_MASSIMO:
        raise OperazioneNonPermessa("Il file è troppo grande: al massimo 64 MB.")
    try:
        testa = lettura.intestazione(_in_memoria(dati, "foto"))
        formato = testa.format
        testa.close()
        if formato not in FORMATI:
            raise OperazioneNonPermessa(NON_SI_USA)
        immagine = _apri_i_byte(dati, "foto" + FORMATI[formato])
    except FileNonLeggibile as errore:
        raise OperazioneNonPermessa("Questa foto non si apre: " + NON_SI_USA) from errore
    larghezza, altezza = immagine.size
    if min(larghezza, altezza) < LATO_MINIMO:
        raise OperazioneNonPermessa(
            f"Questa foto è troppo piccola: serve almeno {LATO_MINIMO} punti per lato.")
    nome = f"importata-{persona_id}-{hashlib.sha256(dati).hexdigest()}{FORMATI[formato]}"
    _scrivi(archivio, nome, dati)
    return {"sorgente": nome, "larghezza": larghezza, "altezza": altezza}


def _l_importata(archivio, persona_id: int, nome: str, lato: int | None = None):
    trovato = NOME_IMPORTATA.fullmatch(nome or "")
    if trovato is None or int(trovato.group(1)) != persona_id:
        raise OperazioneNonPermessa("Questa foto non c'è più: importala di nuovo.")
    dati = _leggi(archivio, nome)
    if dati is None:
        raise OperazioneNonPermessa("Questa foto non c'è più: importala di nuovo.")
    return _apri_i_byte(dati, nome, lato)


def foto_importata(archivio, persona_id: int, nome: str) -> bytes:
    return per_scegliere(_l_importata(archivio, persona_id, nome, LATO_PER_SCEGLIERE))


def scegli(archivio, persona_id: int, come: str, ritaglio, volto_id: int | None = None,
           sorgente: str | None = None) -> dict:
    ritaglio = ritaglio_da(ritaglio)
    _controlla_che_si_scriva(archivio)
    if come == VOLTO:
        if volto_id is None:
            raise OperazioneNonPermessa("Scegli prima un volto.")
        riga, percorso, istante = _il_suo_volto(archivio, persona_id, volto_id)
        immagine = _apri_il_volto(riga, percorso, istante)
        sorgente = None
    elif come == IMPORTATA:
        with archivio.lettura() as connessione:
            _controlla_la_persona(connessione, persona_id)
        immagine = _l_importata(archivio, persona_id, sorgente)
        volto_id = None
    else:
        raise OperazioneNonPermessa("Questo modo di scegliere la foto non c'è.")
    dati = ritaglia(immagine, ritaglio)
    nome = f"profilo-{persona_id}-{secrets.token_hex(8)}.jpg"
    _scrivi(archivio, nome, dati)
    try:
        with archivio.scrittura() as connessione:
            _controlla_la_persona(connessione, persona_id)
            if volto_id is not None and perche_non_vale(connessione, persona_id, volto_id):
                raise OperazioneNonPermessa("Questo volto nel frattempo è cambiato: riprova.")
            vecchia = _riga(connessione, persona_id)
            connessione.execute(
                "INSERT OR REPLACE INTO foto_profilo (persona_id, come, volto_id, sorgente, "
                "ritaglio, file, scelta_il, persa_il, perche) VALUES (?,?,?,?,?,?,?,NULL,NULL)",
                (persona_id, come, volto_id, sorgente, json.dumps(ritaglio), nome, adesso()))
            connessione.execute("UPDATE persone SET volto_copertina = ? WHERE id = ?",
                                (volto_id, persona_id))
    except BaseException:
        _butta(archivio, [nome])
        raise
    if vecchia is not None and vecchia["file"] != nome:
        _butta(archivio, [vecchia["file"]])
    lascia_le_provvisorie(archivio, persona_id)
    registro.evento("foto_profilo.scelta", come=come)
    return {"scelta": come, "indirizzo": f"/profilo/{persona_id}/{_segno(nome)}"}


def torna_automatica(archivio, persona_id: int, solo_se_persa: bool = False) -> bool:
    with archivio.scrittura() as connessione:
        riga = _riga(connessione, persona_id)
        if riga is None:
            return False
        if solo_se_persa and not riga["persa_il"] and not perche_persa(connessione, riga):
            return False
        connessione.execute("DELETE FROM foto_profilo WHERE persona_id = ?", (persona_id,))
        connessione.execute("UPDATE persone SET volto_copertina = NULL WHERE id = ?",
                            (persona_id,))
    _butta(archivio, [riga["file"]])
    lascia_le_provvisorie(archivio, persona_id)
    return True


def _nostri(archivio):
    try:
        return sorted(archivio.dove.profili.iterdir())
    except OSError:
        return []


def _nome_in_chiaro(percorso: Path) -> str:
    from officina.sicuro import cache_cifrata

    return percorso.name.removesuffix(cache_cifrata.CODA)


def lascia_le_provvisorie(archivio, persona_id: int) -> int:
    with archivio.lettura() as connessione:
        riga = _riga(connessione, persona_id)
    tenute = {riga["sorgente"], riga["file"]} if riga is not None else set()
    via = []
    for percorso in _nostri(archivio):
        nome = _nome_in_chiaro(percorso)
        trovato = NOME_IMPORTATA.fullmatch(nome) or NOME_RITAGLIO.fullmatch(nome)
        if trovato and int(trovato.group(1)) == persona_id and nome not in tenute:
            via.append(nome)
    _butta(archivio, sorted(set(via)))
    return len(set(via))


def ripulisci(archivio) -> int:
    with archivio.lettura() as connessione:
        vive = {r["id"] for r in tutti(connessione, "SELECT id FROM persone")}
    via = []
    for percorso in _nostri(archivio):
        nome = _nome_in_chiaro(percorso)
        trovato = NOME_IMPORTATA.fullmatch(nome) or NOME_RITAGLIO.fullmatch(nome)
        if trovato and int(trovato.group(1)) not in vive:
            via.append(nome)
    _butta(archivio, sorted(set(via)))
    return len(set(via))


def leggi(archivio, persona_id: int, segno: str | None = None) -> bytes | None:
    with archivio.lettura() as connessione:
        scelta = valida(connessione, persona_id)
    if scelta is None or (segno is not None and _segno(scelta["file"]) != segno):
        return None
    return _leggi(archivio, scelta["file"])


def da_scegliere(connessione: sqlite3.Connection, persona_id: int) -> dict:
    from officina.ritocco import volti as volti_ritoccati

    controlla = volti_ritoccati.ci_sono_per_la_persona(connessione, persona_id)
    volti, scatti = [], []
    visti: set[int] = set()
    for riga in tutti(
            connessione,
            "SELECT v.id, v.scatto_id, v.file_id, v.fotogramma, v.riquadro, v.persona_id "
            "FROM volti v JOIN scatti s ON s.id = v.scatto_id "
            "WHERE v.persona_id = ? AND v.file_id IS NOT NULL AND s.fuori_archivio = 0 "
            "ORDER BY v.nitidezza DESC, v.area DESC", persona_id):
        if controlla and volti_ritoccati.pixelato(connessione, riga):
            continue
        voce = {"id": riga["id"], "riquadro": json.loads(riga["riquadro"])}
        if len(volti) < QUANTI_DA_SCEGLIERE:
            volti.append(voce)
        if riga["scatto_id"] not in visti and len(scatti) < QUANTI_DA_SCEGLIERE:
            visti.add(riga["scatto_id"])
            scatti.append({**voce, "file_id": riga["file_id"]})
        if len(volti) >= QUANTI_DA_SCEGLIERE and len(scatti) >= QUANTI_DA_SCEGLIERE:
            break
    return {"volti": volti, "scatti": scatti, "attorno_al_volto": ATTORNO_AL_VOLTO,
            "attorno_nello_scatto": ATTORNO_NELLO_SCATTO}


def per_il_pacchetto(connessione: sqlite3.Connection) -> dict[int, dict]:
    fuori = {}
    for riga in tutti(connessione,
                      "SELECT persona_id FROM foto_profilo WHERE persa_il IS NULL "
                      "AND file IS NOT NULL"):
        scelta = valida(connessione, riga["persona_id"])
        if scelta is not None:
            fuori[riga["persona_id"]] = scelta
    return fuori


def nel_pacchetto(archivio, nome: str, lato: int, qualita: int) -> bytes:
    from PIL import Image

    from officina.errori import FileNonLeggibile

    dati = _leggi(archivio, nome)
    if dati is None:
        raise FileNonLeggibile(
            "La foto profilo scelta non si legge: nel pacchetto la persona va senza faccina.",
            codice="volto_impossibile")
    immagine = Image.open(io.BytesIO(dati), formats=("JPEG",))
    immagine.load()
    if immagine.mode != "RGB":
        immagine = immagine.convert("RGB")
    immagine = immagine.resize((lato, lato), Image.Resampling.LANCZOS)
    appoggio = io.BytesIO()
    immagine.save(appoggio, "JPEG", quality=qualita, optimize=True)
    return appoggio.getvalue()
