from __future__ import annotations

import json
from pathlib import Path

from officina import modelli_in_casa
from officina.archivio.database import tutti
from officina.doppioni import decisioni as doppioni_decisioni
from officina.errori import perche_saltato
from officina.modello import file_media, inizi, salute_file, scatti, segnalazioni
from officina.web import da_sistemare as casi
from officina.web import vista

FOTO_IN_CIMA = 3
SI_RISPONDE_SUBITO = 4
PER_VOLTA = 120
MESSI_PER_VOLTA = 40
NON_IMPORTATI_AL_MASSIMO = 200
IN_ORDINE = ("La prima", "La seconda", "La terza", "La quarta")


class Nome:

    def __init__(self, quanti: int, generi) -> None:
        generi = {"video" if genere == "video" else "foto" for genere in generi}
        misti = len(generi) > 1
        self.quanti = quanti
        self.uno = quanti == 1
        self.donna = generi == {"foto"}
        self.parola = (("scatto" if self.uno else "scatti") if misti
                       else "video" if generi == {"video"} else "foto")

    @property
    def questi(self) -> str:
        if self.uno:
            return f"{'questa' if self.donna else 'questo'} {self.parola}"
        return (f"{'queste' if self.donna else 'questi'} "
                f"{vista.numero_a_parole(self.quanti)} {self.parola}")

    @property
    def la(self) -> str:
        if self.uno:
            return "la" if self.donna else "lo"
        return "le" if self.donna else "li"

    @property
    def a(self) -> str:
        if self.uno:
            return "a" if self.donna else "o"
        return "e" if self.donna else "i"

    @property
    def uno_per_uno(self) -> str:
        return "Scegli una per una" if self.donna else "Scegli uno per uno"


def _maiuscola(testo: str) -> str:
    return testo[:1].upper() + testo[1:]


def _modulo(nome: str, dove: str, **campi) -> dict:
    return {"tipo": "modulo", "nome": nome, "dove": dove, "campi": campi}


def _vai(nome: str, dove: str) -> dict:
    return {"tipo": "vai", "nome": nome, "dove": dove}


def _elenco(nome: str, caso: str, tutte: bool = False) -> dict:
    return {"tipo": "elenco", "nome": nome, "caso": caso, "tutte": tutte}


def _scatti(nome: str, azione: str, numeri: list[int], caso: str = "",
            detto: str = "", annulla: str = "") -> dict:
    return {"tipo": "scatti", "nome": nome, "azione": azione, "caso": caso,
            "scatti": ",".join(str(numero) for numero in numeri),
            "detto": detto, "annulla": annulla}


def _foto(file_id) -> list[dict]:
    return [{"file_id": quale} for quale in file_id if quale][:FOTO_IN_CIMA]


def _principali(connessione, quali: list[int]) -> dict[int, int]:
    trovati: dict[int, int] = {}
    for riga in tutti(connessione,
                      "SELECT scatto_id, id FROM file_media WHERE ruolo = 'principale' "
                      "AND scatto_id IN (SELECT value FROM json_each(?)) ORDER BY scatto_id, id",
                      json.dumps(sorted(set(quali)))):
        trovati.setdefault(riga["scatto_id"], riga["id"])
    return trovati


def _doppioni(connessione) -> dict:
    conto = doppioni_decisioni.il_conto(connessione)
    primi = doppioni_decisioni.da_decidere(connessione, 0, 1)
    altri = conto["restano"] - 1
    altro = [_vai("Rivedi quelli già decisi", "/doppioni")] if conto["decisi"] else []
    copie = primi[0]["copie"] if primi else []
    if not copie or len(copie) > SI_RISPONDE_SUBITO:
        return {
            "colore": 1, "altro": altro,
            "foto": [{"file_id": copia["file_id"]} for copia in copie[:SI_RISPONDE_SUBITO]],
            "domanda": (f"Queste {len(copie)} foto sembrano uguali. Quale tieni?" if copie
                        else "Ci sono foto che sembrano uguali. Quali tieni?"),
            "dice": "Quelle che non tieni escono dalla Galleria. I file non si cancellano.",
            "tasti": [_vai("Scegli", "/doppioni")],
        }
    firma = primi[0]["firma"]
    due = len(copie) == 2
    tasti = [{"tipo": "gruppo", "nome": IN_ORDINE[posto], "firma": firma, "tieni": copia["file_id"]}
             for posto, copia in enumerate(copie)]
    tasti.append({"tipo": "gruppo", "nome": "Tutte e due" if due else "Tutte",
                  "firma": firma, "tieni": ""})
    if altri > 0:
        altro.insert(0, _vai("Vedi anche l'altro gruppo" if altri == 1
                             else f"Vedi anche gli altri {vista.numero_a_parole(altri)} gruppi",
                             "/doppioni"))
    return {
        "colore": 1, "altro": altro, "tasti": tasti,
        "foto": [{"file_id": copia["file_id"],
                  "sotto": f"{copia['larghezza']} × {copia['altezza']} · "
                           f"{vista.peso_a_parole(copia['dimensione'])}"} for copia in copie],
        "domanda": f"Queste {'due' if due else len(copie)} foto sembrano uguali. Quale tieni?",
        "dice": ("Quella che non tieni esce dalla Galleria. Il file non si cancella." if due
                 else "Quelle che non tieni escono dalla Galleria. I file non si cancellano."),
    }


def _di_scatti(connessione, caso: str) -> tuple[Nome, list[dict], list[int]]:
    generi = casi.per_genere(connessione, caso)
    nome = Nome(sum(generi.values()), generi)
    voci = casi.pagina_di_scatti(connessione, caso, 0, SI_RISPONDE_SUBITO)
    pochi = [voce["id"] for voce in voci] if nome.quanti <= SI_RISPONDE_SUBITO else []
    return nome, voci, pochi


def _senza_data(connessione) -> dict:
    nome, voci, pochi = _di_scatti(connessione, casi.SENZA_DATA)
    return {
        "colore": 2, "foto": _foto(voce["file_id"] for voce in voci),
        "domanda": f"Quando hai fatto {nome.questi}?",
        "dice": ("Nel file non c'è la data. Finché manca, "
                 f"non {'compare' if nome.uno else 'compaiono'} in ordine di tempo."),
        "tasti": [
            _elenco("Scrivi la data", casi.SENZA_DATA, tutte=bool(pochi)),
            _scatti("Non lo so", "lascia_senza_data", pochi,
                    detto=f"{'Resta' if nome.uno else 'Restano'} senza data. {_maiuscola(nome.la)} "
                          "ritrovi in fondo, in «Controlli da fare a mano».")
            if pochi else _elenco("Non lo so", casi.SENZA_DATA)],
        "altro": [_vai("Fatti proporre un giorno", "/senza-data"),
                  _vai("Vai in Galleria", "/?senza_data=1")],
    }


def _data_indovinata(connessione) -> dict:
    nome, voci, pochi = _di_scatti(connessione, casi.DATA_INDOVINATA)
    if nome.uno:
        domanda = (f"{_maiuscola(nome.questi)} è del "
                   f"{scatti.giorno_a_parole(str(voci[0]['data_locale'])[:10])}?")
        dice = ("Nel file la data non c'era. Ho preso quella che Windows dà al file: può essere sbagliata."
                if voci[0]["origine_data"] == "file"
                else "Nel file la data non c'era: l'ho letta nel nome del file.")
        tasti = [_scatti("Sì, è giusta", "data_giusta", pochi, detto="Va bene, tengo questa data."),
                 _elenco("No, la scrivo io", casi.DATA_INDOVINATA, tutte=True)]
    else:
        domanda = f"Le date di {nome.questi} sono giuste?"
        dice = "Nei file non c'erano. Le ho lette nel nome del file, o prese da Windows, che può sbagliare."
        tasti = [_elenco("Guarda le date e rispondi", casi.DATA_INDOVINATA)]
    return {"colore": 2, "foto": _foto(voce["file_id"] for voce in voci),
            "domanda": domanda, "dice": dice, "tasti": tasti, "altro": []}


def _schermate(connessione) -> dict:
    nome, voci, _ = _di_scatti(connessione, casi.SCHERMATE)
    restano = "il file resta" if nome.uno else "i file restano"
    return {
        "colore": 1, "foto": _foto(voce["file_id"] for voce in voci),
        "domanda": (f"{_maiuscola(nome.questi)} "
                    + ("sembra una schermata. " if nome.uno else "sembrano schermate. ")
                    + f"{_maiuscola(nome.la)} tieni?"),
        "dice": (f"Se {nome.la} togli, {'esce' if nome.uno else 'escono'} dalla Galleria "
                 f"ma {restano} sul disco."),
        "tasti": [
            _modulo(f"Sì, tieni{nome.la}", "/elenchi/schermate-tienile"),
            _scatti(f"Togli{nome.la} dalla Galleria", "fuori_archivio", [], caso=casi.SCHERMATE,
                    annulla="rimetti_in_archivio",
                    detto=f"Tolt{nome.a} dalla Galleria. {_maiuscola(restano)} sul disco."),
            _elenco("Non è una schermata", casi.SCHERMATE, tutte=True) if nome.uno
            else _elenco(nome.uno_per_uno, casi.SCHERMATE)],
        "altro": [_vai("Vai in Galleria", "/?schermate=1")],
    }


def _un_rovinato(riga: dict) -> dict:
    ripara = _modulo("Rimettilo com'era", f"/elenchi/salute/ripara/{riga['percorso_id']}")
    ricontrolla = _modulo("Ricontrolla", "/elenchi/salute/controlla")
    if riga["esito"] == salute_file.CAMBIATO:
        return {
            "domanda": "Un altro programma ha cambiato questo file. Va bene così?",
            "dice": "Se va bene, alla prossima importazione lo riprendo com'è adesso.",
            "tasti": [_modulo("Va bene così", f"/elenchi/salute/va-bene/{riga['percorso_id']}"),
                      ripara if riga["ha_un_doppione"] else ricontrolla],
            "altro": [ricontrolla] if riga["ha_un_doppione"] else []}
    if riga["ha_un_doppione"]:
        return {
            "domanda": "Questo file si è rovinato. Lo rimetto com'era?",
            "dice": ("Uso la copia uguale che hai in un'altra cartella. La versione rovinata "
                     "non si butta: va nella cartella «rovinati»."),
            "tasti": [ripara], "altro": [ricontrolla]}
    return {
        "domanda": "Questo file si è rovinato. Ne hai una copia buona?",
        "dice": "Mettila nella stessa cartella, al posto di quella rovinata, poi premi Ricontrolla.",
        "tasti": [ricontrolla], "altro": []}


def _rovinati(connessione) -> dict:
    righe = salute_file.da_riparare(connessione)
    foto = [riga["file_id"] for riga in tutti(
        connessione, "SELECT file_id FROM percorsi WHERE id IN (SELECT value FROM json_each(?))",
        json.dumps([riga["percorso_id"] for riga in righe[:FOTO_IN_CIMA]]))]
    comune = {"colore": 3, "rotta": True, "foto": _foto(foto)}
    if len(righe) == 1:
        fatto = _un_rovinato(righe[0])
        fatto["altro"].append(_elenco("Vedi quale file è", casi.ROVINATI))
        return {**comune, **fatto}
    riparabili = sum(1 for riga in righe if riga["ha_un_doppione"])
    tasti = [_elenco("Scegli uno per uno", casi.ROVINATI)]
    dice = "Si sono rovinati sul disco, oppure li ha cambiati un altro programma."
    if riparabili:
        dice += (" Di uno hai un'altra copia: posso rimetterlo com'era." if riparabili == 1
                 else f" Di {vista.numero_a_parole(riparabili)} hai un'altra copia: "
                      "posso rimetterli com'erano.")
        tasti.append(_modulo("Ripara quello che puoi", "/elenchi/salute/ripara-tutti"))
    return {**comune,
            "domanda": f"{vista.numero_a_parole(len(righe))} file non sono più come prima. Cosa ne faccio?",
            "dice": dice, "tasti": tasti,
            "altro": [_modulo("Ricontrolla", "/elenchi/salute/controlla")]}


def _non_trovati(connessione) -> dict:
    righe = file_media.non_trovati(connessione)
    nome = Nome(len(righe), [riga["genere"] for riga in righe])
    il_file = "il file" if nome.uno else "i file"
    return {
        "colore": 3, "rotta": True, "foto": _foto(riga["id"] for riga in righe),
        "domanda": ("Dov'è" if nome.uno else "Dove sono") + f" finit{nome.a} {nome.questi}?",
        "dice": (f"{_maiuscola(il_file)} non {'è' if nome.uno else 'sono'} più sul disco. "
                 f"Ricollega il disco o rimetti a posto {il_file}, poi premi Ricontrolla."),
        "tasti": [_modulo("Ricontrolla", "/elenchi/controlla-i-file"),
                  _elenco("Vedi quale" if nome.uno else "Vedi quali", casi.NON_TROVATI)],
        "altro": [],
    }


def _messi_da_parte(connessione) -> dict:
    quanti = casi.quanti(connessione, casi.MESSI_DA_PARTE)
    primi = [riga["scatto_id"] for riga in segnalazioni.non_si_aprono(connessione, FOTO_IN_CIMA)
             if riga["scatto_id"]]
    principali = _principali(connessione, primi)
    foto = [principali[quale] for quale in primi if quale in principali]
    generi = [riga["genere"] for riga in tutti(
        connessione, "SELECT genere FROM scatti WHERE id IN (SELECT value FROM json_each(?))",
        json.dumps(primi))] if quanti <= FOTO_IN_CIMA else ["foto", "video"]
    nome = Nome(quanti, generi or ["foto"])
    tasti = [_modulo("Riprova", "/elenchi/riprova-i-messi-da-parte")]
    altro = []
    if quanti == 1 and primi:
        tasti.append(_modulo(f"Togli{nome.la} dalla Galleria",
                             f"/elenchi/togli-messo-da-parte/{primi[0]}"))
        altro.append(_elenco("Vedi perché", casi.MESSI_DA_PARTE))
    else:
        tasti.append(_elenco(nome.uno_per_uno, casi.MESSI_DA_PARTE))
    return {
        "colore": 3, "rotta": True, "foto": _foto(foto),
        "domanda": f"{_maiuscola(nome.questi)} non si {'apre' if nome.uno else 'aprono'}. Riprovo?",
        "dice": (f"Se hai rimesso a posto {'il file' if nome.uno else 'i file'}, premi Riprova. Se {nome.la} togli dalla Galleria, "
                 f"{'il file resta' if nome.uno else 'i file restano'} sul disco."),
        "tasti": tasti, "altro": altro,
    }


def _non_importati(connessione) -> dict:
    quanti = casi.quanti(connessione, casi.NON_IMPORTATI)
    uno = quanti == 1
    return {
        "colore": 3, "foto": [],
        "domanda": ("Un file non è entrato in Galleria. Riprovo?" if uno
                    else f"{vista.numero_a_parole(quanti)} file non sono entrati in Galleria. Riprovo?"),
        "dice": ("Non sono riuscito a leggerlo. Il file non è stato toccato." if uno
                 else "Non sono riuscito a leggerli. I file non sono stati toccati."),
        "tasti": [_modulo("Riprova", "/elenchi/riprova-tutti"),
                  _elenco("Vedi quale e perché" if uno else "Vedi quali e perché", casi.NON_IMPORTATI)],
        "altro": [],
    }


def _coppie(connessione) -> dict:
    quanti = casi.quanti(connessione, casi.COPPIE)
    uno = quanti == 1
    foto = [riga["file_id"] for riga in segnalazioni.aperte(
        connessione, casi.SEGNALAZIONI[casi.COPPIE], FOTO_IN_CIMA)]
    return {
        "colore": 4, "foto": _foto(foto),
        "domanda": ("Questo video sembra andare insieme a una foto. Li lascio separati?" if uno else
                    f"{vista.numero_a_parole(quanti)} video sembrano andare insieme a una foto. "
                    "Li lascio separati?"),
        "dice": "Non ero sicuro, quindi non li ho uniti. In Galleria li vedi uno per uno.",
        "tasti": [_modulo("Sì, separati", f"/elenchi/visto/{casi.COPPIE}"),
                  _elenco("Vedi quale" if uno else "Vedi quali", casi.COPPIE)],
        "altro": [],
    }


def _stesso_file(connessione) -> dict:
    quanti = casi.quanti(connessione, casi.STESSO_FILE)
    return {
        "colore": 4, "foto": _foto(riga["file_id"] for riga in
                                   _in_piu_cartelle(connessione, 0, FOTO_IN_CIMA)),
        "domanda": ("Hai questo file in più cartelle. Va bene così?" if quanti == 1
                    else f"Hai {vista.numero_a_parole(quanti)} file in più cartelle. Va bene così?"),
        "dice": "In Galleria ogni file si vede una volta sola. Le copie nelle cartelle non le tocco.",
        "tasti": [_modulo("Va bene così", f"/elenchi/visto/{casi.STESSO_FILE}"),
                  _elenco("Vedi dove sono", casi.STESSO_FILE)],
        "altro": [],
    }


def _copia() -> dict:
    return {
        "colore": 4, "foto": [],
        "domanda": "Non hai ancora una copia di riserva. La faccio adesso?",
        "dice": "Salva nodi, nomi, persone e luoghi. Le foto no: quelle stanno solo nelle tue cartelle.",
        "tasti": [_modulo("Fai la copia adesso", "/impostazioni/copia", dove_torno="/sistemare")],
        "altro": [_vai("Copia anche le foto su un altro disco", "/impostazioni#c5")],
    }


def _modelli(mancano: list[dict], guasto: str) -> dict:
    uno = len(mancano) == 1
    peso = casi.peso_che_manca(mancano)
    nomi = [riga["titolo"] for riga in mancano]
    elenco = ", ".join(nomi[:2]) + (f" e altri {len(nomi) - 2}" if len(nomi) > 2 else "")
    dice = guasto or (f"{elenco}. "
                      + (f"Sono {peso} da scaricare: il" if peso else "Il")
                      + " resto del programma va lo stesso.")
    aggiorna = uno and not guasto and modelli_in_casa.da_aggiornare(mancano[0]["quale"])
    if aggiorna:
        dice = (f"{elenco}: il modello c'è già, manca solo una libreria nuova"
                + (f" ({peso})" if peso else "") + ". Fino ad allora le foto le migliora SeedVR2.")
    permessi = modelli_in_casa.permessi_in_attesa()
    return {
        "colore": 1, "foto": [],
        "domanda": ("Lo scaricamento dei modelli si è fermato. Riprovo?" if guasto
                    else "Un modello va aggiornato. Lo faccio?" if aggiorna
                    else "Manca un modello. Lo scarico?" if uno
                    else f"Mancano {len(mancano)} modelli. Li scarico?"),
        "dice": dice,
        "nota": (f"Per {', '.join(permessi)} serve prima il tuo sì sul sito Hugging Face."
                 if permessi else ""),
        "tasti": [_modulo("Riprova" if guasto else "Aggiornalo" if aggiorna
                          else "Scaricalo" if uno else "Scaricali",
                          "/modelli/scarica-quel-che-manca", dove_torno="/sistemare"),
                  _vai("Vedi quale" if uno else "Vedi quali", "/impostazioni#salute")],
        "altro": [],
    }


def _spazio(liberi: int) -> dict:
    return {
        "colore": 3, "foto": [],
        "domanda": "Il disco è quasi pieno. Riesci a liberare spazio?",
        "dice": (f"Restano {vista.peso_a_parole(liberi)}. Sotto i 2 GB conviene fare spazio "
                 "prima di aggiungere altre foto."),
        "tasti": [_vai("Fatto, ricontrolla", "/sistemare"),
                  _vai("Vedi cosa occupa spazio", "/impostazioni#archivio")],
        "altro": [],
    }


_NELL_ARCHIVIO = {
    casi.DOPPIONI: _doppioni, casi.SENZA_DATA: _senza_data,
    casi.DATA_INDOVINATA: _data_indovinata, casi.SCHERMATE: _schermate,
    casi.ROVINATI: _rovinati, casi.NON_TROVATI: _non_trovati,
    casi.MESSI_DA_PARTE: _messi_da_parte, casi.NON_IMPORTATI: _non_importati,
    casi.COPPIE: _coppie, casi.STESSO_FILE: _stesso_file,
}


def riquadro(connessione, archivio, caso: str, guasto: str = "") -> dict:
    if caso in _NELL_ARCHIVIO:
        fatto = _NELL_ARCHIVIO[caso](connessione)
    elif caso == casi.COPIA:
        fatto = _copia()
    elif caso == casi.MODELLI:
        fatto = _modelli(casi.il_computer(archivio)["mancano"], guasto)
    else:
        fatto = _spazio(casi.il_computer(archivio)["liberi"])
    return {"id": caso, "rotta": False, **fatto}


def _cartella_di(percorso: str) -> str:
    pezzi = Path(percorso).parent.parts
    return "/".join(pezzi[-2:]) if pezzi else ""


def _in_piu_cartelle(connessione, da: int, quante: int) -> list[dict]:
    righe = [dict(riga) for riga in tutti(
        connessione,
        "SELECT DISTINCT g.file_id, f.scatto_id, "
        "(SELECT q.nome FROM percorsi q WHERE q.file_id = g.file_id ORDER BY q.id LIMIT 1) AS nome "
        "FROM segnalazioni g JOIN file_media f ON f.id = g.file_id "
        "WHERE g.tipo = ? AND g.risolta = 0 ORDER BY g.file_id LIMIT ? OFFSET ?",
        casi.SEGNALAZIONI[casi.STESSO_FILE], quante, da)]
    cartelle: dict[int, list[str]] = {}
    for riga in tutti(connessione,
                      "SELECT file_id, percorso FROM percorsi WHERE file_id IN "
                      "(SELECT value FROM json_each(?)) ORDER BY file_id, id",
                      json.dumps([riga["file_id"] for riga in righe])):
        cartelle.setdefault(riga["file_id"], []).append(_cartella_di(riga["percorso"]))
    for riga in righe:
        riga["cartelle"] = cartelle.get(riga["file_id"], [])
    return righe


def _messi_uno_per_uno(connessione, da: int, quante: int) -> list[dict]:
    righe = [
        {"scatto_id": riga["scatto_id"],
         "nome": riga["nome"] or f"scatto {riga['scatto_id']}",
         "perche": perche_saltato(riga["dettaglio"] or "")}
        for riga in segnalazioni.non_si_aprono(connessione, da + quante)[da:]
    ]
    principali = _principali(connessione, [riga["scatto_id"] for riga in righe if riga["scatto_id"]])
    for riga in righe:
        riga["file_id"] = principali.get(riga["scatto_id"])
        riga["inizio_di"] = inizi.sano_che_lo_contiene(connessione, riga["scatto_id"])
        riga["gemello_di"] = (None if riga["inizio_di"]
                              else inizi.gemello_probabile(connessione, riga["scatto_id"]))
    return righe


def _voci(connessione, caso: str, da: int, quante: int) -> list[dict]:
    if caso in casi.DA_SCEGLIERE:
        voci = casi.pagina_di_scatti(connessione, caso, da, quante)
        for voce in voci:
            voce["giorno"] = (scatti.giorno_a_parole(str(voce["data_locale"])[:10])
                              if caso == casi.DATA_INDOVINATA else "")
        return voci
    if caso == casi.STESSO_FILE:
        return _in_piu_cartelle(connessione, da, quante)
    if caso == casi.MESSI_DA_PARTE:
        return _messi_uno_per_uno(connessione, da, quante)
    if caso == casi.NON_IMPORTATI:
        righe = tutti(connessione,
                      "SELECT * FROM non_importati ORDER BY tentato_il DESC LIMIT 200")
        return [{"id": riga["id"], "nome": Path(riga["percorso"]).name,
                 "dettaglio": riga["dettaglio"]} for riga in righe[da:da + quante]]
    if caso == casi.NON_TROVATI:
        return [{"nome": riga["nome"], "file_id": riga["id"], "scatto_id": riga["scatto_id"]}
                for riga in file_media.non_trovati(connessione)[da:da + quante]]
    if caso == casi.ROVINATI:
        return salute_file.da_riparare(connessione)[da:da + quante]
    return [dict(riga) for riga in tutti(
        connessione,
        "SELECT g.dettaglio, g.file_id, f.scatto_id FROM segnalazioni g "
        "LEFT JOIN file_media f ON f.id = g.file_id "
        "WHERE g.tipo = ? AND g.risolta = 0 ORDER BY g.id LIMIT ? OFFSET ?",
        casi.SEGNALAZIONI[casi.COPPIE], quante, da)]


def pezzo_di_elenco(connessione, caso: str, da: int) -> dict:
    quante = MESSI_PER_VOLTA if caso == casi.MESSI_DA_PARTE else PER_VOLTA
    quanti = casi.quanti(connessione, caso)
    if caso == casi.NON_IMPORTATI:
        quanti = min(quanti, NON_IMPORTATI_AL_MASSIMO)
    return {"caso": caso, "voci": _voci(connessione, caso, da, quante), "da": da, "quanti": quanti,
            "prossimo": da + quante if da + quante < quanti else None}
