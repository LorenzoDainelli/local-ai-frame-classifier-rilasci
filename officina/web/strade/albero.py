from __future__ import annotations


from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from officina.archivio import accesso
from officina.archivio.database import tutti, uno
from officina.errori import ErroreOfficina
from officina.modello import etichette, fotografie, frasi, nodi, persone
from officina.parole import a_parole
from officina.web import vista

from officina.web.strade import base, comune, luoghi

strada = APIRouter()


@strada.get("/albero")
def albero(da: str = "", scheda: str = ""):
    dove = "/" if da == "foto" else "/officina"
    coda = f"&scheda={scheda}" if scheda in ("persone", "luoghi", "oggetti") else ""
    return RedirectResponse(f"{dove}?albero=1{coda}", status_code=303)


@strada.get("/api/albero/schermata", response_class=HTMLResponse)
def albero_schermata(richiesta: Request):
    with accesso.aperto().lettura() as connessione:
        forma = forma_dell_albero(connessione, con_archiviati=True)
        senza = etichette.quanti_senza_etichetta(connessione)
        luoghi_forma = luoghi.forma_dei_luoghi(connessione)
        oggetti_forma = forma_degli_oggetti(connessione)
        chi = []
        for voce in persone.elenco(connessione):
            copertina = persone.copertina(connessione, voce["id"])
            chi.append({"id": voce["id"], "nome": voce["nome"] or "senza nome",
                        "scatti": voce["scatti"],
                        "volto": copertina["id"] if copertina else None,
                        "faccia": copertina["indirizzo"] if copertina else None})
    return base.pagine.TemplateResponse(richiesta, "_albero.html", {
        **base.comune(richiesta, "albero"),
        "senza_etichetta": senza,
        "persone": chi,
        "dati_luoghi": vista.json_per_la_pagina({"nodi": luoghi_forma}),
        "dati_oggetti": vista.json_per_la_pagina({"nodi": oggetti_forma}),
        "dati": vista.json_per_la_pagina({"nodi": forma,
                                         "senza_etichetta": senza}),
    })


def forma_dell_albero(connessione, con_archiviati: bool = True) -> list[dict]:
    conti: dict[int, int] = {}

    def raccogli(elenco):
        for nodo in elenco:
            conti[nodo.id] = nodo.esempi
            raccogli(nodo.figli)

    raccogli(nodi.albero(connessione))
    corsie = {riga.nodo_id: riga.corsia for riga in comune.pagella_pronta.per_subito(connessione).righe}

    stati = ("attivo", "congelato") if con_archiviati else ("attivo",)
    segnaposti = ",".join("?" * len(stati))
    idee = frasi.con_le_frasi(connessione)
    return [
        {"id": riga["id"], "genitore": riga["genitore_id"], "nome": riga["nome"],
         "esempi": conti.get(riga["id"], 0),
         "corsia": corsie.get(riga["id"]),
         "archiviato": riga["stato"] == "congelato",
         "da_solo": bool(riga["anche_da_solo"]),
         "idea": riga["id"] in idee,
         "volte": frasi.Volte(riga["volte_da"], riga["volte_a"]).a_parole()}
        for riga in tutti(
            connessione,
            f"SELECT id, genitore_id, nome, stato, anche_da_solo, volte_da, volte_a FROM nodi "
            f"WHERE stato IN ({segnaposti}) ORDER BY id", *stati)
    ]


@strada.get("/api/albero")
def api_albero():
    with accesso.aperto().lettura() as connessione:
        return {"nodi": forma_dell_albero(connessione),
                "senza_etichetta": etichette.quanti_senza_etichetta(connessione)}


@strada.get("/api/albero/nodo/{nodo_id}")
def api_nodo(nodo_id: int):
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        riga = nodi.per_id(connessione, nodo_id)
        if riga is None:
            raise ErroreOfficina("Questo nodo non c'è più.")
        conto = uno(connessione,
                    "SELECT count(*) AS q FROM etichette "
                    "WHERE nodo_id = ? AND stato = 'si'", nodo_id)
        ultimi = [
            {"scatto_id": r["scatto_id"], "file_id": r["file_id"]}
            for r in tutti(connessione,
                           "SELECT e.scatto_id, f.id AS file_id FROM etichette e "
                           "JOIN file_media f ON f.scatto_id = e.scatto_id "
                           "AND f.ruolo = 'principale' "
                           "WHERE e.nodo_id = ? AND e.stato = 'si' "
                           "ORDER BY e.id DESC LIMIT 8", nodo_id)
        ]
        pagella_del_nodo = _pagella_di(connessione, nodo_id)
        risposta = {
            "nodo_id": nodo_id,
            "nome": riga["nome"],
            "percorso": (nodi.percorso(connessione, riga["genitore_id"])
                         if riga["genitore_id"] else ""),
            "archiviato": riga["stato"] == "congelato",
            "scegline_uno": bool(riga["scegline_uno"]),
            "da_solo": bool(riga["anche_da_solo"]),
            "esempi": conto["q"] if conto else 0,
            "figli_sotto": len(nodi.discendenti(connessione, nodo_id)) - 1,
            "scatti_ramo": nodi.conseguenze_della_cancellazione(
                connessione, nodo_id)["scatti"],
            "ultimi": ultimi,
        }
    risposta.update(pagella_del_nodo)
    return risposta


def _pagella_di(connessione, nodo_id: int) -> dict:
    conto = comune.pagella_pronta.per_subito(connessione)
    for riga in conto.righe:
        if riga.nodo_id == nodo_id:
            return {"voto": riga.a_dizionario()}
    return {"voto": None}


@strada.post("/api/albero/sposta")
def api_sposta(nodo_id: int = Form(...), come: str = Form("figlio"),
               destinazione: str = Form(""), con_figli: str = Form("1")):
    dove = int(destinazione) if destinazione.strip().isdecimal() else None
    porta_i_figli = con_figli not in ("0", "", "no")

    with accesso.aperto().scrittura() as connessione:
        prima = nodi.per_id(connessione, nodo_id)
        if prima is None:
            raise ErroreOfficina("Questo nodo non c'è più.")
        fotografie.scatta(connessione, f"prima di spostare «{prima['nome']}»")

        if not porta_i_figli:
            for figlio in tutti(connessione,
                                "SELECT id FROM nodi WHERE genitore_id = ?", nodo_id):
                nodi.sposta(connessione, figlio["id"], prima["genitore_id"])

        if come == "radice":
            nodi.sposta(connessione, nodo_id, None)
        elif come == "in_mezzo":
            if dove is None:
                raise ErroreOfficina("Manca il nodo sotto cui incastrarlo.")
            nodi.incastra(connessione, nodo_id, dove)
        else:
            nodi.sposta(connessione, nodo_id, dove)

    return {"fatto": True}


@strada.post("/api/albero/rimetti")
def api_rimetti(coppie: str = Form(...)):
    try:
        elenco = base.coppie_da_rimettere(coppie)
    except (TypeError, ValueError, KeyError, AttributeError) as errore:
        raise ErroreOfficina("Non ho capito cosa rimettere a posto.") from errore

    with accesso.aperto().scrittura() as connessione:
        fotografie.scatta(connessione, "prima di annullare uno spostamento")
        for nodo_id, padre in elenco:
            nodi.sposta(connessione, nodo_id, padre)
    return {"fatto": True, "quanti": len(elenco)}


@strada.post("/api/albero/rinomina")
def api_rinomina(nodo_id: int = Form(...), nome: str = Form(...)):
    with accesso.aperto().scrittura() as connessione:
        nodi.rinomina(connessione, nodo_id, nome)
        percorso = nodi.percorso(connessione, nodo_id)
    return {"nodo_id": nodo_id, "nome": nome.strip(), "percorso": percorso}


@strada.post("/api/albero/scegline-uno")
def api_scegline_uno(nodo_id: int = Form(...), acceso: str = Form("1")):
    with accesso.aperto().scrittura() as connessione:
        if nodi.per_id(connessione, nodo_id) is None:
            raise ErroreOfficina("Questo nodo non c'è più.")
        connessione.execute("UPDATE nodi SET scegline_uno = ? WHERE id = ?",
                            (1 if acceso == "1" else 0, nodo_id))
    return {"fatto": True}


@strada.post("/api/albero/da-solo")
def api_da_solo(nodo_id: int = Form(...), acceso: str = Form("1")):
    with accesso.aperto().scrittura() as connessione:
        if nodi.per_id(connessione, nodo_id) is None:
            raise ErroreOfficina("Questo nodo non c'è più.")
        connessione.execute("UPDATE nodi SET anche_da_solo = ? WHERE id = ?",
                            (1 if acceso == "1" else 0, nodo_id))
    return {"fatto": True}


@strada.post("/api/albero/copia")
def api_copia(nodo_id: int = Form(...), dentro: str = Form(...)):
    mete = [int(x) for x in dentro.split(",") if x.strip().isdecimal()]
    if not mete:
        raise ErroreOfficina("Scegli almeno un nodo in cui copiarlo.")
    fatti, saltati = [], []
    with accesso.aperto().scrittura() as connessione:
        riga = nodi.per_id(connessione, nodo_id)
        if riga is None:
            raise ErroreOfficina("Questo nodo non c'è più.")
        fotografie.scatta(connessione, f"prima di copiare «{riga['nome']}»")
        for meta in mete:
            bersaglio = nodi.per_id(connessione, meta)
            nome = bersaglio["nome"] if bersaglio else "?"
            try:
                connessione.execute("SAVEPOINT copia")
                nodi.copia_ramo(connessione, nodo_id, meta)
                connessione.execute("RELEASE copia")
                fatti.append(nome)
            except ErroreOfficina as errore:
                connessione.execute("ROLLBACK TO copia")
                connessione.execute("RELEASE copia")
                saltati.append({"nome": nome, "perche": str(errore)})
    return {"fatto": True, "copiati": fatti, "saltati": saltati}


@strada.post("/api/albero/stato")
def api_stato_nodo(nodo_id: int = Form(...), stato: str = Form("congelato")):
    if stato not in ("attivo", "congelato", "cestino"):
        raise ErroreOfficina("Stato sconosciuto.")
    with accesso.aperto().scrittura() as connessione:
        riga = nodi.per_id(connessione, nodo_id)
        if riga is None:
            raise ErroreOfficina("Questo nodo non c'è più.")
        fotografie.scatta(connessione, f"prima di archiviare «{riga['nome']}»")
        nodi.cambia_stato(connessione, nodo_id, stato)
    return {"fatto": True}


@strada.post("/api/albero/cestina")
def api_cestina(nodo_id: int = Form(...)):
    with accesso.aperto().scrittura() as connessione:
        riga = nodi.per_id(connessione, nodo_id)
        if riga is None:
            raise ErroreOfficina("Questo nodo non c'è più.")
        fotografie.scatta(connessione, f"prima di mettere nel cestino «{riga['nome']}»")
        quanti = nodi.cestina_ramo(connessione, nodo_id)
    return {"fatto": True, "quanti": quanti}


@strada.post("/api/albero/dal-cestino")
def api_dal_cestino(nodo_id: int = Form(...)):
    with accesso.aperto().scrittura() as connessione:
        quanti = nodi.rimetti_ramo(connessione, nodo_id)
    return {"fatto": True, "quanti": quanti}


@strada.post("/api/albero/unisci")
def api_unisci(nodo_id: int = Form(...), dentro: int = Form(...)):
    with accesso.aperto().scrittura() as connessione:
        prima = nodi.per_id(connessione, nodo_id)
        dopo = nodi.per_id(connessione, dentro)
        if prima is None or dopo is None:
            raise ErroreOfficina("Uno dei due nodi non c'è più.")
        fotografie.scatta(
            connessione, f"prima di unire «{prima['nome']}» a «{dopo['nome']}»")
        fatto = nodi.unisci(connessione, nodo_id, dentro)
    return {"fatto": True, **fatto}


@strada.post("/albero/crea")
def crea_nodo(nome: str = Form(...), genitore_id: str = Form("")):
    with accesso.aperto().scrittura() as connessione:
        nodi.crea(connessione, nome,
                  int(genitore_id) if genitore_id.strip().isdecimal() else None)
    return RedirectResponse("/albero", status_code=303)


@strada.post("/albero/{nodo_id}/cestina")
def cestina_nodo(nodo_id: int):
    with accesso.aperto().scrittura() as connessione:
        nodi.cestina_ramo(connessione, nodo_id)
    return RedirectResponse("/albero", status_code=303)


@strada.get("/api/albero/nodo/{nodo_id}/frasi")
def api_frasi(nodo_id: int):
    with accesso.aperto().lettura() as connessione:
        return frasi.del_nodo(connessione, nodo_id)


@strada.post("/api/albero/nodo/{nodo_id}/frasi")
def api_aggiungi_frase(nodo_id: int, testo: str = Form(...), contro: str = Form("0")):
    archivio = accesso.aperto()
    with archivio.scrittura() as connessione:
        frasi.aggiungi(connessione, nodo_id, testo, contro == "1")
        dati = frasi.del_nodo(connessione, nodo_id)
    a_parole.prepara_in_disparte(archivio, nodo_id)
    return dati


@strada.post("/api/albero/nodo/{nodo_id}/frasi/{frase_id}/togli")
def api_togli_frase(nodo_id: int, frase_id: int):
    with accesso.aperto().scrittura() as connessione:
        frasi.togli(connessione, nodo_id, frase_id)
        return frasi.del_nodo(connessione, nodo_id)


@strada.post("/api/albero/nodo/{nodo_id}/conta-le-volte")
def api_conta_le_volte(nodo_id: int, acceso: str = Form("1")):
    with accesso.aperto().scrittura() as connessione:
        frasi.conta_le_volte(connessione, nodo_id, acceso == "1")
        return frasi.del_nodo(connessione, nodo_id)


@strada.post("/api/albero/nodo/{nodo_id}/volte")
def api_volte(nodo_id: int, volte: str = Form("")):
    with accesso.aperto().scrittura() as connessione:
        frasi.metti_le_volte(connessione, nodo_id, volte)
        genitore = nodi.per_id(connessione, nodo_id)["genitore_id"]
        return frasi.del_nodo(connessione, genitore)


def _corsia_dell_oggetto(voce: dict) -> str:
    if voce["parola"]:
        return "salute"
    return "crescita" if voce["esempi"] else "nutrire"


def forma_degli_oggetti(connessione) -> list[dict]:
    from officina.modello import oggetti

    return sorted(
        ({"id": voce["id"], "genitore": voce["genitore_id"], "nome": voce["nome"],
          "esempi": voce["trovati"], "corsia": _corsia_dell_oggetto(voce),
          "archiviato": False, "da_solo": False}
         for voce in oggetti.elenco(connessione)),
        key=lambda voce: voce["id"])


def _oggetto_vivo(connessione, oggetto_id: int) -> dict:
    from officina.modello import oggetti

    voce = oggetti.uno_solo(connessione, oggetto_id)
    if voce is None:
        raise ErroreOfficina("Questo oggetto non c'è più.")
    return voce


def _percorso_dell_oggetto(connessione, oggetto_id: int) -> str:
    from officina.modello import oggetti

    catena = [oggetto_id, *oggetti.antenati(connessione, oggetto_id)]
    return " › ".join(oggetti.uno_solo(connessione, x)["nome"] for x in reversed(catena))


def _crea_oggetto(connessione, nome: str, parola: str, padre: int | None) -> dict:
    from officina.modello import oggetti

    nuovo = oggetti.aggiungi(connessione, nome, parola, padre)
    return {"nodo_id": nuovo, "nome": oggetti.uno_solo(connessione, nuovo)["nome"],
            "percorso": _percorso_dell_oggetto(connessione, nuovo)}


@strada.get("/api/oggetti/albero")
def api_albero_degli_oggetti():
    with accesso.aperto().lettura() as connessione:
        return {"nodi": forma_degli_oggetti(connessione)}


@strada.get("/api/oggetti/oggetto/{oggetto_id}")
def api_oggetto(oggetto_id: int):
    from officina.modello import oggetti

    with accesso.aperto().lettura() as connessione:
        _oggetto_vivo(connessione, oggetto_id)
        voce = next(v for v in oggetti.elenco(connessione) if v["id"] == oggetto_id)
        cercato = oggetti.cercato_da(connessione, oggetto_id)
        percorso = _percorso_dell_oggetto(connessione, oggetto_id)
        return {"oggetto_id": oggetto_id, "nome": voce["nome"],
                "parole": oggetti.parole_di(voce["parola"]),
                "percorso": percorso.rsplit(" › ", 1)[0] if " › " in percorso else "",
                "con_padre": voce["genitore_id"] is not None,
                "corsia": _corsia_dell_oggetto(voce),
                "trovati": voce["trovati"], "da_ripassare": voce["da_ripassare"],
                "esempi": voce["esempi"], "guardati": voce["guardati"],
                "figli_sotto": len(oggetti.discendenti(connessione, oggetto_id)) - 1,
                "cercato_come": (oggetti.uno_solo(connessione, cercato)["nome"]
                                 if cercato not in (None, oggetto_id) else None),
                "nodi": voce["nodi"]}


@strada.post("/api/oggetti/crea")
def api_crea_oggetto(nome: str = Form(...), genitore_id: str = Form(""), parola: str = Form("")):
    padre = int(genitore_id) if genitore_id.strip().isdecimal() else None
    with accesso.aperto().scrittura() as connessione:
        return _crea_oggetto(connessione, nome, parola, padre)


@strada.post("/api/oggetti/rinomina")
def api_rinomina_oggetto(nodo_id: int = Form(...), nome: str = Form(...)):
    from officina.modello import oggetti

    with accesso.aperto().scrittura() as connessione:
        prima = _oggetto_vivo(connessione, nodo_id)
        oggetti.cambia(connessione, nodo_id, nome, prima["parola"])
        return {"nodo_id": nodo_id, "nome": oggetti.uno_solo(connessione, nodo_id)["nome"],
                "percorso": _percorso_dell_oggetto(connessione, nodo_id)}


@strada.post("/api/oggetti/parole")
def api_parole_dell_oggetto(nodo_id: int = Form(...), parola: str = Form("")):
    from officina.modello import oggetti

    with accesso.aperto().scrittura() as connessione:
        prima = _oggetto_vivo(connessione, nodo_id)
        da_rifare = oggetti.cambia(connessione, nodo_id, prima["nome"], parola)
        return {"nodo_id": nodo_id, "da_rifare": da_rifare,
                "parole": oggetti.parole_di(oggetti.uno_solo(connessione, nodo_id)["parola"])}


@strada.post("/api/oggetti/sposta")
def api_sposta_oggetto(nodo_id: int = Form(...), come: str = Form("figlio"),
                       destinazione: str = Form(""), con_figli: str = Form("1")):
    from officina.modello import oggetti

    dove = int(destinazione) if destinazione.strip().isdecimal() else None
    with accesso.aperto().scrittura() as connessione:
        prima = _oggetto_vivo(connessione, nodo_id)
        if con_figli in ("0", "", "no"):
            for figlio in tutti(connessione, "SELECT id FROM oggetti WHERE genitore_id = ?",
                                nodo_id):
                oggetti.sposta(connessione, figlio["id"], prima["genitore_id"])
        if come == "radice":
            oggetti.sposta(connessione, nodo_id, None)
        elif come == "in_mezzo":
            if dove is None:
                raise ErroreOfficina("Manca l'oggetto sotto cui incastrarlo.")
            sotto = _oggetto_vivo(connessione, dove)
            oggetti.sposta(connessione, nodo_id, sotto["genitore_id"])
            oggetti.sposta(connessione, dove, nodo_id)
        else:
            if dove is not None:
                _oggetto_vivo(connessione, dove)
            oggetti.sposta(connessione, nodo_id, dove)
    return {"fatto": True}


@strada.post("/api/oggetti/rimetti")
def api_rimetti_oggetti(coppie: str = Form(...)):
    from officina.modello import oggetti

    try:
        elenco = base.coppie_da_rimettere(coppie)
    except (TypeError, ValueError, KeyError, AttributeError) as errore:
        raise ErroreOfficina("Non ho capito cosa rimettere a posto.") from errore
    with accesso.aperto().scrittura() as connessione:
        for nodo_id, padre in elenco:
            oggetti.sposta(connessione, nodo_id, padre)
    return {"fatto": True, "quanti": len(elenco)}


@strada.post("/api/oggetti/cestina")
def api_togli_oggetto(nodo_id: int = Form(...)):
    from officina.modello import oggetti

    with accesso.aperto().scrittura() as connessione:
        _oggetto_vivo(connessione, nodo_id)
        quanti = len(oggetti.discendenti(connessione, nodo_id))
        oggetti.togli(connessione, nodo_id)
    return {"fatto": True, "quanti": quanti}
