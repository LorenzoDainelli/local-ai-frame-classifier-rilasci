from __future__ import annotations

import math
import threading
from collections.abc import Callable

from officina import registro
from officina.archivio.database import uno
from officina.errori import ErroreOfficina
from officina.modello import oggetti as elenco
from officina.modello import sagome as magazzino

COSA = "la proposta della prima sagoma"
FOTOGRAMMI_DA_GUARDARE = 48
PER_RIPARTIRE = 5.0

IN_CODA = "in_coda"
IN_LAVORO = "in_lavoro"
FATTA = "fatta"
NIENTE = "niente"
LASCIATA = "lasciata"
GUASTA = "guasta"
IN_CORSO = (IN_CODA, IN_LAVORO)


def chiave_del_ricordo(file_id: int, chiave: int) -> str:
    return f"sagome_proposta:{int(file_id)}:{int(chiave)}"


def vuoto_per_l_oggetto(connessione, file_id: int, chiave: int) -> bool:
    return (uno(connessione, "SELECT 1 FROM sagome WHERE file_id = ? AND chiave = ? "
                "AND fotogramma >= 0 LIMIT 1", file_id, int(chiave)) is None
            and uno(connessione, "SELECT 1 FROM sagome_assenti WHERE file_id = ? AND chiave = ? "
                    "LIMIT 1", file_id, int(chiave)) is None)


def firma_accesa(connessione, chiave: int) -> str | None:
    if not magazzino.e_un_oggetto(chiave):
        return None
    riga = uno(connessione,
               "SELECT i.firma FROM oggetti_imparati i JOIN oggetti o ON o.id = i.oggetto_id "
               "WHERE i.oggetto_id = ? AND i.acceso = 1 AND o.parola IS NOT NULL", -int(chiave))
    return riga["firma"] if riga else None


def si_puo_chiedere(archivio, file_id: int, chiave: int) -> bool:
    if not magazzino.e_un_oggetto(chiave):
        return False
    with archivio.lettura() as connessione:
        firma = firma_accesa(connessione, chiave)
        if firma is None or not vuoto_per_l_oggetto(connessione, file_id, chiave):
            return False
    return archivio.impostazione(chiave_del_ricordo(file_id, chiave)) != firma


def fotogrammi_da_guardare(quanti: int, quanti_al_massimo: int = FOTOGRAMMI_DA_GUARDARE
                           ) -> list[int]:
    quanti = int(quanti)
    if quanti <= 0:
        return []
    passi = min(quanti, int(quanti_al_massimo))
    return sorted({min(quanti - 1, int((posto + 0.5) * quanti / passi)) for posto in range(passi)})


def _si_toccano(a, b) -> bool:
    return (min(a[0] + a[2], b[0] + b[2]) > max(a[0], b[0])
            and min(a[1] + a[3], b[1] + b[3]) > max(a[1], b[1]))


def scegli_il_trovato(trovati: list, riquadro, sicurezza_minima: float) -> tuple | None:
    buoni = [t for t in trovati if t[1] >= sicurezza_minima and t[2] and _si_toccano(t[0], riquadro)]
    return max(buoni, key=lambda t: t[1]) if buoni else None


def scegli_il_fotogramma(candidati: list[tuple[int, tuple]]) -> tuple[int, tuple] | None:
    if not candidati:
        return None
    return min(candidati, key=lambda voce: (-voce[1][1], voce[0]))


def in_sagoma(riquadro, dati: bytes, larghezza: int, altezza: int) -> bytes:
    from PIL import Image

    from officina.corpi import maschere as maschere_trovate
    from officina.descrittori import vettori
    from officina.ritocco import maschere

    numpy = vettori.numpy_o_spiega()
    x, y, w, h = (float(v) for v in riquadro)
    x0, y0 = max(0, math.floor(x * larghezza)), max(0, math.floor(y * altezza))
    x1 = min(int(larghezza), math.ceil((x + w) * larghezza))
    y1 = min(int(altezza), math.ceil((y + h) * altezza))
    pezzo = maschere_trovate.apri(dati) if dati else numpy.zeros((0, 0), dtype=bool)
    if x1 <= x0 or y1 <= y0 or not pezzo.size or not pezzo.any():
        return b""
    grande = Image.fromarray(pezzo.astype(numpy.uint8) * 255).resize(
        (x1 - x0, y1 - y0), Image.Resampling.BILINEAR)
    return maschere.comprimi(numpy.asarray(grande) >= 128, (x0, y0), int(larghezza),
                             int(altezza))


def d_accordo(grezza: bytes, fine: bytes) -> bool:
    from officina.corpi import oggetti_imparati as imp

    return imp.sovrapposizione(imp.griglia_della_sagoma(grezza),
                               imp.griglia_della_sagoma(fine)) >= imp.STESSO_OGGETTO


def _strumenti(archivio):
    from officina.corpi import oggetti as cercatore_oggetti
    from officina.corpi import prova_oggetti_imparati as prova_imp

    if cercatore_oggetti.cosa_manca(archivio.dove.modelli):
        return None, None, None
    descrittore, carta = prova_imp.apri_il_descrittore(archivio)
    if descrittore is None:
        return None, None, None
    return descrittore, carta, cercatore_oggetti.apri_il_cercatore(archivio.dove.modelli)


def _leggi_dall_archivio(archivio, riga: dict):
    from officina.corpi import prova_oggetti_imparati as prova_imp

    return prova_imp._leggi_dall_archivio(archivio, riga)


class Lasciata(Exception):
    pass


class Proponitore:

    def __init__(self, archivio: Callable[[], object] | None = None, strumenti=None,
                 leggi=None, turno=None, seguitore=None, al_clic=None):
        from officina.web.lavori import Lavoro

        self._archivio = archivio
        self._strumenti = strumenti
        self._leggi = leggi
        self._turno = turno
        self._seguitore = seguitore
        self._al_clic = al_clic
        self.lavoro = Lavoro(COSA)
        self._lucchetto = threading.Lock()
        self._stati: dict[tuple[int, int], dict] = {}
        self._richieste: dict[tuple[int, int], tuple] = {}
        self._lasciati: set[tuple[int, int]] = set()
        self._chi: tuple[int, int] | None = None
        self._gira_ora = False

    @property
    def archivio(self):
        if self._archivio is not None:
            return self._archivio()
        from officina.archivio import accesso

        return accesso.aperto()

    @property
    def turno(self):
        if self._turno is not None:
            return self._turno
        from officina.web import lavori

        return lavori.turno

    @property
    def seguitore(self):
        if self._seguitore is not None:
            return self._seguitore
        from officina.web import seguire_sagome

        return seguire_sagome.seguitore

    def stato(self, file_id: int, chiave: int) -> dict | None:
        with self._lucchetto:
            stato = self._stati.get((int(file_id), int(chiave)))
            return dict(stato) if stato is not None else None

    def chiedi(self, file_id: int, chiave: int, cartella, percorso, chiave_video: str,
               preparato: dict) -> dict:
        chi = (int(file_id), int(chiave))
        with self._lucchetto:
            if chi in self._stati:
                return dict(self._stati[chi])
            self._lasciati.discard(chi)
            self._stati[chi] = {"stato": IN_CODA, "fotogramma": None}
            self._richieste[chi] = (cartella, percorso, chiave_video, dict(preparato))
            stato = dict(self._stati[chi])
            if self._gira_ora:
                return stato
            self._gira_ora = True
        if not self.lavoro.parti(self._gira, nome=COSA):
            self.lavoro.aspetta_che_finisca(PER_RIPARTIRE)
            if not self.lavoro.parti(self._gira, nome=COSA):
                with self._lucchetto:
                    self._gira_ora = False
                    self._richieste.pop(chi, None)
                    self._stati[chi] = {"stato": GUASTA, "fotogramma": None}
                    return dict(self._stati[chi])
        return stato

    def lascia(self, file_id: int, chiave: int) -> None:
        self._lascia([(int(file_id), int(chiave))])

    def lascia_il_video(self, file_id: int) -> None:
        with self._lucchetto:
            chi = [c for c in {*self._richieste, *([self._chi] if self._chi else [])}
                   if c[0] == int(file_id)]
        self._lascia(chi)

    def _lascia(self, quali: list[tuple[int, int]]) -> None:
        rinuncia = False
        with self._lucchetto:
            for chi in quali:
                self._lasciati.add(chi)
                if self._richieste.pop(chi, None) is not None:
                    self._stati[chi] = {"stato": LASCIATA, "fotogramma": None}
                rinuncia = rinuncia or self._chi == chi
        if rinuncia:
            self.turno.rinuncia(COSA)

    def aspetta(self, entro: float = 10.0) -> bool:
        return self.lavoro.aspetta_che_finisca(entro)

    def _segna(self, chi, **cosa) -> None:
        with self._lucchetto:
            self._stati.setdefault(chi, {}).update(cosa)

    def _lasciata(self, chi) -> bool:
        with self._lucchetto:
            return chi in self._lasciati

    def _gira(self) -> None:
        try:
            self._giri()
        finally:
            with self._lucchetto:
                self._gira_ora = False

    def _giri(self) -> None:
        while True:
            with self._lucchetto:
                if not self._richieste:
                    self._gira_ora = False
                    return
                chi = next(iter(self._richieste))
                richiesta = self._richieste.pop(chi)
                self._chi = chi
            try:
                self._una(chi, *richiesta)
            except Lasciata:
                self._segna(chi, stato=LASCIATA)
            except (ErroreOfficina, OSError, ValueError, RuntimeError) as guasto:
                if isinstance(guasto, RuntimeError):
                    from officina.descrittori import torcia

                    if torcia.memoria_finita(guasto):
                        torcia.libera()
                self._segna(chi, stato=GUASTA)
                registro.errore("sagome.proposta_guasta", file=chi[0],
                                dettaglio=registro.passi_del_guasto(guasto))
            finally:
                with self._lucchetto:
                    self._chi = None
                    if self._stati.get(chi, {}).get("stato") in IN_CORSO:
                        self._stati[chi]["stato"] = GUASTA

    def _controlla(self, chi) -> None:
        if self._lasciata(chi):
            raise Lasciata()

    def _una(self, chi, cartella, percorso, chiave_video: str, preparato: dict) -> None:
        from officina.web import seguire_sagome

        file_id, chiave = chi
        archivio = self.archivio
        if self.turno.chi is not None:
            self._segna(chi, attesa=seguire_sagome._chi_ha_la_scheda())
        if not self.turno.prendi(self.lavoro, COSA):
            raise Lasciata()
        try:
            self._segna(chi, stato=IN_LAVORO, attesa=None)
            self._controlla(chi)
            trovato, firma = self._cerca(archivio, chi, preparato)
        finally:
            self.turno.lascia(self.lavoro)
        self._controlla(chi)
        if firma is None:
            self._segna(chi, stato=NIENTE)
            return
        if trovato is None:
            archivio.imposta(chiave_del_ricordo(file_id, chiave), firma)
            self._segna(chi, stato=NIENTE)
            registro.evento("sagome.proposta_niente", file=file_id)
            return
        fotogramma, (riquadro, sicurezza, dati) = trovato
        grezza = in_sagoma(riquadro, dati, int(preparato["larghezza"]),
                           int(preparato["altezza"]))
        if not grezza:
            archivio.imposta(chiave_del_ricordo(file_id, chiave), firma)
            self._segna(chi, stato=NIENTE)
            return
        self._controlla(chi)
        try:
            maschera = self._rifinisci(cartella, percorso, chiave_video, preparato, fotogramma,
                                       riquadro)
        except ErroreOfficina as guasto:
            registro.avviso("sagome.proposta_non_rifinita", file=file_id,
                            motivo=getattr(guasto, "codice", ""))
            self._segna(chi, stato=NIENTE)
            return
        self._controlla(chi)
        if not maschera or not d_accordo(grezza, maschera):
            archivio.imposta(chiave_del_ricordo(file_id, chiave), firma)
            self._segna(chi, stato=NIENTE)
            registro.evento("sagome.proposta_scartata", file=file_id)
            return
        istanti = list(preparato.get("istanti") or [])
        inizio = int(preparato.get("inizio") or 0)
        with archivio.scrittura() as connessione:
            if not vuoto_per_l_oggetto(connessione, file_id, chiave) or self._lasciata(chi):
                raise Lasciata()
            scatto = uno(connessione, "SELECT scatto_id FROM file_media WHERE id = ?", file_id)
            if scatto is None:
                raise Lasciata()
            magazzino.salva(connessione, scatto_id=scatto["scatto_id"], file_id=file_id,
                            nodo_id=chiave, maschera=maschera, come=magazzino.SEGUITA,
                            fotogramma=fotogramma,
                            istante_ms=inizio + int(istanti[fotogramma])
                            if fotogramma < len(istanti) else None,
                            sicurezza=float(sicurezza), da_controllare=True)
        archivio.imposta(chiave_del_ricordo(file_id, chiave), firma)
        registro.evento("sagome.proposta_fatta", file=file_id,
                        sicurezza=round(float(sicurezza), 3))
        try:
            self.seguitore.parti(file_id, chiave, cartella, percorso, chiave_video, preparato,
                                 fotogramma)
        finally:
            self._segna(chi, stato=FATTA, fotogramma=fotogramma)

    @property
    def al_clic(self):
        if self._al_clic is not None:
            return self._al_clic
        from officina.web import ritocco as ritocco_web

        return ritocco_web.al_clic

    def _rifinisci(self, cartella, percorso, chiave_video: str, preparato: dict,
                   fotogramma: int, riquadro) -> bytes:
        from officina.ritocco import scelta

        x, y, w, h = (float(v) for v in riquadro)
        scatola = scelta.Riquadro(max(0.0, x), max(0.0, y), min(1.0, x + w), min(1.0, y + h))
        if scatola.x2 <= scatola.x1 or scatola.y2 <= scatola.y1:
            return b""
        dati = self.al_clic.scegli(cartella, chiave_video, percorso, [], scatola, fotogramma)
        if (int(dati.get("larghezza") or 0), int(dati.get("altezza") or 0)) != (
                int(preparato["larghezza"]), int(preparato["altezza"])):
            return b""
        return dati.get("maschera") or b""

    def _cerca(self, archivio, chi, preparato: dict) -> tuple[tuple | None, str | None]:
        from officina.corpi import imparate
        from officina.corpi import oggetti_imparati as imp
        from officina.descrittori import griglia

        file_id, chiave = chi
        descrittore, carta, cercatore = (self._strumenti or _strumenti)(archivio)
        if descrittore is None:
            return None, None
        leggi = self._leggi or (lambda riga: _leggi_dall_archivio(archivio, riga))
        try:
            with archivio.scrittura() as connessione:
                imparato = imp.accesi(connessione, carta.nome, carta.versione,
                                      getattr(carta, "dimensione", None)).get(-chiave)
                oggetto = elenco.uno_solo(connessione, -chiave)
            if imparato is None or oggetto is None:
                return None, None
            parole = elenco.parole_di(oggetto["parola"])
            if not parole:
                return None, None
            descrittore.apri()
            istanti = list(preparato.get("istanti") or [])
            inizio = int(preparato.get("inizio") or 0)
            candidati: list[tuple[int, tuple]] = []
            for fotogramma in fotogrammi_da_guardare(int(preparato["quanti"])):
                self._controlla(chi)
                riga = {"file_id": file_id, "fotogramma": fotogramma,
                        "istante_ms": inizio + int(istanti[fotogramma])
                        if fotogramma < len(istanti) else None}
                try:
                    immagine = leggi(riga)
                except (ErroreOfficina, OSError, ValueError):
                    continue
                impronte = imparate.impronte_delle_caselle(descrittore, carta, immagine)
                caselle = griglia.caselle(immagine.size[0], immagine.size[1], imparate.CASELLE)
                if len(caselle) != len(impronte):
                    continue
                riquadro = imp.riquadro_proposto(imparato, impronte, caselle)
                if riquadro is None:
                    continue
                esito = cercatore.cerca_con_sagome(immagine, parole,
                                                   riquadri={p: riquadro for p in parole})
                scelto = scegli_il_trovato(imp.unisci_le_parole(esito, parole), riquadro,
                                           imp.SICUREZZA_VISTA)
                if scelto is not None:
                    candidati.append((fotogramma, scelto))
            return scegli_il_fotogramma(candidati), imparato.firma
        finally:
            cercatore.spegni()
            descrittore.chiudi()


proponitore = Proponitore()
