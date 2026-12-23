from __future__ import annotations


from officina.web import vista

IN_LETTERE = ("nessuno", "uno", "due", "tre", "quattro", "cinque", "sei", "sette",
              "otto", "nove", "dieci", "undici", "dodici")


def in_lettere(quanti: int) -> str:
    return IN_LETTERE[quanti] if 0 <= quanti < len(IN_LETTERE) else vista.numero_a_parole(quanti)


def _numero(numeri: list, voce: str) -> int:
    for nome, valore in numeri:
        if nome == voce and isinstance(valore, int):
            return valore
    return 0


def da_sistemare(salute: dict) -> list[dict]:
    fuori: list[dict] = []
    mancano = [modello for modello in salute["modelli"] if not modello["in_casa"]]
    scaricamento = salute["scaricamento"]
    if scaricamento.get("guasto"):
        fuori.append({
            "titolo": "Lo scaricamento dei modelli si è fermato",
            "testo": scaricamento["guasto"],
            "azione": {"nome": "Riprova", "modulo": "/modelli/scarica-quel-che-manca"},
            "dove": "modelli",
            "grave": True,
        })
    elif mancano and not scaricamento.get("sta_lavorando"):
        nomi = ", ".join(modello["titolo"] for modello in mancano[:3])
        if len(mancano) > 3:
            nomi += f" e altri {in_lettere(len(mancano) - 3)}"
        fuori.append({
            "titolo": (f"«{mancano[0]['titolo']}» non è in casa" if len(mancano) == 1
                       else f"{in_lettere(len(mancano)).capitalize()} modelli non sono in casa"),
            "testo": (f"Senza, {mancano[0]['a_cosa_serve']} non funziona." if len(mancano) == 1
                      else f"Mancano {nomi}. Il resto del programma va lo stesso."),
            "azione": {"nome": "Scarica quello che manca", "modulo": "/modelli/scarica-quel-che-manca"},
            "dove": "modelli",
            "grave": True,
        })
    attesa = salute.get("permessi_in_attesa") or []
    if attesa:
        elenco = attesa[0] if len(attesa) == 1 else ", ".join(attesa[:-1]) + " e " + attesa[-1]
        fuori.append({
            "titolo": "Le funzioni dei corpi aspettano un permesso",
            "testo": (f"Hugging Face non ha ancora dato il permesso per {elenco}. Accetta le "
                      "condizioni sulla sua pagina: a ogni avvio riprovo da solo."),
            "azione": None,
            "dove": "modelli",
            "grave": False,
        })
    persi = _numero(salute["numeri"], "File non trovati sul disco")
    if persi:
        fuori.append({
            "titolo": (f"{vista.numero_a_parole(persi)} file non si trovano più sul disco"
                       if persi > 1 else "Un file non si trova più sul disco"),
            "testo": "Le etichette restano. Se hai spostato una cartella, il programma li ritrova da solo quando la ricolleghi.",
            "azione": {"nome": "Guarda quali", "dove": "/sistemare#non-trovati"},
            "dove": "archivio",
        })
    rovinati = _numero(salute["numeri"], "File rovinati")
    if rovinati:
        fuori.append({
            "titolo": (f"{vista.numero_a_parole(rovinati)} file si sono rovinati da soli"
                       if rovinati > 1 else "Un file si è rovinato da solo"),
            "testo": ("Il contenuto non è più quello di quando l'hai importato, ma nessuno "
                      "l'ha modificato: succede quando un disco invecchia. Se c'è un doppione "
                      "sano, il programma lo rimette com'era."),
            "azione": {"nome": "Guarda quali", "dove": "/sistemare#rovinati"},
            "dove": "archivio",
            "grave": True,
        })
    if not salute["copie"]:
        fuori.append({
            "titolo": "Non c'è ancora nessuna copia dell'archivio",
            "testo": "Se ne fa una a ogni chiusura; intanto puoi farne una adesso.",
            "azione": {"nome": "Falla adesso", "modulo": "/impostazioni/copia"},
            "dove": "archivio",
        })
    for voce, valore, nota in salute["capacita"]:
        if not valore and voce != "Scrive i WebP":
            fuori.append({
                "titolo": f"Questa macchina non {voce[0].lower() + voce[1:]}",
                "testo": nota[0].upper() + nota[1:] + ".",
                "azione": None,
                "dove": "modelli",
            })
    return fuori


def semaforo(problemi: list) -> dict:
    gravi = [problema for problema in problemi if problema.get("grave")]
    if gravi:
        altri = len(problemi) - 1
        coda = ("" if not altri else ", e un'altra cosa" if altri == 1
                else f", e altre {in_lettere(altri)} cose")
        return {"colore": "rosso", "parola": "Qualcosa non va",
                "testo": gravi[0]["titolo"] + coda + "."}
    if problemi:
        return {"colore": "giallo", "parola": "Quasi tutto bene",
                "testo": (problemi[0]["titolo"] + "." if len(problemi) == 1
                          else f"{in_lettere(len(problemi)).capitalize()} cose piccole da sistemare.")}
    return {"colore": "verde", "parola": "Tutto bene", "testo": "Non c'è niente da sistemare."}
