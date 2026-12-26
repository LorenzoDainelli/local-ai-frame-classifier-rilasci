from __future__ import annotations

import json
import math
import sqlite3
import threading
import types
from collections.abc import Callable

from officina import registro
from officina.archivio.database import tutti, uno
from officina.errori import ErroreOfficina
from officina.web import (
    causa_dell_errore,
    cede_il_passo,
    esiti_tenuti,
    giudice_sagome,
    tempi_della_prova,
)

COSA = "la prova sul video"
VERSIONE = "11"
VERDETTI = "3"

VECCHIA = "vecchia"
LONTANE = "lontane"
IMPARA = "impara"
INSIEME = "insieme"
AVANTI = "avanti"
FUTURO = "futuro"
LONTANE_FUTURO = "lontane_futuro"
CORRETTO = "corretto"
TRE = "tre"
PRUDENTE = "prudente"
DENTRO = "prudente_dentro"
DUE_LATI = "due_lati"
MODI = (VECCHIA, LONTANE, IMPARA, INSIEME, AVANTI, FUTURO, LONTANE_FUTURO, PRUDENTE,
        DENTRO)
SEMPRE = (VECCHIA, LONTANE, AVANTI, FUTURO, LONTANE_FUTURO, PRUDENTE, DENTRO)
CON_IL_DOVE = (LONTANE_FUTURO, PRUDENTE, DENTRO)
CON_IL_MANCA = (PRUDENTE, DENTRO)
PRUDENZE = (0.0, 2.0, 4.0)
PRUDENZA_DENTRO = 2.0
GUIDA_CONTRO_OGGI = ("5", "6", "7", "8", "9", "10", VERSIONE)
MISURE = {DUE_LATI: (VECCHIA, AVANTI), FUTURO: (FUTURO, VECCHIA),
          LONTANE_FUTURO: (LONTANE_FUTURO, VECCHIA),
          "insieme_e_lontane": (LONTANE_FUTURO, LONTANE),
          "insieme_e_futuro": (LONTANE_FUTURO, FUTURO),
          CORRETTO: (CORRETTO, VECCHIA), TRE: (TRE, VECCHIA),
          "tre_e_due": (TRE, LONTANE_FUTURO),
          PRUDENTE: (PRUDENTE, VECCHIA), "prudente_e_due": (PRUDENTE, LONTANE_FUTURO),
          DENTRO: (DENTRO, VECCHIA), "dentro_e_due": (DENTRO, LONTANE_FUTURO),
          "dentro_e_fuori": (DENTRO, PRUDENTE)}
NUOVE = (LONTANE, IMPARA)
GRUPPI = ("totale", "difficili", "vicine", "lontane")
CHIAVI = ("con", "iou", "trovati", "persi", "senza", "inventati", "troppo", "manca")
SOGLIE = (1.0, 2.0, 4.0)
INGRANDIMENTO_DI_SAM = 4
VICINO = 1.0
MEDIO = 3.0
POSTI = ("bordo", "medio", "lontano", "staccati", "sopra", "sotto", "sinistra", "destra")
ESITI = f"sagome_prova_sul_video:v{VERDETTI}:esiti"
FILA = "sagome_prova_sul_video:fila"

NIENTE_DA_PROVARE = ("Per questa prova servono almeno 2 sagome tue nello stesso video, "
                     "disegnate o segnate Buona.")
VIDEO_NON_PRONTO = "Il video non si è preparato."
STA_FERMANDO = "La prova si sta fermando: riprova fra un momento."
GUASTI_DI_UNA_PROVA = (ArithmeticError, AttributeError, LookupError, OSError, RuntimeError,
                       sqlite3.Error, TypeError, ValueError)


def _cause(cause) -> str:
    if not isinstance(cause, dict):
        return ""
    return (f" (buie {cause.get('buia', 0)} · mosse {cause.get('mossa', 0)} · "
            f"piccole {cause.get('piccola', 0)})")


def minimo_video() -> int:
    from officina.corpi import oggetti_imparati as imp

    return imp.MINIMO_VIDEO


def chiave_del_video(cosa: str, file_id: int) -> str:
    return f"sagome_{cosa}:v{VERDETTI}:{int(file_id)}"


def chiave_generale(cosa: str) -> str:
    return f"sagome_{cosa}:v{VERDETTI}"


def chiave_dei_video(cosa: str) -> str:
    return f"sagome_{cosa}:v{VERDETTI}:video"


def ogni_quanti() -> int:
    from officina.ritocco import memoria_lunga

    return 4 * memoria_lunga.FINESTRA


def lontana(distanza: int) -> bool:
    from officina.ritocco import memoria_lunga

    return distanza > memoria_lunga.FINESTRA


def _json(archivio, chiave: str) -> dict:
    testo = archivio.impostazione(chiave)
    if not testo:
        return {}
    try:
        letto = json.loads(testo)
    except (TypeError, ValueError):
        return {}
    return letto if isinstance(letto, dict) else {}


def acceso(archivio, cosa: str, file_id: int | None) -> bool:
    if file_id is not None:
        qui = archivio.impostazione(chiave_del_video(cosa, file_id))
        if qui in ("1", "0"):
            return qui == "1"
    return archivio.impostazione(chiave_generale(cosa)) == "1"


def in_generale(verdetti: dict) -> bool:
    vinti = sum(1 for valore in verdetti.values() if valore)
    return vinti >= minimo_video() and all(verdetti.values())


def ricorda(archivio, cosa: str, file_id: int, vinto: bool) -> None:
    archivio.imposta(chiave_del_video(cosa, file_id), "1" if vinto else "0")
    verdetti = _json(archivio, chiave_dei_video(cosa))
    verdetti[str(int(file_id))] = bool(vinto)
    archivio.imposta(chiave_dei_video(cosa), json.dumps(verdetti, sort_keys=True))
    archivio.imposta(chiave_generale(cosa), "1" if in_generale(verdetti) else "0")


def spec_dell_oggetto(connessione, oggetto_id: int, carta) -> dict | None:
    from officina.corpi import imparate
    from officina.corpi import oggetti_imparati as imp

    imparato = imp.accesi(connessione, carta.nome, carta.versione,
                          getattr(carta, "dimensione", None)).get(int(oggetto_id))
    if imparato is None:
        return None
    return {"pesi": imparate.in_byte(imparato.modello), "soglia": float(imparato.soglia),
            "larga": float(imparato.larga), "alta": float(imparato.alta)}


def parte_del_nodo(connessione, nodo_id: int) -> int | None:
    riga = uno(connessione, "SELECT id FROM parti_del_corpo WHERE nodo_id = ? ORDER BY id",
               int(nodo_id))
    return int(riga["id"]) if riga else None


def spec_della_parte(connessione, nodo_id: int, carta) -> dict | None:
    from officina.corpi import imparate

    parte_id = parte_del_nodo(connessione, nodo_id)
    if parte_id is None:
        return None
    for imparata in imparate.imparate(connessione, carta.nome, carta.versione):
        if imparata.parte_id == parte_id:
            return {"pesi": imparate.in_byte(imparata.modello), "soglia": float(imparata.soglia)}
    return None


def opzioni(archivio, file_id: int, nodi: dict) -> dict:
    from officina.apprendimento import proposte
    from officina.descrittori import scheda
    from officina.modello import sagome as magazzino
    from officina.ritocco import memoria_lunga

    lontane = acceso(archivio, LONTANE, file_id)
    impara = acceso(archivio, IMPARA, file_id)
    if not lontane and not impara:
        return {}
    with archivio.lettura() as connessione:
        nome, _ = proposte.scegli_descrittore(connessione)
    if not nome:
        return {}
    carta = scheda(nome)
    imparati: dict = {}
    if impara:
        with archivio.scrittura() as connessione:
            for chi, nodo in nodi.items():
                if magazzino.e_un_oggetto(nodo):
                    voce = spec_dell_oggetto(connessione, -int(nodo), carta)
                else:
                    voce = spec_della_parte(connessione, int(nodo), carta)
                if voce is not None:
                    imparati[chi] = voce
    if not lontane and not imparati:
        return {}
    fuori: dict = {memoria_lunga.DESCRITTORE: nome}
    if lontane:
        fuori[memoria_lunga.LONTANE] = True
    if imparati:
        fuori[memoria_lunga.IMPARATI] = imparati
    return fuori


def con_tutte_le_tue(opzioni_: dict) -> bool:
    from officina.ritocco import memoria_lunga

    return bool(opzioni_.get(memoria_lunga.LONTANE))


def nascondi(risposte: list[int], ogni: int | None = None) -> tuple[list[int], list[int]]:
    passo = ogni_quanti() if ogni is None else int(ogni)
    tenute: list[int] = []
    nascoste: list[int] = []
    for fotogramma in sorted({int(f) for f in risposte}):
        if not tenute or fotogramma - tenute[-1] >= passo:
            tenute.append(fotogramma)
        else:
            nascoste.append(fotogramma)
    return tenute, nascoste


def distanza(fotogramma: int, tenute: dict[int, bytes]) -> int | None:
    vicine = [abs(int(fotogramma) - f) for f, dati in tenute.items() if dati]
    return min(vicine) if vicine else None


def tratti_per(tenute: dict[int, bytes], nascoste: list[int], quanti: int) -> list:
    from officina.ritocco import segui

    con_maschera = {f: dati for f, dati in tenute.items() if dati}
    if not con_maschera:
        return []
    regioni = segui.regioni(con_maschera, quanti)
    ancore = {f: {"manuale": True, "maschera": dati} for f, dati in con_maschera.items()}
    estremi: dict[tuple[int, bool], int] = {}
    for nascosta in nascoste:
        regione = next((r for r in regioni if r.inizio <= nascosta <= r.fine), None)
        if regione is None or nascosta == regione.da:
            continue
        indietro = nascosta < regione.da
        chiave = (regione.da, indietro)
        prima = estremi.get(chiave)
        estremi[chiave] = nascosta if prima is None else (
            min(prima, nascosta) if indietro else max(prima, nascosta))
    fuori = []
    for (da, indietro), fin_dove in sorted(estremi.items()):
        inizio, fine = (fin_dove, da - 1) if indietro else (da + 1, fin_dove)
        fuori.append(segui.Tratto(da, inizio, fine, segui.scegli_guide(ancore, da, indietro)))
    return fuori


def tratti_in_avanti(tenute: dict[int, bytes], nascoste: list[int], quanti: int) -> list:
    from officina.ritocco import segui

    ancore = {f: ({"id": f, "manuale": True, "maschera": dati} if dati else {"assente": True})
              for f, dati in tenute.items()}
    fuori = []
    for tratto in segui.piano(ancore, {}, quanti, blocco=None).tratti:
        dentro = [f for f in nascoste if tratto.inizio <= f <= tratto.fine]
        if not dentro:
            continue
        inizio, fine = ((min(dentro), tratto.fine) if tratto.fine < tratto.da
                        else (tratto.inizio, max(dentro)))
        fuori.append(segui.Tratto(tratto.da, inizio, fine, tratto.guide))
    return fuori


def per_partenza(tratti: list) -> dict[int, list]:
    fuori: dict[int, list] = {}
    for tratto in tratti:
        fuori.setdefault(int(tratto.da), []).append(tratto)
    return fuori


def _dentro(tratti: list, letti: list[int]) -> list[int]:
    return [f for f in letti if any(t.inizio <= f <= t.fine for t in tratti)]


def quanti_insieme(tenute: int) -> int:
    from officina.miglioria import ram
    from officina.ritocco import visti

    return visti.quanti_ci_stanno(ram.libera()) - int(tenute)


def in_giri(percorsi: dict[str, list], quanti: int) -> list[dict[str, list]]:
    estremi: dict[int, tuple[int, int]] = {}
    for tratti in percorsi.values():
        for t in tratti:
            prima, dopo = estremi.get(t.da, (t.da, t.da))
            estremi[t.da] = (min(prima, t.inizio), max(dopo, t.fine))
    gruppi_: list[set[int]] = []
    inizio = fine = 0
    for da in sorted(estremi):
        prima, dopo = estremi[da]
        if gruppi_ and (quanti <= 0 or max(fine, dopo) - min(inizio, prima) < quanti):
            gruppi_[-1].add(da)
            inizio, fine = min(inizio, prima), max(fine, dopo)
        else:
            gruppi_.append({da})
            inizio, fine = prima, dopo
    giri = [{modo: suoi for modo, tratti in percorsi.items()
             if (suoi := [t for t in tratti if t.da in gruppo])} for gruppo in gruppi_]
    return [giro for giro in giri if giro]


def esito(giusta: bytes | None, trovata: bytes | None) -> dict:
    from officina.corpi import oggetti_imparati as imp

    if not giusta:
        return {"c_e": False, "inventato": bool(trovata)}
    if not trovata:
        return {"c_e": True, "iou": 0.0, "trovato": False, "troppo": 0.0, "manca": 1.0}
    griglia_giusta = imp.griglia_della_sagoma(giusta)
    griglia_trovata = imp.griglia_della_sagoma(trovata)
    iou = imp.sovrapposizione(griglia_giusta, griglia_trovata)
    troppo, manca = imp.di_troppo_e_manca(griglia_giusta, griglia_trovata)
    return {"c_e": True, "iou": round(iou, 4), "trovato": iou >= imp.STESSO_OGGETTO,
            "troppo": round(troppo, 4), "manca": round(manca, 4)}


def quadretti_di_sam() -> int:
    from officina.ritocco import memoria_lunga

    return memoria_lunga.LATO_DI_SAM // memoria_lunga.PASSO_DI_SAM * INGRANDIMENTO_DI_SAM


def _sulla_stessa_tela(giusta: bytes, trovata: bytes):
    from officina.descrittori import vettori
    from officina.ritocco import maschere

    numpy = vettori.numpy_o_spiega()
    vera, vista = maschere.apri(giusta), maschere.apri(trovata)
    if vera is None or vista is None or not vera.maschera.any():
        return None
    larghezza = max(vera.larghezza, vista.larghezza)
    altezza = max(vera.altezza, vista.altezza)
    vera = maschere.per_misura(vera, larghezza, altezza)
    vista = maschere.per_misura(vista, larghezza, altezza)
    pezzi = (vera, vista)
    x0 = min(pezzo.x for pezzo in pezzi)
    y0 = min(pezzo.y for pezzo in pezzi)
    x1 = max(pezzo.x + pezzo.maschera.shape[1] for pezzo in pezzi)
    y1 = max(pezzo.y + pezzo.maschera.shape[0] for pezzo in pezzi)
    tele = []
    for pezzo in pezzi:
        tela = numpy.zeros((y1 - y0, x1 - x0), dtype=bool)
        alta, larga = pezzo.maschera.shape
        tela[pezzo.y - y0:pezzo.y - y0 + alta, pezzo.x - x0:pezzo.x - x0 + larga] = pezzo.maschera
        tele.append(tela)
    return tele[0], tele[1], larghezza, altezza


def dove_sta_il_troppo(giusta: bytes | None, trovata: bytes | None) -> dict | None:
    import cv2

    from officina.descrittori import vettori

    if not giusta or not trovata:
        return None
    tele = _sulla_stessa_tela(giusta, trovata)
    if tele is None:
        return None
    numpy = vettori.numpy_o_spiega()
    vera, vista, larghezza, altezza = tele
    di_piu = vista & ~vera
    fuori = {"giusti": int(vera.sum()), "troppo": int(di_piu.sum()),
             **{posto: 0 for posto in POSTI}}
    if not fuori["troppo"]:
        return fuori
    _distanze, etichette = cv2.distanceTransformWithLabels(
        (~vera).astype(numpy.uint8), cv2.DIST_L2, cv2.DIST_MASK_5,
        labelType=cv2.DIST_LABEL_PIXEL)
    righe_vere, colonne_vere = numpy.nonzero(vera)
    etichette_vere = etichette[righe_vere, colonne_vere]
    riga_di = numpy.zeros(int(etichette.max()) + 1, dtype=numpy.int64)
    colonna_di = numpy.zeros_like(riga_di)
    riga_di[etichette_vere] = righe_vere
    colonna_di[etichette_vere] = colonne_vere
    righe, colonne = numpy.nonzero(di_piu)
    vicina = etichette[righe, colonne]
    quadretti = quadretti_di_sam()
    giu = (righe - riga_di[vicina]) / (altezza / quadretti)
    destra = (colonne - colonna_di[vicina]) / (larghezza / quadretti)
    quanto = numpy.hypot(giu, destra)
    verticale = numpy.abs(giu) >= numpy.abs(destra)
    _quanti, pezzi = cv2.connectedComponents(vista.astype(numpy.uint8), connectivity=8)
    toccano = numpy.zeros(int(pezzi.max()) + 1, dtype=bool)
    toccano[numpy.unique(pezzi[vera & vista])] = True
    fuori.update(
        bordo=int((quanto <= VICINO).sum()),
        medio=int(((quanto > VICINO) & (quanto <= MEDIO)).sum()),
        lontano=int((quanto > MEDIO).sum()),
        staccati=int((~toccano[pezzi[righe, colonne]]).sum()),
        sopra=int((verticale & (giu < 0)).sum()),
        sotto=int((verticale & (giu > 0)).sum()),
        sinistra=int((~verticale & (destra < 0)).sum()),
        destra=int((~verticale & (destra > 0)).sum()))
    return fuori


def somma_il_dove(quadri: list, dove_per_posto: dict[int, dict]) -> dict:
    fuori = {}
    for nome, scelti in gruppi():
        somme = {"fotogrammi": 0, "giusti": 0, "troppo": 0, **{posto: 0 for posto in POSTI}}
        for posto, dove in dove_per_posto.items():
            if not scelti(quadri[posto]):
                continue
            somme["fotogrammi"] += 1
            for chiave in somme:
                if chiave != "fotogrammi":
                    somme[chiave] += int(dove[chiave])
        troppo = somme["troppo"]
        fuori[nome] = {
            "fotogrammi": somme["fotogrammi"],
            "pieno": round(troppo / somme["giusti"], 4) if somme["giusti"] else None,
            **{posto: round(somme[posto] / troppo, 4) if troppo else None for posto in POSTI}}
    return fuori


def conta_le_soglie(quadri: list, vecchia: dict[int, dict],
                    esiti_per_soglia: dict[float, dict[int, dict]]) -> dict:
    from officina.corpi import oggetti_imparati as imp

    fuori = {}
    for soglia, esiti_ in esiti_per_soglia.items():
        conti = imp.conta(quadri, vecchia, esiti_, gruppi())
        fuori[f"{soglia:g}"] = {gruppo: {**conto["imparato"], "meglio": conto["meglio"],
                                         "peggio": conto["peggio"]}
                                for gruppo, conto in conti.items()}
    return fuori


def gruppi():
    from officina.corpi import oggetti_imparati as imp

    return (*imp.GRUPPI,
            ("vicine", lambda quadro: not lontana(quadro.distanza)),
            ("lontane", lambda quadro: lontana(quadro.distanza)))


def decidi(conti: dict) -> tuple[bool, str]:
    from officina.corpi import oggetti_imparati as imp

    if not conti["totale"]["parola"]["con"]:
        return False, "niente_da_provare"
    if not conti["difficili"]["parola"]["con"]:
        return False, "nessun_difficile"
    if not conti["lontane"]["parola"]["con"]:
        return False, "nessuna_lontana"
    for gruppo, motivo in (("totale", "non_batte_sul_totale"),
                           ("difficili", "non_batte_sui_difficili"),
                           ("lontane", "non_batte_sulle_lontane")):
        if not imp.batte(conti[gruppo], anche_troppo=True):
            return False, motivo
    return True, "batte"


def conta(quadri: list, esiti_per_modo: dict[str, dict[int, dict]]) -> dict:
    from officina.corpi import oggetti_imparati as imp

    vecchia = esiti_per_modo.get(VECCHIA) or {}
    fuori = {}
    for modo in (LONTANE, IMPARA, INSIEME):
        nuova = esiti_per_modo.get(modo)
        if nuova is None:
            continue
        conti = imp.conta(quadri, vecchia, nuova, gruppi())
        vinto, motivo = decidi(conti)
        fuori[modo] = {"conti": conti, "vinto": vinto, "motivo": motivo}
    return fuori


def misura(quadri: list, esiti_per_modo: dict[str, dict[int, dict]]) -> dict:
    from officina.corpi import oggetti_imparati as imp

    fuori = {}
    for cosa, (modo, contro) in MISURE.items():
        nuova, base = esiti_per_modo.get(modo), esiti_per_modo.get(contro)
        if nuova is None or base is None:
            continue
        conti = imp.conta(quadri, base, nuova, gruppi())
        vinto, motivo = decidi(conti)
        fuori[cosa] = {"conti": conti, "vinto": vinto, "motivo": motivo}
    return fuori


def scegli_chi_accendere(risultati: dict) -> dict[str, bool]:
    scelte = {cosa: bool((risultati.get(cosa) or {}).get("vinto")) for cosa in NUOVE}
    insieme = risultati.get(INSIEME)
    if all(scelte.values()) and insieme is not None and not insieme.get("vinto"):
        migliore = max(NUOVE, key=lambda cosa: (
            risultati[cosa]["conti"]["totale"]["imparato"]["iou"] or 0.0,
            cosa == LONTANE))
        scelte = {cosa: cosa == migliore for cosa in NUOVE}
    return scelte


def _quante_risposte(connessione) -> dict[tuple[int, int], int]:
    from officina.modello import sagome as magazzino

    conti: dict[tuple[int, int], int] = {}
    for riga in tutti(
            connessione,
            "SELECT file_id, chiave, come, origine_id IS NULL AS sua, COUNT(*) AS quante "
            "FROM sagome WHERE fotogramma >= 0 AND buona = 1 AND (origine_id IS NULL "
            "OR (come = ? AND controllata = 1)) GROUP BY file_id, chiave, come, sua",
            magazzino.SEGUITA):
        if riga["sua"] and riga["come"] not in magazzino.FATTE_DALL_UTENTE:
            continue
        posto = (int(riga["file_id"]), int(riga["chiave"]))
        conti[posto] = conti.get(posto, 0) + int(riga["quante"])
    return conti


def da_provare(connessione) -> list[dict]:
    from officina.modello import sagome as magazzino

    righe = [{"file_id": f, "chiave": c, "quante": q}
             for (f, c), q in sorted(_quante_risposte(connessione).items())
             if q >= 2]
    fuori = []
    for numero, riga in enumerate(righe, start=1):
        chiave = int(riga["chiave"])
        if magazzino.e_un_oggetto(chiave):
            nome = uno(connessione, "SELECT nome FROM oggetti WHERE id = ?", -chiave)
        else:
            nome = uno(connessione, "SELECT nome FROM nodi WHERE id = ?", chiave)
        fuori.append({"numero": numero, "file_id": int(riga["file_id"]), "chiave": chiave,
                      "quante": int(riga["quante"]), "oggetto": magazzino.e_un_oggetto(chiave),
                      "nome": nome["nome"] if nome else ""})
    return fuori


def esiti_salvati(archivio) -> dict:
    return _json(archivio, ESITI)


def fila_salvata(archivio) -> list[tuple[int, int]]:
    try:
        voci = json.loads(archivio.impostazione(FILA) or "[]")
        return list(dict.fromkeys((int(f), int(c)) for f, c in voci))
    except (TypeError, ValueError):
        return []


def salva_l_esito(archivio, file_id: int, chiave: int, esito_: dict) -> None:
    tutti_ = esiti_salvati(archivio)
    tutti_[f"{int(file_id)}:{int(chiave)}"] = esito_
    archivio.imposta(ESITI, json.dumps(tutti_, sort_keys=True))


def _righe_dei_conti(dati: dict, base: str, modo: str) -> list[str]:
    righe = []
    for gruppo in GRUPPI:
        conto = (dati.get("conti") or {}).get(gruppo)
        if not conto:
            continue
        for come, nome in (("parola", base), ("imparato", modo)):
            numeri = " · ".join(f"{k} {conto[come].get(k)}" for k in CHIAVI)
            righe.append(f"    {gruppo} {nome}: {numeri}")
        righe.append(f"    {gruppo} meglio {conto['meglio']} · peggio {conto['peggio']}")
    return righe


def dettagli(voci: list[dict], esiti_: dict, stato: dict) -> str:
    from officina.ritocco import memoria_lunga

    righe = [f"prova sul video · versione {VERSIONE}",
             (f"sta lavorando: {'si' if stato.get('sta_lavorando') else 'no'} · "
              f"guasto: {'si' if stato.get('guasto') else 'no'}"),
             (f"regole: una tenuta ogni {ogni_quanti()} · lontane oltre "
              f"{memoria_lunga.FINESTRA} · iou trovato 0.5 · guide vicine "
              f"{memoria_lunga.GUIDE_VICINE} · finestra {memoria_lunga.FINESTRA} · "
              f"distanza {memoria_lunga.DISTANZA} · tenuti {memoria_lunga.TENUTI} · "
              f"costo guida {memoria_lunga.costo_di_una_guida()} · "
              f"riserva un oggetto {memoria_lunga.riserva(1)} · "
              f"misura troppo diversa {memoria_lunga.TROPPO_DIVERSA} · "
              f"riallena ogni {_ogni_quante()} · video per accendere {minimo_video()} · "
              f"soglie in più {' · '.join(f'{s:g}' for s in SOGLIE)} · "
              f"quadretti di sam {quadretti_di_sam()} · bordo entro {VICINO:g} · "
              f"medio entro {MEDIO:g}")]
    for cosa in NUOVE:
        righe.append(f"{cosa}: acceso in generale {'si' if stato.get(cosa) else 'no'}")
    for voce in voci:
        esito_ = esiti_.get(f"{voce['file_id']}:{voce['chiave']}")
        testa = f"prova {voce['numero']}: sagome {voce['quante']}"
        if not esito_:
            righe.append(f"{testa} · da provare")
            continue
        righe.append(f"{testa} · tenute {esito_.get('tenute')} · nascoste "
                     f"{esito_.get('nascoste')} · difficili {esito_.get('difficili')}"
                     f"{_cause(esito_.get('cause'))} · "
                     f"lontane {esito_.get('lontane')} · "
                     f"imparato {esito_.get('imparato')} · saltati {esito_.get('saltati', 0)} · "
                     f"modi ripresi {esito_.get('ripresi', 0)}")
        for modo, dati in (esito_.get("risultati") or {}).items():
            righe.append(f"  {modo}: esito {dati.get('motivo')} · "
                         f"acceso {'si' if (esito_.get('accesi') or {}).get(modo) else 'no'}")
            righe.extend(_righe_dei_conti(dati, "vecchia", modo))
        if esito_.get("misure"):
            righe.append(f"  confronti (solo misura) · versione "
                         f"{esito_.get('versione')}")
        for modo, dati in (esito_.get("misure") or {}).items():
            nuovo, contro = MISURE.get(modo, (modo, AVANTI))
            if modo == FUTURO and esito_.get("versione") not in GUIDA_CONTRO_OGGI:
                contro = AVANTI
            righe.append(f"  {modo}: {nuovo} contro {contro} · esito {dati.get('motivo')}")
            righe.extend(_righe_dei_conti(dati, contro, nuovo))
        livelli = [*((f"soglia {n}", conti) for n, conti in (esito_.get("soglie") or {}).items()),
                   *((f"prudenza {n}, contro vecchia", conti)
                     for n, conti in (esito_.get("prudenze") or {}).items())]
        for nome, conti in livelli:
            righe.append(f"  {nome} (solo misura):")
            for gruppo in GRUPPI:
                conto = conti.get(gruppo)
                if conto:
                    numeri = " · ".join(f"{k} {conto.get(k)}"
                                        for k in (*CHIAVI, "meglio", "peggio"))
                    righe.append(f"    {gruppo}: {numeri}")
        if esito_.get("dove"):
            righe.append("  dove sta il troppo (vecchia, parti del troppo):")
            for gruppo in GRUPPI:
                dove = esito_["dove"].get(gruppo)
                if dove:
                    numeri = " · ".join(f"{k} {dove.get(k)}"
                                        for k in ("fotogrammi", "pieno", *POSTI))
                    righe.append(f"    {gruppo}: {numeri}")
        parti = [*((f"dove sta il troppo ({modo}, parti del troppo)", dove_suo)
                   for modo, dove_suo in (esito_.get("dove_nei_modi") or {}).items()),
                 *((f"dove manca ({modo}, parti del pezzo che manca)", esito_[quale])
                   for modo, quale in ((PRUDENTE, "dove_manca"), (DENTRO, "dove_manca_dentro"))
                   if esito_.get(quale))]
        for nome, dove_suo in parti:
            righe.append(f"  {nome}:")
            for gruppo in GRUPPI:
                dove = dove_suo.get(gruppo)
                if dove:
                    numeri = " · ".join(f"{k} {dove.get(k)}"
                                        for k in ("fotogrammi", "pieno", *POSTI))
                    righe.append(f"    {gruppo}: {numeri}")
        righe.extend(causa_dell_errore.dettagli(esito_.get("causa") or {}))
    return "\n".join(righe)


def _ogni_quante() -> int:
    from officina.web import riallena_sagome

    return riallena_sagome.ogni_quante()


class Fermata(Exception):
    pass


def _leggi_dall_archivio(archivio, riga: dict):
    from officina.corpi import prova_oggetti_imparati as prova_imp

    return prova_imp._leggi_dall_archivio(archivio, riga)


def _in_un_passaggio(archivio, file_id: int, righe: dict[int, dict]):
    from officina.apprendimento import pezzi
    from officina.immagini import fotogrammi
    from officina.modello import file_media
    from officina.sicuro import dall_archivio

    with archivio.lettura() as connessione:
        percorso = file_media.da_guardare(connessione, file_id)
    if percorso is None:
        return
    with dall_archivio.attento(percorso):
        yield from fotogrammi.in_ordine(
            percorso, [(f, riga["istante_ms"]) for f, riga in righe.items()],
            pezzi.LATO_DEL_FILE)


def _studiate(archivio, righe: list[dict]):
    from officina.corpi import parti

    per_file: dict[int, dict[int, list[int]]] = {}
    for numero, riga in enumerate(righe):
        if int(riga["fotogramma"]) >= 0:
            per_file.setdefault(int(riga["file_id"]), {}).setdefault(
                int(riga["fotogramma"]), []).append(numero)
    for file_id, dentro in per_file.items():
        if len(dentro) < 2:
            continue
        try:
            for f, immagine in _in_un_passaggio(
                    archivio, file_id, {f: righe[numeri[0]] for f, numeri in dentro.items()}):
                for numero in dentro[f]:
                    yield numero, parti._di_lavoro(immagine)
        except (ErroreOfficina, OSError, ValueError) as errore:
            registro.avviso("sagome.prova_un_passaggio",
                            motivo=registro.Parola(type(errore).__name__))


def da_dove_riprendere(tratti: list, ultimo: int | None) -> list:
    if ultimo is None:
        return list(tratti)
    primo = next((n for n, tratto in enumerate(tratti) if tratto.da == ultimo), 0)
    return list(tratti[primo:])


def _apri_il_descrittore(archivio):
    from officina.corpi import prova_oggetti_imparati as prova_imp

    return prova_imp.apri_il_descrittore(archivio)


class ProvaSulVideo:

    def __init__(self, archivio, turno=None, al_clic=None, leggi=None, descrittore=None,
                 carta=None):
        from officina.web.lavori import Lavoro

        self.archivio = archivio
        self._turno = turno
        self._al_clic = al_clic
        self._leggi = leggi
        self._descrittore = descrittore
        self._carta = carta
        self.lavoro = Lavoro(COSA, avvisa=True)
        self._fermati = threading.Event()
        self._passo: cede_il_passo.CedeIlPasso | None = None
        self._lucchetto = threading.Lock()
        self._coda: list[tuple[int, int, object]] = []
        self._adesso: tuple[int, int] | None = None
        self._gira_la_coda = False
        self._fatte = 0
        self._ferme = fila_salvata(archivio)
        self._scrive = threading.Lock()
        self._guasti: dict[tuple[int, int], str] = {}
        self._misure: dict[tuple[int, int], tuple[int, int]] = {}
        self.saltati = 0
        self._durate: dict[str, tuple[float, int]] = {}
        self._conto: tempi_della_prova.Conto | None = None

    @property
    def turno(self):
        if self._turno is not None:
            return self._turno
        from officina.web import lavori

        return lavori.turno

    @property
    def al_clic(self):
        if self._al_clic is not None:
            return self._al_clic
        from officina.web import ritocco as ritocco_web

        return ritocco_web.al_clic

    def voci(self) -> list[dict]:
        with self.archivio.lettura() as connessione:
            return da_provare(connessione)

    def come_va(self) -> dict:
        stato = self.lavoro.come_va()
        esiti_ = esiti_salvati(self.archivio)
        voci = self.voci()
        stato["voci"] = [{**voce, "esito": esiti_.get(f"{voce['file_id']}:{voce['chiave']}")}
                         for voce in voci]
        for cosa in NUOVE:
            stato[cosa] = self.archivio.impostazione(chiave_generale(cosa)) == "1"
        stato["minimo_video"] = minimo_video()
        stato["coda"] = {**self._la_coda(), "manca": self._manca_alla_coda(stato.get("manca"))}
        ci_sono = {(voce["file_id"], voce["chiave"]) for voce in voci}
        with self._lucchetto:
            stato["coda"]["ferme"] = [f"{f}:{c}" for f, c in self._ferme if (f, c) in ci_sono]
        return stato

    def _ricorda_la_fila(self) -> None:
        with self._scrive:
            with self._lucchetto:
                viva = [v for v in (self._adesso, *(v[:2] for v in self._coda)) if v]
                fila = list(dict.fromkeys([*viva, *self._ferme]))
            try:
                self.archivio.imposta(FILA, json.dumps(fila))
            except (ErroreOfficina, *GUASTI_DI_UNA_PROVA) as errore:
                registro.errore("sagome.fila_non_salvata", **registro.dove_si_e_rotto(errore))

    def svuota(self) -> None:
        with self._lucchetto:
            self._ferme = []
        self._ricorda_la_fila()

    def _la_coda(self) -> dict:
        with self._lucchetto:
            attesa = [f"{f}:{c}" for f, c, _ in self._coda]
            adesso = f"{self._adesso[0]}:{self._adesso[1]}" if self._adesso else None
            return {"adesso": adesso, "attesa": attesa, "numero": self._fatte + 1,
                    "totale": self._fatte + len(attesa) + (1 if adesso else 0),
                    "guasti": {f"{f}:{c}": testo for (f, c), testo in self._guasti.items()}}

    def _manca_alla_coda(self, adesso: float | None) -> int | None:
        with self._lucchetto:
            attesa = [self._misure.get(voce[:2]) for voce in self._coda]
        if adesso is None or not attesa:
            return None
        conto = self._conto
        tempi = (conto.tempi_di_adesso() if conto is not None
                 else tempi_della_prova.salvati(self.archivio))
        tutti_ = [None if voce is None else tempi_della_prova.previsti(
            tempi, voce[0], dict.fromkeys(SEMPRE, voce[1])) for voce in attesa]
        return None if None in tutti_ else round(adesso + sum(tutti_))

    def dettagli(self) -> str:
        stato = self.come_va()
        from officina.web import perche_in_pausa

        return "\n".join((
            dettagli(stato["voci"], esiti_salvati(self.archivio), stato),
            *self._righe_delle_durate(),
            perche_in_pausa.resoconto(self._precedenza().diario, self.al_clic, self.turno)))

    def ferma(self, aspetta: float = 0.0) -> None:
        with self._lucchetto:
            self._fermati.set()
            viva = [v for v in (self._adesso, *(v[:2] for v in self._coda)) if v]
            self._ferme = list(dict.fromkeys([*viva, *self._ferme]))
            self._coda.clear()
        self._ricorda_la_fila()
        self.turno.rinuncia(COSA)
        self.al_clic.ferma_lo_sfondo()
        if aspetta:
            self.lavoro.aspetta_che_finisca(aspetta)

    def parti(self, file_id: int, chiave: int, video) -> bool:
        return self.metti_in_coda([(file_id, chiave, video)])

    def metti_in_coda(self, prove: list[tuple[int, int, object]]) -> bool:
        aggiunte = self._aggiungi(prove)
        self._ricorda_la_fila()
        return aggiunte

    def _aggiungi(self, prove: list[tuple[int, int, object]]) -> bool:
        buone = {(v["file_id"], v["chiave"]) for v in self.voci()}
        nuove = {(int(f), int(c)): video for f, c, video in prove}
        if not nuove or not buone.issuperset(nuove):
            raise ErroreOfficina(NIENTE_DA_PROVARE, codice="prova_sul_video_niente")
        with self.archivio.lettura() as connessione:
            misure = {voce: tempi_della_prova.misure_di(connessione, *voce) for voce in nuove}
        if not self._gira_la_coda:
            self.lavoro.aspetta_che_finisca(2.0)
        with self._lucchetto:
            if self._gira_la_coda and self._fermati.is_set():
                raise ErroreOfficina(STA_FERMANDO, codice="prova_sul_video_si_ferma")
            ci_sono = {(f, c) for f, c, _ in self._coda} | {self._adesso}
            aggiunte = [(f, c, video) for (f, c), video in nuove.items() if (f, c) not in ci_sono]
            self._misure.update(misure)
            for f, c, _ in aggiunte:
                self._guasti.pop((f, c), None)
            self._coda.extend(aggiunte)
            ferme = self._ferme
            self._ferme = [v for v in ferme if v not in nuove]
            if self._gira_la_coda:
                return bool(aggiunte)
            self._fermati.clear()
            self._fatte = 0
            self._guasti = {}
            self._gira_la_coda = self.lavoro.parti(self._gira, nome=COSA)
            if not self._gira_la_coda:
                self._coda.clear()
                self._ferme = ferme
                raise ErroreOfficina(STA_FERMANDO, codice="prova_sul_video_si_ferma")
            return True

    def togli_dalla_coda(self, file_id: int, chiave: int) -> bool:
        with self._lucchetto:
            via = (int(file_id), int(chiave))
            prima = len(self._coda) + len(self._ferme)
            self._coda = [v for v in self._coda if v[:2] != via]
            self._ferme = [v for v in self._ferme if v != via]
            tolta = len(self._coda) + len(self._ferme) < prima
        self._ricorda_la_fila()
        return tolta

    def _controlla(self) -> None:
        if self._fermati.is_set():
            raise Fermata()

    def _precedenza(self) -> cede_il_passo.CedeIlPasso:
        if self._passo is None:
            self._passo = cede_il_passo.CedeIlPasso(self.lavoro, COSA, self.turno, self.al_clic,
                                                    self._fermati.is_set)
        return self._passo

    def _prossima(self) -> tuple[int, int, object] | None:
        with self._lucchetto:
            if self._adesso is not None and not self._fermati.is_set():
                self._fatte += 1
            self._adesso = None
            if self._fermati.is_set() or not self._coda:
                self._gira_la_coda = False
                return None
            voce = self._coda.pop(0)
            self._adesso = voce[:2]
            return voce

    def _gira(self) -> None:
        try:
            while (voce := self._prossima()) is not None:
                self._ricorda_la_fila()
                self._una(*voce)
        finally:
            with self._lucchetto:
                self._coda.clear()
                self._adesso = None
                self._gira_la_coda = False
            self._ricorda_la_fila()
        if self._guasti:
            self.lavoro.guasto = (
                next(iter(self._guasti.values())) if self._fatte == 1
                else f"Non riuscite: {len(self._guasti)} su {self._fatte}. "
                     "Il motivo è nella tabella.")

    def _una(self, file_id: int, chiave: int, video) -> None:
        self.saltati = 0
        self._durate = {}
        self.lavoro.avanzamento.ricomincia()
        try:
            self._prova_una(file_id, chiave, video)
        except ErroreOfficina as errore:
            registro.errore("lavoro.fallito", motivo=registro.Parola(errore.codice))
            self._segna_il_guasto(file_id, chiave, errore.messaggio)
        except GUASTI_DI_UNA_PROVA as errore:
            from officina.web import lavori

            registro.errore("lavoro.rotto", **registro.dove_si_e_rotto(errore))
            self.lavoro.dettaglio = registro.passi_del_guasto(errore)
            self._segna_il_guasto(file_id, chiave, lavori.GUASTO_IMPREVISTO)

    def _segna_il_guasto(self, file_id: int, chiave: int, testo: str) -> None:
        with self._lucchetto:
            self._guasti[(file_id, chiave)] = testo
        self.lavoro.di("prova non riuscita")

    def _prova_una(self, file_id: int, chiave: int, video) -> None:
        try:
            if callable(video):
                self.lavoro.di("preparo il video")
                video = video(self._controlla)
            self._corri(file_id, chiave, video)
            self.lavoro.di("prova finita")
        except (Fermata, cede_il_passo.Rinuncia):
            self.lavoro.di("prova fermata: non cambia niente")
        finally:
            self.lavoro.senza_numeri()
            for voce in ("dove", "prova_n", "prova_di", "prova_cosa"):
                self.lavoro.numeri.pop(voce, None)
            self._precedenza().lascia()

    def _immagine(self, riga: dict):
        leggi = self._leggi or (lambda voce: _leggi_dall_archivio(self.archivio, voce))
        try:
            return leggi(riga)
        except (ErroreOfficina, OSError, ValueError) as errore:
            registro.avviso("sagome.prova_fotogramma_saltato",
                            motivo=registro.Parola(type(errore).__name__))
            self.saltati += 1
            return None

    def _risposte(self, file_id: int, chiave: int) -> tuple[dict, dict]:
        from officina.modello import sagome as magazzino
        from officina.web import seguire_sagome

        with self.archivio.lettura() as connessione:
            sagome_ = seguire_sagome.con_le_buone(
                connessione, file_id, chiave,
                seguire_sagome.scelte_dell_utente(connessione, file_id, chiave))
            assenti = magazzino.assenti(connessione, file_id, chiave)
        maschere = {int(f): riga["maschera"] for f, riga in sagome_.items() if riga["maschera"]}
        vuoti = {int(f): b"" for f in assenti if int(f) not in maschere}
        return maschere, vuoti

    def _le_tue(self, file_id: int, chiave: int) -> set[int]:
        from officina.web import seguire_sagome

        with self.archivio.lettura() as connessione:
            return {int(f) for f in seguire_sagome.scelte_dell_utente(
                connessione, file_id, chiave)}

    def _riga(self, file_id: int, fotogramma: int, preparato: dict) -> dict:
        istanti = list(preparato.get("istanti") or [])
        inizio = int(preparato.get("inizio") or 0)
        return {"file_id": file_id, "fotogramma": fotogramma,
                "istante_ms": inizio + int(istanti[fotogramma])
                if fotogramma < len(istanti) else None}

    def _in_ordine(self, file_id: int, fotogrammi_: list[int], preparato: dict):
        righe = {f: self._riga(file_id, f, preparato) for f in fotogrammi_}
        if self._leggi is None:
            try:
                for f, immagine in _in_un_passaggio(self.archivio, file_id, dict(righe)):
                    del righe[f]
                    yield f, immagine
            except (ErroreOfficina, OSError, ValueError) as errore:
                registro.avviso("sagome.prova_un_passaggio",
                                motivo=registro.Parola(type(errore).__name__))
        for f, riga in righe.items():
            self._controlla()
            immagine = self._immagine(riga)
            if immagine is not None:
                yield f, immagine

    @staticmethod
    def _come(immagine, fotogramma: int, giusta: bytes, lontano: int | None = None):
        from officina.corpi import imparate

        if giusta:
            come = imparate.com_e_fatta(immagine, {"maschera": giusta, "fotogramma": fotogramma})
        else:
            vista = imparate.luce_e_fermezza(immagine)
            come = {"buia": vista["buia"], "mossa": vista["mossa"], "piccola": False}
        return types.SimpleNamespace(come=come, distanza=lontano or 0)

    def _strumenti(self):
        if self._descrittore is not None:
            return self._descrittore, self._carta, False
        descrittore, carta = _apri_il_descrittore(self.archivio)
        return descrittore, carta, descrittore is not None

    def _corri(self, file_id: int, chiave: int, video: tuple) -> None:
        from officina.ritocco import (
            correttore,
            gia_seguiti,
            memoria_lunga,
            segui,
            visti,
        )

        cartella, percorso, chiave_video, preparato = video
        quanti = int(preparato["quanti"])
        maschere, vuoti = self._risposte(file_id, chiave)
        risposte = {**vuoti, **maschere}
        tenute_f, nascoste = nascondi([f for f in risposte if 0 <= f < quanti])
        tenute = {f: risposte[f] for f in tenute_f}
        tratti = tratti_per(tenute, nascoste, quanti)
        if not tratti:
            raise ErroreOfficina(NIENTE_DA_PROVARE, codice="prova_sul_video_niente")
        avanti = tratti_in_avanti(tenute, nascoste, quanti)
        lunghi = {modo: tempi_della_prova.lungo(avanti if modo == AVANTI else tratti)
                  for modo in SEMPRE}
        tempi = tempi_della_prova.salvati(self.archivio)
        previsti = tempi_della_prova.previsti(tempi, len(nascoste), lunghi)
        cerca = self._quanto_dura_la_causa(tempi, len(nascoste))
        if previsti:
            prima = tempi[tempi_della_prova.PREPARA] * len(nascoste)
            self.lavoro.fasi(prepara=prima, modi=max(1.0, previsti - prima), causa=cerca)
            self.lavoro.avanzamento.prevedi(previsti + cerca)
        else:
            self.lavoro.fasi(prepara=20, modi=80, causa=40)
        self.lavoro.fase("prepara")
        partita = self.lavoro.avanzamento.tempo()
        self.lavoro.di(f"tengo {len(tenute)} risposte e ne nascondo {len(nascoste)}")
        quadri, posti = [], {}
        come_sono = {}
        self._durate = {}
        self._conto = None
        self._studio_ripreso = False
        segno_come = esiti_tenuti.firma(risposte, tenute_f, nascoste, [], {"video": chiave_video})
        visti_prima = esiti_tenuti.prendi_i_dati(self.archivio, file_id, chiave,
                                                 esiti_tenuti.COME, segno_come)
        if visti_prima and len(visti_prima) == len(nascoste):
            come_sono = {f: types.SimpleNamespace(come=come, distanza=lontano)
                         for f, (come, lontano) in zip(nascoste, visti_prima, strict=True)}
        else:
            visti_prima = None
            for f, immagine in self._in_ordine(file_id, nascoste, preparato):
                self._controlla()
                come_sono[f] = self._come(immagine, f, risposte[f], distanza(f, tenute))
                self.lavoro.a_che_punto_a_pezzi(len(come_sono), len(nascoste))
            if len(come_sono) == len(nascoste):
                esiti_tenuti.tieni_i_dati(
                    self.archivio, file_id, chiave, esiti_tenuti.COME, segno_come,
                    [[{k: bool(v) for k, v in come_sono[f].come.items()}, come_sono[f].distanza]
                     for f in nascoste])
        for f in nascoste:
            if f in come_sono:
                posti[f] = len(quadri)
                quadri.append(come_sono[f])
        self._segna_la_durata("guardo le nascoste", partita)
        studio = self.lavoro.avanzamento.tempo()
        descrittore, carta, mio = self._strumenti()
        imparato = None
        try:
            if descrittore is not None:
                self.lavoro.di("studio le tue sagome")
                imparato = self._impara_senza(descrittore, carta, file_id, chiave, set(tenute_f))
        finally:
            self._spegni(descrittore, mio)
            self._segna_la_durata("studio le sagome", studio)
        nome = getattr(carta, "nome", None)
        modi = {VECCHIA: {segui.SOGLIE_IN_PIU: SOGLIE}}
        if nome:
            modi[LONTANE] = {memoria_lunga.DESCRITTORE: nome, memoria_lunga.LONTANE: True}
            if imparato is not None:
                spec = {segui.OGGETTO: imparato}
                modi[IMPARA] = {memoria_lunga.DESCRITTORE: nome, memoria_lunga.IMPARATI: spec}
                modi[INSIEME] = {**modi[LONTANE], memoria_lunga.IMPARATI: spec}
        modi[AVANTI] = {}
        modi[FUTURO] = {segui.GUIDA_DAVANTI: True}
        if nome:
            modi[LONTANE_FUTURO] = {**modi[LONTANE], segui.GUIDA_DAVANTI: True}
        modi[PRUDENTE] = {**modi.get(LONTANE_FUTURO, modi[FUTURO]),
                          correttore.PRUDENTE: PRUDENZE}
        modi[DENTRO] = {**modi.get(LONTANE_FUTURO, modi[FUTURO]),
                        correttore.DENTRO: PRUDENZA_DENTRO}
        percorsi = {modo: avanti if modo == AVANTI else tratti for modo in modi}
        letti = [f for f in nascoste if f in posti]
        segni = {modo: esiti_tenuti.firma(risposte, tenute_f, letti, percorsi[modo], opz)
                 for modo, opz in modi.items()}
        gia = {modo: esiti_tenuti.prendi(self.archivio, file_id, chiave, modo, segni[modo],
                                         len(letti)) for modo in modi}
        giri = in_giri({modo: percorsi[modo] for modo in modi if gia[modo] is None},
                       quanti_insieme(len(tenute)))
        pezzi = {modo: {} for modo in modi if gia[modo] is None}
        firme: dict[tuple[str, int], str | None] = {}
        for modo, i_suoi in pezzi.items():
            for da, suoi in per_partenza(percorsi[modo]).items():
                dentro = _dentro(suoi, letti)
                firme[modo, da] = esiti_tenuti.firma(risposte, tenute_f, dentro, suoi, modi[modo])
                pronto = esiti_tenuti.prendi(self.archivio, file_id, chiave,
                                             esiti_tenuti.pezzo(modo, da),
                                             firme[modo, da], len(dentro))
                if pronto is not None:
                    i_suoi[da] = pronto
        ripresi_a_pezzi = {modo for modo, i_suoi in pezzi.items() if i_suoi}
        da_fare = {(modo, n): [t for t in tratti_ if t.da not in pezzi[modo]]
                   for n, giro in enumerate(giri) for modo, tratti_ in giro.items()}
        da_fare = {voce: tratti_ for voce, tratti_ in da_fare.items() if tratti_}
        lunghi = {voce: tempi_della_prova.lungo(tratti_) for voce, tratti_ in da_fare.items()}
        per_modo: dict[str, int] = {}
        for (modo, _), quanti_suoi in lunghi.items():
            per_modo[modo] = per_modo.get(modo, 0) + quanti_suoi
        restano = tempi_della_prova.previsti(tempi, 0, per_modo)
        if restano:
            self.lavoro.avanzamento.prevedi(restano + cerca)
        gia_fatti = {modo: tempi_della_prova.lungo(percorsi[modo]) - per_modo.get(modo, 0)
                     for modo in modi}
        if not (visti_prima or self._studio_ripreso):
            tempi_della_prova.ricorda(self.archivio, tempi_della_prova.PREPARA,
                                      self.lavoro.avanzamento.tempo() - partita, len(nascoste))
        tempi = tempi_della_prova.salvati(self.archivio)
        conto = tempi_della_prova.Conto(tempi, lunghi, self.lavoro.a_che_punto_a_pezzi, gia_fatti,
                                        self.lavoro.avanzamento.tempo)
        self._conto = conto
        self.lavoro.fase("modi")
        self.lavoro.di("seguo il video con SAM" + (
            f" · ripreso da dove era, {conto.percento}% già fatto" if conto.percento else ""))
        if da_fare:
            self._precedenza().prendi()
        finiti = {modo: voce for modo, voce in gia.items() if voce is not None}

        def chiudi(modo: str) -> None:
            suoi, troppi = {}, {}
            for da, tratti_ in per_partenza(percorsi[modo]).items():
                esiti_, altro = pezzi[modo][da]
                for n, f in enumerate(_dentro(tratti_, letti)):
                    suoi[posti[f]] = esiti_[n]
                    if str(f) in altro:
                        troppi[posti[f]] = altro[str(f)]
            tutti_ = {posti[f]: suoi.get(posti[f]) or esito(risposte[f], None) for f in letti}
            altro = {}
            if modo == VECCHIA:
                soglie, dove = self._somma_il_troppo(quadri, troppi, tutti_)
                altro = {"soglie": soglie, "dove": dove}
            elif modo == PRUDENTE:
                oggi = finiti[VECCHIA][0] if VECCHIA in finiti else tutti_
                prudenze, dove = self._somma_il_troppo(quadri, troppi, oggi, PRUDENZE)
                altro = {"prudenze": prudenze, "dove": dove}
            elif modo in CON_IL_DOVE:
                altro = {"dove": self._somma_il_troppo(quadri, troppi, tutti_)[1]}
            if modo in CON_IL_MANCA:
                altro["dove_manca"] = somma_il_dove(
                    quadri, {n: voce[2] for n, voce in troppi.items()
                             if len(voce) > 2 and voce[2] is not None})
            finiti[modo] = tutti_, altro
            esiti_tenuti.tieni(self.archivio, file_id, chiave, modo, segni[modo], tutti_, altro)
            esiti_tenuti.butta_i_pezzi(self.archivio, file_id, chiave, modo)

        numeri = {modo: n for n, modo in enumerate(modi, start=1)}
        secondi = dict.fromkeys(per_modo, 0.0)
        for (modo, giro), tratti_ in da_fare.items():
            self._controlla()
            parte = f"parte {giro + 1} di {len(giri)} · " if len(giri) > 1 else ""
            self.lavoro.numeri["dove"] = f"{parte}modo {numeri[modo]} di {len(modi)}"
            self.lavoro.numeri.update(prova_n=numeri[modo], prova_di=len(modi),
                                      prova_cosa="modo")
            conto.comincia((modo, giro))
            partita = self.lavoro.avanzamento.tempo()
            oltre = (gia_seguiti.oltre(da_fare.get((AVANTI, giro), []))
                     if modo == VECCHIA else ())
            opz = {**modi[modo], visti.VISTI: visti.opzione(giro, tenute, oltre)}
            if len(giri) > 1 or modo in ripresi_a_pezzi:
                opz[segui.DA_CAPO] = True

            partenze = per_partenza(tratti_)

            def finita(da: int, trovate: dict, alle_soglie: dict, modo=modo,
                       partenze=partenze) -> None:
                dentro = _dentro(partenze[da], letti)
                esiti_ = {n: esito(risposte[f], trovate.get(f)) for n, f in enumerate(dentro)}
                altro = (self._il_troppo(dentro, risposte, trovate, alle_soglie,
                                         anche_manca=modo in CON_IL_MANCA)
                         if modo == VECCHIA or modo in CON_IL_DOVE else {})
                pezzi[modo][da] = (esiti_, altro)
                esiti_tenuti.tieni(self.archivio, file_id, chiave, esiti_tenuti.pezzo(modo, da),
                                   firme[modo, da], esiti_, altro)

            self._segui(cartella, chiave_video, percorso, tenute, tratti_, opz, conto.arrivati,
                        finita)
            secondi[modo] += self.lavoro.avanzamento.tempo() - partita
            self._segna_la_durata(f"modo {modo}", partita, lunghi[modo, giro])
            if all(t.da in pezzi[modo] for t in percorsi[modo]):
                chiudi(modo)
                tempi_della_prova.ricorda(self.archivio, modo, secondi[modo], per_modo[modo])
        for modo in pezzi:
            if modo not in finiti:
                chiudi(modo)
        vecchia = finiti[VECCHIA][1]
        soglie, dove = vecchia["soglie"], vecchia["dove"]
        esiti_per_modo = {modo: finiti[modo][0] for modo in modi}
        risultati = conta(quadri, esiti_per_modo)
        accesi = scegli_chi_accendere(risultati)
        for cosa in NUOVE:
            if cosa in risultati:
                ricorda(self.archivio, cosa, file_id, accesi[cosa])
        fatto = {
            "versione": VERSIONE, "tenute": len(tenute), "nascoste": len(nascoste),
            "lontane": sum(1 for q in quadri if lontana(q.distanza)),
            "difficili": sum(1 for q in quadri if any(q.come.get(k) for k in
                                                      ("buia", "mossa", "piccola"))),
            "cause": {k: sum(1 for q in quadri if q.come.get(k))
                      for k in ("buia", "mossa", "piccola")},
            "imparato": imparato is not None, "saltati": self.saltati,
            "ripresi": len(modi) - len(per_modo),
            "risultati": risultati, "accesi": {c: accesi[c] for c in NUOVE if c in risultati},
            "misure": misura(quadri, esiti_per_modo),
            "soglie": soglie, "dove": dove,
            "prudenze": (finiti.get(PRUDENTE) or ({}, {}))[1].get("prudenze") or {},
            "dove_manca": (finiti.get(PRUDENTE) or ({}, {}))[1].get("dove_manca") or {},
            "dove_manca_dentro": (finiti.get(DENTRO) or ({}, {}))[1].get("dove_manca") or {},
            "dove_nei_modi": {modo: finiti[modo][1]["dove"] for modo in CON_IL_DOVE
                              if modo in finiti and finiti[modo][1].get("dove")}}
        salva_l_esito(self.archivio, file_id, chiave, fatto)
        registro.evento("sagome.prova_sul_video", nascoste=len(nascoste),
                        lontane=bool(accesi.get(LONTANE)), impara=bool(accesi.get(IMPARA)))
        base = LONTANE_FUTURO if LONTANE_FUTURO in finiti else FUTURO
        self._cerca_la_causa(video, file_id, chiave, risposte, tenute, letti,
                             {f: finiti[base][0][posti[f]] for f in letti}, base, modi[base],
                             fatto, {modo: {f: dati[0][posti[f]] for f in letti}
                                     for modo, dati in finiti.items()})

    @staticmethod
    def _quanto_dura_la_causa(tempi: dict[str, float], nascoste: int) -> float:
        noti = [tempi[modo] for modo in (LONTANE_FUTURO, FUTURO) if modo in tempi]
        return max(1.0, (noti[0] if noti else 0.0) * nascoste
                   * len(causa_dell_errore.TUTTI))

    def _cerca_la_causa(self, video: tuple, file_id: int, chiave: int, risposte: dict,
                        tenute: dict, letti: list[int], di_base: dict[int, dict], base: str,
                        opz: dict, fatto: dict, dei_modi: dict[str, dict[int, dict]]) -> None:
        cerca = causa_dell_errore
        causa = {"modo": base, "di_base": cerca.media(di_base, letti)}
        fatto["causa"] = causa
        if not cerca.serve(causa["di_base"]):
            causa["non_serve"] = True
            salva_l_esito(self.archivio, file_id, chiave, fatto)
            return
        self.lavoro.fase("causa")
        self.lavoro.di("cerco da dove viene l'errore")
        tue = self._le_tue(file_id, chiave)
        causa.update(cerca.senza_scheda(risposte, tenute, di_base, tue, dei_modi))
        strette = cerca.le_strette(tue, risposte)
        if strette:
            restano = [f for f in letti if f not in strette]
            causa["senza"] = {"senza le tue strette": {
                modo: conto for modo, esiti in dei_modi.items()
                if (conto := cerca.media(esiti, restano))}}
        salva_l_esito(self.archivio, file_id, chiave, fatto)
        con_sagoma = [f for f in letti if risposte[f]]
        doppie = cerca.a_meta(tenute, con_sagoma)
        quadruple = sorted({*doppie, *cerca.a_meta([*tenute, *doppie], con_sagoma)})
        if not doppie:
            return
        esiti_: dict[str, dict[int, dict]] = {}
        causa["prove"] = {}

        def con_in_piu(nome: str, in_piu: list[int]) -> None:
            sue = {**tenute, **{f: risposte[f] for f in in_piu}}
            restano = [f for f in letti if f not in sue]
            esiti_[nome] = self._esiti_con(video, file_id, chiave, nome, risposte, sue,
                                           restano, opz)
            causa["prove"][nome] = {"tenute": len(sue), "in_piu": in_piu}
            tolte = {f for voce in causa["prove"].values() for f in voce["in_piu"]}
            comuni = [f for f in letti if f not in tolte]
            causa["confronto"] = {n: conto for n, e in ((base, di_base), *esiti_.items())
                                  if (conto := cerca.media(e, comuni))}
            salva_l_esito(self.archivio, file_id, chiave, fatto)

        con_in_piu(cerca.DOPPIE, doppie)
        voti = self._chi_ha_ragione(video, file_id, chiave, risposte, tenute, letti, tue, opz,
                                    causa)
        self._senza_le_smentite(causa, voti, letti, dei_modi)
        salva_l_esito(self.archivio, file_id, chiave, fatto)
        accordo = self._accordo(video, file_id, chiave, risposte, tenute, letti)
        causa["segnale"] = cerca.segnale(di_base, accordo)
        scelte = cerca.dove_non_sono_d_accordo(
            {f: quanto for f, quanto in accordo.items() if risposte[f]}, tenute, len(doppie))
        if scelte:
            con_in_piu(cerca.SCELTE, scelte)
        con_in_piu(cerca.QUADRUPLE, quadruple)
        if strette:
            self._partendo_da_sam(video, file_id, chiave, risposte, tenute, letti, tue, opz,
                                  causa, di_base)
            salva_l_esito(self.archivio, file_id, chiave, fatto)
        self.lavoro.a_che_punto_a_pezzi(1, 1)

    @staticmethod
    def _senza_le_smentite(causa: dict, voti: dict[int, dict], letti: list[int],
                           dei_modi: dict[str, dict[int, dict]]) -> None:
        cerca = causa_dell_errore
        if not causa["giudice"]["affidabile"]:
            return
        smentite = {f for f, voto in voti.items() if voto["chi"] == giudice_sagome.TROVATA}
        restano = [f for f in letti if f not in smentite]
        causa.setdefault("senza", {})["senza le smentite dal giudice"] = {
            modo: conto for modo, esiti in dei_modi.items()
            if (conto := cerca.media(esiti, restano))}

    def _partendo_da_sam(self, video: tuple, file_id: int, chiave: int, risposte: dict,
                         tenute: dict, letti: list[int], tue: set[int], opz: dict, causa: dict,
                         di_base: dict[int, dict]) -> None:
        cerca = causa_dell_errore
        cambi = cerca.partenze_di_sam(tue, risposte, tenute)
        if not cambi:
            return
        sue = {**{f: dati for f, dati in tenute.items() if f not in cambi},
               **{g: risposte[g] for g in cambi.values()}}
        restano = [f for f in letti if f not in sue]
        esiti = self._esiti_con(video, file_id, chiave, cerca.DA_SAM, risposte, sue, restano, opz)
        gruppi_ = {"tue": [f for f in restano if f in tue],
                   "sam": [f for f in restano if f not in tue]}
        causa["da_sam"] = {
            "cambi": [[prima, dopo] for prima, dopo in cambi.items()],
            "conti": {f"{nome}, sulle {chi}": conto for chi, quali in gruppi_.items()
                      for nome, dati in (("prima", di_base), ("dopo", esiti))
                      if (conto := cerca.media(dati, quali))}}

    def _chi_ha_ragione(self, video: tuple, file_id: int, chiave: int, risposte: dict,
                        tenute: dict, letti: list[int], tue: set[int], opz: dict,
                        causa: dict) -> dict[int, dict]:
        cerca = causa_dell_errore
        tratti = tratti_per(tenute, letti, int(video[3]["quanti"]))
        segno = esiti_tenuti.firma(risposte, sorted(tenute), letti, tratti,
                                   {**opz, cerca.GIUDICE: giudice_sagome.VERSIONE})
        pronto = esiti_tenuti.prendi_i_dati(self.archivio, file_id, chiave, cerca.GIUDICE, segno)
        if pronto is None:
            trovate = self._passaggio(video, cerca.GIUDICE, tenute, tratti, opz)
            pronto = self._giudica(file_id, video[3], risposte, trovate, tenute, letti)
            esiti_tenuti.tieni_i_dati(self.archivio, file_id, chiave, cerca.GIUDICE, segno,
                                      pronto)
        voti = {int(f): voto for f, voto in pronto["voti"]}
        gruppi_ = {"sulle tue": [f for f in letti if f in tue],
                   "sulle sam": [f for f in letti if f not in tue],
                   **{f"vicino alla sagoma {t}": [f for f in letti
                                                 if cerca.piu_vicina(f, tenute) == t]
                      for t, dati in tenute.items() if dati}}
        causa["giudice"] = {
            "specchio": pronto["specchio"],
            "affidabile": giudice_sagome.affidabile(pronto["specchio"]),
            "conti": {nome: conto for nome, quali in gruppi_.items()
                      if (conto := giudice_sagome.riassumi(voti, quali))},
            "tratti": {"smentita la sagoma": giudice_sagome.tratti(voti, giudice_sagome.TROVATA),
                       "smentita l'IA": giudice_sagome.tratti(voti, giudice_sagome.TUA),
                       "incerto": giudice_sagome.tratti(voti, giudice_sagome.INCERTO)},
            "dove": pronto["dove"]}
        return voti

    def _giudica(self, file_id: int, preparato: dict, risposte: dict, trovate: dict,
                 tenute: dict, letti: list[int]) -> dict:
        cerca = causa_dell_errore
        self.lavoro.di("guardo nell'immagine chi ha ragione")
        con = [f for f in letti if risposte[f] and trovate.get(f)]
        simili = {f: esito(risposte[f], trovate[f])["iou"] for f in con}
        uguali = [f for f in con if simili[f] >= giudice_sagome.D_ACCORDO]
        passo = max(1, math.ceil(len(uguali) / giudice_sagome.CAMPIONI))
        campioni = set(uguali[::passo])
        voti, specchio = [], []
        for f, immagine in self._in_ordine(file_id, con, preparato):
            self._controlla()
            pronta = giudice_sagome.prepara(immagine)
            voto = giudice_sagome.giudica(immagine, risposte[f], trovate[f], pronta)
            if voto:
                voti.append([f, voto])
            if f in campioni:
                specchio.extend(giudice_sagome.allo_specchio(pronta, risposte[f]))
        dove: dict[int, dict[int, dict]] = {}
        for f in con:
            self._controlla()
            posto = dove_sta_il_troppo(risposte[f], trovate[f])
            if posto:
                dove.setdefault(cerca.piu_vicina(f, tenute), {})[f] = posto
        return {"voti": voti, "specchio": giudice_sagome.conta_lo_specchio(specchio),
                "dove": [[tenuta, {k: sum(p[k] for p in posti.values())
                                   for k in ("giusti", "troppo", *POSTI)}]
                         for tenuta, posti in sorted(dove.items())]}

    def _passaggio(self, video: tuple, nome: str, tenute: dict, tratti: list,
                   opz: dict) -> dict[int, bytes]:
        from officina.ritocco import segui, visti

        cartella, percorso, chiave_video, _ = video
        ordine = causa_dell_errore.TUTTI
        posto, lungo = ordine.index(nome), max(1, tempi_della_prova.lungo(tratti))
        self._controlla()
        self._precedenza().prendi()
        self.lavoro.numeri.update(dove=f"da dove viene l'errore, {posto + 1} di {len(ordine)}",
                                  prova_n=posto + 1, prova_di=len(ordine), prova_cosa="modo")
        partita = self.lavoro.avanzamento.tempo()
        arrivati: set[tuple[int, int]] = set()
        fuori: dict[int, bytes] = {}

        def al_passo(voci: list) -> None:
            arrivati.update((int(voce[1]), int(voce[0])) for voce in voci)
            parte = min(1.0, len(arrivati) / lungo)
            self.lavoro.a_che_punto_a_pezzi(round(1000 * (posto + parte)), 1000 * len(ordine))

        def finita(_da: int, trovate: dict, _alle_soglie: dict) -> None:
            fuori.update(trovate)

        self._segui(cartella, chiave_video, percorso, tenute, tratti,
                    {**opz, visti.VISTI: visti.opzione(0, tenute), segui.DA_CAPO: True},
                    al_passo, finita)
        self._segna_la_durata(f"modo {nome}", partita, lungo)
        return fuori

    def _esiti_con(self, video: tuple, file_id: int, chiave: int, nome: str, risposte: dict,
                   tenute: dict, restano: list[int], opz: dict) -> dict[int, dict]:
        tratti = tratti_per(tenute, restano, int(video[3]["quanti"]))
        segno = esiti_tenuti.firma(risposte, sorted(tenute), restano, tratti, opz)
        pronti = esiti_tenuti.prendi(self.archivio, file_id, chiave, nome, segno, len(restano))
        if pronti is None:
            trovate = self._passaggio(video, nome, tenute, tratti, opz)
            suoi = {n: esito(risposte[f], trovate.get(f)) for n, f in enumerate(restano)}
            esiti_tenuti.tieni(self.archivio, file_id, chiave, nome, segno, suoi)
        else:
            suoi = pronti[0]
        return {f: suoi[n] for n, f in enumerate(restano)}

    def _accordo(self, video: tuple, file_id: int, chiave: int, risposte: dict, tenute: dict,
                 letti: list[int]) -> dict[int, float]:
        cerca = causa_dell_errore
        andata, ritorno = cerca.andata_e_ritorno(tenute, letti)
        if not andata:
            return {}
        segno = esiti_tenuti.firma(risposte, sorted(tenute), letti, [*andata, *ritorno], {})
        pronto = esiti_tenuti.prendi_i_dati(self.archivio, file_id, chiave, cerca.ACCORDO, segno)
        if pronto is not None:
            return {int(f): float(quanto) for f, quanto in pronto}
        di_qua = self._passaggio(video, cerca.ANDATA, tenute, andata, {})
        di_la = self._passaggio(video, cerca.RITORNO, tenute, ritorno, {})
        accordo = {}
        for f in _dentro(andata, letti):
            self._controlla()
            una, altra = di_qua.get(f), di_la.get(f)
            accordo[f] = (esito(una, altra)["iou"] if una else 0.0 if altra else 1.0)
        esiti_tenuti.tieni_i_dati(self.archivio, file_id, chiave, cerca.ACCORDO, segno,
                                  [[f, quanto] for f, quanto in accordo.items()])
        return accordo

    def _segna_la_durata(self, cosa: str, da: float, quanti: int = 0) -> None:
        secondi, prima = self._durate.get(cosa, (0.0, 0))
        self._durate[cosa] = (secondi + self.lavoro.avanzamento.tempo() - da, prima + quanti)

    def _righe_delle_durate(self) -> list[str]:
        if not self._durate:
            return []
        return ["durate dell'ultima prova:", *(
            f"  {cosa}: {secondi:.1f} s"
            + (f" · fotogrammi {quanti} · {1000 * secondi / quanti:.0f} ms l'uno" if quanti else "")
            for cosa, (secondi, quanti) in dict(self._durate).items())]

    def _segui(self, cartella, chiave_video: str, percorso, tenute: dict, tratti: list,
               opz: dict | None, arrivati: Callable[[list], None],
               finita: Callable[[int, dict, dict], None]) -> None:
        from officina.ritocco import segui
        from officina.web import ritocco

        trovate: dict[int, bytes] = {}
        alle_soglie: dict[int, tuple] = {}
        ultimo: list[int] = []
        ultimo_posto = {int(tratto.da): n for n, tratto in enumerate(tratti)}
        primo_posto = {int(t.da): n for n, t in reversed(list(enumerate(tratti)))}
        aperte = list(ultimo_posto)

        def chiudi_fino_a(posto: int) -> None:
            for da in [da for da in aperte if ultimo_posto[da] < posto]:
                aperte.remove(da)
                finita(da, trovate, alle_soglie)

        def al_passo(dati: dict) -> None:
            for voce in dati.get("fotogrammi") or []:
                if not ultimo or ultimo[-1] != int(voce[1]):
                    chiudi_fino_a(primo_posto.get(int(voce[1]), 0))
                    ultimo.append(int(voce[1]))
                trovate[int(voce[0])] = voce[2] or b""
                if len(voce) > 4:
                    alle_soglie[int(voce[0])] = tuple(voce[4])
            arrivati(dati.get("fotogrammi") or [])

        restano, opzioni = list(tratti), opz
        while True:
            ultimo.clear()
            try:
                esito_ = self.al_clic.segui(cartella, chiave_video, percorso, dict(tenute),
                                            restano, al_passo, sfondo=self.lavoro,
                                            opzioni=opzioni)
            except ritocco.SchedaOccupata:
                esito_ = {"fermato": True}
            self._controlla()
            if not esito_.get("fermato"):
                chiudi_fino_a(len(tratti))
                return
            restano = da_dove_riprendere(restano, ultimo[-1] if ultimo else None)
            opzioni = {**(opz or {}), segui.DA_CAPO: True}
            self._precedenza().cedi()

    def _il_troppo(self, dentro: list[int], risposte: dict, trovate: dict,
                   alle_soglie: dict, anche_manca: bool = False) -> dict[str, list]:
        fuori = {}
        for f in dentro:
            self._controlla()
            severe = alle_soglie.get(f)
            if severe is not None and len(severe) == len(SOGLIE):
                severe = [esito(risposte[f], maschera) for maschera in severe]
            else:
                severe = None
            dove_ = dove_sta_il_troppo(risposte[f], trovate.get(f))
            manca_ = dove_sta_il_troppo(trovate.get(f), risposte[f]) if anche_manca else None
            if severe is not None or dove_ is not None or manca_ is not None:
                fuori[str(f)] = [severe, dove_, *([manca_] if anche_manca else [])]
        return fuori

    @staticmethod
    def _somma_il_troppo(quadri: list, troppi: dict[int, list],
                         vecchia: dict, livelli: tuple = SOGLIE) -> tuple[dict, dict]:
        per_soglia: dict[float, dict[int, dict]] = {soglia: {} for soglia in livelli}
        dove_per_posto: dict[int, dict] = {}
        for posto in sorted(troppi):
            severe, dove_ = troppi[posto][:2]
            for soglia, esito_ in zip(livelli, severe or (), strict=False):
                per_soglia[soglia][posto] = esito_
            if dove_ is not None:
                dove_per_posto[posto] = dove_
        soglie = conta_le_soglie(quadri, vecchia,
                                 {s: e for s, e in per_soglia.items() if e})
        return soglie, somma_il_dove(quadri, dove_per_posto)

    def _spegni(self, descrittore, mio: bool) -> None:
        if mio and descrittore is not None:
            from officina.descrittori import torcia

            descrittore.chiudi()
            torcia.libera()

    def _da_studiare(self, righe: list[dict]):
        mancano = dict(enumerate(righe))
        if self._leggi is None:
            for numero, immagine in _studiate(self.archivio, righe):
                self._controlla()
                del mancano[numero]
                yield numero, immagine
        for numero, riga in mancano.items():
            self._controlla()
            immagine = self._immagine(riga)
            if immagine is not None:
                yield numero, immagine

    def _impronte(self, descrittore, carta, righe):
        mio = self._descrittore is None
        passo = self._precedenza()
        acceso_ = False
        try:
            for numero, immagine in self._da_studiare(righe):
                self._controlla()
                if acceso_ and passo.bussano:
                    self._spegni(descrittore, mio)
                    acceso_ = False
                    passo.cedi()
                if not acceso_:
                    passo.prendi(con_altro=True)
                    descrittore.apri()
                    acceso_ = True
                yield numero, immagine
        finally:
            self._spegni(descrittore, mio)
            if passo.mia:
                passo.lascia()

    def _impara_senza(self, descrittore, carta, file_id: int, chiave: int,
                      tenute: set[int]) -> dict | None:
        from officina.modello import sagome as magazzino

        if magazzino.e_un_oggetto(chiave):
            return self._oggetto_senza(descrittore, carta, file_id, -chiave, tenute)
        return self._parte_senza(descrittore, carta, file_id, chiave, tenute)

    def _oggetto_senza(self, descrittore, carta, file_id: int, oggetto_id: int,
                       tenute: set[int]) -> dict | None:
        from officina.corpi import imparate
        from officina.corpi import oggetti_imparati as imp

        with self.archivio.lettura() as connessione:
            esempi = imp.esempi_di(connessione, oggetto_id)
        esempi = {tipo: [r for r in righe if r.get("file_id") != file_id
                         or (tipo != imp.NON_BUONA and int(r["fotogramma"]) in tenute)]
                  for tipo, righe in esempi.items()}
        segno = esiti_tenuti.firma_dei_dati(imp.VERSIONE, imparate.CASELLE, carta.nome,
                                            carta.versione, esempi)
        if (gia := self._studio_di_prima(file_id, -oggetto_id, segno)) is not None:
            return gia
        saltati = self.saltati
        fatti = {}
        scelti = imp.da_guardare(esempi)
        for numero, immagine in self._impronte(descrittore, carta, [r for _, r in scelti]):
            tipo, riga = scelti[numero]
            impronte = imparate.impronte_delle_caselle(descrittore, carta, immagine)
            quadro = imp.quadro_da(tipo, riga, immagine, impronte, esempi[imp.BUONA])
            if quadro is not None:
                fatti[numero] = quadro
        quadri = [fatti[numero] for numero in sorted(fatti)]
        allenato = imp.allena_su(quadri, oggetto_id, imp.soglia_alla_cieca(quadri))
        if allenato is None:
            return None
        return self._tieni_lo_studio(file_id, -oggetto_id, segno, saltati, {
            "pesi": imparate.in_byte(allenato.modello), "soglia": float(allenato.soglia),
            "larga": float(allenato.larga), "alta": float(allenato.alta)})

    def _studio_di_prima(self, file_id: int, chiave: int, segno: str | None) -> dict | None:
        gia = esiti_tenuti.prendi_lo_studio(self.archivio, file_id, chiave, segno)
        self._studio_ripreso = gia is not None
        return gia

    def _tieni_lo_studio(self, file_id: int, chiave: int, segno: str | None, saltati: int,
                         spec: dict) -> dict:
        if self.saltati == saltati:
            esiti_tenuti.tieni_lo_studio(self.archivio, file_id, chiave, segno, spec)
        return spec

    def _parte_senza(self, descrittore, carta, file_id: int, nodo_id: int,
                     tenute: set[int]) -> dict | None:
        from officina.corpi import imparate

        with self.archivio.lettura() as connessione:
            parte_id = parte_del_nodo(connessione, nodo_id)
            sagome_ = [] if parte_id is None else imparate.sagome_della_parte(connessione,
                                                                             parte_id)
        sagome_ = [s for s in sagome_ if s.get("file_id") != file_id
                   or int(s["fotogramma"]) in tenute]
        segno = esiti_tenuti.firma_dei_dati(imparate.CASELLE, carta.nome, carta.versione, sagome_)
        if (gia := self._studio_di_prima(file_id, nodo_id, segno)) is not None:
            return gia
        saltati = self.saltati
        fatti = {}
        for numero, immagine in self._impronte(descrittore, carta, sagome_):
            esempio = imparate.esempio_da(descrittore, carta, immagine, sagome_[numero])
            if esempio is not None:
                fatti[numero] = esempio
        esempi = [fatti[numero] for numero in sorted(fatti)]
        if len(esempi) < imparate.MINIMO_SAGOME:
            return None
        fatto = imparate.allena(esempi)
        if fatto is None:
            return None
        modello, resoconto = fatto
        return self._tieni_lo_studio(file_id, nodo_id, segno, saltati, {
            "pesi": imparate.in_byte(modello), "soglia": float(resoconto["soglia"])})


_prova: ProvaSulVideo | None = None
_serratura = threading.Lock()


def la_prova(archivio, fabbrica: Callable[[object], ProvaSulVideo] | None = None
             ) -> ProvaSulVideo:
    global _prova
    with _serratura:
        if _prova is not None and _prova.archivio is archivio:
            return _prova
        if _prova is not None:
            _prova.ferma()
        _prova = (fabbrica or ProvaSulVideo)(archivio)
        return _prova


def sta_girando() -> bool:
    return _prova is not None and _prova.lavoro.sta_lavorando


def ferma_alla_chiusura(aspetta: float = 0.0) -> None:
    if sta_girando():
        _prova.ferma(aspetta)
