from __future__ import annotations

import secrets
import threading
from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from officina import lingua, registro, ricerca
from officina.archivio import accesso
from officina.archivio.database import tutti, uno
from officina.errori import ErroreOfficina
from officina.importazione import miniature
from officina.immagini import consegna
from officina.modello import etichette, nodi, persone, posti, scatti
from officina.web import conteggi
from officina.web import tempi, vista

from officina.web.strade import base, comune, doppioni, importazione

strada = APIRouter()

BLOCCO = 2000
_LAVORI: dict[str, dict] = {}
_LUCCHETTO_LAVORI = threading.Lock()


@strada.get("/", response_class=HTMLResponse)
def galleria(richiesta: Request):
    archivio = accesso.aperto()

    if not comune.gia_ripreso:
        comune.gia_ripreso = True
        importazione.raddrizza_i_video_in_sottofondo(archivio)
        importazione.rileggi_le_date_in_sottofondo(archivio)
        importazione.rileggi_le_macchine_in_sottofondo(archivio)
        importazione.rileggi_gli_fps_in_sottofondo(archivio)
        importazione.riprendi_l_importazione_in_sottofondo(archivio)
        if not archivio.stato("guida_fatta"):
            with archivio.lettura() as connessione:
                vuoto = uno(connessione, "SELECT count(*) AS q FROM scatti")["q"] == 0
                senza_cartelle = uno(connessione,
                                     "SELECT count(*) AS q FROM cartelle_sorgente")["q"] == 0
            if vuoto and senza_cartelle:
                archivio.salva_stato("guida_fatta", True)
                return RedirectResponse("/benvenuto", status_code=303)
        salvato = archivio.stato("ultimo_filtro")
        if salvato and not richiesta.query_params:
            return RedirectResponse(
                vista.indirizzo(vista.filtro_da_parametri(salvato)), status_code=303
            )

    segna = tempi.cronometro("galleria")
    filtro = vista.filtro_da_parametri(richiesta.query_params)
    coda = vista.indirizzo(filtro, "")
    base.ricorda_il_filtro(archivio, vista.parametri_da_filtro(
        filtro.copia_con(parole=None, ordine="data_giu") if filtro.parole else filtro))
    segna("filtro ricordato")

    with archivio.lettura() as connessione:
        filtro = scatti.risolvi_simili(connessione, filtro)
        segna("simili")
        quanti = scatti.conta(connessione, filtro)
        segna("conta degli scatti")
        primi = doppioni.segna_i_doppioni(connessione, [
            vista.scatto_per_griglia(s)
            for s in scatti.pagina(connessione, filtro, 0, 120)])
        _colora_quelle_senza(primi)
        segna("primi scatti e doppioni")

        elenco_nodi = conteggi.voci_dei_nodi(connessione, filtro, vista.indirizzo)
        segna("voci dei nodi")
        elenco_persone = conteggi.voci_delle_persone(connessione, filtro,
                                                     vista.indirizzo)
        for voce in elenco_persone:
            voce["tondo"] = f"/tondo/{voce['id']}"
        segna("voci delle persone")
        elenco_oggetti = conteggi.voci_degli_oggetti(connessione, filtro,
                                                     vista.indirizzo)
        segna("voci degli oggetti")
        elenco_luoghi = conteggi.voci_dei_luoghi(connessione, filtro,
                                                 vista.indirizzo)
        segna("voci dei luoghi")
        elenco_fotocamere = conteggi.voci_delle_fotocamere(connessione, filtro,
                                                           vista.indirizzo)
        segna("voci delle macchine")

        elenco_gruppi_archivio = _voci_dei_gruppi(connessione, filtro)
        segna("gruppi")

        generi = [
            {"chiave": genere, "nome": nome,
             "collegamento": vista.indirizzo(filtro.copia_con(
                 genere=None if filtro.genere == genere else genere))}
            for genere, nome in (("foto", "Foto"), ("live", "Live"),
                                 ("video", "Video"))]
        fasce_fps = [
            {"chiave": fascia, "nome": nome, "quanti": quanti,
             "collegamento": vista.indirizzo(filtro.copia_con(
                 fps=None if filtro.fps == fascia else fascia))}
            for fascia, (nome, quanti) in vista.FPS.items()]
        fasce_misura = [
            {"chiave": fascia, "nome": nome, "quanti": quanti,
             "collegamento": vista.indirizzo(filtro.copia_con(
                 misura=None if filtro.misura == fascia else fascia))}
            for fascia, (nome, quanti) in vista.MISURE.items()]

        pillole = vista.pillole_attive(connessione, filtro)
        frase = vista.frase(connessione, filtro, quanti)
        di_chi = _di_chi(connessione, filtro, quanti)
        segna("pillole, frase e di chi")

        oltre_la_soglia = None
        if filtro.simili_a is not None:
            oltre_la_soglia = {
                "larghi": filtro.simili_larghi,
                "vuoto": quanti == 0,
                "dove": vista.indirizzo(filtro.copia_con(
                    simili_larghi=not filtro.simili_larghi, simili_ids=None)),
            }

    insieme = base.comune(richiesta, "galleria")
    segna("parti comuni")
    risposta = base.pagine.TemplateResponse(richiesta, "galleria.html", {
        **insieme,
        "filtro": filtro,
        "gruppi_filtro": [
            _gruppo_di_filtri("nodi", "Nodi", elenco_nodi),
            _gruppo_di_filtri("persone", "Persone", elenco_persone),
            _gruppo_di_filtri("oggetti", "Oggetti", elenco_oggetti),
            _gruppo_di_filtri("luoghi", "Luoghi", elenco_luoghi),
        ] + [_gruppo_di_filtri(chiave, nome, elenco_fotocamere[chiave])
             for chiave, nome in (("fotocamere", "Macchina"),
                                  ("obiettivi", "Obiettivo"))
             if elenco_fotocamere[chiave]],
        "gruppi_archivio": elenco_gruppi_archivio,
        "conteggio": f"{vista.numero_a_parole(quanti)} scatti",
        "quanti": quanti,
        "nodi_filtro": elenco_nodi,
        "generi": generi,
        "fasce_fps": fasce_fps,
        "fasce_misura": fasce_misura,
        "pillole_attive": pillole,
        "frase_filtri": frase,
        "oltre_la_soglia": oltre_la_soglia,
        "di_chi": di_chi,
        "campi_nascosti": list(vista.parametri_da_filtro(
            filtro.copia_con(dal=None, al=None)).items()),
        "collegamenti": {
            "tutti": vista.indirizzo(filtro.copia_con(senza_etichetta=False)),
            "senza_etichetta": vista.indirizzo(filtro.copia_con(senza_etichetta=True)),
            "senza_data": vista.indirizzo(filtro.copia_con(senza_data=not filtro.senza_data)),
            "schermate": vista.indirizzo(filtro.copia_con(solo_schermate=not filtro.solo_schermate)),
            "fuori_archivio": vista.indirizzo(filtro.copia_con(fuori_archivio=not filtro.fuori_archivio)),
            "cuore": vista.indirizzo(filtro.copia_con(col_cuore=not filtro.col_cuore)),
            "evidenziati": vista.indirizzo(filtro.copia_con(evidenziati=not filtro.evidenziati)),
        },
        "dati_griglia": vista.json_per_la_pagina({
            "scatti": primi,
            "opzioni": {
                "altezzaRiga": archivio.impostazione("griglia_altezza_riga"),
                "mosaico": bool(archivio.impostazione("griglia_mosaico")),
                "coda": coda,
            },
        }),
    })
    segna("pagina scritta")
    return risposta


QUANTE_VOCI_SUBITO = 6

ALTROVE = (
    ("fuori archivio", {"fuori_archivio": True, "evidenziati": False}),
    ("messi da parte", {"fuori_archivio": False, "evidenziati": True}),
    ("fuori archivio e messi da parte", {"fuori_archivio": True, "evidenziati": True}),
)


def _di_chi(connessione, filtro, quanti: int) -> dict | None:
    if len(filtro.persone) != 1:
        return None
    riga = persone.per_id(connessione, filtro.persone[0])
    if riga is None:
        return None
    altrove = []
    if quanti == 0:
        for dove, cambi in ALTROVE:
            altro = filtro.copia_con(**cambi)
            if (altro.fuori_archivio, altro.evidenziati) == (filtro.fuori_archivio,
                                                            filtro.evidenziati):
                continue
            trovati = scatti.conta(connessione, altro)
            if trovati:
                altrove.append({"dove": dove, "trovati": trovati,
                                "collegamento": vista.indirizzo(altro)})
    return {"id": riga["id"], "nome": riga["nome"] or "Senza nome",
            "detto": riga["nome"] or "Persona senza nome",
            "torna": f"/persone/{riga['id']}", "altrove": altrove}


def _voci_dei_gruppi(connessione, filtro) -> list[dict]:
    from officina.importazione import gruppi

    elenco = gruppi.elenco(connessione)
    if not elenco:
        return []
    dove, parametri = scatti._condizioni(connessione, filtro.copia_con(gruppo=None))
    quanti = gruppi.conteggi(connessione, dove, parametri)
    return [{"id": riga["id"], "nome": riga["nome"], "quanti": quanti.get(riga["id"], 0),
             "attivo": filtro.gruppo == riga["id"],
             "collegamento": vista.indirizzo(filtro.copia_con(
                 gruppo=None if filtro.gruppo == riga["id"] else riga["id"]))}
            for riga in elenco]


def _gruppo_di_filtri(chiave: str, nome: str, voci: list[dict]) -> dict:
    accese = [v for v in voci if v["attivo"]]
    spente = sorted((v for v in voci if not v["attivo"]),
                    key=lambda v: (-v["peso"], v["nome"].lower()))
    quante_restano = max(0, QUANTE_VOCI_SUBITO - len(accese))
    return {
        "chiave": chiave,
        "nome": nome,
        "subito": accese + spente[:quante_restano],
        "dopo": spente[quante_restano:],
        "quante": len(voci),
        "quante_accese": len(accese),
    }


@strada.get("/api/conteggi")
def api_conteggi(richiesta: Request):
    filtro = vista.filtro_da_parametri(richiesta.query_params)
    with accesso.aperto().lettura() as connessione:
        filtro = scatti.risolvi_simili(connessione, filtro)
        return conteggi.della_colonna(connessione, filtro)


@strada.get("/api/griglia")
def api_griglia(richiesta: Request, da: int = 0, quanti: int = 120):
    filtro = vista.filtro_da_parametri(richiesta.query_params)
    with accesso.aperto().lettura() as connessione:
        filtro = scatti.risolvi_simili(connessione, filtro)
        pezzo = doppioni.segna_i_doppioni(connessione, [
            vista.scatto_per_griglia(s)
            for s in scatti.pagina(connessione, filtro, min(max(da, 0), 10 ** 9),
                                   min(max(quanti, 1), 300))])
    _colora_quelle_senza(pezzo)
    return {"scatti": pezzo}


def _colora_quelle_senza(voci: list[dict]) -> None:
    mancano = [v["file_id"] for v in voci if not v.get("colore") and v.get("miniatura")]
    if not mancano:
        return
    try:
        fatti = miniature.colora(accesso.aperto(), mancano)
    except Exception:
        return
    for voce in voci:
        if voce.get("file_id") in fatti:
            voce["colore"] = fatti[voce["file_id"]]


@strada.get("/api/cerca")
def api_cerca(frase: str = "", riformula: bool = False):
    from dataclasses import asdict

    archivio = accesso.aperto()
    frase = (frase or "").strip()
    if not frase:
        return {"frase": "", "vuota": True}
    with archivio.lettura() as connessione:
        risposta = ricerca.cerca(connessione, archivio.dove.modelli, frase,
                                 riformula=riformula)
    return {"frase": frase, "vuota": False,
            "c_e_da_riscrivere": lingua.in_casa(archivio.dove.modelli),
            **asdict(risposta)}


def _quali_scatti(dati) -> list[int]:
    try:
        numeri = [int(x) for x in dati.get("scatti", [])]
    except (ValueError, TypeError, AttributeError):
        numeri = []
    if not isinstance(dati.get("filtro") or {}, dict):
        raise ErroreOfficina("Non hai selezionato niente.")
    if dati.get("tutti_i_risultati"):
        filtro = vista.filtro_da_parametri(dati.get("filtro") or {})
        with accesso.aperto().lettura() as connessione:
            filtro = scatti.risolvi_simili(connessione, filtro)
            numeri = scatti.soli_numeri(connessione, filtro)
    if not numeri:
        raise ErroreOfficina("Non hai selezionato niente.")
    return numeri


def _quali_nodi(connessione, dati) -> list[int]:
    try:
        quali = [int(x) for x in dati.get("nodi") or []]
    except (TypeError, ValueError):
        raise ErroreOfficina("I nodi copiati non sono validi.") from None
    quali = [n for n in dict.fromkeys(quali) if nodi.per_id(connessione, n) is not None]
    if not quali:
        raise ErroreOfficina("Non c'è niente da incollare: i nodi copiati non ci sono più.")
    return quali


def _voce_nodo(connessione, riga) -> dict:
    via = nodi.percorso(connessione, riga["nodo_id"]).split(nodi.SEPARATORE)
    return {"nodo_id": riga["nodo_id"], "nome": riga["nome"],
            "percorso": nodi.SEPARATORE.join(via[:-1]), "origine": riga["origine"]}


@strada.get("/api/scatti/{scatto_id}/nodi")
def nodi_dello_scatto(scatto_id: int):
    with accesso.aperto().lettura() as connessione:
        if uno(connessione, "SELECT id FROM scatti WHERE id = ?", scatto_id) is None:
            raise ErroreOfficina("Questo scatto non c'è più.")
        tre = posti.stato_delle_tre(connessione, scatto_id)
        return {"nodi": [_voce_nodo(connessione, riga)
                         for riga in etichette.di_scatto(connessione, scatto_id)],
                "persone": _persone_dello_scatto(connessione, scatto_id),
                "luoghi": posti.di_scatto(connessione, scatto_id),
                "nessuna_persona": tre["nessuna_persona"],
                "non_so": tre["non_so"]}


def _persone_dello_scatto(connessione, scatto_id: int) -> list[dict]:
    fuori = []
    for riga in tutti(connessione,
                      "SELECT n.persona_id, p.nome FROM persone_negli_scatti n "
                      "JOIN persone p ON p.id = n.persona_id "
                      "WHERE n.scatto_id = ? AND p.stato = 'attiva' ORDER BY n.id", scatto_id):
        volto = persone.copertina(connessione, riga["persona_id"])
        fuori.append({"persona_id": riga["persona_id"], "nome": riga["nome"] or "senza nome",
                      "volto": volto["id"] if volto else None,
                      "faccia": volto["indirizzo"] if volto else None})
    return fuori


@strada.post("/api/scatti/altri-nodi")
async def scatti_con_altri_nodi(richiesta: Request):
    try:
        dati = await richiesta.json()
    except ValueError:
        dati = {}
    if not isinstance(dati, dict):
        dati = {}
    return await consegna.subito(_conta_con_altri_nodi, dati)


def _conta_con_altri_nodi(dati: dict) -> dict:
    numeri = _quali_scatti(dati)
    with accesso.aperto().lettura() as connessione:
        copiati = set(_quali_nodi(connessione, dati))
        tuoi = etichette.tuoi_di_tanti(connessione, numeri)
        quanti = sum(1 for numero in numeri if tuoi.get(numero, set()) - copiati)
    return {"scatti": len(numeri), "con_altri": quanti}


@strada.post("/scatti/in-blocco")
async def in_blocco(richiesta: Request):
    try:
        dati = await richiesta.json()
    except ValueError:
        dati = {}
    if not isinstance(dati, dict):
        dati = {}
    return await consegna.subito(_fai_in_blocco, dati)


def _fai_in_blocco(dati: dict) -> dict:
    azione = dati.get("azione")
    numeri = _quali_scatti(dati)
    pezzi = [numeri[inizio:inizio + BLOCCO] for inizio in range(0, len(numeri), BLOCCO)]
    _un_pezzo(azione, pezzi[0], dati)
    if len(pezzi) == 1:
        registro.evento("web.blocco", quanti=len(numeri))
        return {"fatti": len(numeri)}
    lavoro = secrets.token_hex(8)
    with _LUCCHETTO_LAVORI:
        while len(_LAVORI) >= 20:
            _LAVORI.pop(next(iter(_LAVORI)))
        _LAVORI[lavoro] = {"fatti": len(pezzi[0]), "totale": len(numeri),
                           "finito": False, "errore": None}
    threading.Thread(target=_gli_altri_pezzi, args=(lavoro, azione, pezzi[1:], dati),
                     name="in-blocco", daemon=True).start()
    return {"lavoro": lavoro, "fatti": len(pezzi[0]), "totale": len(numeri)}


def _gli_altri_pezzi(lavoro: str, azione, pezzi: list[list[int]], dati: dict) -> None:
    stato = _LAVORI[lavoro]
    try:
        for pezzo in pezzi:
            _un_pezzo(azione, pezzo, dati)
            with _LUCCHETTO_LAVORI:
                stato["fatti"] += len(pezzo)
        registro.evento("web.blocco", quanti=stato["totale"])
    except ErroreOfficina as errore:
        stato["errore"] = errore.messaggio
    except Exception as guasto:
        registro.errore("web.blocco_rotto", **registro.dove_si_e_rotto(guasto))
        stato["errore"] = "Qualcosa non ha funzionato: quelli già fatti restano fatti."
    finally:
        stato["finito"] = True


@strada.get("/scatti/in-blocco/{lavoro}")
def a_che_punto(lavoro: str):
    with _LUCCHETTO_LAVORI:
        stato = _LAVORI.get(lavoro)
        if stato is None:
            raise ErroreOfficina("Questo lavoro non c'è più.")
        if stato["finito"]:
            _LAVORI.pop(lavoro, None)
        return dict(stato)


def _un_pezzo(azione, numeri: list[int], dati: dict) -> None:
    with accesso.aperto().scrittura() as connessione:
        if azione == "fuori_archivio":
            for numero in numeri:
                scatti.fuori_archivio(connessione, numero, True)
        elif azione == "rimetti_in_archivio":
            for numero in numeri:
                scatti.fuori_archivio(connessione, numero, False)
        elif azione == "non_schermata":
            for numero in numeri:
                connessione.execute(
                    "UPDATE scatti SET sembra_schermata = 0 WHERE id = ?", (numero,))
                connessione.execute(
                    "UPDATE segnalazioni SET risolta = 1 WHERE tipo = 'schermata' "
                    "AND scatto_id = ?", (numero,))
        elif azione == "data_giusta":
            for numero in numeri:
                connessione.execute(
                    "UPDATE scatti SET origine_data = origine_data || '_vista' "
                    "WHERE id = ? AND origine_data IN ('nome', 'file')", (numero,))
        elif azione == "lascia_senza_data":
            for numero in numeri:
                scatti.marca_senza_data(connessione, numero)
        elif azione == "data":
            giorno = dati.get("giorno")
            try:
                giorno = date.fromisoformat(giorno).isoformat()
            except (TypeError, ValueError):
                raise ErroreOfficina("Serve una data.") from None
            for numero in numeri:
                scatti.imposta_data(connessione, numero, f"{giorno}T12:00:00",
                                    fuso_minuti=None, origine="manuale")
                scatti.marca_senza_data(connessione, numero)
        elif azione in ("nodo", "togli_nodo"):
            nodo_id = dati.get("nodo_id")
            try:
                nodo_id = int(nodo_id)
            except (TypeError, ValueError):
                raise ErroreOfficina("Serve un nodo.") from None
            if nodi.per_id(connessione, nodo_id) is None:
                raise ErroreOfficina("Quel nodo non c'è più.")
            if azione == "nodo":
                etichette.metti_a_tanti(connessione, numeri, nodo_id)
            else:
                etichette.togli_a_tanti(connessione, ((numero, nodo_id) for numero in numeri))
        elif azione == "incolla":
            copiati = _quali_nodi(connessione, dati)
            modo = dati.get("modo")
            if modo not in ("aggiungi", "sostituisci"):
                raise ErroreOfficina("Scegli se aggiungere o sostituire.")
            if modo == "sostituisci":
                tuoi = etichette.tuoi_di_tanti(connessione, numeri)
                etichette.togli_a_tanti(connessione, (
                    (numero, nodo_id) for numero in numeri
                    for nodo_id in sorted(tuoi.get(numero, ())) if nodo_id not in copiati))
            for nodo_id in copiati:
                etichette.metti_a_tanti(connessione, numeri, nodo_id)
        elif azione in ("cuore", "togli_cuore"):
            for numero in numeri:
                scatti.metti_cuore(connessione, numero, azione == "cuore")
        elif azione in ("stella", "togli_stella"):
            for numero in numeri:
                scatti.metti_stella(connessione, numero, azione == "stella")
        else:
            raise ErroreOfficina(f"Non so fare «{azione}».")
