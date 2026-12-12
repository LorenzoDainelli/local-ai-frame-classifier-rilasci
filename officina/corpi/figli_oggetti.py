from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from PIL import Image

from officina import registro
from officina.archivio.database import (
    leggi_impostazione,
    scrivi_impostazione,
    tutti,
    uno,
)
from officina.descrittori import torcia, vettori
from officina.errori import ErroreOfficina
from officina.immagini import lettura
from officina.modello import file_media
from officina.modello import oggetti as elenco
from officina.sicuro import dall_archivio

DESCRITTORE = "dinov3"
MARGINE = 0.10
LATO_MINIMO = 16
SCATTI_PER_FIGLIO = 3
FIGLI_ALMENO = 2
PRECISIONE_VOLUTA = 0.95
GIUDIZI_ALMENO = 5
PER_GRUPPO = 32
CHIAVE_DELLE_FIRME = "figli_oggetti_firme"


@dataclass(frozen=True)
class Esempio:
    scatto_id: int
    figlio_id: int
    vettore: bytes


@dataclass
class Taratura:
    soglia: float
    margini: list[float]
    giusti: list[bool]
    figli: list[int]
    tabella: object = None
    etichette: list[int] = field(default_factory=list)

    def precisione_da(self, margine: float) -> float:
        tetto = min(margine, max(self.margini))
        sopra = [g for m, g in zip(self.margini, self.giusti, strict=True) if m >= tetto]
        return sum(sopra) / len(sopra)


@dataclass
class Avanzamento:
    esempi: int = 0
    impronte: int = 0
    proposti: int = 0
    senza_esempi: int = 0
    saltati: int = 0
    motivi: dict[str, int] = field(default_factory=dict)

    def a_parole(self) -> str:
        return (f"figli degli oggetti: {self.proposti} proposti · "
                f"impronte nuove {self.impronte}")


def _migliori_per_figlio(punti, etichette: list[int], figli: list[int],
                         escludi=None) -> dict[int, float]:
    numpy = vettori.numpy_o_spiega()
    marche = numpy.asarray(etichette)
    fuori = {}
    for figlio in figli:
        scelta = marche == figlio
        if escludi is not None:
            scelta = scelta & ~escludi
        if scelta.any():
            fuori[figlio] = float(punti[scelta].max())
    return fuori


def _verdetto(migliori: dict[int, float]) -> tuple[int, float] | None:
    if len(migliori) < 2:
        return None
    ordinati = sorted(migliori.items(), key=lambda voce: (-voce[1], voce[0]))
    return ordinati[0][0], ordinati[0][1] - ordinati[1][1]


def tara(esempi: list[Esempio]) -> Taratura | str:
    numpy = vettori.numpy_o_spiega()
    scatti_per: dict[int, set[int]] = {}
    for esempio in esempi:
        scatti_per.setdefault(esempio.figlio_id, set()).add(esempio.scatto_id)
    figli = sorted(f for f, scatti in scatti_per.items() if len(scatti) >= SCATTI_PER_FIGLIO)
    if len(figli) < FIGLI_ALMENO:
        return (f"Servono esempi di almeno {FIGLI_ALMENO} figli, ognuno in almeno "
                f"{SCATTI_PER_FIGLIO} scatti diversi.")
    tenuti = [e for e in esempi if e.figlio_id in figli]
    tabella = vettori.matrice([e.vettore for e in tenuti])
    etichette = [e.figlio_id for e in tenuti]
    scatti = numpy.asarray([e.scatto_id for e in tenuti])
    margini: list[float] = []
    giusti: list[bool] = []
    for indice, esempio in enumerate(tenuti):
        punti = tabella @ tabella[indice]
        esito = _verdetto(_migliori_per_figlio(punti, etichette, figli,
                                               escludi=scatti == esempio.scatto_id))
        if esito is None:
            continue
        margini.append(esito[1])
        giusti.append(esito[0] == esempio.figlio_id)
    soglia = None
    for margine in sorted(set(margini), reverse=True):
        sopra = [g for m, g in zip(margini, giusti, strict=True) if m >= margine]
        if len(sopra) >= GIUDIZI_ALMENO and sum(sopra) / len(sopra) >= PRECISIONE_VOLUTA:
            soglia = margine
    if soglia is None:
        return ("Con questi esempi il programma sbaglierebbe troppo spesso: servono "
                "più esempi, o più diversi fra loro.")
    return Taratura(soglia=soglia, margini=margini, giusti=giusti, figli=figli,
                    tabella=tabella, etichette=etichette)


def proponi(taratura: Taratura, vettore: bytes) -> tuple[int | None, float | None]:
    numpy = vettori.numpy_o_spiega()
    punti = taratura.tabella @ numpy.frombuffer(vettore, dtype="<f4")
    esito = _verdetto(_migliori_per_figlio(punti, taratura.etichette, taratura.figli))
    if esito is None or esito[1] < taratura.soglia:
        return None, None
    return esito[0], round(taratura.precisione_da(esito[1]), 3)


def ritaglio(immagine: Image.Image, riquadro) -> Image.Image | None:
    larghezza, altezza = immagine.size
    x, y, w, h = (float(v) for v in riquadro)
    sinistra = max(0.0, x - w * MARGINE) * larghezza
    sopra = max(0.0, y - h * MARGINE) * altezza
    destra = min(1.0, x + w * (1 + MARGINE)) * larghezza
    sotto = min(1.0, y + h * (1 + MARGINE)) * altezza
    if destra - sinistra < LATO_MINIMO or sotto - sopra < LATO_MINIMO:
        return None
    return immagine.crop((round(sinistra), round(sopra), round(destra),
                          round(sotto))).convert("RGB")


def _da_rifare(connessione, quali: list[dict], chiave: str) -> list[dict]:
    if not quali:
        return []
    fatte = {riga["trovato_id"]: riga for riga in tutti(
        connessione,
        "SELECT trovato_id, descrittore, fotogramma, riquadro FROM oggetti_impronte "
        f"WHERE trovato_id IN ({','.join('?' * len(quali))})",
        *[voce["id"] for voce in quali])}
    fuori = []
    for voce in quali:
        fatta = fatte.get(voce["id"])
        if (fatta is None or fatta["descrittore"] != chiave
                or fatta["fotogramma"] != voce["fotogramma"]
                or json.loads(fatta["riquadro"]) != list(voce["riquadro"])):
            fuori.append(voce)
    return fuori


def _vettori_di(connessione, ids: list[int], chiave: str) -> dict[int, bytes]:
    if not ids:
        return {}
    return {riga["trovato_id"]: bytes(riga["vettore"]) for riga in tutti(
        connessione,
        "SELECT trovato_id, vettore FROM oggetti_impronte WHERE descrittore = ? "
        f"AND trovato_id IN ({','.join('?' * len(ids))})", chiave, *ids)}


def _da_giudicare(connessione, oggetto_id: int) -> list[dict]:
    return [{**dict(riga), "riquadro": json.loads(riga["riquadro"])} for riga in tutti(
        connessione,
        "SELECT id, scatto_id, file_id, fotogramma, riquadro, figlio_rifiutato "
        "FROM oggetti_trovati "
        "WHERE oggetto_id = ? AND stato != 'no' AND figlio_come IS NOT 'tuo' ORDER BY id",
        oggetto_id)]


def _togli_le_proposte(connessione, oggetto_id: int) -> None:
    for riga in tutti(connessione,
                      "SELECT id FROM oggetti_trovati WHERE oggetto_id = ? "
                      "AND figlio_come = 'proposto'", oggetto_id):
        elenco.proponi_figlio(connessione, riga["id"], None, None)


def leggi_i_quadri(archivio, scatto_id: int, file_id: int | None, fotogrammi: list[int]):
    with archivio.lettura() as connessione:
        righe = file_media.di_scatto(connessione, scatto_id)
        riga = next((r for r in righe if r["id"] == file_id), None) or (
            file_media.quello_da_guardare(righe))
        if riga is None:
            raise ErroreOfficina("Questo scatto non ha un file principale.",
                                 codice="senza_file")
        percorso = file_media.da_guardare(connessione, riga["id"])
        istanti = {r["fotogramma"]: r["istante_ms"] for r in tutti(
            connessione,
            "SELECT fotogramma, min(istante_ms) AS istante_ms FROM impronte "
            "WHERE scatto_id = ? GROUP BY fotogramma", scatto_id)}
    if percorso is None:
        raise ErroreOfficina("Il file non si trova sul disco.", codice="file_non_trovato")
    with dall_archivio.attento(percorso):
        if riga["genere"] == "immagine":
            intera = lettura.copia_di_lavoro(percorso)
            return {numero: intera for numero in fotogrammi}
        from officina.immagini import fotogrammi as estrattore

        return {numero: immagine for numero, immagine in estrattore.tanti(
            percorso, [(numero, istanti.get(numero)) for numero in sorted(set(fotogrammi))])
            if immagine is not None}


def firme(connessione) -> dict[str, str]:
    from officina import descrittori

    chiave = descrittori.scheda(DESCRITTORE).chiave
    fuori = {}
    for oggetto_id in elenco.cercati(connessione):
        if len(elenco.discendenti(connessione, oggetto_id)) <= 1:
            continue
        esempi = uno(connessione,
                     "SELECT count(*) AS q, total(id) AS i, total(figlio_id) AS f, "
                     "max(cambiato_il) AS c FROM oggetti_trovati "
                     "WHERE oggetto_id = ? AND figlio_come = 'tuo'", oggetto_id)
        altri = uno(connessione,
                    "SELECT count(*) AS q, max(id) AS m, total(figlio_rifiutato) AS r "
                    "FROM oggetti_trovati "
                    "WHERE oggetto_id = ? AND stato != 'no' AND figlio_come IS NOT 'tuo'",
                    oggetto_id)
        fuori[str(oggetto_id)] = (f"{chiave}|{esempi['q']}|{esempi['i']:.0f}|"
                                  f"{esempi['f']:.0f}|{esempi['c']}|{altri['q']}|{altri['m']}|"
                                  f"{altri['r']:.0f}")
    return fuori


def da_rifare(connessione) -> list[int]:
    fatte = leggi_impostazione(connessione, CHIAVE_DELLE_FIRME, {}) or {}
    return [int(o) for o, firma in firme(connessione).items() if fatte.get(o) != firma]


def quanti_mancano(connessione) -> int:
    return len(da_rifare(connessione))


class Riconoscimento:

    def __init__(self, archivio, descrittore=None, leggi=None,
                 fermato: Callable[[], bool] | None = None):
        self.archivio = archivio
        self._descrittore = descrittore
        self._leggi = leggi or (lambda scatto_id, file_id, fotogrammi: leggi_i_quadri(
            archivio, scatto_id, file_id, fotogrammi))
        self._fuori = fermato
        self.avanzamento = Avanzamento()

    @property
    def fermata(self) -> bool:
        return bool(self._fuori and self._fuori())

    @property
    def descrittore(self):
        if self._descrittore is None:
            from officina import descrittori

            self._descrittore = descrittori.apri(DESCRITTORE, self.archivio.dove.modelli)
        return self._descrittore

    @staticmethod
    def cosa_manca(cartella_modelli) -> str:
        from officina import descrittori

        if descrittori.in_casa(DESCRITTORE, cartella_modelli):
            return ""
        return "Per riconoscere i figli degli oggetti serve DINOv3."

    def _chiave(self) -> str:
        return self.descrittore.scheda.chiave

    def esegui(self) -> Avanzamento:
        try:
            with self.archivio.lettura() as connessione:
                cercati = da_rifare(connessione)
                prima = firme(connessione)
            for oggetto_id in cercati:
                if self.fermata:
                    break
                self._uno(oggetto_id)
                if self.fermata:
                    break
                with self.archivio.scrittura() as connessione:
                    fatte = leggi_impostazione(connessione, CHIAVE_DELLE_FIRME, {}) or {}
                    fatte[str(oggetto_id)] = prima[str(oggetto_id)]
                    scrivi_impostazione(connessione, CHIAVE_DELLE_FIRME, fatte)
        finally:
            if self._descrittore is not None:
                self._descrittore.chiudi()
        registro.evento("oggetti.figli", proposti=self.avanzamento.proposti,
                        impronte=self.avanzamento.impronte,
                        senza_esempi=self.avanzamento.senza_esempi,
                        saltati=self.avanzamento.saltati)
        return self.avanzamento

    def _uno(self, oggetto_id: int) -> None:
        chiave = self._chiave()
        with self.archivio.lettura() as connessione:
            esempi = elenco.esempi_di_figli(connessione, oggetto_id)
            mancano = _da_rifare(connessione, esempi, chiave)
        self._fai_le_impronte(mancano, chiave)
        with self.archivio.lettura() as connessione:
            fatti = _vettori_di(connessione, [e["id"] for e in esempi], chiave)
        self.avanzamento.esempi += len(fatti)
        taratura = tara([Esempio(e["scatto_id"], e["figlio_id"], fatti[e["id"]])
                         for e in esempi if e["id"] in fatti])
        if isinstance(taratura, str):
            self.avanzamento.senza_esempi += 1
            with self.archivio.scrittura() as connessione:
                _togli_le_proposte(connessione, oggetto_id)
            return
        with self.archivio.lettura() as connessione:
            da_giudicare = _da_giudicare(connessione, oggetto_id)
            mancano = _da_rifare(connessione, da_giudicare, chiave)
        self._fai_le_impronte(mancano, chiave)
        with self.archivio.lettura() as connessione:
            fatti = _vettori_di(connessione, [v["id"] for v in da_giudicare], chiave)
        with self.archivio.scrittura() as connessione:
            for voce in da_giudicare:
                if voce["id"] not in fatti:
                    continue
                figlio, sicurezza = proponi(taratura, fatti[voce["id"]])
                if figlio is not None and figlio == voce["figlio_rifiutato"]:
                    figlio, sicurezza = None, None
                if elenco.proponi_figlio(connessione, voce["id"], figlio, sicurezza) and figlio:
                    self.avanzamento.proposti += 1

    def _salta(self, codice: str) -> None:
        self.avanzamento.saltati += 1
        self.avanzamento.motivi[codice] = self.avanzamento.motivi.get(codice, 0) + 1

    def _fai_le_impronte(self, quali: list[dict], chiave: str) -> None:
        per_scatto: dict[tuple[int, int | None], list[dict]] = {}
        for voce in quali:
            per_scatto.setdefault((voce["scatto_id"], voce["file_id"]), []).append(voce)
        pronti: list[tuple[dict, Image.Image]] = []
        for (scatto_id, file_id), voci in per_scatto.items():
            if self.fermata:
                break
            try:
                quadri = self._leggi(scatto_id, file_id, [v["fotogramma"] for v in voci])
            except ErroreOfficina as errore:
                self._salta(errore.codice or "non_letto")
                continue
            for voce in voci:
                immagine = quadri.get(voce["fotogramma"])
                pezzo = ritaglio(immagine, voce["riquadro"]) if immagine is not None else None
                if pezzo is None:
                    self._salta("troppo_piccolo" if immagine is not None else "senza_quadro")
                    continue
                pronti.append((voce, pezzo))
            if len(pronti) >= PER_GRUPPO:
                self._scrivi(pronti, chiave)
                pronti = []
        if pronti:
            self._scrivi(pronti, chiave)

    def _scrivi(self, pronti: list[tuple[dict, Image.Image]], chiave: str) -> None:
        try:
            numeri = self.descrittore.descrivi([pezzo for _, pezzo in pronti])
        except RuntimeError as guasto:
            if not torcia.memoria_finita(guasto):
                raise
            torcia.libera()
            self._salta("memoria_finita")
            return
        with self.archivio.scrittura() as connessione:
            for (voce, _), valori in zip(pronti, numeri, strict=True):
                connessione.execute(
                    "INSERT OR REPLACE INTO oggetti_impronte "
                    "(trovato_id, descrittore, fotogramma, riquadro, vettore) "
                    "SELECT ?, ?, ?, ?, ? WHERE EXISTS "
                    "(SELECT 1 FROM oggetti_trovati WHERE id = ?)",
                    (voce["id"], chiave, voce["fotogramma"],
                     json.dumps(list(voce["riquadro"])),
                     vettori.a_byte(valori, gia_normalizzata=True), voce["id"]))
        self.avanzamento.impronte += len(pronti)
