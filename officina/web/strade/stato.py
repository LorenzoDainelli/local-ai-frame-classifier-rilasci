from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from officina.archivio import accesso, copie, memoria
from officina.archivio.database import tutti, uno
from officina.immagini import consegna
from officina.modello import etichette, salute_file
from officina.modello import impronte as magazzino_impronte
from officina.web import stato_a_parole, vista

from officina.web.strade import base, comune, generale, modelli

strada = APIRouter()


def _dati_della_pagella() -> dict:
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        senza = etichette.quanti_senza_etichetta(connessione)
        conto = comune.pagella_pronta.per_subito(connessione, senza_etichetta=senza)
    return {"pagella": conto.a_dizionario()}




def _la_macchina_in_breve(scheda_video: str | None, capacita: list) -> str:
    pezzi = [scheda_video] if scheda_video else []
    pezzi += [voce[0].lower() + voce[1:] for voce, valore, _ in capacita
              if valore and voce != "Scrive i WebP"]
    return " · ".join(pezzi) or "legge e scrive le foto con quello che trova"


@strada.get("/stato")
def stato(richiesta: Request):
    parametri = urlencode([("dettagli", "1"), *richiesta.query_params.multi_items()])
    return RedirectResponse(f"/impostazioni?{parametri}", status_code=303)


@strada.get("/impostazioni/dettagli", response_class=HTMLResponse)
def dettagli_tecnici(richiesta: Request):
    from officina.programma import librerie

    salute = _dati_della_salute()
    problemi = stato_a_parole.da_sistemare(salute)
    scheda_video = librerie.nome_della_scheda_scritta()
    return base.pagine.TemplateResponse(richiesta, "_dettagli_tecnici.html", {
        "request": richiesta,
        **_dati_della_pagella(), **salute,
        "sistemare": problemi,
        "avvisi": [cosa for cosa in problemi if cosa.get("azione") is None],
        "semaforo": stato_a_parole.semaforo(problemi),
        "lavori_adesso": generale.api_in_corso()["lavori"],
        "stato_numeri": dict(salute["numeri"]),
        "scheda_video": scheda_video,
        "macchina_in_breve": _la_macchina_in_breve(scheda_video, salute["capacita"]),
        "liberati": richiesta.query_params.get("liberati"),
        "rimasti": richiesta.query_params.get("rimasti"),
    })


def _quante_scritte() -> dict:
    from officina import parole as parole_mod
    from officina.parole import magazzino as scritte

    archivio = accesso.aperto()
    try:
        with archivio.lettura() as connessione:
            quante = scritte.quante_ce_ne_sono(connessione)
            restano = scritte.quanti_da_leggere(
                connessione, parole_mod.SCHEDA.nome, parole_mod.SCHEDA.versione)
    except Exception:
        quante, restano = 0, 0
    return {
        "quante": quante,
        "restano": restano,
        "in_casa": parole_mod.in_casa(archivio.dove.modelli),
        "lavoro": comune.lavoro_parole.come_va(),
    }


@strada.post("/archivio/ricalcola-spazio")
def ricalcola_lo_spazio():
    from officina.archivio import spazio

    archivio = accesso.aperto()
    spazio.ricalcola(archivio.dove.miniature, archivio.dove.database)
    return RedirectResponse("/impostazioni#archivio", status_code=303)


@strada.get("/api/periodo")
def api_periodo():
    with accesso.aperto().lettura() as connessione:
        mesi = {
            riga["mese"]: riga["quanti"] for riga in tutti(
                connessione,
                "SELECT substr(data_locale, 1, 7) AS mese, count(*) AS quanti "
                "FROM scatti WHERE +fuori_archivio = 0 AND data_locale IS NOT NULL "
                "GROUP BY mese")
            if riga["mese"] and len(riga["mese"]) == 7}
    return {"mesi": mesi}


@strada.get("/api/spazio")
def api_spazio():
    return base.dati_dello_spazio(accesso.aperto())


def _permessi_in_attesa() -> list[str]:
    from officina import modelli_in_casa

    return modelli_in_casa.permessi_in_attesa()


_CONTI = memoria.Ricordo("stato.conti")
_DOVE_LE_MINIATURE = 12


def _conta(connessione) -> tuple:
    def conto(sql: str) -> int:
        riga = uno(connessione, sql)
        return riga["q"] if riga else 0

    numeri = (
        ("Scatti", conto("SELECT count(*) AS q FROM scatti WHERE fuori_archivio = 0")),
        ("Fuori archivio", conto("SELECT count(*) AS q FROM scatti WHERE fuori_archivio = 1")),
        ("File", conto("SELECT count(*) AS q FROM file_media")),
        ("Percorsi", conto("SELECT count(*) AS q FROM percorsi")),
        ("File non trovati sul disco", conto("SELECT count(*) AS q FROM percorsi WHERE presente = 0")),
        ("File rovinati", salute_file.quanti_rovinati(connessione)),
        ("Coppie live", conto("SELECT count(*) AS q FROM scatti WHERE genere = 'live'")),
        ("Video autonomi", conto("SELECT count(*) AS q FROM scatti WHERE genere = 'video'")),
        ("Senza data", conto("SELECT count(*) AS q FROM scatti WHERE data_locale IS NULL")),
        ("Nodi attivi", conto("SELECT count(*) AS q FROM nodi WHERE stato = 'attivo'")),
        ("Etichette messe da te", conto("SELECT count(*) AS q FROM etichette WHERE origine = 'utente'")),
        ("Non importati", conto("SELECT count(*) AS q FROM non_importati")),
        ("Impronte", conto("SELECT count(*) AS q FROM impronte")),
        ("Peso delle impronte",
         vista.peso_a_parole(magazzino_impronte.peso(connessione))),
    )
    in_breve = {
        "foto": conto("SELECT count(*) AS q FROM scatti WHERE fuori_archivio = 0 AND genere != 'video'"),
        "video": conto("SELECT count(*) AS q FROM scatti WHERE fuori_archivio = 0 AND genere = 'video'"),
        "cartelle": conto("SELECT count(*) AS q FROM cartelle_sorgente "
                          "WHERE attiva = 1 OR conclusa_da IS NOT NULL"),
        "con_impronta": conto("SELECT count(*) AS q FROM scatti WHERE fuori_archivio = 0 "
                              "AND +id IN (SELECT scatto_id FROM impronte)"),
    }
    modelli_usati = magazzino_impronte.avanzamento(connessione)
    return numeri, in_breve, modelli_usati


def _dati_della_salute() -> dict:
    archivio = accesso.aperto()
    spazio_usato = base.dati_dello_spazio(archivio)
    copia_prenotata = copie.prenotata(archivio.dove)
    with archivio.lettura() as connessione:
        contati, in_breve, modelli_usati = _CONTI.prendi(
            connessione, lambda: _conta(connessione))
    in_breve = dict(in_breve)
    numeri = list(contati)
    numeri.insert(_DOVE_LE_MINIATURE, (
        "Miniature", (f"{vista.numero_a_parole(spazio_usato['quante'])} · {spazio_usato['miniature']}"
                      if spazio_usato["pronto"] else "le sto contando")))

    capacita = consegna.capacita()
    tutti_gli_scatti = in_breve["foto"] + in_breve["video"]
    in_breve["senza_impronta"] = max(0, tutti_gli_scatti - in_breve["con_impronta"])
    in_breve["quota_impronta"] = (int(in_breve["con_impronta"] * 100 / tutti_gli_scatti)
                                  if tutti_gli_scatti else 0)
    return {
        "numeri": numeri,
        "in_breve": in_breve,
        "spazio": spazio_usato,
        "modelli_usati": modelli_usati,
        "modelli": modelli.come_stanno_i_modelli(archivio.dove.modelli),
        "dove_stanno_i_modelli": str(archivio.dove.modelli),
        "scaricamento": comune.lavoro_modelli.come_va(),
        "permessi_in_attesa": _permessi_in_attesa(),
        "scritte": _quante_scritte(),
        "capacita": [
            ("Legge gli HEIC", capacita["heic"],
             "senza, le foto dell'iPhone non si aprono (regola 51)"),
            ("Scrive gli AVIF", capacita["avif"],
             "senza, le foto arrivano al browser in JPEG (regola 327)"),
            ("Scrive i WebP", capacita["webp"], "alternativa di riserva"),
        ],
        "copie": [
            {"nome": c.nome, "prenotata": c.nome == copia_prenotata,
             "quando": c.quando, "motivo": _PERCHE_LA_COPIA.get(c.motivo, c.motivo.replace("_", " ")),
             "peso": vista.peso_a_parole(c.byte)}
            for c in archivio.copie_esistenti()[:12]
        ],
        "copia_prenotata": copia_prenotata,
        "vecchi": _i_vecchi(archivio),
    }


def _i_vecchi(archivio) -> dict:
    from officina import modelli_vecchi

    try:
        trovati = modelli_vecchi.trovati(archivio.dove.modelli, archivio.dove.miniature)
    except OSError:
        trovati = []
    return {
        "elenco": [{"nome": t.nome, "perche": t.perche, "peso": vista.peso_a_parole(t.byte)}
                   for t in trovati],
        "in_tutto": vista.peso_a_parole(sum(t.byte for t in trovati)),
    }


@strada.post("/stato/libera-il-disco")
def libera_il_disco():
    from officina import modelli_vecchi

    archivio = accesso.aperto()
    liberati, rimasti = modelli_vecchi.libera(archivio.dove.modelli, archivio.dove.miniature)
    dati = {"dettagli": "1", "liberati": vista.peso_a_parole(liberati)}
    if rimasti:
        dati["rimasti"] = ", ".join(rimasti)
    return RedirectResponse(f"/impostazioni?{urlencode(dati)}#salute", status_code=303)


_PERCHE_LA_COPIA = {
    "chiusura": "alla chiusura",
    "in_sottofondo": "mentre lavoravi",
    "manuale": "fatta da te",
    "prima_aggiornamento": "prima di un aggiornamento",
    "prima_del_ripristino": "prima di rimettere una copia vecchia",
}
