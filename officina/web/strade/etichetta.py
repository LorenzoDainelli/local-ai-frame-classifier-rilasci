from __future__ import annotations

import time

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse

from officina.archivio import accesso
from officina.corpi import chi_e
from officina.errori import ErroreOfficina
from officina.modello import etichette, nodi, oggetti, persone, scatti
from officina.modello import posti as posti_mod
from officina.ritocco import tagli
from officina.web import etichettatura, lavori, sosta, tempi, vista

from officina.web.strade import albero, base, comune

strada = APIRouter()

QUIETE_DOPO_LE_RISPOSTE = 20.0


def _a_pezzi(nome, fai):
    partita = time.perf_counter()
    fatto = fai()
    tempi.segna("dentro", f"etichetta: {nome}", time.perf_counter() - partita, 200)
    return fatto


def _primo_scatto(archivio, connessione, filtro, scatto):
    if scatto is None:
        salvato = scatto_dove_eri(archivio, filtro.gruppo)
        if salvato and salvato in scatti.soli_numeri(connessione, filtro):
            scatto = salvato
    if scatto is None or scatti.per_id(connessione, scatto) is None:
        primi = (scatti.pagina(connessione, filtro.copia_con(senza_etichetta=True), 0, 1)
                 or scatti.pagina(connessione, filtro, 0, 1))
        scatto = primi[0]["id"] if primi else None
    return scatto


@strada.get("/officina", response_class=HTMLResponse)
def pagina_officina(richiesta: Request, scatto: int | None = None, da: str = ""):
    archivio = accesso.aperto()
    filtro = _a_pezzi("filtro", lambda: _filtro_della_coda(richiesta))

    with archivio.lettura() as connessione:
        filtro = _a_pezzi("simili", lambda: scatti.risolvi_simili(connessione, filtro))
        quanti = _a_pezzi("conta", lambda: scatti.conta(connessione, filtro))
        scatto = _a_pezzi("primo scatto",
                          lambda: _primo_scatto(archivio, connessione, filtro, scatto))

        partenza = None
        if scatto is not None:
            partenza = _a_pezzi("scatto", lambda: etichettatura.stato_dello_scatto(
                connessione, comune.bottega, scatto, filtro,
                _quante_proposte(archivio), cartella_modelli=archivio.dove.modelli))
        albero_vicino = _a_pezzi("albero vicino",
                                 lambda: etichettatura.dintorni(connessione, None))
        albero_intero = _a_pezzi("albero intero", lambda: albero.forma_dell_albero(
            connessione, con_archiviati=False))
        senza_etichetta = _a_pezzi("senza etichetta",
                                   lambda: etichette.quanti_senza_etichetta(connessione))
        luoghi_piatti = _a_pezzi("luoghi", lambda: [
            {"id": r["id"], "nome": r["nome"], "genitore": r["genitore_id"]}
            for r in posti_mod.attivi(connessione)])
        tutte_le_persone = _a_pezzi("persone", lambda: _persone_per_la_pagina(connessione))
        oggetti_piatti = _a_pezzi("oggetti", lambda: [
            {"id": r["id"], "nome": r["nome"], "genitore": r["genitore_id"]}
            for r in oggetti.elenco(connessione)])

    comuni = _a_pezzi("parti comuni", lambda: base.comune(richiesta, "officina"))
    ambito = _a_pezzi("ambito", lambda: base.ambito_della_pagina(archivio, "etichetta"))
    dati = _a_pezzi("dati della pagina", lambda: vista.json_per_la_pagina({
        "partenza": partenza,
        "albero": albero_vicino,
        "nodi": albero_intero,
        "filtro": vista.parametri_da_filtro(filtro),
        "quanti": quanti,
        "luoghi": luoghi_piatti,
        "persone": tutte_le_persone,
        "oggetti": oggetti_piatti,
    }))
    return _a_pezzi("pagina scritta", lambda: base.pagine.TemplateResponse(
        richiesta, "officina.html", {
            **comuni,
            **ambito,
            "gruppo_ambito": filtro.gruppo,
            "pieno": True,
            "torna_scatto": scatto if da == "scatto" and scatto is not None else None,
            "filtro": filtro,
            "quanti": quanti,
            "senza_etichetta": senza_etichetta,
            "solo_da_fare": vista.indirizzo(filtro.copia_con(senza_etichetta=True),
                                            "/officina"),
            "dati": dati,
        }))


def _dove_si_ricorda(gruppo: int | None) -> str:
    return f"ultimo_scatto_gruppo_{gruppo}" if gruppo else "ultimo_scatto_etichetta"


def scatto_dove_eri(archivio, gruppo: int | None) -> int | None:
    salvato = archivio.stato(_dove_si_ricorda(gruppo))
    try:
        return int(salvato) if salvato is not None else None
    except (TypeError, ValueError):
        return None


def _persone_per_la_pagina(connessione) -> list[dict]:
    fuori = []
    for voce in persone.elenco(connessione):
        if not voce["nome"]:
            continue
        copertina = persone.copertina(connessione, voce["id"])
        fuori.append({"persona_id": voce["id"], "nome": voce["nome"],
                      "volto": copertina["id"] if copertina else None,
                      "faccia": copertina["indirizzo"] if copertina else None,
                      "scatti": voce["scatti"]})
    return fuori


def _quante_proposte(archivio) -> int:
    quante = archivio.impostazione("quante_proposte")
    try:
        return max(1, min(12, int(quante)))
    except (TypeError, ValueError):
        return etichettatura.QUANTE_PROPOSTE


def _filtro_della_coda(richiesta: Request):
    from officina.importazione import gruppi

    filtro = vista.filtro_da_parametri(richiesta.query_params)
    if "gruppo" not in richiesta.query_params:
        with accesso.aperto().lettura() as connessione:
            filtro = filtro.copia_con(gruppo=gruppi.scelto(connessione, "etichetta"))
    if filtro.evidenziati:
        return filtro
    return filtro.copia_con(senza_evidenziati=True)


@strada.get("/api/officina/{scatto_id}")
def api_officina(richiesta: Request, scatto_id: int):
    archivio = accesso.aperto()
    filtro = _filtro_della_coda(richiesta)
    with archivio.lettura() as connessione:
        filtro = scatti.risolvi_simili(connessione, filtro)
        stato = etichettatura.stato_dello_scatto(
            connessione, comune.bottega, scatto_id, filtro, _quante_proposte(archivio),
            cartella_modelli=archivio.dove.modelli)
    if stato is None:
        raise ErroreOfficina("Questo scatto non c'è più.")
    with archivio.lettura() as connessione:
        stato["albero"] = etichettatura.dintorni(connessione, _ultimo_nodo(stato))
    return stato


@strada.post("/api/officina/{scatto_id}/qui")
def api_officina_qui(scatto_id: int, gruppo: str = Form("")):
    archivio = accesso.aperto()
    base.ricorda(archivio, "ultimo_scatto", scatto_id)
    gruppo_id = int(gruppo) if gruppo.isdecimal() and int(gruppo) else None
    base.ricorda(archivio, _dove_si_ricorda(gruppo_id), scatto_id)
    return {"fatto": True}


def _ultimo_nodo(stato: dict) -> int | None:
    if stato["confermate"]:
        return stato["confermate"][-1]["nodo_id"]
    if stato["proposte"]:
        return stato["proposte"][0]["nodo_id"]
    return None


@strada.post("/api/etichetta")
def api_etichetta(scatto_id: int = Form(...), nodo_id: int = Form(...),
                  stato: str = Form("si")):
    with accesso.aperto().scrittura() as connessione:
        if stato == "togli":
            etichette.togli(connessione, scatto_id, nodo_id)
        else:
            etichette.metti(connessione, scatto_id, nodo_id, stato, "utente")
        tagli.segna_rivisto(connessione, scatto_id)
    return _le_tre(scatto_id)


@strada.post("/api/etichette/incolla")
def api_etichette_incolla(scatto_id: int = Form(...), nodi: str = Form(""),
                          persone_: str = Form("", alias="persone"),
                          posti: str = Form(""), modo: str = Form("aggiungi")):
    def numeri(testo: str) -> list[int]:
        return [int(x) for x in testo.split(",") if x.strip().isdecimal()]

    scelti, gente, luoghi = numeri(nodi), numeri(persone_), numeri(posti)
    if not (scelti or gente or luoghi):
        raise ErroreOfficina("Non c'è niente da incollare.")
    messe = 0
    with accesso.aperto().scrittura() as connessione:
        if scelti:
            tagli.segna_rivisto(connessione, scatto_id)
        if scelti and modo == "sostituisci":
            for voce in etichette.di_scatto(connessione, scatto_id):
                if voce["nodo_id"] not in scelti:
                    etichette.togli(connessione, scatto_id, voce["nodo_id"])
        gia = {voce["nodo_id"] for voce in etichette.di_scatto(connessione, scatto_id)}
        for nodo_id in scelti:
            if nodo_id in gia:
                continue
            etichette.metti(connessione, scatto_id, nodo_id, "si", "utente")
            messe += 1
        gia_gente = {riga[0] for riga in connessione.execute(
            "SELECT persona_id FROM persone_negli_scatti WHERE scatto_id = ?", (scatto_id,))}
        for persona_id in gente:
            if persona_id in gia_gente:
                continue
            persone.metti_a_mano(connessione, scatto_id, persona_id)
            messe += 1
        if gente:
            posti_mod.nessuna_persona(connessione, scatto_id, False)
        gia_posti = {voce["posto_id"] for voce in posti_mod.di_scatto(connessione, scatto_id)}
        for posto_id in luoghi:
            if posto_id in gia_posti:
                continue
            posti_mod.metti(connessione, scatto_id, posto_id)
            messe += 1
    return {**_le_tre(scatto_id), "messe": messe}


@strada.post("/api/cuore")
def api_cuore(scatto_id: int = Form(...), acceso: int = Form(1)):
    with accesso.aperto().scrittura() as connessione:
        scatti.metti_cuore(connessione, scatto_id, bool(acceso))
        acceso_ora = scatti.ha_cuore(connessione, scatto_id)
    return {"fatto": True, "cuore": acceso_ora}


@strada.post("/api/stella")
def api_stella(scatto_id: int = Form(...), acceso: int = Form(1)):
    with accesso.aperto().scrittura() as connessione:
        scatti.metti_stella(connessione, scatto_id, bool(acceso))
    return {"fatto": True, "stella": bool(acceso)}


@strada.post("/api/annulla")
def api_annulla():
    with accesso.aperto().scrittura() as connessione:
        tornato = etichette.annulla_ultima(connessione)
    return {"fatto": tornato}


@strada.get("/api/persone/cerca")
def api_persone_cerca(cerca: str = ""):
    testo = cerca.strip().lower()
    with accesso.aperto().lettura() as connessione:
        elenco = persone.elenco(connessione)
    trovate = []
    for voce in elenco:
        nome = voce["nome"] or ""
        if testo and testo not in nome.lower():
            continue
        trovate.append({"persona_id": voce["id"], "nome": nome or "senza nome",
                        "scatti": voce["scatti"]})
    return {"trovate": trovate[:8]}


@strada.post("/api/persona-a-mano")
def api_persona_a_mano(scatto_id: int = Form(...), persona_id: int = Form(...),
                       stato: str = Form("metti")):
    with accesso.aperto().scrittura() as connessione:
        if stato == "togli":
            persone.togli_a_mano(connessione, scatto_id, persona_id)
            if chi_e.dimentica_nello_scatto(connessione, scatto_id, persona_id):
                _rifai_chi_e_con_calma()
        else:
            persone.metti_a_mano(connessione, scatto_id, persona_id)
            posti_mod.nessuna_persona(connessione, scatto_id, False)
    return {"fatto": True}


@strada.get("/api/nodi")
def api_nodi(cerca: str = "", genitore: str = "", sposta: str = ""):
    genitore_id = int(genitore) if genitore.strip().isdecimal() else None
    non_dentro = int(sposta) if sposta.strip().isdecimal() else None
    with accesso.aperto().lettura() as connessione:
        risposta = etichettatura.come_si_comporta(connessione, cerca, genitore_id)
        if non_dentro is not None:
            risposta["trovati"] = etichettatura.cerca(
                connessione, cerca, non_dentro=non_dentro)
    return risposta


@strada.post("/api/nodi")
def api_crea_nodo(nome: str = Form(...), genitore_id: str = Form("")):
    padre = int(genitore_id) if genitore_id.strip().isdecimal() else None
    with accesso.aperto().scrittura() as connessione:
        nuovo = nodi.crea(connessione, nome, padre)
        percorso = nodi.percorso(connessione, nuovo)
    return {"nodo_id": nuovo, "nome": nome.strip(), "percorso": percorso}


@strada.post("/api/riaddestra")
def api_riaddestra():
    with accesso.aperto().lettura() as connessione:
        fatto = comune.bottega.riaddestra(connessione)
    return fatto


def _le_tre(scatto_id: int) -> dict:
    with accesso.aperto().lettura() as connessione:
        return {"fatto": True,
                "tre": posti_mod.stato_delle_tre(connessione, scatto_id),
                "luoghi": posti_mod.di_scatto(connessione, scatto_id)}


@strada.post("/api/persona-conferma")
def api_persona_conferma(scatto_id: int = Form(...), persona_id: int = Form(...),
                         stato: str = Form("metti")):
    with accesso.aperto().scrittura() as connessione:
        if stato == "togli":
            persone.togli_a_mano(connessione, scatto_id, persona_id)
            if chi_e.dimentica_nello_scatto(connessione, scatto_id, persona_id):
                _rifai_chi_e_con_calma()
        else:
            persone.metti_a_mano(connessione, scatto_id, persona_id)
            posti_mod.nessuna_persona(connessione, scatto_id, False)
    return _le_tre(scatto_id)


@strada.post("/api/persona-volto")
def api_persona_volto(scatto_id: int = Form(...), persona_id: int = Form(...),
                      volto_id: int = Form(...)):
    with accesso.aperto().scrittura() as connessione:
        persone.e_il_suo_volto(connessione, scatto_id, persona_id, volto_id)
        posti_mod.nessuna_persona(connessione, scatto_id, False)
    with accesso.aperto().lettura() as connessione:
        chi = etichettatura.chi_c_e(connessione, scatto_id)
        senza = persone.volti_senza_nome(connessione, scatto_id)
        perche = persone.perche_nessun_volto(connessione, scatto_id)
    return {"persone": chi, "volti_senza_nome": senza, "perche_nessun_volto": perche,
            **_le_tre(scatto_id)}


@strada.post("/api/corpo-risposta")
def api_corpo_risposta(corpo_id: int = Form(...), persona_id: int = Form(...),
                       risposta: str = Form("si")):
    if risposta not in ("si", "no"):
        raise ErroreOfficina("La risposta per una persona dal corpo è «sì» o «no».")
    with accesso.aperto().scrittura() as connessione:
        scatto_id = chi_e.rispondi(connessione, corpo_id, persona_id, risposta)
        if scatto_id is None:
            raise ErroreOfficina("Questa persona non c'è più nello scatto.")
        if risposta == "si":
            posti_mod.nessuna_persona(connessione, scatto_id, False)
    _rifai_chi_e_con_calma()
    with accesso.aperto().lettura() as connessione:
        chi = etichettatura.chi_c_e(connessione, scatto_id)
    return {**_le_tre(scatto_id), "persone": chi}


def _rifai_chi_e_con_calma() -> None:
    comune.ultima_risposta_dei_corpi["quando"] = time.monotonic()
    rifai_chi_e(accesso.aperto())


def rifai_chi_e(archivio) -> bool:
    if comune.lavoro_chi_e.sta_lavorando or comune.lavoro_corpi.sta_lavorando:
        return False
    if sosta.per_la_copia.aspetta(sosta.CHI_E):
        return False
    basta = comune.chi_e_basta
    basta.clear()

    def in_quiete() -> bool:
        passati = time.monotonic() - comune.ultima_risposta_dei_corpi["quando"]
        return passati < QUIETE_DOPO_LE_RISPOSTE

    def lavora() -> None:
        while True:
            while in_quiete() and not basta.is_set():
                basta.wait(min(1.0, QUIETE_DOPO_LE_RISPOSTE))
            if basta.is_set():
                return
            partito = time.monotonic()
            chi_e.Passata(archivio, fermato=basta.is_set).esegui()
            if comune.ultima_risposta_dei_corpi["quando"] < partito:
                return

    return comune.lavoro_chi_e.parti(lavora, "chi_e")


def ferma_chi_e(aspetta: float = lavori.ATTESA_DOPO_FERMA) -> None:
    comune.chi_e_basta.set()
    lavori.turno.rinuncia("chi_e")
    comune.lavoro_chi_e.aspetta_che_finisca(aspetta)


@strada.post("/api/nessuna-persona")
def api_nessuna_persona(scatto_id: int = Form(...), acceso: int = Form(1)):
    with accesso.aperto().scrittura() as connessione:
        posti_mod.nessuna_persona(connessione, scatto_id, bool(acceso))
    return _le_tre(scatto_id)


@strada.post("/api/luogo")
def api_luogo(scatto_id: int = Form(...), posto_id: int = Form(...),
              stato: str = Form("metti")):
    tolti: list[int] = []
    with accesso.aperto().scrittura() as connessione:
        if stato == "togli":
            posti_mod.togli(connessione, scatto_id, posto_id)
            posti_mod.ricalcola_coordinate(connessione, posto_id)
        else:
            tolti = posti_mod.metti(connessione, scatto_id, posto_id)
    risposta = _le_tre(scatto_id)
    risposta["tolti"] = tolti
    return risposta


def _oggetti_qui(connessione, scatto_id: int) -> dict:
    return {"fatto": True, "oggetti": oggetti.nello_scatto(connessione, scatto_id)}


@strada.post("/api/oggetto")
def api_oggetto(scatto_id: int = Form(...), oggetto_id: int = Form(...),
                stato: str = Form("metti")):
    with accesso.aperto().scrittura() as connessione:
        if scatti.per_id(connessione, scatto_id) is None:
            raise ErroreOfficina("Questo scatto non c'è più.")
        if stato == "togli":
            oggetti.non_c_e(connessione, scatto_id, oggetto_id)
        else:
            oggetti.c_e(connessione, scatto_id, oggetto_id)
        return _oggetti_qui(connessione, scatto_id)


@strada.post("/api/oggetto-trovato")
def api_oggetto_trovato(trovato_id: int = Form(...), stato: str = Form(...)):
    with accesso.aperto().scrittura() as connessione:
        voce = oggetti.trovato(connessione, trovato_id)
        if voce is None:
            raise ErroreOfficina("Questo oggetto trovato non c'è più.")
        if stato == "figlio_si" and voce["figlio_id"]:
            oggetti.scegli_figlio(connessione, trovato_id, voce["figlio_id"])
        elif stato == "figlio_no":
            oggetti.rifiuta_figlio(connessione, trovato_id)
        else:
            oggetti.decidi(connessione, trovato_id, stato)
        return _oggetti_qui(connessione, voce["scatto_id"])


@strada.post("/api/oggetto-trovato-figlio")
def api_oggetto_trovato_figlio(trovato_id: int = Form(...), figlio_id: int = Form(...)):
    with accesso.aperto().scrittura() as connessione:
        voce = oggetti.trovato(connessione, trovato_id)
        if voce is None:
            raise ErroreOfficina("Questo oggetto trovato non c'è più.")
        oggetti.scegli_figlio(connessione, trovato_id, figlio_id)
        return _oggetti_qui(connessione, voce["scatto_id"])


@strada.post("/api/non-so-dove")
def api_non_so_dove(scatto_id: int = Form(...), acceso: int = Form(1)):
    with accesso.aperto().scrittura() as connessione:
        posti_mod.non_so(connessione, scatto_id, bool(acceso))
    return _le_tre(scatto_id)


@strada.get("/api/luoghi/cerca")
def api_luoghi_cerca(cerca: str = ""):
    with accesso.aperto().lettura() as connessione:
        return {"trovati": posti_mod.cerca(connessione, cerca)}


@strada.post("/api/luoghi")
def api_crea_luogo(nome: str = Form(...), genitore_id: str = Form("")):
    padre = int(genitore_id) if genitore_id.strip().isdecimal() else None
    with accesso.aperto().scrittura() as connessione:
        nuovo = posti_mod.crea(connessione, nome, padre)
        return {"posto_id": nuovo, "nome": nome.strip(),
                "percorso": posti_mod.percorso_del_padre(connessione, nuovo)}
