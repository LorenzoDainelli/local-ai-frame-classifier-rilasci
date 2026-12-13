from __future__ import annotations

import json
from dataclasses import dataclass

MODIFICATORI = ("Ctrl", "Alt", "Shift")
MOUSE_INDIETRO = "Mouse4"
MOUSE_AVANTI = "Mouse5"
QUANTI_PER_COMANDO = 4
TASTO_PIU_LUNGO = 24

ZONE: dict[str, str] = {
    "ovunque": "Da ogni pagina",
    "galleria": "Galleria",
    "scatto": "Scatto aperto",
    "etichetta": "Etichettatura",
    "sagome": "Sagome",
    "ritocco": "Ritocco di una foto",
    "ritocco_video": "Ritocco di un video",
    "taglia": "Taglia video",
    "pacchetto": "Scatti del pacchetto",
    "albero": "Albero",
    "luoghi": "Luoghi",
    "tempo": "Linea del tempo",
    "rivedi": "Revisione del miglioramento e dei ritocchi",
    "sfida": "Sfida alla cieca",
    "gare": "Gare del Banco prove",
    "banco": "Banco della misura",
}

RISERVATI_OVUNQUE = frozenset({"Escape"})


@dataclass(frozen=True)
class Comando:
    id: str
    zona: str
    nome: str
    tasti: tuple[str, ...]
    fisso: bool = False


def _c(id_: str, nome: str, *tasti: str, fisso: bool = False) -> Comando:
    return Comando(id_, id_.split(".", 1)[0], nome, tuple(tasti), fisso)


COMANDI: tuple[Comando, ...] = (
    _c("ovunque.chiudi", "Chiude quello che è aperto o torna indietro", "Escape", fisso=True),
    _c("ovunque.cerca", "Va alla casella della ricerca a parole", "/"),
    _c("ovunque.albero_cose", "Apre l'albero sulle cose", "A"),
    _c("ovunque.albero_persone", "Apre l'albero sulle persone", "P"),
    _c("ovunque.albero_luoghi", "Apre l'albero sui luoghi", "L"),
    _c("ovunque.albero_oggetti", "Apre l'albero sugli oggetti", "O"),

    _c("galleria.anteprima", "Ingrandisce senza perdere il posto", "Space"),
    _c("galleria.tutti", "Seleziona tutti quelli caricati", "Ctrl+A"),
    _c("galleria.frecce", "Si sposta fra gli scatti", "ArrowLeft", "ArrowRight", "ArrowUp",
       "ArrowDown", fisso=True),

    _c("scatto.nodi", "Apre e chiude i nodi dello scatto", "N"),

    _c("etichetta.cerca", "Va al campo dove si cerca o si crea un nodo", "Ctrl+F", "/"),
    _c("etichetta.annulla", "Annulla l'ultima etichetta", "Ctrl+Z"),
    _c("etichetta.copia", "Copia i nodi dello scatto", "Ctrl+C"),
    _c("etichetta.incolla", "Incolla i nodi copiati", "Ctrl+V"),
    _c("etichetta.dopo", "Scatto dopo", "ArrowRight"),
    _c("etichetta.prima", "Scatto prima", "ArrowLeft"),
    _c("etichetta.giu", "Nodo sotto nell'elenco", "ArrowDown"),
    _c("etichetta.su", "Nodo sopra nell'elenco", "ArrowUp"),
    _c("etichetta.apri_ramo", "Apre il ramo del nodo evidenziato", "Tab"),
    _c("etichetta.scegli", "Mette o toglie il nodo evidenziato", "Enter"),
    _c("etichetta.video", "Fa partire o ferma il video", "Space"),
    _c("etichetta.parte_cose", "Passa alle cose", "Q"),
    _c("etichetta.parte_persone", "Passa alle persone", "W"),
    _c("etichetta.parte_luoghi", "Passa ai luoghi", "E"),
    _c("etichetta.parte_oggetti", "Passa agli oggetti", "R"),
    _c("etichetta.nessuna_persona", "Nessuna persona", "N"),
    _c("etichetta.non_so_dove", "Non so dove", "?"),
    _c("etichetta.cuore", "Cuore: fra i preferiti", "C"),
    _c("etichetta.stella", "Lo mette da parte", "M"),
    _c("etichetta.live", "Accende e spegne la live photo", "F"),
    _c("etichetta.sagome", "Apre sagome e parole", "I"),
    _c("etichetta.numeri", "Mette o toglie il nodo con quel numero", "1", "2", "3", "4", "5",
       "6", "7", "8", "9", fisso=True),
    _c("etichetta.corpo_no", "Al corpo proposto: non è lui", "Delete", fisso=True),

    _c("sagome.salva", "Salva la sagoma", "Enter"),
    _c("sagome.annulla", "Annulla l'ultimo gesto", "Ctrl+Z"),
    _c("sagome.prima", "Fotogramma prima", "ArrowLeft", MOUSE_INDIETRO),
    _c("sagome.dopo", "Fotogramma dopo", "ArrowRight", MOUSE_AVANTI),
    _c("sagome.pennello_meno", "Pennello più piccolo", "["),
    _c("sagome.pennello_piu", "Pennello più grande", "]"),
    _c("sagome.clic", "Strumento clic", "C"),
    _c("sagome.pennello", "Strumento pennello", "B"),
    _c("sagome.gomma", "Strumento gomma", "E"),
    _c("sagome.contorno", "Strumento contorno", "L"),
    _c("sagome.non_ce", "Qui non c'è: la sagoma sparisce e l'IA lo impara", "X"),
    _c("sagome.controllo", "Accende e spegne il controllo veloce", "V"),
    _c("sagome.buona", "Nel controllo veloce: buona", "S"),
    _c("sagome.non_buona", "Nel controllo veloce: non buona", "N"),
    _c("sagome.prossimo", "Nel controllo veloce: prossimo da controllare", "ArrowDown"),
    _c("sagome.precedente", "Nel controllo veloce: quello prima", "ArrowUp"),

    _c("ritocco.annulla", "Annulla l'ultimo gesto", "Ctrl+Z"),
    _c("ritocco.vedi_sotto", "Tenuto: mostra la foto senza ritocco", "Space"),
    _c("ritocco.finisci", "Finisce la cosa che stai togliendo", "Enter"),
    _c("ritocco.clic", "Strumento clic", "C"),
    _c("ritocco.pennello", "Strumento pennello", "P"),
    _c("ritocco.gomma", "Strumento gomma", "G"),

    _c("ritocco_video.vedi_sotto", "Tenuto: mostra il video senza ritocco", "Space"),
    _c("ritocco_video.prima", "Fotogramma prima", "ArrowLeft", MOUSE_INDIETRO),
    _c("ritocco_video.dopo", "Fotogramma dopo", "ArrowRight", MOUSE_AVANTI),
    _c("ritocco_video.prima_10", "Dieci fotogrammi prima", "Shift+ArrowLeft"),
    _c("ritocco_video.dopo_10", "Dieci fotogrammi dopo", "Shift+ArrowRight"),
    _c("ritocco_video.inizio", "Primo fotogramma", "Home"),
    _c("ritocco_video.fine", "Ultimo fotogramma", "End"),
    _c("ritocco_video.gira", "Fa partire o ferma il video", "K"),
    _c("ritocco_video.finisci", "Finisce la parte che stai togliendo", "Enter"),

    _c("taglia.annulla", "Annulla l'ultima mossa", "Ctrl+Z"),
    _c("taglia.rifai", "Rifà la mossa annullata", "Ctrl+Y", "Ctrl+Shift+Z"),
    _c("taglia.gira", "Fa partire o ferma il video", "Space"),
    _c("taglia.inizio", "Mette l'inizio del pezzo qui", "I"),
    _c("taglia.fine", "Mette la fine del pezzo qui", "O"),
    _c("taglia.ferma", "Ferma", "K"),
    _c("taglia.avanti", "Va avanti, più veloce a ogni colpo", "L"),
    _c("taglia.indietro", "Va indietro, più veloce a ogni colpo", "J"),
    _c("taglia.salta_dopo", "Salta avanti", "ArrowRight"),
    _c("taglia.salta_prima", "Salta indietro", "ArrowLeft"),
    _c("taglia.fotogramma_dopo", "Fotogramma dopo", "Shift+ArrowRight", MOUSE_AVANTI),
    _c("taglia.fotogramma_prima", "Fotogramma prima", "Shift+ArrowLeft", MOUSE_INDIETRO),
    _c("taglia.togli_pezzo", "Toglie il pezzo scelto", "Delete", "Backspace"),

    _c("pacchetto.annulla", "Annulla l'ultima scelta", "Ctrl+Z"),
    _c("pacchetto.salva", "Salva", "Ctrl+S"),
    _c("pacchetto.cerca", "Va alla ricerca", "/"),
    _c("pacchetto.tutti", "Sceglie o toglie tutti", "Ctrl+A"),
    _c("pacchetto.frecce", "Si sposta fra gli scatti e li sceglie", "ArrowLeft", "ArrowRight",
       "ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", "Space", "Enter",
       fisso=True),

    _c("albero.annulla", "Annulla l'ultima modifica", "Ctrl+Z"),
    _c("albero.rifai", "Rifà la modifica annullata", "Ctrl+Y", "Ctrl+Shift+Z"),
    _c("albero.cerca", "Va alla ricerca nell'albero", "/"),
    _c("albero.sposta", "Sposta il nodo scelto scrivendo dove", "S"),
    _c("albero.nuovo", "Crea un nodo dentro quello scelto", "N"),

    _c("luoghi.cerca", "Va alla ricerca dei luoghi", "/"),

    _c("tempo.sinistra", "Sposta la vista a sinistra", "ArrowLeft"),
    _c("tempo.destra", "Sposta la vista a destra", "ArrowRight"),
    _c("tempo.su", "Sposta la vista in su", "ArrowUp"),
    _c("tempo.giu", "Sposta la vista in giù", "ArrowDown"),
    _c("tempo.piu", "Ingrandisce", "+", "="),
    _c("tempo.meno", "Rimpicciolisce", "-", "_"),
    _c("tempo.tutto", "Mostra tutti i punti", "0"),

    _c("rivedi.approva", "Approva", "A"),
    _c("rivedi.rifiuta", "Rifiuta", "R"),
    _c("rivedi.dopo", "Passa alla prossima", "ArrowRight", MOUSE_AVANTI),
    _c("rivedi.prima", "Torna a quella prima", "ArrowLeft", MOUSE_INDIETRO),
    _c("rivedi.video", "Fa partire e ferma i due video insieme", "Space"),
    _c("rivedi.piu", "Ingrandisce", "+", "="),
    _c("rivedi.meno", "Rimpicciolisce", "-"),
    _c("rivedi.intera", "Torna intera", "0"),
    _c("rivedi.modo", "Tendina o affiancate", "T"),

    _c("sfida.vince_a", "Vince la versione A", "1", "A"),
    _c("sfida.vince_b", "Vince la versione B", "2", "B"),
    _c("sfida.pari", "Pari", "3"),
    _c("sfida.nessuna", "Nessuna delle due", "4"),
    _c("sfida.lente", "Mostra e nasconde la lente", "L"),
    _c("sfida.piu", "Ingrandisce", "+", "="),
    _c("sfida.meno", "Rimpicciolisce", "-"),
    _c("sfida.intera", "Torna intera", "0"),

    _c("gare.vota_a", "Vota A", "1"),
    _c("gare.vota_b", "Vota B", "2"),
    _c("gare.vota_c", "Vota C", "3"),

    _c("banco.mucchi", "Mette lo scatto nel mucchio con quel numero", "1", "2", "3", "4", "5", "6",
       "7", "8", "9", fisso=True),
    _c("banco.nessuno", "Nessuno di questi: un «no» detto", "0"),
    _c("banco.salta", "Salta: resta indeciso", "S", "Space"),
    _c("banco.dopo", "Scatto dopo", "ArrowRight", MOUSE_AVANTI),
    _c("banco.prima", "Scatto prima", "ArrowLeft", MOUSE_INDIETRO),
)

PER_ID: dict[str, Comando] = {c.id: c for c in COMANDI}

CHIAVI = {"fisso": "tasti_fisso", "portatile": "tasti_portatile"}

NOMI_DEI_TASTI: dict[str, str] = {
    "Space": "Spazio", "Enter": "Invio", "Escape": "Esc", "Delete": "Canc",
    "Backspace": "Cancella indietro", "Tab": "Tab", "Home": "Inizio", "End": "Fine",
    "PageUp": "Pagina su", "PageDown": "Pagina giù", "ArrowLeft": "←", "ArrowRight": "→",
    "ArrowUp": "↑", "ArrowDown": "↓", "Ctrl": "Ctrl", "Alt": "Alt", "Shift": "Maiusc",
    MOUSE_INDIETRO: "Mouse: tasto laterale indietro", MOUSE_AVANTI: "Mouse: tasto laterale avanti",
}


class TastoNonValido(ValueError):
    pass


def normalizza(combinazione: str) -> str:
    if not isinstance(combinazione, str) or not combinazione or len(combinazione) > 64:
        raise TastoNonValido("Questo tasto il programma non lo conosce.")
    if combinazione == "+":
        mod, tasto = [], "+"
    elif combinazione.endswith("++"):
        mod, tasto = combinazione[:-2].split("+"), "+"
    else:
        *mod, tasto = combinazione.split("+")
    if any(m not in MODIFICATORI for m in mod) or len(set(mod)) != len(mod):
        raise TastoNonValido("Questo tasto il programma non lo conosce.")
    if not tasto or len(tasto) > TASTO_PIU_LUNGO or tasto in MODIFICATORI:
        raise TastoNonValido("Serve un tasto vero, non solo Ctrl, Alt o Maiusc.")
    if len(tasto) == 1:
        if tasto.isalpha():
            tasto = tasto.upper()
        elif "Shift" in mod:
            mod.remove("Shift")
    elif not tasto.replace("Arrow", "").isalnum():
        raise TastoNonValido("Questo tasto il programma non lo conosce.")
    ordinati = [m for m in MODIFICATORI if m in mod]
    return "+".join([*ordinati, tasto])


def a_parole(combinazione: str) -> str:
    if combinazione == "+":
        return "+"
    pezzi = combinazione.split("+")
    if combinazione.endswith("++"):
        pezzi = [*combinazione[:-2].split("+"), "+"]
    return " + ".join(NOMI_DEI_TASTI.get(p, p) for p in pezzi if p)


def quale_computer(dal_portatile: bool) -> str:
    return "portatile" if dal_portatile else "fisso"


def leggi_cambiati(testo: str) -> dict[str, list[str]]:
    try:
        dati = json.loads(testo) if testo else {}
    except (TypeError, ValueError):
        return {}
    if not isinstance(dati, dict):
        return {}
    cambiati: dict[str, list[str]] = {}
    for chiave, tasti in dati.items():
        comando = PER_ID.get(chiave)
        if comando is None or comando.fisso or not isinstance(tasti, list):
            continue
        puliti: list[str] = []
        for tasto in tasti[:QUANTI_PER_COMANDO]:
            try:
                pulito = normalizza(tasto)
            except TastoNonValido:
                continue
            if pulito not in puliti:
                puliti.append(pulito)
        cambiati[chiave] = puliti
    return cambiati


def scrivi_cambiati(cambiati: dict[str, list[str]]) -> str:
    return json.dumps({k: cambiati[k] for k in sorted(cambiati)}, ensure_ascii=False,
                      separators=(",", ":"))


def tutti(cambiati: dict[str, list[str]]) -> dict[str, list[str]]:
    return {c.id: list(cambiati.get(c.id, c.tasti)) for c in COMANDI}


def si_toccano(zona_a: str, zona_b: str) -> bool:
    return zona_a == zona_b


def conflitti(id_: str, tasto: str, scelti: dict[str, list[str]]) -> list[str]:
    comando = PER_ID[id_]
    if tasto in RISERVATI_OVUNQUE:
        return ["ovunque.chiudi"]
    return [altro.id for altro in COMANDI
            if altro.id != id_ and si_toccano(comando.zona, altro.zona)
            and tasto in scelti.get(altro.id, ())]


def cambia(cambiati: dict[str, list[str]], id_: str, tasti: list[str] | None,
           togli_dagli_altri: bool = False) -> dict[str, list[str]]:
    comando = PER_ID.get(id_)
    if comando is None:
        raise TastoNonValido("Questo comando il programma non lo conosce.")
    if comando.fisso:
        raise TastoNonValido("Questo comando non si cambia.")
    nuovi = dict(cambiati)
    if tasti is None:
        tasti = list(comando.tasti)
    if len(tasti) > QUANTI_PER_COMANDO:
        raise TastoNonValido(f"Al massimo {QUANTI_PER_COMANDO} tasti per comando.")
    puliti: list[str] = []
    for tasto in tasti:
        pulito = normalizza(tasto)
        if pulito not in puliti:
            puliti.append(pulito)
    scelti = tutti(nuovi)
    for tasto in puliti:
        if tasto in RISERVATI_OVUNQUE:
            raise TastoNonValido(f"«{a_parole(tasto)}» è riservato: chiude quello che è aperto.")
        for altro in conflitti(id_, tasto, scelti):
            if PER_ID[altro].fisso or not togli_dagli_altri:
                raise TastoNonValido(
                    f"«{a_parole(tasto)}» lo usa già «{PER_ID[altro].nome}» "
                    f"in {ZONE[PER_ID[altro].zona]}.")
            nuovi[altro] = [t for t in scelti[altro] if t != tasto]
            scelti[altro] = nuovi[altro]
    if puliti == list(comando.tasti):
        nuovi.pop(id_, None)
    else:
        nuovi[id_] = puliti
    return nuovi


def per_la_pagina() -> list[dict]:
    return [{"zona": zona, "nome": nome,
             "comandi": [{"id": c.id, "nome": c.nome, "predefiniti": list(c.tasti),
                          "fisso": c.fisso} for c in COMANDI if c.zona == zona]}
            for zona, nome in ZONE.items()]
