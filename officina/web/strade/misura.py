from __future__ import annotations

from fastapi import APIRouter, Form
from fastapi.responses import JSONResponse, RedirectResponse

from officina.archivio import accesso
from officina.archivio.database import uno
from officina.errori import (ErroreOfficina, PERCHE_SALTATO,
                             MOTIVO_SENZA_FRASE as _MOTIVO_SENZA_FRASE)

from officina.web import in_disparte, lavori, sosta
from officina.web.strade import base, comune

strada = APIRouter()


def contesto_impronte(archivio, avanzamento: list[dict], quanti_scatti: int) -> dict:
    sta_lavorando = comune.lavoro_impronte_passata.sta_lavorando
    return {
        "righe_impronte": righe_impronte(avanzamento, quanti_scatti,
                                          archivio.dove.modelli),
        "sta_calcolando": sta_lavorando,
        "guasto_impronte": "" if sta_lavorando else (comune.lavoro_impronte_passata.guasto or ""),
    }


def righe_impronte(avanzamento: list[dict], quanti_scatti: int,
                    cartella_modelli) -> list[dict]:
    from officina.descrittori import SENZA_MODELLO, TIPI, VISIVO, in_casa

    per_versione = {(riga["descrittore"], riga["versione"]): riga for riga in avanzamento}
    righe = []
    for tipo in TIPI:
        carta = tipo.scheda
        letta = per_versione.get((carta.nome, carta.versione))
        fatti = min(letta["scatti"], quanti_scatti) if letta else 0
        pronto = in_casa(carta.nome, cartella_modelli)
        if not pronto:
            stato = "da_scaricare"
        elif quanti_scatti and fatti >= quanti_scatti:
            stato = "fatte"
        elif fatti:
            stato = "a_meta"
        else:
            stato = "nessuna"
        if carta.famiglia == SENZA_MODELLO:
            sotto = "colori e bordi, senza IA"
        elif carta.famiglia == VISIVO:
            sotto = "sola visione"
        else:
            sotto = "immagini e parole"
        righe.append({
            "nome": carta.nome,
            "titolo": _titolo_corto(carta.titolo),
            "sotto": sotto,
            "pronto": pronto,
            "scatti": fatti,
            "totale": quanti_scatti,
            "impronte": letta["impronte"] if letta else 0,
            "percentuale": round(fatti * 100 / quanti_scatti, 1) if quanti_scatti else 0,
            "stato": stato,
        })
    return righe


def quanti_scatti_in_archivio(connessione) -> int:
    riga = uno(connessione, "SELECT count(*) AS q FROM scatti WHERE fuori_archivio = 0")
    return riga["q"] if riga else 0


def _quali_in_coda(descrittore: str, archivio) -> list[str]:
    from officina.descrittori import PREDEFINITO, SCHEDE, TIPI, pronti, superato_da

    disponibili = pronti(archivio.dove.modelli)
    voluto = descrittore or "tutti"
    if voluto in SCHEDE:
        dopo = superato_da(voluto, archivio.dove.modelli)
        if dopo:
            raise ErroreOfficina(
                f"{_titolo_corto(SCHEDE[voluto].titolo)} non fa più le impronte: le fa "
                f"{_titolo_corto(SCHEDE[dopo].titolo)} (regola 580).")
        if voluto not in disponibili:
            raise ErroreOfficina(
                f"{_titolo_corto(SCHEDE[voluto].titolo)} non è ancora scaricato. "
                "Si scarica da «Da sistemare», oppure in "
                "Impostazioni › Elaborazione si sceglie «tutti, uno dopo l'altro».")
        return [voluto]
    in_ordine = [tipo.scheda.nome for tipo in TIPI if tipo.scheda.nome in disponibili]
    return in_ordine or [PREDEFINITO]


@strada.post("/misura/impronte")
def parti_impronte(descrittore: str = Form(""), dove_torno: str = Form("")):
    parti_le_impronte_per(accesso.aperto(), descrittore)
    return RedirectResponse(base.torna_a(dove_torno, "/intelligenza"), status_code=303)


def parti_le_impronte_per(archivio, descrittore: str = "") -> bool:
    from officina.impronte.motore import Coda

    if comune.lavoro_impronte_passata.sta_lavorando or comune.lavoro_ia.sta_lavorando:
        return False
    quali = _quali_in_coda(descrittore, archivio)
    if not quali:
        return False
    if sosta.per_la_copia.aspetta(sosta.IMPRONTE,
                                                            descrittore=descrittore):
        return False
    comune.descrittore_chiesto = descrittore
    if in_disparte.A_PARTE:
        return in_disparte.lancia(
            comune.lavoro_impronte_passata, "impronte", archivio.dove.nome,
            "officina.web.strade.misura:impronte_di_la", (quali,),
            ferma_con="officina.web.strade.misura:ferma_di_la",
            racconta="officina.web.in_disparte:racconta_la_coda",
            applica="officina.web.in_disparte:applica_la_coda")
    comune.coda_impronte = Coda(archivio, quali)
    return comune.lavoro_impronte_passata.parti(comune.coda_impronte.esegui, "impronte")


def impronte_chieste() -> dict:
    return {"descrittore": comune.descrittore_chiesto}


def impronte_di_la(archivio, quali: list[str]):
    from officina.impronte.motore import Coda

    comune.coda_impronte = Coda(archivio, quali)
    comune.lavoro_impronte_passata.parti(comune.coda_impronte.esegui, "impronte")
    return comune.lavoro_impronte_passata


def ferma_di_la() -> None:
    if comune.coda_impronte is not None:
        comune.coda_impronte.ferma()


def parti_le_impronte(archivio) -> None:

    from officina.impronte.motore import Coda

    if comune.lavoro_impronte_passata.sta_lavorando:
        return
    comune.coda_impronte = Coda(archivio, _quali_in_coda("", archivio))
    comune.lavoro_impronte_passata.parti(comune.coda_impronte.esegui, "impronte")


@strada.post("/misura/impronte/ferma")
def ferma_impronte():
    from officina.impronte import rifacimento

    sosta.per_la_copia.fermato_da_te(sosta.IMPRONTE)
    rifacimento.del_programma.fermato_da_te()
    ferma_le_impronte()
    return RedirectResponse("/intelligenza", status_code=303)


def ferma_le_impronte(aspetta: float = lavori.ATTESA_DOPO_FERMA) -> None:
    if comune.coda_impronte is not None:
        comune.coda_impronte.ferma()
    comune.lavoro_impronte_passata.aspetta_che_finisca(aspetta)


def _perche_saltati(motivi: dict[str, int]) -> str:
    if not motivi:
        return ""
    pezzi = [f"{PERCHE_SALTATO.get(motivo, _MOTIVO_SENZA_FRASE)} ({quante})"
             for motivo, quante in sorted(motivi.items())]
    return ", ".join(pezzi)


@strada.get("/api/impronte")
def api_impronte():
    aspetta = sosta.per_la_copia.aspetta_la_copia(sosta.IMPRONTE)
    if comune.coda_impronte is None:
        return JSONResponse({"sta_lavorando": False,
                             "guasto": comune.lavoro_impronte_passata.guasto,
                             "aspetta_la_copia": aspetta})
    from officina.descrittori import SCHEDE

    adesso = comune.coda_impronte.adesso
    passata = comune.coda_impronte.passata
    di_adesso = passata.avanzamento if passata else None
    return JSONResponse({
        "sta_lavorando": comune.lavoro_impronte_passata.sta_lavorando,
        "guasto": comune.lavoro_impronte_passata.guasto,
        "descrittore": adesso,
        "titolo": SCHEDE[adesso].titolo if adesso else "",
        "in_coda": [SCHEDE[nome].titolo for nome in comune.coda_impronte.nomi],
        "passo": comune.coda_impronte.passo,
        "quanti_modelli": len(comune.coda_impronte.nomi),
        "totale": comune.coda_impronte.totale,
        "fatti": comune.coda_impronte.fatti,
        "impronte": comune.coda_impronte.impronte,
        "percentuale": comune.coda_impronte.percentuale,
        "quanto_manca": comune.coda_impronte.quanto_manca(),
        "saltati": comune.coda_impronte.saltati,
        "perche_saltati": _perche_saltati(comune.coda_impronte.motivi_saltati),
        "quali_saltati": [{"id": scatto_id,
                           "perche": PERCHE_SALTATO.get(motivo, _MOTIVO_SENZA_FRASE)}
                          for scatto_id, motivo in comune.coda_impronte.scatti_saltati],
        "dove_gira": comune.coda_impronte.dove_gira,
        "sta_aprendo": comune.coda_impronte.sta_aprendo,
        "sta_fermando": (comune.coda_impronte.fermata
                         and comune.lavoro_impronte_passata.sta_lavorando),
        "perche_ci_mette": comune.coda_impronte.perche_ci_mette(),
        "nomi": list(comune.coda_impronte.nomi),
        "finiti": [fatta.descrittore for fatta in comune.coda_impronte.finite],
        "adesso_resta": di_adesso.resta if di_adesso else 0,
        "adesso_impronte": di_adesso.impronte if di_adesso else 0,
        "adesso_quanto_manca": di_adesso.quanto_manca() if di_adesso else "",
        "aspetta_la_copia": aspetta,
    })


def _titolo_corto(titolo: str) -> str:
    return titolo.split(" (")[0]
