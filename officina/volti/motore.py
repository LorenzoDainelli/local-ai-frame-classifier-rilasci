from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from typing import Callable

from officina.importazione import gruppi
from officina import anticipo, cronometro, registro
from officina.archivio.accesso import Archivio
from officina.archivio.database import adesso, leggi_impostazione, tutti, uno
from officina.descrittori import torcia, vettori
from officina.errori import DaRifare, ErroreOfficina, FileNonLeggibile
from officina.immagini import lettura
from officina.modello import file_media, non_volti, segnalazioni
from officina.sicuro import dall_archivio
from officina.volti import rilevatore as rilevatore_mod
from officina.volti import specchio

LATO_DI_LAVORO = 1280
FILE_DEI_TEMPI = "tempi.json"
ETICHETTE_DEI_TEMPI = {
    "aprire": "aprire le foto",
    "preparare": "preparare e raddrizzare",
    "trovare": "trovare i volti",
    "riconoscere": "riconoscerli",
    "salvare": "salvare",
    "riposo": "pause per il caldo",
}


def tempi_da_mostrare(cartella_modelli) -> str | None:
    return cronometro.da_mostrare(
        rilevatore_mod.dove_stanno(cartella_modelli) / FILE_DEI_TEMPI, ETICHETTE_DEI_TEMPI)


@dataclass
class Avanzamento:
    fatti: int = 0
    saltati: int = 0
    volti: int = 0
    scatti_con_volti: int = 0
    totale: int = 0
    motivi: dict[str, int] = field(default_factory=dict)

    def a_parole(self) -> str:
        return (f"fatti {self.fatti} · saltati {self.saltati} · "
                f"volti {self.volti} · scatti con qualcuno {self.scatti_con_volti}")


class Passata:

    def __init__(self, archivio: Archivio, rilevatore=None,
                 intensita: int | None = None):
        self.archivio = archivio
        from officina import volti as volti_mod

        self.rilevatore = rilevatore or volti_mod.apri(
            archivio, sicurezza_minima=_quanta_prudenza(archivio))
        self.intensita = (intensita if intensita is not None
                          else int(archivio.impostazione("intensita_scheda") or 100))
        self.avanzamento = Avanzamento()
        self._fermati = threading.Event()

    def ferma(self) -> None:
        self._fermati.set()

    @property
    def fermata(self) -> bool:
        return self._fermati.is_set()


    def quanti_mancano(self) -> int:
        with self.archivio.lettura() as connessione:
            riga = uno(connessione, self._domanda_da_fare(
                "count(*) AS q", gruppi.clausola(connessione, "intelligenza"),
                con_i_piccoli(connessione)), self._modello(), self._versione())
        return riga["q"] if riga else 0

    def _domanda_da_fare(self, cosa: str, piu: str = "", piccoli: bool = False) -> str:
        return _domanda_da_fare(cosa, piu, piccoli)

    def _modello(self) -> str:
        return rilevatore_mod.NOME

    def _versione(self) -> str:
        return self.rilevatore.versione


    def esegui(self, al_passo: Callable[[Avanzamento], None] | None = None,
               quanti: int | None = None) -> Avanzamento:
        freno = torcia.Freno(self.intensita, fermato=lambda: self.fermata)
        with self.archivio.lettura() as connessione:
            da_fare = [riga["id"] for riga in tutti(
                connessione, self._domanda_da_fare(
                    "s.id", gruppi.clausola(connessione, "intelligenza"),
                    con_i_piccoli(connessione)),
                self._modello(), self._versione())]
        if quanti:
            da_fare = da_fare[:quanti]
        self.avanzamento.totale = len(da_fare)

        import time

        memoria = torcia.ContoDellaMemoria()
        cron = cronometro.Cronometro(self._posto_dei_tempi() if da_fare else None)
        self._con_il_cronometro(cron)
        cron.comincia()
        letture = anticipo.Letture(da_fare, self._leggi, lambda: self.fermata, "volti-legge",
                                   insieme=lettura.quante_aperte_insieme(),
                                   tutto_subito=lambda testa: testa["genere"] == "immagine")
        try:
            for scatto_id in da_fare:
                if self.fermata:
                    break
                partito = time.monotonic()
                pezzi = letture.di(scatto_id)
                try:
                    principale, trovati = None, []
                    for principale, (numero, quadro) in cron.scorri(pezzi, "aprire"):
                        with cron.passo("preparare"):
                            trovati.extend((numero, faccia)
                                           for faccia in self._guarda(principale, quadro))
                    with cron.passo("salvare"):
                        self._salva(scatto_id, principale, trovati)
                    self.avanzamento.fatti += 1
                    cron.scatto_fatto()
                    for pesante in memoria.riuscito():
                        self._segnala(pesante, ErroreOfficina(torcia.TROPPO_PER_LA_MEMORIA))
                except anticipo.Esaurite:
                    break
                except DaRifare as errore:
                    letture.scarta(scatto_id, pezzi)
                    self._rimanda(errore.codice)
                except ErroreOfficina as errore:
                    letture.scarta(scatto_id, pezzi)
                    self._segnala(scatto_id, errore)
                except Exception as guasto:          # noqa: BLE001
                    letture.scarta(scatto_id, pezzi)
                    if torcia.memoria_finita(guasto):
                        memoria.finita(scatto_id, guasto)
                    else:
                        registro.avviso("volti.scatto_rotto", scatto=scatto_id,
                                        **registro.dove_si_e_rotto(guasto))
                        self._segnala(scatto_id, ErroreOfficina(
                            "Questo scatto non si è lasciato guardare."))
                if al_passo:
                    al_passo(self.avanzamento)
                with cron.passo("riposo"):
                    freno.riposa(time.monotonic() - partito)
        finally:
            letture.close()
            cron.salva()
            self._con_il_cronometro(None)
            self.rilevatore.spegni()
        registro.evento("volti.passata", fatti=self.avanzamento.fatti,
                        volti=self.avanzamento.volti)
        return self.avanzamento

    def _posto_dei_tempi(self):
        return rilevatore_mod.dove_stanno(self.archivio.dove.modelli) / FILE_DEI_TEMPI

    def _con_il_cronometro(self, cron) -> None:
        try:
            self.rilevatore.cronometro = cron
        except AttributeError:
            pass

    def _guarda_uno(self, scatto_id: int) -> None:
        principale, quadri = self._leggi(scatto_id)
        trovati: list[tuple[int, object]] = []
        for numero, quadro in quadri:
            trovati.extend((numero, faccia) for faccia in self._guarda(principale, quadro))
        self._salva(scatto_id, principale, trovati)

    def _guarda(self, principale, quadro) -> list:
        if principale["genere"] == "immagine":
            return rilevatore_mod.guarda_anche_girata(self.rilevatore, quadro)
        return self.rilevatore.guarda(quadro)

    def _leggi(self, scatto_id: int):
        with self.archivio.lettura() as connessione:
            righe = file_media.di_scatto(connessione, scatto_id)
            principale = file_media.quello_da_guardare(righe)
            if principale is None:
                raise ErroreOfficina("Questo scatto non ha un file principale.")
            percorso = file_media.da_guardare(connessione, principale["id"])
            fotogrammi = [(riga["fotogramma"], riga["istante_ms"]) for riga in tutti(
                connessione,
                "SELECT fotogramma, min(istante_ms) AS istante_ms FROM impronte "
                "WHERE scatto_id = ? AND inquadratura = 'intera' "
                "GROUP BY fotogramma ORDER BY fotogramma", scatto_id)]

        if percorso is None:
            raise ErroreOfficina("Il file non si trova sul disco.")
        if principale["genere"] != "immagine" and not fotogrammi:
            raise DaRifare("Aspetto le impronte di questo video.",
                           codice="aspetta_le_impronte")

        def quadri():
            with dall_archivio.attento(percorso):
                if principale["genere"] == "immagine":
                    yield 0, lettura.copia_di_lavoro(percorso, LATO_DI_LAVORO)
                    return
                from officina.immagini import fotogrammi as estrattore

                persi = 0
                for numero, quadro in estrattore.tanti(percorso, fotogrammi, LATO_DI_LAVORO):
                    if quadro is None:
                        persi += 1
                        continue
                    yield numero, quadro
                if persi == len(fotogrammi):
                    raise ErroreOfficina("Il video non ha dato nessun fotogramma.",
                                         codice="video_senza_immagini")
                if persi:
                    registro.avviso("volti.fotogrammi_persi", scatto=scatto_id,
                                    persi=persi, su=len(fotogrammi))

        return principale, quadri()

    def _salva(self, scatto_id: int, principale, trovati: list) -> None:
        with self.archivio.scrittura() as connessione:
            chi = (scatto_id, self._modello(), self._versione())
            trovati = solo_i_nuovi(trovati, non_volti.nello_scatto(connessione, scatto_id))
            if uno(connessione, "SELECT 1 FROM volti_guardati WHERE scatto_id = ? "
                   "AND modello = ? AND versione = ? AND da_riguardare != 0", *chi):
                trovati = solo_i_nuovi(trovati, tutti(
                    connessione, "SELECT fotogramma, riquadro FROM volti "
                    "WHERE scatto_id = ? AND modello = ? AND versione = ?", *chi))
            else:
                connessione.execute(
                    "DELETE FROM volti WHERE scatto_id = ? AND modello = ? "
                    "AND versione = ? AND deciso_da = 'sistema'", chi)
            gia = [specchio.Volto(r["fotogramma"], r["area"], r["nitidezza"],
                                  r["impronta"], r["id"]) for r in tutti(
                connessione, "SELECT id, fotogramma, area, nitidezza, impronta FROM volti "
                "WHERE scatto_id = ? AND modello = ? AND versione = ? ORDER BY id", *chi)]
            impronte = [vettori.a_byte(faccia.impronta) if faccia.impronta else None
                        for _numero, faccia in trovati]
            volti = gia + [specchio.Volto(numero, faccia.area, faccia.nitidezza, impronta)
                           for (numero, faccia), impronta in zip(trovati, impronte,
                                                                 strict=True)]
            di_chi = specchio.di_chi_e_riflesso(volti)
            ordine = sorted(range(len(trovati)), key=lambda i: di_chi[len(gia) + i] is not None)
            riflessi = 0
            for i in ordine:
                numero, faccia = trovati[i]
                padrone = di_chi[len(gia) + i]
                if padrone is not None:
                    specchio.salva_riflesso(
                        connessione, volti[padrone].id, scatto_id, principale["id"], numero,
                        faccia.riquadro, faccia.area, faccia.nitidezza, faccia.sicurezza,
                        impronte[i], self._modello(), self._versione(), adesso())
                    riflessi += 1
                    continue
                volti[len(gia) + i].id = connessione.execute(
                    """
                    INSERT INTO volti (scatto_id, file_id, fotogramma, riquadro,
                                       area, nitidezza, sicurezza, impronta,
                                       modello, versione, trovato_il)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (scatto_id, principale["id"], numero,
                     json.dumps(list(faccia.riquadro)), faccia.area,
                     faccia.nitidezza, faccia.sicurezza, impronte[i],
                     self._modello(), self._versione(), adesso()),
                ).lastrowid
            connessione.execute(
                "INSERT OR REPLACE INTO volti_guardati "
                "(scatto_id, modello, versione, quanti, guardato_il) VALUES (?,?,?,?,?)",
                (*chi, uno(connessione, "SELECT count(*) AS q FROM volti "
                           "WHERE scatto_id = ? AND modello = ? AND versione = ?",
                           *chi)["q"], adesso()))
            from officina.modello import corpi as corpi_mod

            corpi_mod.ricollega(connessione, scatto_id)
            if trovati:
                self.avanzamento.scatti_con_volti += 1
            self.avanzamento.volti += len(trovati) - riflessi

    def _rimanda(self, codice: str) -> None:
        self.avanzamento.saltati += 1
        self.avanzamento.motivi[codice] = self.avanzamento.motivi.get(codice, 0) + 1

    def _segnala(self, scatto_id: int, errore: ErroreOfficina) -> None:
        self.avanzamento.saltati += 1
        codice = errore.codice or "non_letto"
        self.avanzamento.motivi[codice] = self.avanzamento.motivi.get(codice, 0) + 1
        quale = (segnalazioni.NON_SI_APRE
                 if isinstance(errore, FileNonLeggibile)
                 else segnalazioni.VOLTI_NON_LETTI)
        dettaglio = (codice if quale == segnalazioni.NON_SI_APRE
                     else errore.messaggio)
        with self.archivio.scrittura() as connessione:
            segnalazioni.segna(connessione, quale, scatto_id,
                               dettaglio=dettaglio,
                               file_id=getattr(errore, "file_id", None))


def _quanta_prudenza(archivio: Archivio) -> float:
    quale = str(archivio.impostazione("volti_prudenza") or "equilibrato")
    return {"prudente": 0.75, "equilibrato": 0.60, "generoso": 0.45}.get(
        quale, rilevatore_mod.SICUREZZA_MINIMA)


def solo_i_nuovi(trovati, gia_salvati) -> list:
    from officina.volti.insight import SOVRAPPOSIZIONE_MASSIMA, _quanto_si_sovrappongono

    def angoli(riquadro):
        x, y, larga, alta = riquadro
        return (x, y, x + larga, y + alta)

    vecchi: dict[int, list] = {}
    for riga in gia_salvati:
        vecchi.setdefault(riga["fotogramma"], []).append(
            angoli(json.loads(riga["riquadro"])))
    return [(numero, faccia) for numero, faccia in trovati
            if all(_quanto_si_sovrappongono(angoli(faccia.riquadro), vecchio)
                   <= SOVRAPPOSIZIONE_MASSIMA for vecchio in vecchi.get(numero, ()))]


PICCOLI = "volti_piccoli"


def con_i_piccoli(connessione) -> bool:
    return leggi_impostazione(connessione, PICCOLI, False) is True


def _domanda_da_fare(cosa: str, piu: str = "", piccoli: bool = False) -> str:
    fatti = "= 0" if piccoli else "IN (0, 2)"
    return f"""
        SELECT {cosa} FROM scatti s
        WHERE s.fuori_archivio = 0{piu}
          AND NOT EXISTS (
              SELECT 1 FROM volti_guardati g
              WHERE g.scatto_id = s.id AND g.modello = ? AND g.versione = ?
                AND g.da_riguardare {fatti})
          {segnalazioni.clausola(segnalazioni.VOLTI_NON_LETTI)}
          {segnalazioni.clausola(segnalazioni.NON_SI_APRE)}
        ORDER BY s.id
    """


def quanti_mancano_senza_aprire(connessione) -> int:
    from officina.volti.insight import VERSIONE

    riga = uno(connessione, _domanda_da_fare("count(*) AS q",
                                             gruppi.clausola(connessione, "intelligenza"),
                                             con_i_piccoli(connessione)),
               rilevatore_mod.NOME, VERSIONE)
    return riga["q"] if riga else 0
