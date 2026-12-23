from __future__ import annotations

import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from officina import registro
from officina.archivio import accesso
from officina.archivio.database import adesso, tutti, uno
from officina.errori import ErroreOfficina
from officina.doppioni import decisioni as doppioni_decisioni
from officina.modello import file_media, salute_file, scatti, segnalazioni
from officina.modello.scatti import Filtro

from officina.web import da_sistemare as casi
from officina.web import riquadri, tempi
from officina.web.strade import base, comune, importazione

strada = APIRouter()

qui_o_portatile = [Depends(base.solo_qui_o_dal_portatile)]

_detto_della_salute: dict = {}


def _dillo(testo: str, guasti: list[str] | None = None) -> None:
    _detto_della_salute.clear()
    _detto_della_salute.update({"testo": testo, "guasti": guasti or []})


@strada.get("/elenchi")
def elenchi():
    return RedirectResponse("/sistemare", status_code=303)


def _quante_senza_data(connessione) -> int:
    return scatti.conta(connessione, Filtro(senza_data=True))


@strada.get("/sistemare", response_class=HTMLResponse)
def da_sistemare(richiesta: Request):
    orologio = [time.perf_counter()]

    def segna(nome: str) -> None:
        adesso = time.perf_counter()
        tempi.segna("dentro", f"da sistemare: {nome}", adesso - orologio[0], 200)
        orologio[0] = adesso

    archivio = accesso.aperto()
    casi.il_computer(archivio, di_nuovo=True)
    segna("copie, modelli e spazio")
    insieme = base.comune(richiesta, "sistemare")
    segna("menu")
    modelli = comune.lavoro_modelli.come_va()
    with archivio.lettura() as connessione:
        quadri = []
        for caso in insieme["domande"]:
            quadri.append(riquadri.riquadro(connessione, archivio, caso,
                                            guasto=modelli.get("guasto") or ""))
            segna(caso.replace("-", " "))
        senza_data = _quante_senza_data(connessione)
        decisi = doppioni_decisioni.il_conto(connessione)["decisi"]
        segna("controlli da fare a mano")

    detto = _detto_della_salute.copy()
    _detto_della_salute.clear()
    pagina = base.pagine.TemplateResponse(richiesta, "sistemare.html", {
        **insieme,
        "riquadri": quadri,
        "detto": detto,
        "lavoro_doppioni": comune.lavoro_doppioni.come_va(),
        "scarica_modelli": modelli["sta_lavorando"],
        "quante_senza_data": senza_data,
        "doppioni_decisi": decisi,
    })
    segna("pagina scritta")
    return pagina


@strada.get("/sistemare/elenco/{caso}", response_class=HTMLResponse)
def un_elenco(richiesta: Request, caso: str, da: int = 0):
    if caso not in casi.CON_ELENCO:
        raise HTTPException(status_code=404)
    with accesso.aperto().lettura() as connessione:
        pezzo = riquadri.pezzo_di_elenco(connessione, caso, min(max(da, 0), 10 ** 9))
    return base.pagine.TemplateResponse(richiesta, "_ds_elenco.html", {"request": richiesta, **pezzo})


@strada.get("/api/sistemare/scatti/{caso}")
def gli_scatti_del_caso(caso: str):
    if caso not in casi.DA_SCEGLIERE:
        raise HTTPException(status_code=404)
    with accesso.aperto().lettura() as connessione:
        return {"scatti": casi.scatti_del_caso(connessione, caso)}


@strada.post("/elenchi/visto/{caso}")
def visto(caso: str):
    tipo = casi.SEGNALAZIONI.get(caso)
    if tipo is None:
        raise HTTPException(status_code=404)
    with accesso.aperto().scrittura() as connessione:
        segnalazioni.riprova(connessione, tipo)
    _dillo("Va bene, non te lo chiedo più. I file non sono stati toccati.")
    return RedirectResponse("/sistemare", status_code=303)


def _riprova_una(riga_id: int) -> None:
    motore = importazione.motore_attuale()
    with accesso.aperto().lettura() as connessione:
        riga = uno(connessione, "SELECT * FROM non_importati WHERE id = ?", riga_id)
    if riga is None:
        raise ErroreOfficina("Questa riga non c'è più.")
    percorso = Path(riga["percorso"])
    try:
        motore._importa(percorso)
    except ErroreOfficina as errore:
        motore._segna_non_importato(percorso, errore.codice, errore.messaggio)
        return
    except Exception as errore:                         # noqa: BLE001
        registro.errore("elenchi.riprova_fallita",
                        **registro.dove_si_e_rotto(errore))
        motore._segna_non_importato(
            percorso, "corrotto",
            f"Con «{percorso.name}» è andato storto di nuovo qualcosa che non "
            "avevo previsto. Il file non è stato toccato: resta qui.",
        )
        return
    with accesso.aperto().scrittura() as connessione:
        connessione.execute("DELETE FROM non_importati WHERE id = ?", (riga_id,))


@strada.post("/elenchi/riprova/{riga_id}")
def riprova(riga_id: int):
    _riprova_una(riga_id)
    return RedirectResponse("/sistemare", status_code=303)


@strada.post("/elenchi/riprova-tutti")
def riprova_tutti():
    with accesso.aperto().lettura() as connessione:
        righe = tutti(connessione, "SELECT id FROM non_importati")
    for riga in righe:
        try:
            _riprova_una(riga["id"])
        except ErroreOfficina:
            continue
    with accesso.aperto().lettura() as connessione:
        restano = casi.quanti(connessione, casi.NON_IMPORTATI)
    _dillo("Fatto: adesso sono in Galleria." if not restano
           else "Ho riprovato: un file non si legge ancora." if restano == 1
           else f"Ho riprovato: {restano} file non si leggono ancora.")
    return RedirectResponse("/sistemare", status_code=303)


@strada.post("/elenchi/schermate-tienile")
def schermate_tienile():
    with accesso.aperto().scrittura() as connessione:
        connessione.execute(
            "UPDATE segnalazioni SET risolta = 1 WHERE tipo = 'schermata'"
        )
        connessione.execute(
            "INSERT INTO segnalazioni (tipo, scatto_id, creata_il, risolta) "
            "SELECT 'schermata', s.id, ?, 1 FROM scatti s "
            "WHERE s.fuori_archivio = 0 AND s.sembra_schermata = 1 AND NOT EXISTS "
            "(SELECT 1 FROM segnalazioni g WHERE g.scatto_id = s.id AND g.tipo = 'schermata')",
            (adesso(),))
    return RedirectResponse("/sistemare", status_code=303)


@strada.post("/elenchi/schermate-fuori-archivio")
def schermate_fuori():
    with accesso.aperto().scrittura() as connessione:
        connessione.execute(
            "UPDATE scatti SET fuori_archivio = 1 WHERE sembra_schermata = 1"
        )
        connessione.execute(
            "UPDATE segnalazioni SET risolta = 1 WHERE tipo = 'schermata'"
        )
    return RedirectResponse("/sistemare", status_code=303)


@strada.post("/elenchi/controlla-i-file")
def controlla_i_file():
    esito = file_media.controlla_presenza_senza_fermare(accesso.aperto())
    registro.evento("archivio.controllo_file", spariti=esito["spariti"],
                    tornati=esito["tornati"],
                    rimessi_in_coda=esito["rimessi_in_coda"])
    with accesso.aperto().lettura() as connessione:
        mancano = casi.quanti(connessione, casi.NON_TROVATI)
    _dillo("Ho controllato: tutti i file sono sul disco." if not mancano
           else "Ho controllato: un file non si trova ancora." if mancano == 1
           else f"Ho controllato: {mancano} file non si trovano ancora.")
    return RedirectResponse("/sistemare", status_code=303)


@strada.post("/elenchi/riprova-i-messi-da-parte")
def riprova_i_messi_da_parte():
    with accesso.aperto().scrittura() as connessione:
        quanti = segnalazioni.riprova(connessione, segnalazioni.NON_SI_APRE)
    registro.evento("archivio.rimessi_in_coda", quanti=quanti)
    _dillo("Li riprovo la prossima volta che parte l'intelligenza artificiale. "
           "Quelli che non si aprono tornano qui.")
    return RedirectResponse("/sistemare", status_code=303)


def _di_nuovo_alla_salute(testo: str, guasti: list[str] | None = None) -> RedirectResponse:
    _dillo(testo, guasti)
    return RedirectResponse("/sistemare#rovinati", status_code=303)


@strada.post("/elenchi/salute/ripara/{percorso_id}", dependencies=qui_o_portatile)
def salute_ripara(percorso_id: int):
    try:
        detto = salute_file.ripara(accesso.aperto(), percorso_id)
    except salute_file.RiparazioneFerma as guasto:
        return _di_nuovo_alla_salute(guasto.messaggio)
    registro.evento("salute.riparato", percorso_id=percorso_id)
    return _di_nuovo_alla_salute(detto)


@strada.post("/elenchi/salute/ripara-tutti", dependencies=qui_o_portatile)
def salute_ripara_tutti():
    riparati, guasti = salute_file.ripara_tutti(accesso.aperto())
    registro.evento("salute.riparati", quanti=riparati, non_riusciti=len(guasti))
    testo = ("Nessun file rimesso a posto." if not riparati
             else "Un file è di nuovo com'era." if riparati == 1
             else f"{riparati} file sono di nuovo com'erano.")
    return _di_nuovo_alla_salute(testo, guasti[:10])


@strada.post("/elenchi/salute/va-bene/{percorso_id}", dependencies=qui_o_portatile)
def salute_va_bene(percorso_id: int):
    try:
        salute_file.accetta(accesso.aperto(), percorso_id)
    except salute_file.RiparazioneFerma as guasto:
        return _di_nuovo_alla_salute(guasto.messaggio)
    return _di_nuovo_alla_salute(
        "Va bene: alla prossima importazione il programma lo riprende così com'è adesso.")


@strada.post("/elenchi/salute/controlla", dependencies=qui_o_portatile)
def salute_controlla():
    archivio = accesso.aperto()
    rivisti = salute_file.ricontrolla_quelli_da_riparare(archivio)
    giro = salute_file.un_giro(archivio, secondi=5.0)
    guardati = rivisti.guardati + giro.guardati
    if not guardati:
        return _di_nuovo_alla_salute("Non c'era niente da ricontrollare adesso: "
                                     "ogni file si riguarda circa una volta al mese.")
    rovinati = giro.rovinati + rivisti.rovinati
    cambiati = giro.cambiati + rivisti.cambiati
    testo = f"Ho ricontrollato {guardati} file"
    if not rovinati and not cambiati:
        testo += ": tutti sani."
    else:
        pezzi = []
        if rovinati:
            pezzi.append("uno si è rovinato" if rovinati == 1 else f"{rovinati} si sono rovinati")
        if cambiati:
            pezzi.append("uno è stato cambiato da un altro programma" if cambiati == 1
                         else f"{cambiati} sono stati cambiati da un altro programma")
        testo += ": " + " e ".join(pezzi) + "."
    return _di_nuovo_alla_salute(testo)
