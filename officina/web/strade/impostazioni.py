from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from officina import forziere, registro, tasti
from officina.archivio import accesso
from officina.archivio.database import tutti, uno
from officina.errori import ErroreOfficina
from officina.impostazioni import (PAROLE_AMMESSE, PREDEFINITE, SOLO_QUESTA_MACCHINA,
                                   questa_macchina, valore_ammesso)
from officina.apprendimento import proposte
from officina.immagini import copie_galleria
from officina.miglioria import centoventi
from officina.modello import fotografie, nodi, persone
from officina.web import blocco, da_sistemare
from officina.web import telefono as telefono_web
from officina.web import vista
from officina.programma import aspetto, sonno
from officina.sicuro import bitlocker

from officina.web.strade import base, comune, copia_esterna, schermo, tentativi

strada = APIRouter()

solo_qui = [Depends(base.solo_da_questo_computer)]
qui_o_portatile = [Depends(base.solo_qui_o_dal_portatile)]

IMPOSTAZIONI_DEL_COMPUTER = frozenset({
    "porta_del_portatile", "blocco_dopo_minuti", "chiusura_dopo_minuti"})

IMPOSTAZIONI_ANCHE_DAL_PORTATILE = frozenset({"cartella_raccolta"})


@strada.get("/prova-della-luce/{quale}")
async def prova_della_luce(quale: str):
    from fastapi.responses import Response

    from officina.immagini import hdr_foto

    if quale not in ("piatta", "luce"):
        return Response(status_code=404)
    piatta, luce = hdr_foto.prova_della_luce()
    return Response(piatta if quale == "piatta" else luce, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@strada.get("/impostazioni", response_class=HTMLResponse)
def impostazioni(richiesta: Request):
    archivio = accesso.aperto()
    spazio_usato = base.dati_dello_spazio(archivio)
    with archivio.lettura() as connessione:
        istantanee = fotografie.elenco(connessione, quante=10)
        archiviati = [
            {"nodo_id": riga["id"], "nome": riga["nome"],
             "percorso": (nodi.percorso(connessione, riga["genitore_id"])
                          if riga["genitore_id"] else "radice"),
             "scatti": uno(connessione,
                           "SELECT count(*) AS q FROM etichette "
                           "WHERE nodo_id = ? AND stato = 'si'", riga["id"])["q"]}
            for riga in tutti(connessione,
                              "SELECT id, nome, genitore_id FROM nodi "
                              "WHERE stato = 'congelato' ORDER BY nome")
        ]
        nel_cestino = [
            {"nodo_id": riga["id"], "nome": riga["nome"],
             "percorso": (nodi.percorso(connessione, riga["genitore_id"])
                          if riga["genitore_id"] else "radice"),
             "sotto": len(nodi.discendenti(connessione, riga["id"])) - 1,
             "scatti": nodi.conseguenze_della_cancellazione(
                 connessione, riga["id"])["scatti"]}
            for riga in tutti(connessione,
                              "SELECT n.id, n.nome, n.genitore_id FROM nodi n "
                              "LEFT JOIN nodi p ON p.id = n.genitore_id "
                              "WHERE n.stato = 'cestino' AND (p.id IS NULL "
                              "OR p.stato != 'cestino' "
                              "OR p.cestinato_il != n.cestinato_il) ORDER BY n.nome")
        ]
        cartelle = tutti(connessione,
                         "SELECT percorso, attiva FROM cartelle_sorgente "
                         "ORDER BY percorso")
    return base.pagine.TemplateResponse(richiesta, "impostazioni.html", {
        **base.comune(richiesta, "impostazioni"),
        "tasti_pagina": {"zone": tasti.per_la_pagina(),
                         "computer": tasti.quale_computer(base.dal_portatile()),
                         "cambiati": sorted(tasti.leggi_cambiati(
                             accesso.aperto().tutte_le_impostazioni().get(
                                 tasti.CHIAVI[tasti.quale_computer(base.dal_portatile())], "")))},
        "quante_miniature": spazio_usato.get("quante", 0),
        "peso_miniature": spazio_usato.get("miniature", "le sto contando"),
        "porta_aperta": base.la_porta().aperta,
        "portatili": schermo.i_portatili(),
        "portatile_collegato": base.la_porta().collegato(),
        "macchina": questa_macchina(),
        "persone_vive": persone.elenco(connessione),
        "forziere_acceso": forziere.per(archivio.dove).acceso,
        "bitlocker_spento": bitlocker.gia_saputo(archivio.dove.radice) == bitlocker.SPENTO,
        "avviso_bitlocker": bitlocker.AVVISO,
        "forziere_peso": vista.peso_a_parole(
            forziere.per(archivio.dove).stato().peso),
        "solo_qui": sorted(SOLO_QUESTA_MACCHINA),
        "fotografie_albero": istantanee,
        "nodi_archiviati": archiviati,
        "nodi_nel_cestino": nel_cestino,
        "quante_cartelle": len(cartelle),
        "copie": copie_esistenti(),
        "copia_esterna": copia_esterna.com_e(),
        "nodi_rimessi": _nodi_rimessi(richiesta.query_params.get("rimesso")),
        "versione_programma": _versione_del_programma(),
        "fps120_scaricati": centoventi.scaricati(archivio),
    })


def _filmati(quanti: int) -> str:
    return "1 video o foto live" if quanti == 1 else (
        f"{vista.numero_a_parole(quanti)} fra video e foto live")


def _copie_piccole_a_parole(conti: dict) -> str:
    if not conti["si_puo"]:
        return "Manca il pezzo che scrive i video: si installa dai motori dei modelli."
    if not conti["totale"]:
        return "Non ci sono video né foto live."
    mancano = conti["totale"] - conti["pronte"] - conti["saltate"]
    spazio = (f"al massimo {vista.peso_a_parole(conti['servono'])}. "
              f"Liberi: {vista.peso_a_parole(conti['liberi'])}.")
    if not conti["accese"]:
        if not mancano:
            return "Le copie ci sono già tutte."
        if not conti["ci_sta"]:
            return f"Non c'è abbastanza spazio. Per {_filmati(mancano)} servono {spazio}"
        return f"Per {_filmati(mancano)} servono {spazio}"
    pronte = (f"Pronte {vista.numero_a_parole(conti['pronte'])} "
              f"su {vista.numero_a_parole(conti['totale'])}.")
    if conti["saltate"]:
        pronte += (" 1 non si può copiare: parte dall'originale." if conti["saltate"] == 1 else
                   f" {vista.numero_a_parole(conti['saltate'])} non si possono copiare: "
                   "partono dall'originale.")
    if mancano and conti["poco_spazio"]:
        return f"{pronte} Sono ferme: sul disco resta poco spazio."
    return pronte


def _come_vanno_le_copie_piccole() -> dict:
    conti = copie_galleria.come_va(accesso.aperto())
    mancano = conti["totale"] - conti["pronte"] - conti["saltate"]
    return {"accese": conti["accese"], "testo": _copie_piccole_a_parole(conti),
            "si_puo": bool(conti["si_puo"] and conti["totale"]
                           and (conti["ci_sta"] or not mancano))}


@strada.get("/api/copie-galleria")
def api_copie_galleria():
    return _come_vanno_le_copie_piccole()


@strada.post("/api/copie-galleria")
def api_accendi_le_copie_galleria():
    adesso = _come_vanno_le_copie_piccole()
    if adesso["accese"] or not adesso["si_puo"]:
        return adesso
    copie_galleria.accendi(accesso.aperto())
    return _come_vanno_le_copie_piccole()


@strada.post("/api/copie-galleria/ferma")
def api_ferma_le_copie_galleria():
    copie_galleria.spegni(accesso.aperto())
    return _come_vanno_le_copie_piccole()


def _versione_del_programma() -> str:
    from officina.programma import aggiornamenti

    return f"{aggiornamenti.versione_attuale()} · {aggiornamenti.canale_attuale()}"


def _nodi_rimessi(chiesto: str | None) -> int | None:
    if not chiesto or not chiesto.isdecimal() or len(chiesto) > 9:
        return None
    return int(chiesto)


def copie_esistenti() -> list[dict]:
    from officina.archivio import copie as magazzino_copie

    archivio = accesso.aperto()
    return [{"nome": c.nome, "quando": c.quando, "peso": vista.peso_a_parole(c.byte)}
            for c in magazzino_copie.elenco(archivio.dove)[:6]]


@strada.post("/dopo-la-chiusura/visto")
def dopo_la_chiusura_visto(richiesta: Request):
    from officina.archivio import chiusura

    archivio = accesso.aperto()
    chiusura.visto(archivio.dove)
    return RedirectResponse(base.dove_torna(richiesta, "/"), status_code=303)


@strada.post("/impostazioni/albero/ripristina")
def ripristina_fotografia(numero: int = Form(...)):
    with accesso.aperto().scrittura() as connessione:
        fatto = fotografie.ripristina(connessione, numero)
    comune.pagella_pronta.dimentica()
    return RedirectResponse(
        f"/impostazioni?rimesso={fatto['tornano_al_posto']}", status_code=303)


@strada.post("/impostazioni/azzera-addestramento", dependencies=qui_o_portatile)
def azzera_addestramento():
    comune.bottega = proposte.Bottega(sottofondo=comune._per_le_proposte)
    comune.pagella_pronta.dimentica()
    quanti = 0
    imparato = accesso.aperto().dove.imparato
    if imparato.is_dir():
        for roba in imparato.iterdir():
            if roba.is_file():
                roba.unlink()
                quanti += 1
    registro.evento("web.azzerato_addestramento", file=quanti)
    return RedirectResponse("/impostazioni?azzerato=1", status_code=303)


@strada.post("/impostazioni/riporta-i-valori", dependencies=qui_o_portatile)
def riporta_i_valori():
    archivio = accesso.aperto()
    with archivio.scrittura() as connessione:
        connessione.execute("DELETE FROM impostazioni")
    archivio._scrivi_valori_di_partenza()
    return RedirectResponse("/impostazioni?rimesse=1", status_code=303)


def _numero(valore, predefinito: int, minimo: int, massimo: int) -> int:
    try:
        numero = int(valore)
    except (TypeError, ValueError):
        return predefinito
    return min(max(numero, minimo), massimo)


@strada.post("/impostazioni", dependencies=qui_o_portatile)
async def salva_impostazioni(richiesta: Request):
    modulo = await richiesta.form()
    archivio = accesso.aperto()
    forma = modulo.get("filtri_forma")
    archivio.imposta("filtri_forma",
                     forma if forma in PAROLE_AMMESSE["filtri_forma"] else "pillole")
    archivio.imposta("griglia_altezza_riga", _numero(modulo.get("griglia_altezza_riga"), 150, 60, 600))
    archivio.imposta("griglia_mosaico", "griglia_mosaico" in modulo)
    archivio.imposta("movimento", "movimento" in modulo)
    archivio.imposta("miniatura_lato", _numero(modulo.get("miniatura_lato"), 640, 128, 2048))
    return RedirectResponse("/impostazioni", status_code=303)


@strada.post("/api/impostazione")
def api_una_impostazione(richiesta: Request, chiave: str = Form(...),
                         valore: str = Form("")):
    if chiave not in PREDEFINITE or chiave in tasti.CHIAVI.values():
        raise ErroreOfficina(f"«{chiave}» non è un'impostazione di questo programma.")
    if chiave in IMPOSTAZIONI_DEL_COMPUTER:
        base.solo_da_questo_computer(richiesta)
    if chiave in IMPOSTAZIONI_ANCHE_DAL_PORTATILE:
        base.solo_qui_o_dal_portatile(richiesta)

    predefinito = PREDEFINITE[chiave]
    if isinstance(predefinito, bool):
        pulito = valore.strip().lower() in ("1", "si", "true", "on")
    elif isinstance(predefinito, int):
        try:
            pulito = int(valore)
        except (TypeError, ValueError) as errore:
            raise ErroreOfficina(f"«{valore[:40]}» non è un numero.") from errore
    else:
        pulito = valore

    try:
        pulito = valore_ammesso(chiave, pulito)
    except ValueError as errore:
        raise ErroreOfficina(
            f"Per «{chiave}» questa scelta il programma non la conosce.") from errore
    accesso.aperto().imposta(chiave, pulito)
    return {"chiave": chiave, "valore": pulito}


@strada.post("/impostazioni/svuota-miniature")
def svuota_miniature():
    from officina.archivio import spazio

    archivio = accesso.aperto()
    archivio.svuota_miniature()
    spazio.ricalcola(archivio.dove.miniature, archivio.dove.database)
    return RedirectResponse("/impostazioni", status_code=303)


@strada.post("/impostazioni/copia")
def copia_adesso(dove_torno: str = Form("")):
    accesso.aperto().copia_adesso("manuale")
    da_sistemare.scorda()
    return RedirectResponse(base.torna_a(dove_torno, "/impostazioni#archivio"), status_code=303)


@strada.post("/impostazioni/copia/rimetti", dependencies=qui_o_portatile)
def rimetti_copia(nome: str = Form(...)):
    from officina.archivio import copie
    copie.prenota(accesso.aperto().dove, nome)
    return RedirectResponse("/impostazioni#archivio", status_code=303)


@strada.post("/impostazioni/copia/disdici", dependencies=qui_o_portatile)
def disdici_copia():
    from officina.archivio import copie
    copie.disdici(accesso.aperto().dove)
    return RedirectResponse("/impostazioni#archivio", status_code=303)


@strada.get("/blocco", response_class=HTMLResponse)
def pagina_blocco(richiesta: Request):
    dorme = sonno.dorme()
    chi = blocco.chi_e(richiesta)
    if not dorme and not blocco.guardia.e_bloccato(chi):
        return RedirectResponse("/", status_code=303)
    attesa = tentativi.freno.da_aspettare(chi)
    return base.pagine.TemplateResponse(richiesta, "blocco.html", {
        "request": richiesta,
        "attributi_aspetto": aspetto.attributi_html(aspetto.leggi()),
        "impostazioni": dict(PREDEFINITE) if dorme
        else accesso.aperto().tutte_le_impostazioni(),
        "dorme": dorme,
        "testo_dorme": sonno.testo_della_pagina() if dorme else "",
        "sbagliata": bool(richiesta.query_params.get("sbagliata")),
        "occupato": tentativi.MESSAGGIO_OCCUPATO if richiesta.query_params.get("occupato") else "",
        "aspetta": tentativi.messaggio_di_attesa(attesa) if attesa else "",
        "con_windows": chi == "qui" and _c_e_il_sigillo(),
    })


def _c_e_il_sigillo() -> bool:
    from officina.impostazioni import REALE, posizione
    from officina.programma import archivio_sicuro, sigillo

    try:
        if archivio_sicuro.serve_la_password_scritta(posizione(REALE)):
            return False
    except Exception as guasto:
        registro.avviso("blocco.mese_non_contato", **registro.dove_si_e_rotto(guasto))
        return False
    return sigillo.c_e(REALE)


def _password_scritta(dove) -> None:
    from officina.impostazioni import REALE
    from officina.programma import archivio_sicuro

    if dove.nome != REALE:
        return
    try:
        archivio_sicuro.password_scritta()
    except Exception as guasto:
        registro.avviso("blocco.password_non_segnata", **registro.dove_si_e_rotto(guasto))


@strada.post("/blocco/apri")
def apri_il_blocco(richiesta: Request, password: str = Form("")):
    from officina.impostazioni import REALE, posizione

    chi = blocco.chi_e(richiesta)
    dove = posizione(REALE) if sonno.dorme() else accesso.aperto().dove
    giusta, _, occupato = tentativi.freno.prova(
        chi, lambda: blocco.guardia.sblocca(chi, dove, password))
    if occupato:
        return RedirectResponse("/blocco?sbagliata=1&occupato=1", status_code=303)
    if not giusta:
        return RedirectResponse("/blocco?sbagliata=1", status_code=303)
    sonno.sveglia(password)
    _password_scritta(dove)
    return RedirectResponse("/", status_code=303)


@strada.post("/blocco/adesso")
def blocca_adesso(richiesta: Request):
    archivio = accesso.aperto()
    if not forziere.per(archivio.dove).acceso:
        raise ErroreOfficina(
            "Non c'è un forziere su questo archivio: senza password non ci "
            "sarebbe modo di rientrare. Si accende da Impostazioni.")
    blocco.guardia.blocca_adesso(blocco.chi_e(richiesta))
    return {"bloccato": True}


def _lega_a_windows(nome: str, password: str) -> bool:
    from officina.programma import sigillo

    if sigillo.come_si_puo() is None:
        return False
    sigillo.sigilla(nome, password)
    return True


def _slega_da_windows(nome: str) -> None:
    from officina.programma import sigillo

    try:
        sigillo.togli(nome)
    except Exception as guasto:
        registro.errore("forziere.sigillo_non_tolto", **registro.dove_si_e_rotto(guasto))


_DA_MOSTRARE: dict[str, tuple[str, str]] = {}
LETTERE_CHIARE = "abcdefghjkmnpqrstuvwxyz23456789"
SENZA_WINDOWS = ("Su questo computer non trovo né Windows Hello né la password di Windows, "
                 "quindi non posso tenerla io: scrivi tu una password.")


@strada.post("/forziere/accendi", dependencies=solo_qui)
def accendi_il_forziere(password: str = Form(""), ancora: str = Form(""),
                        su_carta: str = Form(""), dove_torno: str = Form("")):
    archivio = accesso.aperto()
    nome = archivio.dove.nome
    dove = base.torna_a(dove_torno, "/impostazioni#c6")

    if not su_carta:
        raise ErroreOfficina(
            "Metti la spunta: senza quella password l'archivio non si apre "
            "più, e non esiste un modo per recuperarla. Scrivila da qualche "
            "parte prima di continuare.")
    if password != ancora:
        raise ErroreOfficina(
            "Le due password non coincidono. Non ho toccato niente.")
    creata = not password
    if creata:
        password = _password_a_caso()

    cassa = forziere.per(archivio.dove)
    if cassa.acceso:
        raise ErroreOfficina(
            "Questo archivio ha già un forziere. Per cambiare la password si "
            "apre e si richiude con quella nuova.")

    forziere._password_utile(password)
    legata = _lega_a_windows(nome, password)
    if creata and not legata:
        raise ErroreOfficina(SENZA_WINDOWS)

    accesso.chiudi(con_copia=False)
    try:
        cassa.accendi(password)
    except Exception:
        from officina.sicuro import sempre

        if sempre.scambio_in_sospeso(cassa):
            raise
        if legata:
            _slega_da_windows(nome)
        accesso.apri(nome)
        raise
    accesso.apri(nome, password)
    telefono_web.dimentica_le_cartelle()
    if creata:
        gettone = secrets.token_urlsafe(24)
        _DA_MOSTRARE.clear()
        _DA_MOSTRARE[gettone] = (password, dove)
        return RedirectResponse(f"/forziere/creata?g={gettone}", status_code=303)
    return RedirectResponse(dove, status_code=303)


def _password_a_caso() -> str:
    return "-".join("".join(secrets.choice(LETTERE_CHIARE) for _ in range(5)) for _ in range(6))


@strada.get("/forziere/creata", response_class=HTMLResponse, dependencies=solo_qui)
def mostra_la_password_creata(richiesta: Request, g: str = ""):
    trovata = _DA_MOSTRARE.pop(g, None) if g else None
    if trovata is None:
        return RedirectResponse("/impostazioni#c6", status_code=303)
    password, dove = trovata
    risposta = base.pagine.TemplateResponse(richiesta, "forziere-creato.html", {
        "request": richiesta,
        "attributi_aspetto": aspetto.attributi_html(aspetto.leggi()),
        "impostazioni": accesso.aperto().tutte_le_impostazioni(),
        "password": password,
        "dove": dove,
    })
    risposta.headers["Cache-Control"] = "no-store"
    return risposta


@strada.post("/api/tasti", dependencies=qui_o_portatile)
async def cambia_i_tasti(richiesta: Request):
    try:
        dati = await richiesta.json()
    except ValueError as errore:
        raise ErroreOfficina("La richiesta non si legge.") from errore
    if not isinstance(dati, dict):
        raise ErroreOfficina("La richiesta non si legge.")
    chiave = tasti.CHIAVI[tasti.quale_computer(base.dal_portatile())]
    archivio = accesso.aperto()
    cambiati = tasti.leggi_cambiati(archivio.tutte_le_impostazioni().get(chiave, ""))
    if dati.get("tutti_da_capo") is True:
        cambiati = {}
    else:
        scelti = dati.get("tasti")
        if scelti is not None and (not isinstance(scelti, list)
                                   or not all(isinstance(t, str) for t in scelti)):
            raise ErroreOfficina("La richiesta non si legge.")
        try:
            cambiati = tasti.cambia(cambiati, str(dati.get("id", "")), scelti,
                                    dati.get("togli_dagli_altri") is True)
        except tasti.TastoNonValido as errore:
            raise ErroreOfficina(str(errore)) from errore
    archivio.imposta(chiave, tasti.scrivi_cambiati(cambiati))
    return {"tasti": tasti.tutti(cambiati), "cambiati": sorted(cambiati)}
