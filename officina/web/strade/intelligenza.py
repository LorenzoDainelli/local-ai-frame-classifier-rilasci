from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from officina import registro
from officina.archivio import accesso
from officina.archivio.database import uno
from officina.errori import ErroreOfficina
from officina.modello import impronte as magazzino_impronte
from officina.modello import nodi as nodi_mod
from officina.volti import motore as volti_motore
from officina.volti import rilevatore as volti_rilevatore
from officina.volti import scheda as volti_scheda
from officina.corpi import motore as corpi_motore
from officina.corpi import rilevatore as corpi_rilevatore

from officina.web import in_disparte, lavori, sosta
from officina.web import passi as passi_mod
from officina.web.strade import base, comune, misura, persone
from officina.archivio import motore

strada = APIRouter()
solo_qui = [Depends(base.solo_da_questo_computer)]
_una_prova_alla_volta = threading.Lock()

@strada.post("/parole/leggi")
def leggi_le_scritte():
    leggi_le_scritte_in(accesso.aperto())
    return RedirectResponse("/intelligenza", status_code=303)


def leggi_le_scritte_in(archivio) -> bool:
    from officina import parole as parole_mod

    if not parole_mod.in_casa(archivio.dove.modelli):
        raise ErroreOfficina(
            "Il lettore delle scritte non è ancora in casa. Si scarica da "
            "Impostazioni, sotto «Dettagli tecnici».")
    if comune.lavoro_parole.sta_lavorando:
        return False
    if sosta.per_la_copia.aspetta(sosta.SCRITTE):
        return False
    if not in_disparte.A_PARTE:
        _parti_le_scritte(archivio)
        return True
    if not in_disparte.lancia(
            comune.lavoro_parole, "scritte", archivio.dove.nome,
            "officina.web.strade.intelligenza:scritte_di_la",
            ferma_con="officina.web.strade.intelligenza:ferma_le_scritte_di_la"):
        return False
    comune.passata_parole = in_disparte.PassataRiflessa("scritte", a="scritte")
    return True


def scritte_di_la(archivio):
    _parti_le_scritte(archivio)
    return comune.lavoro_parole


def ferma_le_scritte_di_la() -> None:
    if comune.passata_parole is not None:
        comune.passata_parole.ferma()


def _parti_le_scritte(archivio) -> None:

    from officina import parole as parole_mod
    from officina.parole import motore as parole_motore

    if not parole_mod.in_casa(archivio.dove.modelli):
        raise ErroreOfficina(
            "Il lettore delle scritte non è ancora in casa. Si scarica da "
            "Impostazioni, sotto «Dettagli tecnici».")
    if comune.lavoro_parole.sta_lavorando:
        return
    comune.passata_parole = parole_motore.Passata(archivio)
    passata = comune.passata_parole
    comune.lavoro_parole.numeri = {"fatti": 0, "totale": passata.quanti_mancano(),
                            "scritte": 0, "quanto_manca": "sto ancora misurando"}
    comune.lavoro_parole.parti(lambda: _leggi_le_scritte(passata), "parole")


def _leggi_le_scritte(passata) -> None:
    def al_passo(avanzamento) -> None:
        comune.lavoro_parole.numeri = {
            "fatti": avanzamento.letti + avanzamento.saltati,
            "totale": avanzamento.totale,
            "scritte": avanzamento.scritte,
            "quanto_manca": avanzamento.quanto_manca(),
        }

    passata.esegui(al_passo=al_passo)
    avanzamento = passata.avanzamento
    comune.lavoro_parole.di(
        f"Lette {avanzamento.letti} foto, trovate {avanzamento.scritte} "
        f"scritte in {avanzamento.con_qualcosa} di loro, "
        f"{avanzamento.descritte} descritte.")
    if avanzamento.saltati:
        comune.lavoro_parole.di(
            f"{avanzamento.saltati} non si sono lasciate leggere: "
            + ", ".join(f"{motivo} ({quante})"
                        for motivo, quante in avanzamento.motivi_saltati.items()))


@strada.post("/parole/ferma")
def ferma_le_scritte():
    sosta.per_la_copia.fermato_da_te(sosta.SCRITTE)
    ferma_la_lettura()
    return RedirectResponse("/intelligenza", status_code=303)


def ferma_la_lettura(aspetta: float = lavori.ATTESA_DOPO_FERMA) -> None:
    if comune.passata_parole is not None:
        comune.passata_parole.ferma()
    comune.lavoro_parole.aspetta_che_finisca(aspetta)


@strada.get("/api/parole")
def api_parole():
    aspetta = sosta.per_la_copia.aspetta_la_copia(sosta.SCRITTE)
    return JSONResponse({**comune.lavoro_parole.come_va(), "aspetta_la_copia": aspetta})


def parti_i_corpi(archivio) -> None:
    manca = corpi_rilevatore.cosa_manca(archivio.dove.modelli)
    if manca:
        raise ErroreOfficina(manca)
    if comune.lavoro_corpi.sta_lavorando:
        return
    comune.passata_corpi = corpi_motore.Passata(archivio)
    passata = comune.passata_corpi
    quanti = passata.quanti_mancano()
    comune.lavoro_corpi.parti(lambda: _guarda_i_corpi(passata), "corpi")
    comune.lavoro_corpi.numeri.setdefault("totale", quanti)
    comune.lavoro_corpi.numeri.setdefault("fatti", 0)
    comune.lavoro_corpi.numeri.setdefault("quanto_manca", "sto ancora misurando")


def _guarda_i_corpi(passata) -> None:
    from officina.parole.motore import Avanzamento as Misuratore

    partito = time.monotonic()

    def al_passo(avanzamento) -> None:
        fatti = avanzamento.fatti + avanzamento.saltati
        misura = Misuratore(totale=avanzamento.totale)
        misura.letti = fatti
        if fatti >= 3:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / fatti
        _metti_corpi("corpi", {
            "fatti": fatti + avanzamento.gia_fatti,
            "totale": avanzamento.totale + avanzamento.gia_fatti,
            "corpi": avanzamento.corpi,
            "quanto_manca": misura.quanto_manca(),
        })

    passi = passi_mod.Passi(comune.lavoro_corpi, PASSI_DEI_CORPI,
                            lambda: _stime_dei_corpi(passata))
    comune.passi_corpi = passi
    fermata = lambda: passata.fermata          # noqa: E731
    try:
        def i_corpi() -> None:
            passata.esegui(al_passo=al_passo)
            comune.lavoro_corpi.di(passata.avanzamento.a_parole())

        passi.fai("corpi", i_corpi, fermata)
        passi.fai("punti", lambda: _rifai_i_punti(passata), fermata)
        passi.fai("figure", lambda: _fai_le_figure(passata), fermata)
        passi.fai("superfici", lambda: _fai_le_superfici(passata), fermata)
        passi.fai("aiuti", lambda: _guarda_gli_aiuti_delle_persone(passata), fermata)
        passi.fai("parti", lambda: _cerca_le_parti(passata), fermata)
        passi.fai("imparate", lambda: _cerca_le_parti_imparate(passata), fermata)
        passi.fai("oggetti", lambda: _cerca_gli_oggetti(passata), fermata)
        passi.fai("figli", lambda: _riconosci_i_figli(passata), fermata)
        passi.fai("chi_e", lambda: cerca_chi_e(
            passata.archivio, comune.lavoro_corpi, fermato=fermata,
            segna=lambda numeri: _metti_corpi("chi_e", numeri)), fermata)
        passi.fai("stanze", lambda: _fai_le_stanze(passata), fermata)
    finally:
        comune.passi_corpi = None


PASSI_DEI_CORPI = {
    "corpi": "Corpi",
    "punti": "Punti del corpo",
    "figure": "Figure",
    "superfici": "Superfici",
    "aiuti": "Aiuti delle persone",
    "parti": "Parti del corpo",
    "imparate": "Parti imparate",
    "oggetti": "Oggetti",
    "figli": "Figli degli oggetti",
    "chi_e": "Chi è",
    "stanze": "Stanze",
}


def _metti_corpi(chiave: str, numeri: dict) -> None:
    passi = comune.passi_corpi
    if passi is None:
        comune.lavoro_corpi.numeri = numeri
        return
    altro = {k: v for k, v in numeri.items() if k not in ("fatti", "totale", "quanto_manca")}
    passi.segna(chiave, numeri.get("fatti", 0), numeri.get("totale", 0),
                numeri.get("quanto_manca", ""), **altro)


def _stime_dei_corpi(passata) -> dict[str, int]:
    archivio = passata.archivio
    modelli = archivio.dove.modelli
    stime: dict[str, int] = {"chi_e": 1}

    def prova(chiave: str, conta) -> None:
        try:
            stime[chiave] = int(conta() or 0)
        except Exception as guasto:          # noqa: BLE001
            registro.avviso("passi.stima_saltata", passo=registro.Parola(chiave),
                            motivo=registro.Parola(type(guasto).__name__))

    prova("corpi", passata.quanti_mancano)
    with archivio.lettura() as connessione:
        from officina.corpi import figure, imparate, superfici
        from officina.corpi import parti as parti_del_corpo
        from officina.modello import parti as elenco_delle_parti
        from officina.stanza import costruzione

        prova("punti", lambda: corpi_motore.quanti_da_ripuntare_senza_aprire(connessione))
        if not figure.cosa_manca(modelli):
            prova("figure", lambda: figure.quanti_mancano_senza_aprire(connessione))
        if not superfici.cosa_manca(modelli):
            prova("superfici", lambda: superfici.quanti_mancano_senza_aprire(connessione))
        prova("aiuti", lambda: uno(
            connessione, "SELECT count(*) AS q FROM aiuti a JOIN persone p "
            "ON p.id = a.persona_id WHERE p.stato != 'cestino' AND a.guardato IS NULL")["q"])
        if not parti_del_corpo.cosa_manca(modelli):
            prova("parti", lambda: elenco_delle_parti.quanti_mancano(connessione))
        prova("imparate", lambda: imparate.quanti_mancano(connessione))
        from officina.corpi import oggetti as oggetti_lavoro
        from officina.modello import oggetti as elenco_degli_oggetti

        if not oggetti_lavoro.cosa_manca(modelli):
            prova("oggetti", lambda: elenco_degli_oggetti.quanti_mancano(connessione))
            from officina.corpi import figli_oggetti

            if not figli_oggetti.Riconoscimento.cosa_manca(modelli):
                prova("figli", lambda: figli_oggetti.quanti_mancano(connessione))
        if not costruzione.cosa_manca(modelli):
            prova("stanze", lambda: len(costruzione.da_fare(connessione)))
    return stime


def _guarda_gli_aiuti_delle_persone(passata_corpi) -> None:
    from officina.corpi import aiuti_persona

    passata = aiuti_persona.Passata(passata_corpi.archivio, rilevatore=passata_corpi.rilevatore,
                                    fermato=lambda: passata_corpi.fermata)

    def al_passo(avanzamento) -> None:
        _metti_corpi("aiuti", {"fatti": avanzamento.fatti + avanzamento.saltati,
                                      "totale": avanzamento.totale, "corpi": avanzamento.corpi,
                                      "quanto_manca": ""})

    try:
        if passata.esegui(al_passo=al_passo).totale:
            comune.lavoro_corpi.di(passata.avanzamento.a_parole())
    except ErroreOfficina as errore:
        comune.lavoro_corpi.di(errore.messaggio.split("\n")[0])


def _fai_le_superfici(passata_corpi) -> None:
    from officina.corpi import superfici
    from officina.parole.motore import Avanzamento as Misuratore

    if superfici.cosa_manca(passata_corpi.archivio.dove.modelli):
        return
    passata = superfici.Passata(passata_corpi.archivio, fermato=lambda: passata_corpi.fermata)
    partito = time.monotonic()

    def al_passo(avanzamento) -> None:
        misura = Misuratore(totale=avanzamento.totale)
        misura.letti = avanzamento.fatti
        if avanzamento.fatti >= 3:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / avanzamento.fatti
        _metti_corpi("superfici", {
            "fatti": avanzamento.fatti,
            "totale": avanzamento.totale,
            "corpi": avanzamento.superfici,
            "quanto_manca": misura.quanto_manca(),
        })

    if passata.esegui(al_passo=al_passo).totale:
        comune.lavoro_corpi.di(passata.avanzamento.a_parole())


def _fai_le_stanze(passata_corpi) -> None:
    from officina.parole.motore import Avanzamento as Misuratore
    from officina.stanza import costruzione

    manca = costruzione.cosa_manca(passata_corpi.archivio.dove.modelli)
    if manca:
        comune.lavoro_corpi.di(manca.split("\n")[0])
        return
    passata = costruzione.Passata(passata_corpi.archivio, fermato=lambda: passata_corpi.fermata)
    partito = time.monotonic()

    def al_passo(avanzamento) -> None:
        misura = Misuratore(totale=avanzamento.totale)
        misura.letti = avanzamento.fatti
        if avanzamento.fatti:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / avanzamento.fatti
        _metti_corpi("stanze", {
            "fatti": avanzamento.fatti,
            "totale": avanzamento.totale,
            "corpi": avanzamento.foto_messe,
            "quanto_manca": misura.quanto_manca(),
        })

    if passata.esegui(al_passo=al_passo).totale:
        comune.lavoro_corpi.di(passata.avanzamento.a_parole())


def _rifai_i_punti(passata) -> None:
    from officina.parole.motore import Avanzamento as Misuratore

    partito = time.monotonic()

    def al_passo(fatti: int, totale: int) -> None:
        misura = Misuratore(totale=totale)
        misura.letti = fatti
        if fatti >= 3:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / fatti
        _metti_corpi("punti", {"fatti": fatti, "totale": totale, "corpi": 0,
                                      "quanto_manca": misura.quanto_manca()})

    rifatti = passata.rifai_i_punti(al_passo=al_passo)
    if rifatti:
        comune.lavoro_corpi.di(f"punti del corpo rifatti per {rifatti} persone")


def _cerca_le_parti(passata_corpi) -> None:
    from officina.corpi import parti
    from officina.parole.motore import Avanzamento as Misuratore

    if parti.cosa_manca(passata_corpi.archivio.dove.modelli):
        return
    passata = parti.Passata(passata_corpi.archivio, fermato=lambda: passata_corpi.fermata)
    if not passata.quanti_mancano():
        return
    partito = time.monotonic()

    def al_passo(avanzamento) -> None:
        fatti = avanzamento.fatti + avanzamento.saltati
        misura = Misuratore(totale=avanzamento.totale)
        misura.letti = fatti
        if fatti >= 3:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / fatti
        _metti_corpi("parti", {
            "fatti": fatti,
            "totale": avanzamento.totale,
            "corpi": avanzamento.parti,
            "quanto_manca": misura.quanto_manca(),
        })

    try:
        passata.esegui(al_passo=al_passo)
    except ErroreOfficina as errore:
        comune.lavoro_corpi.di(errore.messaggio.split("\n")[0])
        return
    comune.lavoro_corpi.di(passata.avanzamento.a_parole())


def _cerca_gli_oggetti(passata_corpi) -> None:
    from officina.corpi import oggetti

    if oggetti.cosa_manca(passata_corpi.archivio.dove.modelli):
        return
    passata = oggetti.Passata(passata_corpi.archivio, fermato=lambda: passata_corpi.fermata)
    if passata.quanti_mancano():
        _passa_gli_oggetti(passata)


def _riconosci_i_figli(passata_corpi) -> None:
    from officina.corpi import figli_oggetti

    archivio = passata_corpi.archivio
    if figli_oggetti.Riconoscimento.cosa_manca(archivio.dove.modelli):
        return
    lavoro = figli_oggetti.Riconoscimento(archivio, fermato=lambda: passata_corpi.fermata)
    try:
        lavoro.esegui()
    except ErroreOfficina as errore:
        comune.lavoro_corpi.di(errore.messaggio.split("\n")[0])
        return
    comune.lavoro_corpi.di(lavoro.avanzamento.a_parole())


def _passa_gli_oggetti(passata) -> None:
    from officina.parole.motore import Avanzamento as Misuratore

    partito = time.monotonic()

    def al_passo(avanzamento) -> None:
        fatti = avanzamento.fatti + avanzamento.saltati
        misura = Misuratore(totale=avanzamento.totale)
        misura.letti = fatti
        if fatti >= 3:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / fatti
        _metti_corpi("oggetti", {
            "fatti": fatti,
            "totale": avanzamento.totale,
            "corpi": avanzamento.trovati,
            "quanto_manca": misura.quanto_manca(),
        })

    try:
        passata.esegui(al_passo=al_passo)
    except ErroreOfficina as errore:
        comune.lavoro_corpi.di(errore.messaggio.split("\n")[0])
        return
    comune.lavoro_corpi.di(passata.avanzamento.a_parole())


def _cerca_le_parti_imparate(passata_corpi) -> None:
    from officina.corpi import imparate
    from officina.parole.motore import Avanzamento as Misuratore

    passata = imparate.Passata(passata_corpi.archivio, fermato=lambda: passata_corpi.fermata)
    try:
        if not passata.quanti_mancano():
            return
    except Exception as guasto:          # noqa: BLE001
        registro.errore("imparate.non_contate", **registro.dove_si_e_rotto(guasto))
        return
    partito = time.monotonic()

    def al_passo(avanzamento) -> None:
        fatti = avanzamento.fatti + avanzamento.saltati
        misura = Misuratore(totale=avanzamento.totale)
        misura.letti = fatti
        if fatti >= 3:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / fatti
        _metti_corpi("imparate", {
            "fatti": fatti,
            "totale": avanzamento.totale,
            "corpi": avanzamento.parti,
            "quanto_manca": misura.quanto_manca(),
        })

    try:
        passata.esegui(al_passo=al_passo)
    except ErroreOfficina as errore:
        comune.lavoro_corpi.di(errore.messaggio.split("\n")[0])
        return
    comune.lavoro_corpi.di(passata.avanzamento.a_parole())


def _fai_le_figure(passata_corpi) -> None:
    from officina.corpi import figure
    from officina.parole.motore import Avanzamento as Misuratore

    manca = figure.cosa_manca(passata_corpi.archivio.dove.modelli)
    if manca:
        comune.lavoro_corpi.di(manca.split("\n")[0])
        return
    passata = figure.Passata(passata_corpi.archivio, fermato=lambda: passata_corpi.fermata)
    partito = time.monotonic()

    def al_passo(avanzamento) -> None:
        fatti = avanzamento.fatti + avanzamento.saltati
        misura = Misuratore(totale=avanzamento.totale)
        misura.letti = fatti
        if fatti >= 3:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / fatti
        _metti_corpi("figure", {
            "fatti": fatti,
            "totale": avanzamento.totale,
            "corpi": avanzamento.figure,
            "quanto_manca": misura.quanto_manca(),
        })

    passata.esegui(al_passo=al_passo)
    comune.lavoro_corpi.di(passata.avanzamento.a_parole())


def cerca_chi_e(archivio, lavoro, fermato=None, segna=None) -> None:
    from officina.corpi import chi_e, vestiti_a_parole
    from officina.parole.motore import Avanzamento as Misuratore

    try:
        vestiti_a_parole.prepara(archivio)
    except ErroreOfficina as errore:
        lavoro.di("i nomi dei vestiti aspettano SigLIP 2: " + errore.messaggio.split("\n")[0])
    except Exception as guasto:
        registro.errore("chi_e.parole_dei_vestiti_rotte", **registro.dove_si_e_rotto(guasto))
    passata = chi_e.Passata(archivio, fermato=fermato)
    partito = time.monotonic()

    def al_passo(avanzamento) -> None:
        misura = Misuratore(totale=avanzamento.totale)
        misura.letti = avanzamento.fatti
        if avanzamento.fatti:
            misura.ms_per_scatto = (time.monotonic() - partito) * 1000 / avanzamento.fatti
        numeri = {
            "fatti": avanzamento.fatti,
            "totale": avanzamento.totale,
            "corpi": avanzamento.proposte,
            "quanto_manca": misura.quanto_manca(),
        }
        if segna is not None:
            segna(numeri)
        else:
            lavoro.numeri = numeri

    passata.esegui(al_passo=al_passo)
    lavoro.di(passata.avanzamento.a_parole())


IA_IN_FILA = ("impronte", "volti", "corpi", "scritte")


def sotto_lavoro_ia(chiave: str):
    return {"impronte": comune.lavoro_impronte_passata, "volti": comune.lavoro_volti,
            "corpi": comune.lavoro_corpi, "scritte": comune.lavoro_parole}[chiave]


def _ferma_il_sotto_lavoro(chiave: str) -> None:
    passata = {"impronte": comune.coda_impronte, "volti": comune.passata_volti,
               "corpi": comune.passata_corpi, "scritte": comune.passata_parole}[chiave]
    if passata is not None:
        passata.ferma()


def _la_fila_ia(archivio) -> None:
    partenze = {"impronte": misura.parti_le_impronte, "volti": persone.parti_i_volti,
                "corpi": parti_i_corpi, "scritte": _parti_le_scritte}
    for chiave in IA_IN_FILA:
        if comune.fila_ia["fermata"]:
            break
        if chiave not in comune.fila_ia["scelti"]:
            continue
        comune.fila_ia["adesso"] = chiave
        sotto = sotto_lavoro_ia(chiave)
        try:
            partenze[chiave](archivio)
        except ErroreOfficina:
            comune.fila_ia["dove_guasto"] = chiave
            raise
        while sotto.sta_lavorando:
            if comune.fila_ia["fermata"]:
                _ferma_il_sotto_lavoro(chiave)
            time.sleep(0.5)
        if sotto.guasto:
            comune.fila_ia["dove_guasto"] = chiave
            guasto = ErroreOfficina(sotto.guasto, codice="ia_" + chiave)
            guasto.dettaglio = sotto.dettaglio
            raise guasto
    comune.fila_ia["adesso"] = ""


def _pezzi_che_mancano(archivio) -> int:
    from officina.apprendimento import pezzi, proposte
    from officina.descrittori import pronti, scheda

    try:
        with archivio.lettura() as connessione:
            nome, _ = proposte.scegli_descrittore(connessione)
            if not nome or nome not in pronti(archivio.dove.modelli):
                return 0
            return pezzi.quanti_da_fare(connessione, nome, scheda(nome).versione)
    except Exception:
        return 0


def quanti_mancano_ia(archivio) -> dict:
    from officina.descrittori import pronti
    from officina.parole import magazzino as scritte
    from officina import parole as parole_mod

    from officina.descrittori import TIPI
    from officina.importazione import gruppi

    with archivio.lettura() as connessione:
        quanti_scatti = misura.quanti_scatti_in_archivio(connessione)
        avanzamento = magazzino_impronte.avanzamento(connessione)
        nel_gruppo = gruppi.clausola(connessione, "intelligenza")
        if nel_gruppo:
            riga = uno(connessione, "SELECT count(*) AS q FROM scatti s "
                       "WHERE s.fuori_archivio = 0" + nel_gruppo)
            quanti_scatti = riga["q"] if riga else 0
        impronte_per_tipo = {
            t.scheda.nome: magazzino_impronte.quanti_da_fare(
                connessione, t.scheda.nome, t.scheda.versione)
            for t in TIPI if t.scheda.nome in pronti(archivio.dove.modelli)} if nel_gruppo else {}
        try:
            volti_mancano = volti_motore.quanti_mancano_senza_aprire(connessione)
        except Exception:
            volti_mancano = 0
        stanze_mancano = 0
        corpi_da_guardare = 0
        try:
            corpi_da_guardare = corpi_motore.quanti_mancano_senza_aprire(connessione)
            corpi_mancano = (corpi_da_guardare
                             + corpi_motore.quanti_da_ripuntare_senza_aprire(connessione))
        except Exception:
            corpi_mancano = 0
        try:
            from officina.corpi import figure

            if not figure.cosa_manca(archivio.dove.modelli):
                corpi_mancano += figure.quanti_mancano_senza_aprire(connessione)
        except Exception:
            pass
        try:
            from officina.corpi import superfici

            if not superfici.cosa_manca(archivio.dove.modelli):
                corpi_mancano += superfici.quanti_mancano_senza_aprire(connessione)
        except Exception:
            pass
        try:
            from officina.corpi import parti as parti_del_corpo
            from officina.modello import parti as elenco_delle_parti

            if not parti_del_corpo.cosa_manca(archivio.dove.modelli):
                corpi_mancano += elenco_delle_parti.quanti_mancano(connessione)
        except Exception:
            pass
        try:
            from officina.corpi import imparate

            corpi_mancano += imparate.quanti_mancano(connessione)
        except Exception:
            pass
        try:
            from officina.corpi import oggetti as oggetti_lavoro
            from officina.modello import oggetti as elenco_degli_oggetti

            if not oggetti_lavoro.cosa_manca(archivio.dove.modelli):
                corpi_mancano += elenco_degli_oggetti.quanti_mancano(connessione)
            from officina.corpi import figli_oggetti

            if (not oggetti_lavoro.cosa_manca(archivio.dove.modelli)
                    and not figli_oggetti.Riconoscimento.cosa_manca(archivio.dove.modelli)):
                corpi_mancano += figli_oggetti.quanti_mancano(connessione)
        except (ErroreOfficina, *motore.Error) as guasto:
            registro.avviso("oggetti.non_contati", motivo=registro.tipo_di(guasto))
        try:
            from officina.stanza import costruzione

            if costruzione.ci_sono(archivio.dove.modelli):
                stanze_mancano = len(costruzione.da_fare(connessione))
        except Exception:
            pass
        corpi_mancano += stanze_mancano
        try:
            scritte_mancano = scritte.quanti_da_leggere(
                connessione, parole_mod.SCHEDA.nome, parole_mod.SCHEDA.versione)
        except Exception:
            scritte_mancano = 0
    righe = [r for r in misura.righe_impronte(avanzamento, quanti_scatti, archivio.dove.modelli)
             if r["nome"] in pronti(archivio.dove.modelli)]
    impronte_mancano = max((impronte_per_tipo.get(r["nome"], r["totale"] - r["scatti"])
                            for r in righe), default=quanti_scatti)
    if nel_gruppo:
        impronte_mancano = min(impronte_mancano, quanti_scatti)
    return {"totale": quanti_scatti,
            "impronte": max(0, impronte_mancano),
            "pezzi": _pezzi_che_mancano(archivio),
            "volti": volti_mancano,
            "corpi": corpi_mancano,
            "corpi_da_guardare": corpi_da_guardare,
            "stanze": stanze_mancano,
            "scritte": scritte_mancano,
            "modelli_impronte": [r["titolo"] for r in righe]}


def impronte_da_sole() -> bool:
    return (comune.lavoro_impronte_passata.sta_lavorando
            and not comune.lavoro_ia.sta_lavorando)


def chi_tiene_la_scheda() -> str:
    cosa = comune.lavoro_ia.numeri.get("in_attesa_della_scheda") or ""
    return lavori.NOMI_NEL_TURNO.get(cosa, cosa)


def come_va_la_fila_ia() -> dict:
    corre = comune.lavoro_ia.sta_lavorando
    lavori_qui = {}
    for chiave in IA_IN_FILA:
        sotto = sotto_lavoro_ia(chiave)
        numeri = dict(sotto.numeri)
        if chiave == "impronte" and comune.coda_impronte is not None and (
                sotto.sta_lavorando or comune.fila_ia["adesso"] == "impronte"):
            from officina.descrittori import SCHEDE

            scatti_fatti, scatti_totale = comune.coda_impronte.scatti
            numeri = {"fatti": scatti_fatti, "totale": scatti_totale,
                      "percento": int(comune.coda_impronte.percentuale or 0),
                      "quanto_manca": comune.coda_impronte.quanto_manca(),
                      "modelli": [{**riga, "titolo": SCHEDE[riga["nome"]].titolo.split(" (")[0]}
                                  for riga in comune.coda_impronte.per_modello()]}
        elif numeri.get("totale"):
            numeri["percento"] = min(99, int(numeri.get("fatti", 0) * 100 / numeri["totale"]))
        lavori_qui[chiave] = {"sta_lavorando": sotto.sta_lavorando, **numeri}
    return {
        "sta_lavorando": corre,
        "scelti": list(comune.fila_ia["scelti"]),
        "adesso": comune.fila_ia["adesso"] if corre else "",
        "sta_fermando": corre and comune.fila_ia["fermata"],
        "guasto": "" if corre else comune.lavoro_ia.guasto,
        "dettaglio": "" if corre else comune.lavoro_ia.dettaglio,
        "dove_guasto": "" if corre else comune.fila_ia["dove_guasto"],
        "lavori": lavori_qui,
        "aspetta_la_copia": sosta.per_la_copia.aspetta_la_copia(sosta.IA),
        "impronte_da_sole": impronte_da_sole(),
        "aspetta_la_scheda": chi_tiene_la_scheda() if corre else "",
    }


@strada.get("/intelligenza/perche-mancano", response_class=HTMLResponse)
def pagina_perche_mancano(richiesta: Request):
    from officina.impronte import perche

    from officina.impronte import giusto

    archivio = accesso.aperto()
    return base.pagine.TemplateResponse(richiesta, "perche-mancano.html", {
        **base.comune(richiesta, "intelligenza"),
        "cosa": perche.guarda(archivio),
        "giusti": giusto.caricati(archivio),
        "tolti": _tolti(archivio),
    })


def _tolti(archivio) -> list[dict]:
    from officina.modello import tolti

    with archivio.lettura() as connessione:
        return tolti.elenco(connessione)


@strada.post("/api/perche-mancano/{scatto_id}/giusto")
async def api_il_file_giusto(scatto_id: int, file: UploadFile = File(...)):
    from officina.immagini import consegna
    from officina.impronte import giusto

    try:
        return await consegna.subito(giusto.ricevi, accesso.aperto(), scatto_id,
                                     file.filename or "", file.file)
    finally:
        await file.close()


@strada.post("/api/perche-mancano/{scatto_id}/togli")
def api_togli_il_file_giusto(scatto_id: int):
    from officina.impronte import giusto

    giusto.togli(accesso.aperto(), scatto_id)
    return {"tolto": True}


@strada.post("/api/perche-mancano/{scatto_id}/togli-dal-programma")
def api_togli_dal_programma(scatto_id: int, tagli: str = Form("")):
    from officina.impronte import perche
    from officina.modello import tolti

    scelta = {"togli": True, "tieni": False}.get(tagli)
    try:
        fatto = perche.togli_dal_programma(accesso.aperto(), scatto_id, scelta)
    except tolti.NonSiToglie as errore:
        return JSONResponse({"messaggio": errore.messaggio, "codice": errore.codice},
                            status_code=409)
    return {"tolto": True, "nome": fatto["nome"], "tagli_rimasti": fatto["tagli_rimasti"]}


@strada.post("/api/tolti-dal-programma/{tolto_id}/rimetti")
def api_rimetti_nel_programma(tolto_id: int):
    from officina.modello import tolti

    with accesso.aperto().scrittura() as connessione:
        if not tolti.rimetti(connessione, tolto_id):
            return JSONResponse({"messaggio": "Non c'è più in questo elenco."},
                                status_code=404)
    return {"rimesso": True}


@strada.post("/api/perche-mancano/salva")
def api_salva_i_file_giusti():
    from officina.impronte import giusto

    return giusto.salva(accesso.aperto())


@strada.post("/intelligenza/perche-mancano/{scatto_id}/apri", dependencies=solo_qui)
def apri_la_cartella_dello_scatto(scatto_id: int):
    from officina.importazione import pagina
    from officina.impronte import perche
    from officina.modello import file_media

    with accesso.aperto().lettura() as connessione:
        principale = file_media.quello_da_guardare(
            file_media.di_scatto(connessione, scatto_id))
        riga = uno(connessione, "SELECT percorso FROM percorsi WHERE file_id = ? "
                   "ORDER BY presente DESC, id LIMIT 1",
                   principale["id"]) if principale else None
    cartella = perche.cartella_di(riga["percorso"]) if riga else None
    if cartella is None:
        raise ErroreOfficina("Di questo scatto non conosco la cartella.")
    if pagina.perche_staccata(cartella):
        raise ErroreOfficina("Non trovo la cartella: forse il disco non è attaccato.")
    try:
        pagina.apri_in_esplora(cartella)
    except OSError:
        raise ErroreOfficina("Esplora risorse non si è aperto.") from None
    return RedirectResponse("/intelligenza/perche-mancano", status_code=303)


def _quanti_sotto(attivi) -> dict[int, int]:
    figli: dict[int, list[int]] = {}
    for riga in attivi:
        if riga["genitore_id"] is not None:
            figli.setdefault(riga["genitore_id"], []).append(riga["id"])
    conto: dict[int, int] = {}

    def conta(nodo_id: int, strada_fatta: frozenset) -> int:
        if nodo_id not in conto:
            conto[nodo_id] = sum(1 + conta(figlio, strada_fatta | {nodo_id})
                                 for figlio in figli.get(nodo_id, [])
                                 if figlio not in strada_fatta)
        return conto[nodo_id]

    for riga in attivi:
        conta(riga["id"], frozenset())
    return conto


def _minimo_delle_imparate() -> int:
    from officina.corpi import imparate

    return imparate.MINIMO_SAGOME


def _minimo_delle_foto() -> int:
    from officina.corpi import imparate

    return imparate.MINIMO_FOTO


def _stato_delle_imparate(connessione) -> list[dict]:
    from officina.corpi import imparate

    try:
        return imparate.stato_delle_parti(connessione)
    except Exception as guasto:          # noqa: BLE001
        registro.errore("imparate.stato_rotto", **registro.dove_si_e_rotto(guasto))
        return []


@strada.get("/intelligenza/parti", response_class=HTMLResponse)
def pagina_delle_parti(richiesta: Request):
    from officina.corpi import parti as lavoro
    from officina.modello import oggetti, parti

    archivio = accesso.aperto()
    with archivio.lettura() as connessione:
        elenco_oggetti = oggetti.elenco(connessione)
        oggetti_mancano = oggetti.quanti_mancano(connessione) if elenco_oggetti else 0
        oggetti_cercati = sum(1 for voce in elenco_oggetti if voce["parola"])
        elenco = parti.elenco(connessione)
        mancano = parti.quanti_mancano(connessione) if elenco else 0
        imparate = _stato_delle_imparate(connessione) if elenco else []
        con_persone = uno(connessione,
                          "SELECT count(DISTINCT scatto_id) AS q FROM corpi")["q"]
        attivi = nodi_mod.elenco(connessione)
        sotto = _quanti_sotto(attivi)
        percorsi = nodi_mod.tutti_i_percorsi(connessione)
        nodi_da_scegliere = sorted(
            ({"id": riga["id"], "percorso": percorsi[riga["id"]],
              "sotto": sotto[riga["id"]]}
             for riga in attivi),
            key=lambda voce: voce["percorso"].casefold())
    return base.pagine.TemplateResponse(richiesta, "parti-del-corpo.html", {
        **base.comune(richiesta, "intelligenza"),
        "elenco": elenco, "mancano": mancano, "con_persone": con_persone,
        "nodi": nodi_da_scegliere, "imparate": imparate,
        "imparate_minimo": _minimo_delle_imparate(),
        "imparate_minimo_foto": _minimo_delle_foto(),
        "manca_il_modello": lavoro.cosa_manca(archivio.dove.modelli),
        "al_massimo": parti.QUANTE_AL_MASSIMO,
        "oggetti": elenco_oggetti, "oggetti_mancano": oggetti_mancano,
        "oggetti_cercati": oggetti_cercati,
        "oggetti_al_massimo": oggetti.CERCATI_AL_MASSIMO,
        "oggetti_profondita": oggetti.PROFONDITA_MASSIMA,
        "al_lavoro": comune.lavoro_ia.sta_lavorando or comune.lavoro_corpi.sta_lavorando,
    })


@strada.get("/intelligenza/oggetti/{oggetto_id}/ripassa", response_class=HTMLResponse)
def pagina_ripassa_oggetto(richiesta: Request, oggetto_id: int):
    from officina.modello import oggetti

    with accesso.aperto().lettura() as connessione:
        oggetto = oggetti.uno_solo(connessione, oggetto_id)
        if oggetto is None or not oggetto["parola"]:
            return RedirectResponse("/intelligenza/parti#pdc-oggetti", status_code=303)
        voci = oggetti.da_ripassare(connessione, oggetto_id)
        tutti_gli_oggetti = {voce["id"]: voce for voce in oggetti.elenco(connessione)}
        figli = [tutti_gli_oggetti[i] for i in oggetti.discendenti(connessione, oggetto_id)
                 if i != oggetto_id and i in tutti_gli_oggetti]
        quanti = tutti_gli_oggetti[oggetto_id]["da_ripassare"] if oggetto_id in tutti_gli_oggetti else 0
        livello_base = tutti_gli_oggetti[oggetto_id]["livello"] if oggetto_id in tutti_gli_oggetti else 0
    return base.pagine.TemplateResponse(richiesta, "oggetti-ripassa.html", {
        **base.comune(richiesta, "intelligenza"),
        "oggetto": oggetto, "voci": voci, "figli": figli, "quanti": quanti,
        "per_volta": oggetti.RIPASSATI_PER_VOLTA, "livello_base": livello_base,
    })


@strada.post("/intelligenza/parti")
def aggiungi_una_parte(nome: str = Form(""), parola: str = Form(""),
                       nodo: str = Form("")):
    from officina.modello import parti

    with accesso.aperto().scrittura() as connessione:
        nuova = parti.aggiungi(connessione, nome, parola)
        parti.scegli_il_nodo(connessione, nuova, int(nodo) if nodo.isdecimal() else None)
    registro.evento("parti.aggiunta")
    return RedirectResponse("/intelligenza/parti", status_code=303)


@strada.post("/intelligenza/parti/prova")
def prova_una_parola(parola: str = Form(""), nodo: str = Form("")):
    from officina.corpi import parti as lavoro

    archivio = accesso.aperto()
    manca = lavoro.cosa_manca(archivio.dove.modelli)
    if manca:
        raise ErroreOfficina(manca)
    if comune.lavoro_ia.sta_lavorando or comune.lavoro_corpi.sta_lavorando:
        raise ErroreOfficina("L'intelligenza artificiale sta lavorando: la prova si può "
                             "fare quando ha finito o quando la fermi.")
    if not _una_prova_alla_volta.acquire(blocking=False):
        raise ErroreOfficina("Sto già facendo una prova: aspetta che finisca.")
    try:
        if nodo.isdecimal():
            foto = lavoro.prova(archivio, parola, nodo_id=int(nodo))
        else:
            foto = lavoro.prova(archivio, parola)
    finally:
        _una_prova_alla_volta.release()
    return JSONResponse({"foto": foto})


def _oggetti_o_errore(fai) -> RedirectResponse:
    from officina.modello import oggetti

    with accesso.aperto().scrittura() as connessione:
        fai(oggetti, connessione)
    return RedirectResponse("/intelligenza/parti#pdc-oggetti", status_code=303)


@strada.post("/intelligenza/oggetti")
def aggiungi_un_oggetto(nome: str = Form(""), parola: str = Form(""),
                        genitore: str = Form("")):
    fuori = _oggetti_o_errore(lambda oggetti, connessione: oggetti.aggiungi(
        connessione, nome, parola, int(genitore) if genitore.isdecimal() else None))
    registro.evento("oggetti.aggiunto")
    return fuori


@strada.post("/intelligenza/oggetti/prova")
def prova_un_oggetto(parola: str = Form("")):
    from officina.corpi import oggetti as lavoro

    archivio = accesso.aperto()
    manca = lavoro.cosa_manca(archivio.dove.modelli)
    if manca:
        raise ErroreOfficina(manca)
    if comune.lavoro_ia.sta_lavorando or comune.lavoro_corpi.sta_lavorando:
        raise ErroreOfficina("L'intelligenza artificiale sta lavorando: la prova si può "
                             "fare quando ha finito o quando la fermi.")
    if not _una_prova_alla_volta.acquire(blocking=False):
        raise ErroreOfficina("Sto già facendo una prova: aspetta che finisca.")
    try:
        foto = lavoro.prova(archivio, parola)
    finally:
        _una_prova_alla_volta.release()
    return JSONResponse({"foto": foto})


@strada.post("/intelligenza/oggetti/{oggetto_id}")
def cambia_un_oggetto(oggetto_id: int, nome: str = Form(""), parola: str = Form("")):
    fuori = _oggetti_o_errore(lambda oggetti, connessione: oggetti.cambia(
        connessione, oggetto_id, nome, parola))
    registro.evento("oggetti.cambiato")
    return fuori


@strada.post("/intelligenza/oggetti/{oggetto_id}/togli")
def togli_un_oggetto(oggetto_id: int):
    fuori = _oggetti_o_errore(lambda oggetti, connessione: oggetti.togli(
        connessione, oggetto_id))
    registro.evento("oggetti.tolto")
    return fuori


@strada.post("/intelligenza/oggetti/{oggetto_id}/nodi")
def collega_un_nodo(oggetto_id: int, nodo: str = Form("")):
    if not nodo.isdecimal():
        raise ErroreOfficina("Scegli il nodo da collegare.")
    fuori = _oggetti_o_errore(lambda oggetti, connessione: oggetti.collega_nodo(
        connessione, oggetto_id, int(nodo)))
    registro.evento("oggetti.nodo_collegato")
    return fuori


@strada.post("/intelligenza/oggetti/{oggetto_id}/nodi/{nodo_id}/togli")
def scollega_un_nodo(oggetto_id: int, nodo_id: int):
    fuori = _oggetti_o_errore(lambda oggetti, connessione: oggetti.scollega_nodo(
        connessione, oggetto_id, nodo_id))
    registro.evento("oggetti.nodo_scollegato")
    return fuori


@strada.post("/intelligenza/parti/{parte_id}")
def cambia_una_parte(parte_id: int, nome: str = Form(""), parola: str = Form(""),
                     nodo: str = Form("")):
    from officina.modello import parti

    with accesso.aperto().scrittura() as connessione:
        parti.cambia(connessione, parte_id, nome, parola)
        parti.scegli_il_nodo(connessione, parte_id,
                             int(nodo) if nodo.isdecimal() else None)
    registro.evento("parti.cambiata")
    return RedirectResponse("/intelligenza/parti", status_code=303)


@strada.post("/intelligenza/parti/{parte_id}/togli")
def togli_una_parte(parte_id: int):
    from officina.modello import parti

    with accesso.aperto().scrittura() as connessione:
        parti.togli(connessione, parte_id)
    registro.evento("parti.tolta")
    return RedirectResponse("/intelligenza/parti", status_code=303)


@strada.get("/intelligenza", response_class=HTMLResponse)
def pagina_intelligenza(richiesta: Request):
    from officina import parole as parole_mod
    from officina.descrittori import pronti

    archivio = accesso.aperto()
    mancano = quanti_mancano_ia(archivio)
    in_casa = {
        "impronte": bool(pronti(archivio.dove.modelli)),
        "volti": not volti_rilevatore.cosa_manca(archivio.dove.modelli),
        "corpi": not corpi_rilevatore.cosa_manca(archivio.dove.modelli),
        "scritte": parole_mod.in_casa(archivio.dove.modelli),
    }
    return base.pagine.TemplateResponse(richiesta, "intelligenza.html", {
        **base.comune(richiesta, "intelligenza"),
        "mancano": mancano,
        "in_casa": in_casa,
        "fila": come_va_la_fila_ia(),
        "volti_dove": _volti_dove(archivio),
        "tempi": _tempi(archivio),
        "avviso_scritte": _avviso_scritte(archivio),
        **base.ambito_della_pagina(archivio, "intelligenza"),
    })


AVVISO_SCRITTE = "avviso_scritte_visto"


def _avviso_scritte(archivio) -> bool:
    from officina import parole as parole_mod
    from officina.parole import magazzino as scritte

    if archivio.impostazione(AVVISO_SCRITTE) == parole_mod.SCHEDA.versione:
        return False
    try:
        with archivio.lettura() as connessione:
            return scritte.ci_sono_letture_vecchie(
                connessione, parole_mod.SCHEDA.nome, parole_mod.SCHEDA.versione)
    except Exception:
        return False


@strada.post("/api/intelligenza/avviso-scritte")
def avviso_scritte_visto():
    from officina import parole as parole_mod

    accesso.aperto().imposta(AVVISO_SCRITTE, parole_mod.SCHEDA.versione)
    return JSONResponse({"fatto": True})


def parti_la_fila(archivio, scelti) -> bool:
    voluti = [chiave for chiave in IA_IN_FILA if chiave in (scelti or [])]
    if not voluti or comune.lavoro_ia.sta_lavorando:
        return False
    if sosta.per_la_copia.aspetta(sosta.IA, scelti=voluti):
        return False
    if impronte_da_sole():
        misura.ferma_le_impronte(aspetta=0)
    comune.fila_ia.update({"scelti": voluti, "adesso": "", "fermata": False,
                    "dove_guasto": ""})
    if in_disparte.A_PARTE:
        nome = archivio.dove.nome
        return comune.lavoro_ia.parti(lambda: in_disparte.ponte(nome, voluti),
                                      "intelligenza")
    return comune.lavoro_ia.parti(lambda: _la_fila_ia(archivio), "intelligenza")


@strada.post("/intelligenza/avvia")
def avvia_l_intelligenza(scelti: list[str] = Form([])):
    parti_la_fila(accesso.aperto(), scelti)
    return RedirectResponse("/intelligenza", status_code=303)


@strada.post("/api/intelligenza/scelta")
def scelta_dell_intelligenza(chiave: str = Form(...), acceso: bool = Form(...)):
    if chiave in IA_IN_FILA and comune.lavoro_ia.sta_lavorando:
        adesso = comune.fila_ia["adesso"]
        gia = IA_IN_FILA.index(adesso) if adesso in IA_IN_FILA else -1
        if IA_IN_FILA.index(chiave) > gia:
            scelti = set(comune.fila_ia["scelti"])
            (scelti.add if acceso else scelti.discard)(chiave)
            comune.fila_ia["scelti"] = [k for k in IA_IN_FILA if k in scelti]
            in_disparte.manda("scelti", comune.fila_ia["scelti"])
    return JSONResponse(come_va_la_fila_ia())


def ferma_la_fila() -> None:
    comune.fila_ia["fermata"] = True
    in_disparte.ferma()
    if comune.fila_ia["adesso"]:
        _ferma_il_sotto_lavoro(comune.fila_ia["adesso"])
    comune.lavoro_ia.aspetta_che_finisca(2.0)


@strada.post("/intelligenza/ferma")
def ferma_l_intelligenza():
    sosta.per_la_copia.fermato_da_te(sosta.IA)
    ferma_la_fila()
    return RedirectResponse("/intelligenza", status_code=303)


def _tempi(archivio=None) -> dict[str, str | None]:
    from officina.corpi import motore as corpi_motore
    from officina.volti import motore as volti_motore

    try:
        archivio = archivio or accesso.aperto()
        modelli = archivio.dove.modelli
        return {"volti": volti_motore.tempi_da_mostrare(modelli),
                "corpi": corpi_motore.tempi_da_mostrare(modelli)}
    except Exception:
        return {"volti": None, "corpi": None}


def _volti_dove(archivio=None) -> str | None:
    try:
        archivio = archivio or accesso.aperto()
        return volti_scheda.da_mostrare(volti_scheda.nei_modelli(archivio.dove.modelli))
    except Exception:
        return None


@strada.get("/api/intelligenza")
def api_intelligenza(solo_fila: bool = False):
    if solo_fila:
        return JSONResponse({**come_va_la_fila_ia(), "volti_dove": _volti_dove(),
                             "tempi": _tempi()})
    return JSONResponse({**come_va_la_fila_ia(),
                         "mancano": quanti_mancano_ia(accesso.aperto())})
