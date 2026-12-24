from __future__ import annotations

import base64
import binascii

from fastapi import APIRouter, Request
from fastapi.responses import Response

from officina.archivio import accesso
from officina.errori import ErroreOfficina
from officina.immagini import consegna
from officina.modello import file_media, frasi, sposta_sagome
from officina.modello import sagome as magazzino
from officina.parole import a_parole
from officina.ritocco import maschere, scelta, strumento, tagli
from officina.web import (
    fotogrammi_in_ram,
    live_sagome,
    proposte_sagome,
    riallena_sagome,
    seguire,
    seguire_sagome,
)
from officina.web import ritocco as ritocco_web
from officina.web.strade import ritocco as ritocco_strade
from officina.web.strade import ritocco_video, scatto

strada = APIRouter()

NON_SI_CAPISCE = "La sagoma non si capisce: riprova a cliccare o a disegnare."
NON_C_E = "Questa sagoma non c'è più: forse l'hai già tolta."
NIENTE = ("Qui SAM non ha trovato niente: clicca più al centro della cosa, oppure "
          "disegnala tu col pennello o col contorno.")
LATO_MASSIMO = 8192
NON_PRONTO = "Il video non è ancora pronto: aspetta che finisca di prepararlo."
FUORI = "Questo fotogramma non c'è nel video: torna indietro e riprova."
CAMBIATA = ("Questa sagoma è appena cambiata perché l'IA la sta seguendo di nuovo: "
            "guardala e vota ancora.")
VISTA = ("fotogramma", "x", "y", "w", "h", "area")
NODI_INSIEME = 64
DOVE_PER_VOLTA = 40
ANCORA_SEGUE = ("Sto ancora seguendo questa sagoma nel video: aspetta che finisca o fermala, "
                "poi spostala.")
NON_SI_FERMA = ("Sto ancora seguendo una sagoma nel movimento e non si è fermata in tempo: "
                "non ho tolto niente. Riprova fra poco.")
SENZA_IL_PRIMO = ("Prima fai la sagoma del primo nel video, poi aggiungi l'altro uguale.")
NESSUNA_DA_SEGUIRE = ("Nessuno dei nodi scelti ha ancora una sagoma su un fotogramma: "
                      "disegnala per almeno un nodo, poi premi Segui.")


def _intero(valore, *, minimo: int = 0, massimo: int = 10 ** 9) -> int:
    if isinstance(valore, bool) or not isinstance(valore, int) or not minimo <= valore <= massimo:
        raise ValueError
    return valore


def _chiave(valore) -> int:
    chiave = _intero(valore, minimo=-(10 ** 9))
    if chiave == 0:
        raise ValueError
    return chiave


async def _corpo(richiesta: Request) -> dict:
    try:
        dati = await richiesta.json()
    except ValueError:
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None
    if not isinstance(dati, dict):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce")
    return dati


def _la_foto(file_id: int):
    return ritocco_strade._da_guardare(file_id)


def _guarda(file_id: int) -> dict:
    cartella = ritocco_strade._cartella_di_sam3()
    percorso, chiave = _la_foto(file_id)
    dati = ritocco_web.al_clic.guarda(cartella, chiave, percorso)
    return {"larghezza": dati["larghezza"], "altezza": dati["altezza"], "dove": dati["dove"]}


def in_png(dati: bytes | None) -> dict | None:
    disegnata = scelta.in_png(dati) if dati else None
    if disegnata is None:
        return None
    png, dove = disegnata
    return {**dove, "png": base64.b64encode(png).decode("ascii")}


def _scegli(file_id: int, punti: list) -> dict:
    cartella = ritocco_strade._cartella_di_sam3()
    percorso, chiave = _la_foto(file_id)
    dati = ritocco_web.al_clic.scegli(cartella, chiave, percorso, punti, None)
    disegnata = in_png(dati["maschera"])
    if disegnata is None:
        return {"vuota": True, "messaggio": NIENTE, "dove": dati["dove"]}
    return {"vuota": False, **disegnata, "punteggio": round(float(dati["punteggio"]), 4),
            "dove": dati["dove"]}


def leggi_la_maschera(dati: dict) -> bytes:
    larghezza = _intero(dati.get("larghezza"), minimo=1, massimo=LATO_MASSIMO)
    altezza = _intero(dati.get("altezza"), minimo=1, massimo=LATO_MASSIMO)
    x = _intero(dati.get("x"), massimo=larghezza - 1)
    y = _intero(dati.get("y"), massimo=altezza - 1)
    larga = _intero(dati.get("larga"), minimo=1, massimo=larghezza - x)
    alta = _intero(dati.get("alta"), minimo=1, massimo=altezza - y)
    png = base64.b64decode(str(dati.get("png") or ""), validate=True)
    pezzo = strumento.dal_browser(png, larga, alta)
    compressa = maschere.comprimi(pezzo, (x, y), larghezza, altezza)
    if not compressa:
        raise ErroreOfficina("La sagoma è vuota: clicca sulla cosa o disegnala, poi salva.",
                             codice="sagoma_vuota")
    return compressa


def elenco(connessione, scatto_id: int) -> list[dict]:
    return [{**voce, "da_controllare": bool(voce["da_controllare"]), "buona": bool(voce["buona"])}
            for voce in magazzino.di_scatto(connessione, scatto_id)]


def _salva(dati: dict) -> dict:
    scatto_id = _intero(dati.get("scatto_id"), minimo=1)
    file_id = _intero(dati.get("file_id"), minimo=1)
    nodo_id = _chiave(dati.get("nodo_id"))
    fotogramma = _intero(dati.get("fotogramma", magazzino.FOTO), minimo=magazzino.FOTO)
    come = dati.get("come")
    if come not in magazzino.FATTE_DALL_UTENTE:
        raise ValueError
    sicurezza = dati.get("sicurezza")
    if sicurezza is not None and not isinstance(sicurezza, (int, float)):
        raise ValueError
    da_seguire = dati.get("segui", True)
    if da_seguire is not True and da_seguire is not False:
        raise ValueError
    maschera = leggi_la_maschera(dati)
    istante_ms = None
    video = None
    if fotogramma == magazzino.FOTO:
        with accesso.aperto().lettura() as connessione:
            riga = file_media.per_id(connessione, file_id)
        if riga is None or riga["genere"] != "immagine":
            raise ErroreOfficina(ritocco_strade.NON_SI_SCEGLIE, codice="sagoma_non_si_sceglie")
    else:
        video = _video_pronto(file_id)
        _, _, _, preparato = video
        if fotogramma >= preparato["quanti"]:
            raise ErroreOfficina(FUORI, codice="sagoma_fuori_dal_video")
        if (dati["larghezza"], dati["altezza"]) != (preparato["larghezza"],
                                                    preparato["altezza"]):
            raise ValueError
        istante_ms = int(preparato.get("inizio") or 0) + int(preparato["istanti"][fotogramma])
    if video is not None:
        proposte_sagome.proponitore.lascia(file_id, nodo_id)
    with accesso.aperto().scrittura() as connessione:
        sagoma_id = magazzino.salva(connessione, scatto_id=scatto_id, file_id=file_id,
                                    nodo_id=nodo_id, maschera=maschera, come=come,
                                    fotogramma=fotogramma, istante_ms=istante_ms,
                                    sicurezza=None if sicurezza is None else float(sicurezza))
        if video is not None:
            seguire_sagome.seguitore.togli_le_figlie(connessione, file_id, nodo_id, sagoma_id)
        fuori = {"id": sagoma_id, "sagome": elenco(connessione, scatto_id)}
    if video is not None:
        riallena_sagome.riallenatore.conta(file_id, nodo_id)
    if video is None and da_seguire:
        live_sagome.riportatore.chiedi(scatto_id, file_id, nodo_id, come, maschera)
    if video is not None and da_seguire:
        cartella, percorso, chiave, preparato = video
        fuori["seguita"] = seguire_sagome.seguitore.parti(file_id, nodo_id, cartella, percorso,
                                                          chiave, preparato, fotogramma)
    return fuori


def _video_pronto(file_id: int) -> tuple:
    cartella = ritocco_strade._cartella_di_sam3()
    _, percorso, chiave = ritocco_video._il_video(file_id)
    preparato = seguire.inseguitore.video(file_id)
    if preparato.get("stato") != seguire.PRONTO or preparato.get("chiave") != chiave:
        raise ErroreOfficina(NON_PRONTO, codice="sagoma_video_non_pronto")
    return cartella, percorso, chiave, preparato


def _prepara(file_id: int) -> dict:
    cartella = ritocco_strade._cartella_di_sam3()
    _, percorso, chiave = ritocco_video._il_video(file_id)
    preparato = _da_mostrare(seguire.inseguitore.prepara(file_id, cartella, chiave, percorso))
    _tieni_in_ram(file_id)
    return preparato


def _tieni_in_ram(file_id: int) -> None:
    trovato = scatto._cosa_mostrare(file_id, True)
    if trovato is None:
        return
    _, percorso, impronta = trovato
    misura = consegna.lato_per_guardare(fotogrammi_in_ram.LATO_DELLA_PAGINA)
    fotogrammi_in_ram.magazzino.riempi(percorso, impronta, misura)


def _finito(file_id: int) -> dict:
    from officina.ritocco import quadri_salvati

    _, _, chiave = ritocco_video._il_video(file_id)
    trovato = scatto._cosa_mostrare(file_id, True)
    impronta = trovato[2] if trovato is not None else None
    seguire.inseguitore.dimentica(file_id)
    proposte_sagome.proponitore.lascia_il_video(file_id)
    with accesso.aperto().scrittura() as connessione:
        magazzino.dimentica_le_vuote(connessione, file_id)
    if impronta:
        fotogrammi_in_ram.magazzino.dimentica(impronta)
    return {"buttati": quadri_salvati.butta(accesso.aperto(), chiave, impronta)}


def _da_mostrare(preparato: dict) -> dict:
    return {chiave: valore for chiave, valore in preparato.items() if chiave != "chiave"}


def _pronto(file_id: int) -> dict:
    ritocco_video._il_video(file_id)
    return _da_mostrare(seguire.inseguitore.video(file_id))


def _scegli_nel_video(file_id: int, fotogramma: int, punti: list) -> dict:
    cartella, percorso, chiave, preparato = _video_pronto(file_id)
    if not 0 <= fotogramma < preparato["quanti"]:
        raise ErroreOfficina(FUORI, codice="sagoma_fuori_dal_video")
    dati = ritocco_web.al_clic.scegli(cartella, chiave, percorso, punti, None, fotogramma)
    disegnata = in_png(dati["maschera"])
    if disegnata is None:
        return {"vuota": True, "messaggio": NIENTE, "dove": dati["dove"]}
    return {"vuota": False, **disegnata, "punteggio": round(float(dati["punteggio"]), 4),
            "dove": dati["dove"]}


def striscia(connessione, file_id: int, nodo_id: int) -> list[dict]:
    return [{"id": riga["id"], "fotogramma": riga["fotogramma"], "come": riga["come"],
             "sicurezza": riga["sicurezza"], "buona": bool(riga["buona"]),
             "da_controllare": bool(riga["da_controllare"]),
             "controllata": bool(riga["controllata"]), "x": riga["x"], "y": riga["y"],
             "w": riga["w"], "h": riga["h"], "area": riga["area"],
             "proposta": riga["come"] == magazzino.SEGUITA and riga["origine_id"] is None}
            for riga in connessione.execute(
                "SELECT id, fotogramma, come, sicurezza, buona, da_controllare, controllata, "
                "x, y, w, h, area, origine_id FROM sagome WHERE file_id = ? AND chiave = ? AND fotogramma >= 0 "
                "ORDER BY fotogramma", (file_id, nodo_id))]


def _nel_video(file_id: int, nodo_id: int, proponi: bool = False) -> dict:
    with accesso.aperto().lettura() as connessione:
        righe = striscia(connessione, file_id, nodo_id)
        vuoti = sorted(magazzino.assenti(connessione, file_id, nodo_id))
    proposta = proposte_sagome.proponitore.stato(file_id, nodo_id)
    if proponi and proposta is None and not righe and not vuoti:
        proposta = _proponi(file_id, nodo_id)
    return {"seguita": seguire_sagome.seguitore.stato(file_id, nodo_id), "fotogrammi": righe,
            "assenti": vuoti, "proposta": proposta,
            "avviso": live_sagome.riportatore.avviso(file_id, nodo_id)}


def _proponi(file_id: int, nodo_id: int) -> dict | None:
    if not proposte_sagome.si_puo_chiedere(accesso.aperto(), file_id, nodo_id):
        return None
    try:
        video = _video_pronto(file_id)
    except ErroreOfficina:
        return None
    return proposte_sagome.proponitore.chiedi(file_id, nodo_id, *video)


def _assente(dati: dict, segna: bool) -> dict:
    scatto_id = _intero(dati.get("scatto_id"), minimo=1)
    file_id = _intero(dati.get("file_id"), minimo=1)
    nodo_id = _chiave(dati.get("nodo_id"))
    fotogramma = _intero(dati.get("fotogramma"), minimo=0)
    da_seguire = dati.get("segui", True)
    if da_seguire is not True and da_seguire is not False:
        raise ValueError
    cartella, percorso, chiave, preparato = _video_pronto(file_id)
    if fotogramma >= preparato["quanti"]:
        raise ErroreOfficina(FUORI, codice="sagoma_fuori_dal_video")
    proposte_sagome.proponitore.lascia(file_id, nodo_id)
    conferma = False
    with accesso.aperto().scrittura() as connessione:
        if segna:
            conferma = seguire_sagome.seguitore.gia_vuoto(connessione, file_id, nodo_id,
                                                         fotogramma)
            magazzino.segna_assente(connessione, scatto_id=scatto_id, file_id=file_id,
                                    nodo_id=nodo_id, fotogramma=fotogramma, conferma=conferma)
            if not conferma:
                seguire_sagome.seguitore.togli_oltre_il_vuoto(connessione, file_id, nodo_id,
                                                              fotogramma)
        else:
            magazzino.togli_assente(connessione, file_id, fotogramma, nodo_id)
    if segna:
        riallena_sagome.riallenatore.conta(file_id, nodo_id)
    fuori = {**_nel_video(file_id, nodo_id), "confermato": conferma}
    if da_seguire and not conferma:
        fuori["seguita"] = seguire_sagome.seguitore.parti(file_id, nodo_id, cartella, percorso,
                                                          chiave, preparato, fotogramma)
    return fuori


def leggi_dove_e_tutto(dati: dict) -> tuple[int, bool]:
    dove = dati.get("dove", 0)
    tutto = dati.get("tutto", False)
    if isinstance(dove, bool) or not isinstance(dove, int) or dove < 0:
        raise ValueError
    if tutto is not True and tutto is not False:
        raise ValueError
    return dove, tutto


def _segui_di_nuovo(file_id: int, nodo_id: int, dove: int = 0, tutto: bool = False) -> dict:
    cartella, percorso, chiave, preparato = _video_pronto(file_id)
    seguire_sagome.seguitore.parti(file_id, nodo_id, cartella, percorso, chiave, preparato,
                                   min(dove, max(int(preparato["quanti"]) - 1, 0)), tutto)
    return _nel_video(file_id, nodo_id)


def _aggiungi_un_altro(file_id: int, nodo_id: int, dati: dict) -> dict:
    fotogramma = _intero(dati.get("fotogramma"))
    maschera = leggi_la_maschera(dati)
    cartella, percorso, chiave, preparato = _video_pronto(file_id)
    if fotogramma >= preparato["quanti"]:
        raise ErroreOfficina(FUORI, codice="sagoma_fuori_dal_video")
    if (dati["larghezza"], dati["altezza"]) != (preparato["larghezza"], preparato["altezza"]):
        raise ValueError
    with accesso.aperto().lettura() as connessione:
        if not striscia(connessione, file_id, nodo_id):
            raise ErroreOfficina(SENZA_IL_PRIMO, codice="sagoma_senza_il_primo")
    proposte_sagome.proponitore.lascia(file_id, nodo_id)
    seguire_sagome.seguitore.aggiungi(file_id, nodo_id, cartella, percorso, chiave, preparato,
                                      fotogramma, maschera)
    return _nel_video(file_id, nodo_id)


def leggi_i_nodi(valori) -> tuple:
    if not isinstance(valori, list) or not 1 <= len(valori) <= NODI_INSIEME:
        raise ValueError
    return seguire_sagome.insieme(_chiave(valore) for valore in valori)


def _insieme(file_id: int, nodi: tuple) -> dict:
    with accesso.aperto().lettura() as connessione:
        per_nodo = {str(nodo): {"seguita": seguire_sagome.seguitore.stato(file_id, nodo),
                                "fotogrammi": striscia(connessione, file_id, nodo),
                                "assenti": sorted(magazzino.assenti(connessione, file_id, nodo))}
                    for nodo in nodi}
    return {"insieme": seguire_sagome.seguitore.stato_insieme(file_id, nodi), "nodi": per_nodo}


def _segui_insieme(file_id: int, nodi: tuple, dove: int = 0, tutto: bool = False) -> dict:
    cartella, percorso, chiave, preparato = _video_pronto(file_id)
    with accesso.aperto().lettura() as connessione:
        con_scelte = [nodo for nodo in nodi
                      if seguire_sagome.partenze(connessione, file_id, nodo)]
    if not con_scelte:
        raise ErroreOfficina(NESSUNA_DA_SEGUIRE, codice="sagome_niente_da_seguire")
    seguire_sagome.seguitore.parti_insieme(file_id, nodi, cartella, percorso, chiave,
                                           preparato,
                                           min(dove, max(int(preparato["quanti"]) - 1, 0)),
                                           tutto)
    return _insieme(file_id, nodi)


def _ferma_insieme(file_id: int, nodi: tuple) -> dict:
    seguire_sagome.seguitore.ferma(file_id, nodi)
    return _insieme(file_id, nodi)


def _di_scatto(scatto_id: int) -> dict:
    with accesso.aperto().lettura() as connessione:
        return {"sagome": elenco(connessione, scatto_id),
                "quante": magazzino.quante_nello_scatto(connessione, scatto_id)}


def _la_maschera(sagoma_id: int) -> bytes | None:
    with accesso.aperto().lettura() as connessione:
        riga = magazzino.per_id(connessione, sagoma_id)
    if riga is None:
        return None
    disegnata = scelta.in_png(riga["maschera"])
    return None if disegnata is None else disegnata[0]


def _togli(sagoma_id: int) -> dict:
    with accesso.aperto().scrittura() as connessione:
        riga = magazzino.per_id(connessione, sagoma_id)
        if riga is None:
            raise ErroreOfficina(NON_C_E, codice="sagoma_non_c_e")
        magazzino.togli(connessione, sagoma_id)
        return {"tolta": True, "sagome": elenco(connessione, riga["scatto_id"])}


def _togli_tutte(scatto_id: int) -> dict:
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        file_ids = [riga["id"] for riga in file_media.di_scatto(connessione, scatto_id)]
        movimento_id = live_sagome.movimento_di(connessione, scatto_id)
    live_sagome.riportatore.dimentica(scatto_id, movimento_id)
    for file_id in file_ids:
        proposte_sagome.proponitore.lascia_il_video(file_id)
    if not seguire_sagome.seguitore.lascia_i_file(file_ids):
        raise ErroreOfficina(NON_SI_FERMA, codice="sagoma_ancora_seguita")
    with archivio.scrittura() as connessione:
        quante = magazzino.togli_tutte(connessione, scatto_id)
        return {"tolte": quante, "sagome": elenco(connessione, scatto_id)}


def _sposta(scatto_id: int, da: int, a: int) -> dict:
    with accesso.aperto().lettura() as connessione:
        file_ids = [riga["file_id"] for riga in connessione.execute(
            "SELECT DISTINCT file_id FROM sagome WHERE scatto_id = ? AND chiave = ?",
            (scatto_id, da))]
    if any(seguire_sagome.seguitore.sta_seguendo(file_id, da) for file_id in file_ids):
        raise ErroreOfficina(ANCORA_SEGUE, codice="sagoma_ancora_seguita")
    with accesso.aperto().scrittura() as connessione:
        quante = sposta_sagome.sposta(connessione, scatto_id, da, a)
        if da > 0 or a > 0:
            tagli.segna_rivisto(connessione, scatto_id)
        return {"spostate": quante, "sagome": elenco(connessione, scatto_id)}


def _dove_spostare(scatto_id: int, da: int, cerca: str) -> dict:
    testo = cerca.strip().casefold()
    with accesso.aperto().lettura() as connessione:
        voci = sposta_sagome.dove(connessione)
    fuori = [voce for voce in voci if voce["id"] != da
             and (not testo or testo in voce["nome"].casefold() or testo in voce["via"].casefold())]
    return {"voci": fuori[:DOVE_PER_VOLTA]}


def _vista(dati: dict) -> dict | None:
    vista = dati.get("vista")
    if vista is None:
        return None
    if not isinstance(vista, dict) or any(
            isinstance(vista.get(chiave), bool) or not isinstance(vista.get(chiave), (int, float))
            for chiave in VISTA):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce")
    return {chiave: vista[chiave] for chiave in VISTA}


def _buona(sagoma_id: int, buona: bool, vista: dict | None = None,
           con_l_elenco: bool = True) -> dict:
    with accesso.aperto().scrittura() as connessione:
        riga = magazzino.per_id(connessione, sagoma_id)
        if riga is None:
            raise ErroreOfficina(NON_C_E, codice="sagoma_non_c_e")
        if vista is not None and any(riga[chiave] != vista[chiave] for chiave in VISTA):
            raise ErroreOfficina(CAMBIATA, codice="sagoma_cambiata")
        magazzino.segna_buona(connessione, sagoma_id, buona)
        if not con_l_elenco:
            return {"segnata": True}
        return {"sagome": elenco(connessione, riga["scatto_id"])}


VOTI_INSIEME = 500


def _buone(voti: list[tuple[int, dict]]) -> dict:
    segnate, cambiate = [], []
    with accesso.aperto().scrittura() as connessione:
        for sagoma_id, vista in voti:
            riga = magazzino.per_id(connessione, sagoma_id)
            if (riga is None or riga["come"] != magazzino.SEGUITA
                    or (riga["controllata"] and not riga["da_controllare"])
                    or any(riga[chiave] != vista[chiave] for chiave in VISTA)):
                cambiate.append(sagoma_id)
                continue
            magazzino.segna_buona(connessione, sagoma_id, True)
            segnate.append(sagoma_id)
    return {"segnate": segnate, "cambiate": cambiate}


@strada.post("/api/sagome/{file_id}/guarda")
async def api_guarda(file_id: int, richiesta: Request):
    return await consegna.con_sam(richiesta, _guarda, file_id)


@strada.post("/api/sagome/{file_id}/scegli")
async def api_scegli(file_id: int, richiesta: Request):
    dati = await _corpo(richiesta)
    try:
        punti = scelta.leggi_i_punti(dati.get("punti") or [])
        if not punti:
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None
    return await consegna.con_sam(richiesta, _scegli, file_id, punti)


@strada.post("/api/sagome/salva")
async def api_salva(richiesta: Request):
    dati = await _corpo(richiesta)
    try:
        return await consegna.subito(_salva, dati)
    except (ValueError, TypeError, KeyError, binascii.Error, OSError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None


@strada.post("/api/sagome/assente")
async def api_assente(richiesta: Request):
    dati = await _corpo(richiesta)
    try:
        return await consegna.subito(_assente, dati, True)
    except (ValueError, TypeError, KeyError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None


@strada.post("/api/sagome/assente/togli")
async def api_togli_assente(richiesta: Request):
    dati = await _corpo(richiesta)
    try:
        return await consegna.subito(_assente, dati, False)
    except (ValueError, TypeError, KeyError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None


@strada.post("/api/sagome/video/{file_id}/prepara")
async def api_prepara(file_id: int):
    return await consegna.subito(_prepara, file_id)


@strada.post("/api/sagome/video/{file_id}/finito")
async def api_finito(file_id: int):
    return await consegna.subito(_finito, file_id)


@strada.get("/api/sagome/video/{file_id}/pronto")
async def api_pronto(file_id: int):
    return await consegna.subito(_pronto, file_id)


@strada.post("/api/sagome/video/{file_id}/scegli")
async def api_scegli_nel_video(file_id: int, richiesta: Request):
    dati = await _corpo(richiesta)
    try:
        punti = scelta.leggi_i_punti(dati.get("punti") or [])
        fotogramma = _intero(dati.get("fotogramma"))
        if not punti:
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None
    return await consegna.con_sam(richiesta, _scegli_nel_video, file_id, fotogramma, punti)


@strada.get("/api/sagome/video/{file_id}/{nodo_id}")
async def api_nel_video(file_id: int, nodo_id: int, proponi: bool = False):
    return await consegna.subito(_nel_video, file_id, nodo_id, proponi)


async def _dove_e_tutto(richiesta: Request) -> tuple[int, bool]:
    dati = await _corpo(richiesta) if await richiesta.body() else {}
    try:
        return leggi_dove_e_tutto(dati)
    except (ValueError, TypeError, AttributeError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None


@strada.post("/api/sagome/video/{file_id}/{nodo_id}/segui")
async def api_segui_di_nuovo(file_id: int, nodo_id: int, richiesta: Request):
    dove, tutto = await _dove_e_tutto(richiesta)
    return await consegna.subito(_segui_di_nuovo, file_id, nodo_id, dove, tutto)


@strada.post("/api/sagome/video/{file_id}/{nodo_id}/aggiungi")
async def api_aggiungi_un_altro(file_id: int, nodo_id: int, richiesta: Request):
    dati = await _corpo(richiesta)
    try:
        nodo = _chiave(nodo_id)
        return await consegna.subito(_aggiungi_un_altro, file_id, nodo, dati)
    except (ValueError, TypeError, KeyError, binascii.Error, OSError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None


@strada.post("/api/sagome/video/{file_id}/{nodo_id}/ferma")
async def api_ferma(file_id: int, nodo_id: int):
    seguire_sagome.seguitore.ferma(file_id, nodo_id)
    return await consegna.subito(_nel_video, file_id, nodo_id)


def _nodi_della_richiesta(nodi: str) -> tuple:
    try:
        return leggi_i_nodi([int(pezzo) for pezzo in nodi.split(",") if pezzo.strip()])
    except (ValueError, TypeError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None


async def _nodi_del_corpo(richiesta: Request) -> tuple:
    dati = await _corpo(richiesta)
    try:
        return leggi_i_nodi(dati.get("nodi"))
    except (ValueError, TypeError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None


@strada.get("/api/sagome/insieme/{file_id}")
async def api_insieme(file_id: int, nodi: str = ""):
    return await consegna.subito(_insieme, file_id, _nodi_della_richiesta(nodi))


@strada.post("/api/sagome/insieme/{file_id}/segui")
async def api_segui_insieme(file_id: int, richiesta: Request):
    nodi = await _nodi_del_corpo(richiesta)
    dove, tutto = await _dove_e_tutto(richiesta)
    return await consegna.subito(_segui_insieme, file_id, nodi, dove, tutto)


@strada.post("/api/sagome/insieme/{file_id}/ferma")
async def api_ferma_insieme(file_id: int, richiesta: Request):
    nodi = await _nodi_del_corpo(richiesta)
    return await consegna.subito(_ferma_insieme, file_id, nodi)


@strada.get("/api/sagome/scatto/{scatto_id}")
async def api_di_scatto(scatto_id: int):
    return await consegna.subito(_di_scatto, scatto_id)


@strada.get("/api/sagome/{sagoma_id}/maschera")
async def api_maschera(sagoma_id: int):
    png = await consegna.subito(_la_maschera, sagoma_id)
    if png is None:
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@strada.post("/api/sagome/{sagoma_id}/togli")
async def api_togli(sagoma_id: int):
    return await consegna.subito(_togli, sagoma_id)


def _lascia_la_scheda() -> dict:
    if seguire_sagome.seguitore.sta_girando():
        return {"lasciata": False}
    return {"lasciata": ritocco_web.al_clic.lascia_se_fermo()}


@strada.post("/api/sagome/lascia-la-scheda")
async def api_lascia_la_scheda():
    return await consegna.subito(_lascia_la_scheda)


@strada.post("/api/sagome/scatto/{scatto_id}/togli-tutte")
async def api_togli_tutte(scatto_id: int):
    return await consegna.subito(_togli_tutte, scatto_id)


@strada.post("/api/sagome/scatto/{scatto_id}/sposta")
async def api_sposta(scatto_id: int, richiesta: Request):
    dati = await _corpo(richiesta)
    try:
        da, a = _chiave(dati.get("da")), _chiave(dati.get("a"))
    except ValueError:
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce") from None
    return await consegna.subito(_sposta, scatto_id, da, a)


@strada.get("/api/sagome/scatto/{scatto_id}/dove-spostare")
async def api_dove_spostare(scatto_id: int, da: int = 0, cerca: str = ""):
    return await consegna.subito(_dove_spostare, scatto_id, da, cerca[:100])


@strada.post("/api/sagome/{sagoma_id}/buona")
async def api_buona(sagoma_id: int, richiesta: Request):
    dati = await _corpo(richiesta)
    if not isinstance(dati.get("buona"), bool):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce")
    return await consegna.subito(_buona, sagoma_id, dati["buona"], _vista(dati),
                                 dati.get("elenco", True) is not False)


@strada.post("/api/sagome/buone")
async def api_buone(richiesta: Request):
    dati = await _corpo(richiesta)
    voci = dati.get("voti")
    if not isinstance(voci, list) or not voci or len(voci) > VOTI_INSIEME:
        raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce")
    voti = []
    for voce in voci:
        if not isinstance(voce, dict):
            raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce")
        vista = _vista(voce)
        if vista is None:
            raise ErroreOfficina(NON_SI_CAPISCE, codice="sagoma_non_si_capisce")
        voti.append((_intero(voce.get("id"), minimo=1), vista))
    return await consegna.subito(_buone, voti)



def _il_principale(connessione, scatto_id: int) -> tuple[int | None, bool]:
    riga = connessione.execute(
        "SELECT id, genere FROM file_media WHERE scatto_id = ? AND ruolo = 'principale' "
        "ORDER BY id LIMIT 1", (scatto_id,)).fetchone()
    if riga is None:
        return None, False
    return riga["id"], riga["genere"] == "video"


def _a_parole(scatto_id: int, nodo_id: int) -> dict:
    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        da_fare = a_parole.mancanti(connessione, archivio.dove.modelli, nodo_id)
    if da_fare["frasi"]:
        calcolati = a_parole.calcola(archivio.dove.modelli, da_fare)
        with archivio.scrittura() as connessione:
            a_parole.salva_i_vettori(connessione, da_fare, calcolati)
    with archivio.lettura() as connessione:
        file_id, video = _il_principale(connessione, scatto_id)
        return a_parole.proposta(connessione, archivio.dove.modelli, scatto_id, nodo_id,
                                 file_id, video=video)


def _rispondi_a_parole(scatto_id: int, nodo_id: int, dati: dict) -> dict:
    giusta = dati.get("giusta")
    if giusta is not True and giusta is not False:
        raise ValueError
    volte_ia = dati.get("volte_ia")
    volte_giuste = dati.get("volte_giuste")
    for numero in (volte_ia, volte_giuste):
        if numero is not None:
            _intero(numero)
    segni = dati.get("segni")
    if segni is not None:
        if not isinstance(segni, list) or len(segni) > frasi.VOLTE_MASSIME:
            raise ValueError
        segni = [_intero(t) for t in segni]
    perche_no = dati.get("perche_no")
    if perche_no is not None and not isinstance(perche_no, str):
        raise ValueError
    with accesso.aperto().scrittura() as connessione:
        file_id, _ = _il_principale(connessione, scatto_id)
        return a_parole.rispondi(connessione, scatto_id, nodo_id, giusta, file_id=file_id,
                                 volte_ia=volte_ia, volte_giuste=volte_giuste, segni=segni,
                                 perche_no=perche_no)


@strada.get("/api/parole/{scatto_id}/{nodo_id}")
async def api_a_parole(scatto_id: int, nodo_id: int):
    return await consegna.subito(_a_parole, scatto_id, nodo_id)


@strada.post("/api/parole/{scatto_id}/{nodo_id}/risposta")
async def api_rispondi_a_parole(scatto_id: int, nodo_id: int, richiesta: Request):
    dati = await _corpo(richiesta)
    try:
        return await consegna.subito(_rispondi_a_parole, scatto_id, nodo_id, dati)
    except (ValueError, TypeError):
        raise ErroreOfficina(NON_SI_CAPISCE, codice="parole_non_si_capisce") from None
