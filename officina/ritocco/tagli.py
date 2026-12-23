from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import struct
import threading
from dataclasses import dataclass, field
from pathlib import Path

from officina import registro
from officina.archivio.database import MESI, adesso, inserisci, ora_di_qui, tutti, uno
from officina.errori import ErroreOfficina
from officina.immagini import compatibile, fotogrammi
from officina.importazione import impronta as impronta_file
from officina.importazione import metadati, miniature, quicktime, scansione
from officina.miglioria import attesa, date
from officina.modello import file_media, scatti, tolti
from officina.ritocco import coda as ritocchi_in_coda
from officina.ritocco import (
    compatibili,
    coperte,
    dissolvenza,
    elenco,
    in_chiaro,
    taglio,
)
from officina.sicuro import cache_cifrata
from officina.sicuro.dall_archivio import CHIUSO, SI_APRE, DallArchivio
from officina.sicuro.ricevuti import con_gli_scatti, presta_gli_scatti, sul_disco

ARCHIVIO_CHIUSO = ("Questo video c'è solo nell'Archivio sicuro, che è chiuso: aprilo e "
                   "riprova. Il video resta com'è.")
ARCHIVIO_MUTO = "L'Archivio sicuro non ha risposto: riprova tra poco. Il video resta com'è."
ARCHIVIO_DIVERSO = ("Nell'Archivio sicuro c'è solo una versione cambiata di questo video: "
                    "non la taglio. Il video resta com'è.")
ARCHIVIO_SENZA_CASA = ("Questo video è nell'Archivio sicuro, ma non so in che cartella stava: "
                       "non lo taglio. Il video resta com'è.")
NON_PRESO = "L'Archivio sicuro non ha preso il video tagliato: {perche}"
UNO_NON_PRESO = "{nome} non è entrato nell'Archivio sicuro, quindi non c'è: {perche}"
RESTA_CIFRATO = ("{nome} resta cifrato nell'Archivio sicuro, perché da lì non cancello niente: "
                 "nel programma non c'è più.")
NOMI_PROVATI = 1000
NON_C_E_GIA = ("c_e_gia", "sul_disco")
NON_TROVATO = "Non trovo questo video sul disco: il video resta com'è."
NON_VIDEO = "Si tagliano solo i video."
NON_SCRITTO = ("Non sono riuscito a scrivere il video tagliato nella cartella "
               "dell'originale: l'originale resta com'è.")
OCCUPATO = "Sto già tagliando un altro video: aspetta che finisca."
COME_SBAGLIATO = "Scegli come salvare: pezzi separati, video unico o tutti e due."
GIA_FATTI = "Questi tagli ci sono già: {nomi}. Non ne faccio altri uguali."
NON_SI_ANNULLA = "Si può annullare solo l'ultimo salvataggio di questo video."
GIA_ANNULLATO = "Questo salvataggio è già annullato."
ANNULLO_FERMATO = "Non annullo: {nome} {motivo}"
SENZA_ORIGINALE = ("L'originale non c'è più sul disco: non posso rifare i tagli che "
                   "avevi sostituito, quindi non annullo niente.")

GIA_MIGLIORATI = ("Il video era già migliorato: ho tagliato negli stessi punti anche la "
                  "versione migliorata, quindi i tagli sono già migliorati.")
MIGLIORARE_IL_TAGLIO = ("Il video era nel Miglioramento: il taglio è in coda e si "
                        "migliora partendo dall'originale.")
MIGLIORARE_I_TAGLI = ("Il video era nel Miglioramento: i {quanti} tagli sono in coda e si "
                      "migliorano partendo dall'originale.")
MIGLIORARE_DOPO = ("Il video era nel Miglioramento: i tagli con parti coperte non li ho messi in "
                   "coda lì. Prima guarda e tieni il ritocco.")
COPERTE_GIA_MESSE = ("Questi tagli ci sono già, con le stesse parti coperte: {nomi}. Non ne "
                     "faccio altri uguali.")
INTERO_FUORI_DALLA_CODA = ("Il video intero è uscito dalla coda: si migliorano i tagli. Se lo "
                           "vuoi intero, dalla sua pagina c'è «Migliora anche l'originale "
                           "intero».")

POCHI_DA_UNIRE = "Scegli almeno due video da unire."
NON_SI_UNISCONO = "Questi video non si uniscono senza perdite. {nome}: {perche}."
COME = ("separati", "unico", "entrambi")
UGUALE = 0.002
IN_PREPARAZIONE = ".in-preparazione"

_uno_alla_volta = threading.Lock()


@dataclass
class Sorgente:
    scatto_id: int
    file_id: int
    percorso: Path | DallArchivio
    impronta: str
    casa: Path | None = None
    date: dict | None = None
    posto: Path | None = None
    migliorata: Path | None = None
    miglioria: dict | None = None

    @property
    def dove(self) -> Path:
        if self.casa is not None:
            return self.casa
        return self.posto if self.posto is not None else self.percorso

    @property
    def nell_archivio(self) -> bool:
        return self.casa is not None


@dataclass
class Uscita:
    genere: str
    pezzi: list[tuple[float, float]]
    numero: int | None = None
    sostituisce: dict | None = None
    provvisorio: Path | None = None
    finale: Path | None = None
    in_chiaro: Path | None = None
    impronta: str | None = None
    fatto: taglio.Fatto | None = None
    etichette: list | None = None
    rivisto_il: str | None = None
    scelte: list[bool] | None = None
    giunte: list[dict] | None = None
    coppia: Path | None = None
    migliorata: Path | None = None
    posti: list | None = None
    posti_della_coppia: list | None = None
    portate: list | None = None


@dataclass
class Coperte:
    parti: list[coperte.Parte]
    primo: float = 0.0
    messe: coperte.Messe = field(default_factory=coperte.Messe)


@dataclass
class Piano:
    da_fare: list[Uscita]
    gia_fatti: list[dict]
    cambiati: list[dict]


@dataclass
class Prodotti:
    uscite: list[Uscita] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)


def _cestino():
    from officina.sicuro.cestino import cestino_di_sistema

    return cestino_di_sistema()


def _principale(connessione, scatto_id: int):
    scatto = scatti.per_id(connessione, scatto_id)
    if scatto is None or scatto["genere"] != "video":
        raise taglio.TaglioFermato(NON_VIDEO)
    riga = file_media.quello_da_guardare(file_media.di_scatto(connessione, scatto_id))
    if riga is None or riga["genere"] != "video":
        raise taglio.TaglioFermato(NON_VIDEO)
    return scatto, riga


def sorgente(archivio, scatto_id: int) -> Sorgente:
    with archivio.lettura() as connessione:
        _, riga = _principale(connessione, scatto_id)
        if not _ritoccato(connessione, riga["id"]):
            return _l_originale(connessione, scatto_id, riga)
        percorso, altra = file_media.da_mostrare(connessione, riga["id"])
        if percorso is None:
            fonte = _dall_archivio(connessione, scatto_id, riga)
            taglio.formato_di(fonte.dove)
            return fonte
    taglio.formato_di(percorso)
    return Sorgente(scatto_id, riga["id"], percorso, altra or riga["impronta"])


def _ritoccato(connessione, file_id: int) -> bool:
    return uno(connessione, "SELECT 1 FROM ritoccate WHERE file_id = ?", file_id) is not None


def _l_originale(connessione, scatto_id: int, riga) -> Sorgente:
    percorso = file_media.percorso_migliore(connessione, riga["id"])
    if percorso is None:
        fonte = _originale_dall_archivio(connessione, scatto_id, riga)
        taglio.formato_di(fonte.dove)
        return fonte
    taglio.formato_di(percorso)
    fonte = Sorgente(scatto_id, riga["id"], percorso, riga["impronta"])
    migliorata = uno(connessione,
                     "SELECT percorso_migliorata, percorso_spostato, motori, larghezza_prima, "
                     "altezza_prima, larghezza_dopo, altezza_dopo FROM migliorie "
                     "WHERE file_id = ? AND stato = 'approvata' ORDER BY id DESC LIMIT 1",
                     riga["id"])
    if (migliorata is None or not migliorata["percorso_migliorata"]
            or Path(migliorata["percorso_spostato"] or "") != percorso):
        return fonte
    finale = sul_disco(migliorata["percorso_migliorata"])
    fonte.posto = finale.with_name(finale.stem + percorso.suffix)
    if finale.is_file():
        fonte.migliorata, fonte.miglioria = finale, dict(migliorata)
    return fonte


def _originale_dall_archivio(connessione, scatto_id: int, riga) -> Sorgente:
    try:
        ricerca = file_media.cerca_nell_archivio(connessione, riga["id"])
    except ErroreOfficina as errore:
        registro.avviso("taglio.archivio_muto", motivo=registro.Parola(errore.codice))
        raise taglio.TaglioFermato(ARCHIVIO_MUTO) from None
    trovata = ricerca.trovata
    if trovata is None:
        if ricerca.perche in (CHIUSO, SI_APRE):
            raise taglio.TaglioFermato(ARCHIVIO_CHIUSO)
        raise taglio.TaglioFermato(NON_TROVATO)
    if not isinstance(trovata, DallArchivio):
        return Sorgente(scatto_id, riga["id"], Path(trovata), riga["impronta"])
    if trovata.diversa or trovata.blake2b != riga["impronta"]:
        raise taglio.TaglioFermato(ARCHIVIO_DIVERSO)
    return Sorgente(scatto_id, riga["id"], trovata, riga["impronta"],
                    casa=_casa_nell_archivio(connessione, riga, None))


def _dall_archivio(connessione, scatto_id: int, riga) -> Sorgente:
    try:
        trovata, altra, ricerca = file_media.da_mostrare_con_ricerca(connessione, riga["id"])
    except ErroreOfficina as errore:
        registro.avviso("taglio.archivio_muto", motivo=registro.Parola(errore.codice))
        raise taglio.TaglioFermato(ARCHIVIO_MUTO) from None
    if trovata is None:
        perche = ricerca.perche if ricerca is not None else None
        if perche in (CHIUSO, SI_APRE):
            raise taglio.TaglioFermato(ARCHIVIO_CHIUSO)
        raise taglio.TaglioFermato(NON_TROVATO)
    impronta = altra or riga["impronta"]
    if not isinstance(trovata, DallArchivio):
        return Sorgente(scatto_id, riga["id"], Path(trovata), impronta)
    if trovata.diversa or trovata.blake2b != impronta:
        raise taglio.TaglioFermato(ARCHIVIO_DIVERSO)
    return Sorgente(scatto_id, riga["id"], trovata, impronta,
                    casa=_casa_nell_archivio(connessione, riga, altra))


def _casa_nell_archivio(connessione, riga, altra: str | None) -> Path:
    if altra is not None:
        for domanda in ("SELECT percorso_copia AS percorso FROM ritoccate WHERE file_id = ? "
                        "AND impronta_copia = ?",
                        "SELECT percorso_migliorata AS percorso FROM migliorie WHERE "
                        "file_id = ? AND impronta_migliorata = ? AND stato = 'approvata' "
                        "ORDER BY id DESC LIMIT 1"):
            trovato = uno(connessione, domanda, riga["id"], altra)
            if trovato is not None and trovato["percorso"]:
                return Path(trovato["percorso"])
        raise taglio.TaglioFermato(ARCHIVIO_SENZA_CASA)
    try:
        casa, perche = file_media.casa_nell_archivio(connessione, riga["id"])
    except ErroreOfficina as errore:
        registro.avviso("taglio.archivio_muto", motivo=registro.Parola(errore.codice))
        raise taglio.TaglioFermato(ARCHIVIO_MUTO) from None
    if casa is not None:
        return Path(casa)
    if perche in (CHIUSO, SI_APRE):
        raise taglio.TaglioFermato(ARCHIVIO_CHIUSO)
    if perche == "versione_diversa":
        raise taglio.TaglioFermato(ARCHIVIO_DIVERSO)
    raise taglio.TaglioFermato(ARCHIVIO_SENZA_CASA)


def _servizio():
    from officina.programma import archivio_sicuro

    _, servizio = archivio_sicuro.per_le_foto()
    if servizio is None:
        raise taglio.TaglioFermato(ARCHIVIO_CHIUSO)
    return servizio


def _date_della_fonte(fonte: Sorgente) -> dict:
    if fonte.date is None:
        try:
            trovate = _servizio().date(fonte.impronta, None, str(fonte.casa))
        except ErroreOfficina as errore:
            registro.avviso("taglio.archivio_muto", motivo=registro.Parola(errore.codice))
            raise taglio.TaglioFermato(ARCHIVIO_MUTO) from None
        if trovate is None:
            raise taglio.TaglioFermato(ARCHIVIO_CHIUSO)
        fonte.date = trovate
    return fonte.date


def _cartella_di_lavoro(archivio, fonte: Sorgente) -> Path | None:
    if not fonte.nell_archivio:
        return None
    with archivio.lettura() as connessione:
        dove = attesa.cartella(connessione, fonte.dove, archivio.dove.radice)
    return attesa.prepara(dove)


def _a_coppie(pezzi) -> list[tuple[float, float]]:
    return [(float(da), float(a)) for da, a in pezzi]


def _uguali(uno_, altro) -> bool:
    return len(uno_) == len(altro) and all(
        abs(a[0] - b[0]) <= UGUALE and abs(a[1] - b[1]) <= UGUALE
        for a, b in zip(uno_, altro, strict=True))


def _si_toccano(uno_, altro) -> bool:
    return any(a[0] < b[1] - UGUALE and b[0] < a[1] - UGUALE for a in uno_ for b in altro)


def _dissolte(scelte) -> tuple[bool, ...]:
    scelte = tuple(bool(s) for s in scelte or ())
    return scelte if any(scelte) else ()


def giunte_vere(pezzi) -> list[tuple[float, float]]:
    return [(pezzi[k][1], pezzi[k + 1][0]) for k in range(len(pezzi) - 1)]


def scelte_delle_giunte(giunte, vere: list[tuple[float, float]],
                        punti: list[float]) -> list[bool]:
    fuori = []
    for fine, inizio in vere:
        scelta = False
        for giunta in giunte or []:
            if abs(taglio._dopo(giunta["fine"], punti) - fine) <= UGUALE and \
                    abs(taglio._prima(giunta["inizio"], punti) - inizio) <= UGUALE:
                scelta = bool(giunta["dissolvenza"])
        fuori.append(scelta)
    return fuori


def _giunte_da_scrivere(uscita: Uscita) -> str | None:
    if not uscita.giunte or not any(g.get("dissolvenza") for g in uscita.giunte):
        return None
    return json.dumps(uscita.giunte)


def _per_scrivere(pezzi) -> str:
    return json.dumps([[round(a, 3), round(b, 3)] for a, b in pezzi])


def vivi(connessione, scatto_id: int) -> list[dict]:
    fuori = []
    for riga in tutti(
            connessione,
            "SELECT t.scatto_id, t.numero, t.genere, t.pezzi, t.rivisto_il, t.file_id, "
            "t.giunte, "
            "(SELECT p.nome FROM percorsi p WHERE p.file_id = t.file_id "
            "ORDER BY p.presente DESC, p.id LIMIT 1) AS nome "
            "FROM tagli t WHERE t.da_scatto_id = ? ORDER BY t.numero IS NULL, t.numero, t.id",
            scatto_id):
        fuori.append({"scatto": riga["scatto_id"], "numero": riga["numero"],
                      "genere": riga["genere"], "pezzi": _a_coppie(json.loads(riga["pezzi"])),
                      "nome": riga["nome"], "file_id": riga["file_id"],
                      "rivisto": riga["rivisto_il"] is not None,
                      "dissolvenze": list(_dissolte(
                          g.get("dissolvenza") for g in json.loads(riga["giunte"] or "[]")))})
    return fuori


def ultimo_salvataggio(connessione, scatto_id: int):
    return uno(connessione, "SELECT * FROM tagli_salvataggi WHERE da_scatto_id = ? "
               "AND annullato_il IS NULL ORDER BY id DESC LIMIT 1", scatto_id)


def giunte_ricordate(connessione, scatto_id: int) -> list[dict]:
    salvato = uno(connessione, "SELECT dati FROM tagli_salvataggi WHERE da_scatto_id = ? "
                  "ORDER BY id DESC LIMIT 1", scatto_id)
    if salvato is None:
        return []
    return [g for g in json.loads(salvato["dati"]).get("giunte", []) if g.get("dissolvenza")]


def ricordati(connessione, scatto_id: int) -> list[tuple[float, float]]:
    salvato = uno(connessione, "SELECT pezzi FROM tagli_salvataggi WHERE da_scatto_id = ? "
                  "ORDER BY id DESC LIMIT 1", scatto_id)
    if salvato is not None:
        return _a_coppie(json.loads(salvato["pezzi"]))
    tutti_i_pezzi = sorted(p for taglio_ in vivi(connessione, scatto_id)
                           for p in taglio_["pezzi"])
    uniti: list[tuple[float, float]] = []
    for da, a in tutti_i_pezzi:
        if uniti and da <= uniti[-1][1] + UGUALE:
            uniti[-1] = (uniti[-1][0], max(uniti[-1][1], a))
        else:
            uniti.append((da, a))
    return uniti


def mappa(archivio, scatto_id: int) -> dict:
    fonte = sorgente(archivio, scatto_id)
    chiavi = taglio.chiavi(fonte.percorso)
    with archivio.lettura() as connessione:
        gia = vivi(connessione, scatto_id)
        pezzi = ricordati(connessione, scatto_id)
        giunte = giunte_ricordate(connessione, scatto_id)
        salvato = ultimo_salvataggio(connessione, scatto_id)
        visti = persone_viste(connessione, scatto_id)
    usati = numeri_usati(fonte.dove.parent, fonte.dove.stem, fonte.dove.suffix, gia)
    return {"file": fonte.file_id, "durata": chiavi.durata, "chiavi": chiavi.chiavi,
            "passo": chiavi.passo, "nome": fonte.dove.name, "radice": fonte.dove.stem,
            "estensione": fonte.dove.suffix, "prossimo": max(usati, default=0) + 1,
            "nell_archivio": fonte.nell_archivio,
            "pezzi": [list(p) for p in pezzi], "giunte": giunte,
            "tagli": [{**t, "pezzi": [list(p) for p in t["pezzi"]]} for t in gia],
            "salvataggio": _descrivi_salvataggio(salvato), "persone": visti}


def persone_viste(connessione, scatto_id: int) -> list[dict]:
    return [{"istante": riga["istante_ms"] / 1000, "nome": riga["nome"] or "Qualcuno"}
            for riga in tutti(
                connessione,
                "SELECT DISTINCT i.istante_ms, p.nome FROM volti v "
                "JOIN impronte i ON i.scatto_id = v.scatto_id AND i.fotogramma = v.fotogramma "
                "AND i.inquadratura = 'intera' "
                "LEFT JOIN persone p ON p.id = v.persona_id AND p.stato = 'attiva' "
                "WHERE v.scatto_id = ? AND i.istante_ms IS NOT NULL "
                "ORDER BY i.istante_ms", scatto_id)]


def _descrivi_salvataggio(riga) -> dict | None:
    if riga is None:
        return None
    dati = json.loads(riga["dati"])
    return {"id": riga["id"], "fatto_il": riga["fatto_il"], "come": riga["come"],
            "fatti": dati.get("fatti", []), "nomi": dati.get("nomi", []),
            "sostituiti": [s["nome"] for s in dati.get("sostituiti", [])],
            "avvisi": dati.get("avvisi", [])}


def uscite_per(pezzi, come: str, scelte: list[bool] | None = None) -> list[Uscita]:
    if come not in COME:
        raise taglio.TaglioFermato(COME_SBAGLIATO)
    pezzi = _a_coppie(pezzi)
    if len(pezzi) == 1:
        return [Uscita("pezzo", pezzi)]
    fuori = []
    if come in ("separati", "entrambi"):
        fuori.extend(Uscita("pezzo", [p]) for p in pezzi)
    if come in ("unico", "entrambi"):
        fuori.append(Uscita("unico", pezzi, scelte=list(_dissolte(scelte)) or None))
    return fuori


def pianifica(gia: list[dict], uscite: list[Uscita]) -> Piano:
    da_fare, gia_fatti = [], []
    for uscita in uscite:
        uguale = next((t for t in gia if t["genere"] == uscita.genere
                       and _uguali(t["pezzi"], uscita.pezzi)
                       and _dissolte(t.get("dissolvenze")) == _dissolte(uscita.scelte)),
                      None)
        if uguale is None:
            da_fare.append(uscita)
        elif uguale not in gia_fatti:
            gia_fatti.append(uguale)
    cambiati = []
    for vecchio in gia:
        if vecchio in gia_fatti:
            continue
        simili = [u for u in da_fare if u.genere == vecchio["genere"]
                  and (u.genere == "unico" or _si_toccano(u.pezzi, vecchio["pezzi"]))]
        if simili:
            cambiati.append(vecchio)
    return Piano(da_fare, gia_fatti, cambiati)


def _accoppia(piano: Piano, sostituiti: list[dict]) -> None:
    for vecchio in sostituiti:
        libera = next((u for u in piano.da_fare if u.sostituisce is None
                       and u.genere == vecchio["genere"]
                       and (u.genere == "unico" or _si_toccano(u.pezzi, vecchio["pezzi"]))),
                      None)
        if libera is not None:
            libera.sostituisce = vecchio


_NUMERO = re.compile(r"^(?P<stem>.*) \((?P<n>\d+)\)$")


def numeri_usati(cartella: Path, stem: str, suffisso: str, gia: list[dict]) -> set[int]:
    usati = {t["numero"] for t in gia if t["numero"]}
    try:
        nomi = os.listdir(cartella)
    except OSError:
        nomi = []
    for nome in nomi:
        base = nome.removesuffix(IN_PREPARAZIONE).removesuffix(taglio.PARZIALE)
        radice, est = os.path.splitext(base)
        if est.lower() != suffisso.lower():
            continue
        trovato = _NUMERO.match(radice)
        if trovato and trovato["stem"] == stem:
            usati.add(int(trovato["n"]))
    return usati


def nome_di(originale: Path, numero: int) -> Path:
    return originale.with_name(f"{originale.stem} ({numero}){originale.suffix}")


def _provvisorio(originale: Path, indice: int, lavoro: Path | None = None) -> Path:
    if lavoro is not None:
        return lavoro / f"taglio-{secrets.token_hex(6)}-{indice}{originale.suffix}"
    return originale.with_name(f"{originale.stem} (taglio in preparazione {indice})"
                               f"{originale.suffix}{IN_PREPARAZIONE}")


def _occupato(percorso: Path) -> bool:
    return (percorso.exists() or percorso.with_name(percorso.name + taglio.PARZIALE).exists()
            or percorso.with_name(percorso.name + IN_PREPARAZIONE).exists())


def posti_della_coppia(fonte: Sorgente, numero: int) -> tuple[Path, Path, Path]:
    nome = nome_di(fonte.dove, numero)
    return (nome, attesa.dove_va_l_originale(nome),
            nome.with_suffix(fonte.migliorata.suffix if fonte.migliorata else nome.suffix))


def _preso(fonte: Sorgente, uscita: Uscita, numero: int) -> bool:
    if uscita.coppia is None:
        return _occupato(nome_di(fonte.dove, numero))
    return any(_occupato(p) for p in posti_della_coppia(fonte, numero))


def _numera(fonte: Sorgente, uscite: list[Uscita], restano: list[dict]) -> set[int]:
    usati = numeri_usati(fonte.dove.parent, fonte.dove.stem, fonte.dove.suffix, restano)
    for uscita in uscite:
        if uscita.numero is not None and (uscita.numero in usati
                                          or _preso(fonte, uscita, uscita.numero)):
            uscita.numero = None
        if uscita.numero is not None:
            usati.add(uscita.numero)
    for uscita in uscite:
        if uscita.numero is None:
            prossimo = max(usati, default=0) + 1
            while _preso(fonte, uscita, prossimo):
                prossimo += 1
            uscita.numero = prossimo
            usati.add(prossimo)
    return usati


def _rinomina(fonte: Sorgente, uscite: list[Uscita]) -> None:
    for uscita in uscite:
        if uscita.coppia is not None:
            _rinomina_la_coppia(fonte, uscita)
            continue
        finale = nome_di(fonte.dove, uscita.numero)
        if _occupato(finale):
            raise FileExistsError(str(finale))
        os.replace(uscita.provvisorio, finale)
        uscita.finale, uscita.provvisorio = finale, None


def _rinomina_la_coppia(fonte: Sorgente, uscita: Uscita) -> None:
    _, spostato, visibile = posti_della_coppia(fonte, uscita.numero)
    if _occupato(spostato) or _occupato(visibile):
        raise FileExistsError(str(visibile))
    spostato.parent.mkdir(parents=True, exist_ok=True)
    os.replace(uscita.provvisorio, spostato)
    uscita.finale, uscita.provvisorio = spostato, None
    os.replace(uscita.coppia, visibile)
    uscita.migliorata, uscita.coppia = visibile, None


def _ordina(uscite: list[Uscita]) -> list[Uscita]:
    pezzi = sorted((u for u in uscite if u.genere == "pezzo"), key=lambda u: u.pezzi[0])
    return pezzi + [u for u in uscite if u.genere == "unico"]


def _scrivi_i_file(fonte: Sorgente, chiavi: taglio.Chiavi, uscite: list[Uscita],
                   lavoro: Path | None = None) -> None:
    try:
        for indice, uscita in enumerate(uscite, 1):
            uscita.provvisorio = _provvisorio(fonte.dove, indice, lavoro)
            if _dissolte(uscita.scelte):
                esito = dissolvenza.scrivi([(fonte.percorso, uscita.pezzi)], None,
                                           uscita.provvisorio, list(uscita.scelte))
                uscita.fatto = taglio.Fatto(list(uscita.pezzi), esito.lasciate)
                uscita.posti = esito.posti
                uscita.giunte = esito.giunte
            else:
                uscita.fatto = taglio.taglia(fonte.percorso, uscita.pezzi, uscita.provvisorio,
                                             chiavi)
                uscita.posti = None
            _metti_le_date(fonte, uscita.provvisorio)
    except taglio.TaglioFermato:
        _togli_i_provvisori(uscite)
        raise
    except OSError as errore:
        _togli_i_provvisori(uscite)
        registro.avviso("taglio.non_scritto", motivo=registro.tipo_di(errore))
        raise taglio.TaglioFermato(NON_SCRITTO) from errore
    except BaseException:
        _togli_i_provvisori(uscite)
        raise


def _sulle_sue_chiavi(pezzi, mie: taglio.Chiavi, sue: taglio.Chiavi):
    vicino = max(mie.passo, sue.passo) / 2 or taglio.SCARTO
    spostati = []
    for da, a in pezzi:
        coppia = []
        for punto in (float(da), float(a)):
            if punto >= mie.durata - taglio.SCARTO:
                coppia.append(sue.durata)
                continue
            chiave = min(sue.chiavi, key=lambda k: abs(k - punto))
            if abs(chiave - punto) > vicino + taglio.SCARTO:
                return None
            coppia.append(chiave)
        spostati.append((coppia[0], coppia[1]))
    return spostati


def _scrivi_le_coppie(fonte: Sorgente, chiavi: taglio.Chiavi, uscite: list[Uscita],
                      lavoro: Path | None = None) -> bool:
    if fonte.migliorata is None or fonte.nell_archivio:
        return False
    try:
        sue = taglio.chiavi(fonte.migliorata)
        for indice, uscita in enumerate(uscite, 1):
            pezzi = _sulle_sue_chiavi(uscita.fatto.pezzi, chiavi, sue)
            if pezzi is None:
                registro.evento("taglio.coppia_non_allineata")
                _togli_le_coppie(uscite)
                return False
            uscita.coppia = _provvisorio(fonte.migliorata, 1000 + indice, lavoro)
            if _dissolte(uscita.scelte):
                uscita.posti_della_coppia = dissolvenza.scrivi(
                    [(fonte.migliorata, pezzi)], None, uscita.coppia,
                    list(uscita.scelte)).posti
            else:
                fatto = taglio.taglia(fonte.migliorata, pezzi, uscita.coppia, sue)
                uscita.posti_della_coppia = coperte.posti_netti(fatto.pezzi, sue)
            date.copia(fonte.migliorata, uscita.coppia)
            lunga, corta = taglio.mappa_di(uscita.coppia).durata, \
                taglio.mappa_di(uscita.provvisorio).durata
            if abs(lunga - corta) > (max(chiavi.passo, sue.passo) or taglio.SCARTO) * \
                    (len(pezzi) + 1):
                registro.evento("taglio.coppia_di_durata_diversa")
                _togli_le_coppie(uscite)
                return False
    except (taglio.TaglioFermato, OSError) as errore:
        registro.avviso("taglio.coppia_non_fatta", motivo=registro.tipo_di(errore))
        _togli_le_coppie(uscite)
        return False
    return True


def _togli_le_coppie(uscite: list[Uscita]) -> None:
    for uscita in uscite:
        if uscita.coppia is not None and uscita.coppia.exists():
            try:
                uscita.coppia.unlink()
            except OSError as errore:
                registro.avviso("taglio.provvisorio_rimasto", motivo=registro.tipo_di(errore))
        uscita.coppia = None


def _metti_le_date(fonte: Sorgente, verso: Path) -> None:
    if fonte.nell_archivio:
        date.rimetti(verso, _date_della_fonte(fonte))
    else:
        date.copia(fonte.percorso, verso)


def _al_suo_posto(archivio, fonte: Sorgente, uscite: list[Uscita],
                  usati: set[int]) -> tuple[list[Uscita], list[str]]:
    if not fonte.nell_archivio:
        try:
            _rinomina(fonte, uscite)
        except OSError as errore:
            _togli_i_provvisori(uscite)
            registro.avviso("taglio.non_rinominato", motivo=registro.tipo_di(errore))
            raise taglio.TaglioFermato(NON_SCRITTO) from errore
        return uscite, []
    entrate, avvisi, perche = [], [], ""
    for uscita in uscite:
        try:
            _nell_archivio(fonte, uscita, usati)
        except taglio.TaglioFermato as errore:
            perche = str(errore)
            avvisi.append(UNO_NON_PRESO.format(nome=nome_di(fonte.dove, uscita.numero).name,
                                               perche=perche))
            _via_il_chiaro(uscita)
            continue
        entrate.append(uscita)
    if not entrate:
        raise taglio.TaglioFermato(NON_PRESO.format(perche=perche))
    return entrate, avvisi


def _nell_archivio(fonte: Sorgente, uscita: Uscita, usati: set[int]) -> None:
    from officina.sicuro.accoglienza import AGGIUNGI
    from officina.sicuro.sottofondo import FINITO

    chiaro = uscita.provvisorio
    sua = impronta_file.del_file(chiaro)
    for _ in range(NOMI_PROVATI):
        verso = nome_di(fonte.dove, uscita.numero)
        try:
            fatto = _servizio().accogli({"come": AGGIUNGI, "nuova": str(chiaro),
                                         "verso": str(verso), "base": str(fonte.dove),
                                         "impronta_nuova": sua,
                                         "impronta_base": fonte.impronta})
        except taglio.TaglioFermato:
            raise
        except ErroreOfficina as errore:
            if errore.codice in ("sicuro_chiuso", "archivio_chiuso"):
                raise taglio.TaglioFermato(ARCHIVIO_CHIUSO) from None
            raise taglio.TaglioFermato(str(errore)) from None
        if fatto["stato"] == FINITO and fatto["esito"] is not None:
            uscita.finale = Path(fatto["esito"]["verso"])
            uscita.in_chiaro, uscita.impronta, uscita.provvisorio = chiaro, sua, None
            registro.evento("taglio.nell_archivio", gia_fatto=bool(fatto["esito"]["gia_fatto"]))
            return
        if fatto["scritto"] or fatto["codice"] not in NON_C_E_GIA:
            raise taglio.TaglioFermato(fatto["errore"] or ARCHIVIO_MUTO)
        usati.add(uscita.numero)
        uscita.numero = max(usati) + 1
        usati.add(uscita.numero)
    raise taglio.TaglioFermato(ARCHIVIO_MUTO)


def _via_il_chiaro(uscita: Uscita) -> None:
    for percorso in (uscita.provvisorio, uscita.in_chiaro):
        if percorso is not None and percorso.exists():
            try:
                percorso.unlink()
            except OSError as errore:
                registro.avviso("taglio.provvisorio_rimasto", motivo=registro.tipo_di(errore))


def _butta_il_chiaro(archivio, uscite: list[Uscita], fatti: list[int]) -> None:
    da_buttare = [(u, s) for u, s in zip(uscite, fatti, strict=True) if u.in_chiaro]
    if not da_buttare:
        return
    with archivio.scrittura() as connessione:
        for uscita, scatto_id in da_buttare:
            file_id = uno(connessione, "SELECT file_id FROM tagli WHERE scatto_id = ?",
                          scatto_id)["file_id"]
            in_chiaro.segna(connessione, file_id, uscita.in_chiaro, uscita.impronta)
    for uscita, _ in da_buttare:
        try:
            in_chiaro.butta(archivio, uscita.in_chiaro)
        except Exception as guasto:                     # noqa: BLE001
            registro.errore("taglio.cestino_guasto", **registro.dove_si_e_rotto(guasto))


def _resta_cifrato(connessione, scatto_id: int) -> bool:
    riga = uno(connessione, "SELECT p.percorso, p.presente FROM tagli t JOIN percorsi p "
               "ON p.file_id = t.file_id WHERE t.scatto_id = ? ORDER BY p.presente DESC, "
               "p.id LIMIT 1", scatto_id)
    return (riga is not None and not riga["presente"]
            and not os.path.lexists(riga["percorso"]))


def _togli_i_provvisori(uscite: list[Uscita]) -> None:
    _togli_le_coppie(uscite)
    for uscita in uscite:
        for percorso in (uscita.provvisorio, uscita.finale, uscita.migliorata):
            if percorso is not None and percorso.exists() and (
                    percorso.name.endswith(IN_PREPARAZIONE) or uscita.fatto is not None):
                try:
                    percorso.unlink()
                except OSError as errore:
                    registro.avviso("taglio.provvisorio_rimasto",
                                    motivo=registro.tipo_di(errore))


def _butta(percorso: Path | None) -> bool:
    if percorso is None or not percorso.exists():
        return True
    try:
        mossa = _cestino().butta(str(percorso))
    except Exception as errore:                         # noqa: BLE001
        registro.avviso("taglio.cestino_rotto", **registro.dove_si_e_rotto(errore))
        return False
    return bool(mossa.fatta) and not percorso.exists()


def migliorata_di(connessione, file_id: int | None) -> Path | None:
    if file_id is None:
        return None
    riga = uno(connessione, "SELECT percorso_migliorata FROM migliorie WHERE file_id = ? "
               "AND stato = 'approvata' AND nell_archivio = 0 ORDER BY id DESC LIMIT 1",
               file_id)
    return Path(riga["percorso_migliorata"]) if riga and riga["percorso_migliorata"] else None


def _butta_coi_migliorati(percorso: Path | None, migliorata: Path | None) -> bool:
    if migliorata is not None and migliorata != percorso and not _butta(migliorata):
        return False
    return _butta(percorso)


def _percorso_di(connessione, file_id: int | None) -> Path | None:
    if file_id is None:
        return None
    riga = uno(connessione, "SELECT percorso FROM percorsi WHERE file_id = ? "
               "ORDER BY presente DESC, id LIMIT 1", file_id)
    return Path(riga["percorso"]) if riga else None


def _etichette_utente(connessione, scatto_id: int) -> list[list]:
    return [[r["nodo_id"], r["stato"]] for r in tutti(
        connessione, "SELECT nodo_id, stato FROM etichette WHERE scatto_id = ? "
        "AND origine = 'utente' ORDER BY id", scatto_id)]


def fai(archivio, scatto_id: int, pezzi, come: str = "unico",
        sostituisci: bool | None = None, giunte: list[dict] | None = None,
        parti: list[dict] | None = None, senza: list[dict] | None = None) -> dict:
    if not _uno_alla_volta.acquire(blocking=False):
        raise taglio.TaglioFermato(OCCUPATO)
    try:
        return _fai(archivio, scatto_id, pezzi, come, sostituisci, giunte, parti, senza)
    finally:
        _uno_alla_volta.release()


@con_gli_scatti
def _fai(archivio, scatto_id: int, pezzi, come: str, sostituisci: bool | None,
         giunte: list[dict] | None = None, parti: list[dict] | None = None,
         senza: list[dict] | None = None) -> dict:
    fonte = sorgente(archivio, scatto_id)
    chiavi = taglio.chiavi(fonte.percorso)
    pezzi = taglio.sistema(pezzi, chiavi)
    punti = sorted(set(chiavi.chiavi + [chiavi.durata]))
    vere = giunte_vere(pezzi)
    scelte = scelte_delle_giunte(giunte, vere, punti)
    scelte_giunte = [{"fine": fine, "inizio": inizio, "dissolvenza": scelta}
                     for (fine, inizio), scelta in zip(vere, scelte, strict=True)]
    uscite = uscite_per(pezzi, come, scelte)
    with archivio.lettura() as connessione:
        gia = vivi(connessione, scatto_id)
    piano = pianifica(gia, uscite)
    da_coprire = _le_coperte(archivio, fonte, parti)
    if da_coprire is not None:
        mancano = _non_viste(da_coprire, pezzi, chiavi, senza)
        if mancano:
            return {"chiedi_coperte": mancano}
        if not piano.da_fare:
            return _copri_i_gia_fatti(archivio, fonte, chiavi, pezzi, come, piano, da_coprire,
                                      scelte_giunte)
    if not piano.da_fare:
        raise taglio.TaglioFermato(GIA_FATTI.format(
            nomi=", ".join(t["nome"] or f"({t['numero']})" for t in piano.gia_fatti)))
    if piano.cambiati and sostituisci is None:
        return {"chiedi": [{"scatto": t["scatto"], "nome": t["nome"], "numero": t["numero"],
                            "genere": t["genere"]} for t in piano.cambiati],
                "nuovi": len(piano.da_fare)}

    avvisi: list[str] = []
    da_sostituire: list[dict] = []
    if sostituisci:
        with archivio.lettura() as connessione:
            for vecchio in piano.cambiati:
                motivo = tolti.perche_no(connessione, vecchio["scatto"], True)
                if motivo:
                    avvisi.append(f"{vecchio['nome']} resta: {motivo[0].lower()}{motivo[1:]}")
                    continue
                vecchio = {**vecchio,
                           "etichette": _etichette_utente(connessione, vecchio["scatto"]),
                           "rivisto_il": uno(connessione, "SELECT rivisto_il FROM tagli "
                                             "WHERE scatto_id = ?", vecchio["scatto"])
                           ["rivisto_il"],
                           "percorso": _percorso_di(connessione, vecchio["file_id"]),
                           "migliorata": migliorata_di(connessione, vecchio["file_id"])}
                da_sostituire.append(vecchio)
        _accoppia(piano, da_sostituire)

    for uscita in piano.da_fare:
        if uscita.sostituisce is not None:
            uscita.etichette = uscita.sostituisce["etichette"]
            uscita.rivisto_il = uscita.sostituisce["rivisto_il"]
    ordinate = _ordina(piano.da_fare)
    lavoro = _cartella_di_lavoro(archivio, fonte)
    _scrivi_i_file(fonte, chiavi, ordinate, lavoro)
    _scrivi_le_coppie(fonte, chiavi, ordinate, lavoro)
    gia_da_coprire = []
    if da_coprire is not None:
        try:
            _porta_le_coperte(fonte, chiavi, ordinate, da_coprire)
            gia_da_coprire = _porta_sui_gia_fatti(archivio, fonte, chiavi, piano.gia_fatti,
                                                  da_coprire)
        except BaseException:
            _togli_i_provvisori(ordinate)
            raise

    nel_cestino = set()
    with archivio.lettura() as connessione:
        cifrati = {v["scatto"] for v in da_sostituire if _resta_cifrato(connessione, v["scatto"])}
    for vecchio in da_sostituire:
        if vecchio["scatto"] in cifrati:
            avvisi.append(RESTA_CIFRATO.format(nome=vecchio["nome"] or "Un taglio"))
        elif _butta_coi_migliorati(vecchio["percorso"], vecchio["migliorata"]):
            nel_cestino.add(vecchio["scatto"])
        else:
            avvisi.append(f"{vecchio['nome']} è rimasto nella cartella: non sono riuscito a "
                          "metterlo nel cestino, quindi non l'ho cancellato. Nel programma "
                          "non c'è più.")
    via = {v["scatto"] for v in da_sostituire}
    restano = [t for t in gia if t["scatto"] not in via]
    for uscita in ordinate:
        vecchio = uscita.sostituisce
        if vecchio is not None and vecchio["numero"] and vecchio["scatto"] in nel_cestino:
            uscita.numero = vecchio["numero"]
    usati = _numera(fonte, ordinate, restano)
    ordinate, non_entrati = _al_suo_posto(archivio, fonte, ordinate, usati)
    avvisi.extend(non_entrati)

    try:
        salvataggio, fatti = _registra(archivio, fonte, pezzi, come, ordinate,
                                       da_sostituire, nel_cestino, avvisi, scelte_giunte,
                                       da_coprire, gia_da_coprire)
    except BaseException:
        _togli_i_provvisori(ordinate)
        for uscita in ordinate:
            _via_il_chiaro(uscita)
        raise
    _butta_il_chiaro(archivio, ordinate, fatti)
    if da_coprire is not None:
        ritocchi_in_coda.butta_i_disfatti(archivio, da_coprire.messe.buttare,
                                          da_coprire.messe.toppe)
    _miniature(archivio, fatti)
    da_migliorare_ora = [s for u, s in zip(ordinate, fatti, strict=True)
                         if u.migliorata is None and not u.portate]
    avvisi.extend(da_migliorare(archivio, fonte.file_id, da_migliorare_ora))
    if any(u.portate and u.migliorata is None for u in ordinate) and _nel_miglioramento(
            archivio, fonte.file_id):
        avvisi.append(MIGLIORARE_DOPO)
    if any(u.migliorata is not None for u in ordinate):
        avvisi.append(GIA_MIGLIORATI)
    for uscita in ordinate:
        if uscita.fatto and uscita.fatto.lasciate:
            registro.avviso("taglio.tracce_lasciate", quante=len(uscita.fatto.lasciate))
    primo = next((s for u, s in zip(ordinate, fatti, strict=True) if u.genere == "pezzo"),
                 fatti[0])
    return {"salvataggio": salvataggio, "fatti": fatti, "scatto": primo,
            "nomi": [u.finale.name for u in ordinate], "avvisi": avvisi,
            "gia_fatti": [t["nome"] for t in piano.gia_fatti],
            "giunte": next((u.giunte for u in ordinate if u.giunte), []),
            **_coperte_a_parole(da_coprire)}


def _coperte_a_parole(da_coprire: Coperte | None) -> dict:
    if da_coprire is None:
        return {}
    return {"coperte": {"lavori": da_coprire.messe.lavori,
                        "quante": len(da_coprire.messe.ritocchi)}}


def _le_coperte(archivio, fonte: Sorgente, parti: list[dict] | None) -> Coperte | None:
    if not parti:
        return None
    if fonte.nell_archivio and any(p.get("genere") == elenco.TOGLI for p in parti):
        raise taglio.TaglioFermato(coperte.SENZA_TOGLI)
    with archivio.lettura() as connessione:
        lette = coperte.leggi(connessione, parti)
    return Coperte(lette, coperte.primo_istante(fonte.percorso))


def _non_viste(da_coprire: Coperte, pezzi, chiavi: taglio.Chiavi,
               senza: list[dict] | None) -> list[dict]:
    accettate = {(voce["seguito"], round(voce["da"], 3), round(voce["a"], 3))
                 for voce in senza or []}
    return [voce for voce in coperte.assenti(da_coprire.parti, pezzi, chiavi, da_coprire.primo)
            if (voce["seguito"], voce["da"], voce["a"]) not in accettate]


def _porta_le_coperte(fonte: Sorgente, chiavi: taglio.Chiavi, uscite: list[Uscita],
                      da_coprire: Coperte) -> None:
    for uscita in uscite:
        netti = uscita.posti or coperte.posti_netti(uscita.fatto.pezzi, chiavi)
        if not uscita.posti:
            coperte.controlla_i_pacchetti(fonte.percorso, uscita.provvisorio, netti)
        percorso, posti, primo = uscita.provvisorio, netti, da_coprire.primo
        if uscita.coppia is not None:
            percorso, posti = uscita.coppia, uscita.posti_della_coppia
            primo = coperte.primo_istante(fonte.migliorata)
        uscita.portate = coperte.porta(da_coprire.parti, percorso, posti, primo)


def _porta_sui_gia_fatti(archivio, fonte: Sorgente, chiavi: taglio.Chiavi, gia_fatti: list[dict],
                         da_coprire: Coperte) -> list[tuple]:
    fuori = []
    for vecchio in gia_fatti:
        percorso = coperte.file_del_taglio(archivio, vecchio["file_id"])
        scelte = _dissolte(vecchio.get("dissolvenze"))
        pezzi = taglio.sistema(vecchio["pezzi"], chiavi)
        posti = (dissolvenza.dove_cadono(fonte.percorso, pezzi, list(scelte)) if scelte
                 else coperte.posti_netti(pezzi, chiavi))
        try:
            portate = coperte.porta(da_coprire.parti, percorso, posti, da_coprire.primo)
        except coperte.NonTorna:
            raise taglio.TaglioFermato(coperte.NON_COMBACIA.format(
                nome=vecchio["nome"] or "un taglio")) from None
        fuori.append((vecchio, percorso, portate))
    return fuori


def _copri_i_gia_fatti(archivio, fonte: Sorgente, chiavi: taglio.Chiavi, pezzi, come: str,
                       piano: Piano, da_coprire: Coperte, scelte_giunte: list[dict]) -> dict:
    da_fare = _porta_sui_gia_fatti(archivio, fonte, chiavi, piano.gia_fatti, da_coprire)
    nomi = [t["nome"] or f"({t['numero']})" for t in piano.gia_fatti]
    with archivio.scrittura() as connessione:
        for vecchio, percorso, portate in da_fare:
            coperte.scrivi(connessione, vecchio["file_id"], percorso, portate, da_coprire.messe)
        if not da_coprire.messe.ritocchi:
            raise taglio.TaglioFermato((COPERTE_GIA_MESSE if any(p for _, _, p in da_fare)
                                        else GIA_FATTI).format(nomi=", ".join(nomi)))
        dati = {"fatti": [], "nomi": nomi, "avvisi": [], "sostituiti": [],
                "giunte": scelte_giunte, "ritocchi": da_coprire.messe.ritocchi}
        salvataggio = inserisci(
            connessione,
            "INSERT INTO tagli_salvataggi (da_scatto_id, pezzi, come, fatto_il, dati) "
            "VALUES (?,?,?,?,?)", fonte.scatto_id, _per_scrivere(pezzi), come, adesso(),
            json.dumps(dati))
    ritocchi_in_coda.butta_i_disfatti(archivio, da_coprire.messe.buttare, da_coprire.messe.toppe)
    registro.evento("taglio.coperti_i_gia_fatti", quanti=len(da_coprire.messe.ritocchi))
    return {"salvataggio": salvataggio, "fatti": [], "scatto": piano.gia_fatti[0]["scatto"],
            "nomi": nomi, "avvisi": [], "gia_fatti": nomi, "giunte": [],
            **_coperte_a_parole(da_coprire)}


def _nel_miglioramento(archivio, file_id: int) -> bool:
    with archivio.lettura() as connessione:
        return uno(connessione, "SELECT 1 FROM migliorie WHERE file_id = ? AND stato IN "
                   "('in_coda','in_lavoro','da_rivedere','in_scambio','approvata') LIMIT 1",
                   file_id) is not None


def da_migliorare(archivio, file_id: int, fatti: list[int]) -> list[str]:
    from officina.miglioria import centoventi, coda as miglioria_coda

    with archivio.lettura() as connessione:
        prima = uno(connessione, "SELECT id, stato FROM migliorie WHERE file_id = ? AND stato "
                    "IN ('in_coda','in_lavoro','da_rivedere','in_scambio','approvata') "
                    "ORDER BY id DESC LIMIT 1", file_id)
    if prima is None or not fatti:
        return []
    a_120 = centoventi.motore_da_usare(archivio) is not None
    with archivio.scrittura() as connessione:
        tolto = (prima["stato"] == miglioria_coda.IN_CODA
                 and miglioria_coda.togli(connessione, prima["id"]))
        esito = miglioria_coda.metti(connessione, fatti, False, fps120=a_120)
    registro.evento("taglio.in_coda_del_miglioramento", messi=esito.messi,
                    intero_tolto=bool(tolto))
    pezzi = []
    if esito.messi:
        pezzi.append(MIGLIORARE_IL_TAGLIO if esito.messi == 1 else
                     MIGLIORARE_I_TAGLI.format(quanti=esito.messi))
    if tolto:
        pezzi.append(INTERO_FUORI_DALLA_CODA)
    return pezzi


def _registra(archivio, fonte: Sorgente, pezzi, come: str, ordinate: list[Uscita],
              sostituiti: list[dict], nel_cestino: set[int],
              avvisi: list[str], scelte_giunte: list[dict] | None = None,
              da_coprire: Coperte | None = None, gia_da_coprire: list[tuple] = ()
              ) -> tuple[int, list[int]]:
    with archivio.scrittura() as connessione:
        scatto, riga = _principale(connessione, fonte.scatto_id)
        quando = adesso()
        dati = {"fatti": [], "nomi": [], "avvisi": avvisi, "sostituiti": [],
                "giunte": scelte_giunte or []}
        salvataggio = inserisci(
            connessione,
            "INSERT INTO tagli_salvataggi (da_scatto_id, pezzi, come, fatto_il, dati) "
            "VALUES (?,?,?,?,?)", fonte.scatto_id, _per_scrivere(pezzi), come, quando, "{}")
        for vecchio in sostituiti:
            dati["sostituiti"].append({
                "numero": vecchio["numero"], "genere": vecchio["genere"],
                "pezzi": [list(p) for p in vecchio["pezzi"]], "nome": vecchio["nome"],
                "dissolvenze": list(_dissolte(vecchio.get("dissolvenze"))),
                "etichette": vecchio["etichette"], "rivisto_il": vecchio["rivisto_il"],
                "nel_cestino": vecchio["scatto"] in nel_cestino})
            tolti.togli(connessione, vecchio["scatto"], migliorie_rifacibili=True)
        fatti_per_uscita: dict[int, int] = {}
        for uscita in sorted(ordinate, key=lambda u: -u.numero):
            fatti_per_uscita[id(uscita)] = _registra_uno(
                connessione, fonte, scatto, riga, uscita, salvataggio, quando)
        fatti = [fatti_per_uscita[id(u)] for u in ordinate]
        dati["fatti"] = fatti
        dati["nomi"] = [u.finale.name for u in ordinate]
        if da_coprire is not None:
            _copri(connessione, ordinate, fatti, gia_da_coprire, da_coprire)
            dati["ritocchi"] = da_coprire.messe.ritocchi
        connessione.execute("UPDATE tagli_salvataggi SET dati = ? WHERE id = ?",
                            (json.dumps(dati), salvataggio))
    registro.evento("taglio.salvato", quanti=len(fatti), come=come)
    return salvataggio, fatti


def _copri(connessione, ordinate: list[Uscita], fatti: list[int], gia_da_coprire: list[tuple],
           da_coprire: Coperte) -> None:
    for uscita, scatto_id in zip(ordinate, fatti, strict=True):
        if not uscita.portate:
            continue
        file_id = uno(connessione, "SELECT file_id FROM tagli WHERE scatto_id = ?",
                      scatto_id)["file_id"]
        coperte.scrivi(connessione, file_id,
                       uscita.migliorata or uscita.in_chiaro or uscita.finale, uscita.portate,
                       da_coprire.messe)
    for vecchio, percorso, portate in gia_da_coprire:
        coperte.scrivi(connessione, vecchio["file_id"], percorso, portate, da_coprire.messe)


def _registra_uno(connessione, fonte: Sorgente, scatto, riga, uscita: Uscita,
                  salvataggio: int | None, quando: str, fonti: list | None = None) -> int:
    letto = uscita.in_chiaro or uscita.finale
    dati = metadati.leggi(letto)
    segno = uscita.impronta or impronta_file.del_file(letto)
    dimensione = letto.stat().st_size
    for campo in ("data_locale", "fuso_minuti", "istante_utc", "origine_data",
                  "latitudine", "longitudine"):
        setattr(dati, campo, scatto[campo])
    for campo in ("marca", "modello", "obiettivo"):
        setattr(dati, campo, riga[campo] if riga[campo] is not None
                else getattr(dati, campo))
    dati.identificatore_ios = None
    dati.sembra_schermata = False
    connessione.execute("DELETE FROM tolti_dal_programma WHERE impronta = ?", (segno,))
    file_id = file_media.crea(connessione, segno, dimensione, "video", dati)
    percorso_id, _ = file_media.aggiungi_percorso(
        connessione, file_id, uscita.finale, scansione.cartella_di(connessione, uscita.finale))
    if uscita.in_chiaro is not None:
        connessione.execute("UPDATE percorsi SET presente = 0 WHERE id = ?", (percorso_id,))
    nuovo = scatti.crea(connessione, "video", dati)
    connessione.execute(
        "UPDATE scatti SET giorno = ?, luogo_id = ?, nota = ?, posto_non_so = ? WHERE id = ?",
        (scatto["giorno"], scatto["luogo_id"], scatto["nota"], scatto["posto_non_so"], nuovo))
    file_media.collega_a_scatto(connessione, file_id, nuovo, "principale")
    if uscita.migliorata is not None:
        _registra_la_migliorata(connessione, fonte, uscita, file_id, nuovo, segno, quando)
    if uscita.etichette is not None:
        for nodo_id, stato in uscita.etichette:
            connessione.execute(
                "INSERT OR IGNORE INTO etichette (scatto_id, nodo_id, stato, origine, "
                "creata_il) SELECT ?, id, ?, 'utente', ? FROM nodi WHERE id = ?",
                (nuovo, stato, quando, nodo_id))
    else:
        connessione.execute(
            "INSERT OR IGNORE INTO etichette (scatto_id, nodo_id, stato, origine, sicurezza, "
            "creata_il) SELECT ?, nodo_id, stato, origine, sicurezza, ? FROM etichette "
            "WHERE scatto_id = ? AND origine = 'utente'", (nuovo, quando, fonte.scatto_id))
    inserisci(
        connessione,
        "INSERT INTO tagli (scatto_id, file_id, da_scatto_id, da_file_id, da_impronta, "
        "pezzi, fatto_il, numero, genere, salvataggio_id, rivisto_il, fonti, giunte) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        nuovo, file_id, fonte.scatto_id, fonte.file_id, fonte.impronta,
        _per_scrivere(uscita.fatto.pezzi if uscita.fatto else uscita.pezzi), quando,
        uscita.numero, uscita.genere, salvataggio, uscita.rivisto_il,
        json.dumps(fonti) if fonti is not None else None, _giunte_da_scrivere(uscita))
    return nuovo


def _registra_la_migliorata(connessione, fonte: Sorgente, uscita: Uscita, file_id: int,
                            scatto_id: int, segno: str, quando: str) -> None:
    prima = fonte.miglioria or {}
    inserisci(
        connessione,
        "INSERT INTO migliorie (file_id, scatto_id, stato, impronta_originale, "
        "percorso_originale, larghezza_prima, altezza_prima, larghezza_dopo, altezza_dopo, "
        "impronta_migliorata, percorso_migliorata, percorso_spostato, motori, messa_il, "
        "finita_il, decisa_il, dal_taglio) VALUES (?,?,'approvata',?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
        file_id, scatto_id, segno, str(nome_di(fonte.dove, uscita.numero)),
        prima.get("larghezza_prima"), prima.get("altezza_prima"), prima.get("larghezza_dopo"),
        prima.get("altezza_dopo"), impronta_file.del_file(uscita.migliorata),
        str(uscita.migliorata), str(uscita.finale), prima.get("motori"), quando, quando,
        quando)


def _miniature(archivio, fatti: list[int]) -> None:
    lato = int(archivio.impostazione("miniatura_lato") or 640)
    for nuovo in fatti:
        with archivio.lettura() as connessione:
            riga = uno(connessione, "SELECT f.* FROM file_media f JOIN tagli t "
                       "ON t.file_id = f.id WHERE t.scatto_id = ?", nuovo)
        if riga is None:
            continue
        try:
            miniature.per_file(archivio, riga, lato, con_la_copertina=True,
                               anche_dall_archivio=True)
        except Exception as errore:                     # noqa: BLE001
            registro.avviso("taglio.miniatura_non_fatta", **registro.dove_si_e_rotto(errore))


def annulla(archivio, salvataggio_id: int) -> dict:
    if not _uno_alla_volta.acquire(blocking=False):
        raise taglio.TaglioFermato(OCCUPATO)
    try:
        return _annulla(archivio, salvataggio_id)
    finally:
        _uno_alla_volta.release()


class _SoloProva(Exception):
    pass


@contextlib.contextmanager
def _disfatti_per_prova(archivio, coperti: list[int]):
    if not coperti:
        with archivio.lettura() as connessione:
            yield connessione
        return
    with contextlib.suppress(_SoloProva), archivio.scrittura() as connessione:
        try:
            ritocchi_in_coda.disfa(connessione, coperti)
        except ErroreOfficina as errore:
            raise taglio.TaglioFermato(_perche_non_si_disfa(
                connessione, coperti, errore)) from errore
        yield connessione
        raise _SoloProva


def _perche_non_si_disfa(connessione, coperti: list[int], errore: ErroreOfficina) -> str:
    if errore.messaggio != ritocchi_in_coda.GIA_APPROVATO:
        return errore.messaggio
    approvato = next((lavoro for lavoro in ritocchi_in_coda.lavori_dei_ritocchi(
        connessione, coperti) if lavoro["stato"] in (ritocchi_in_coda.FATTO,
                                                     ritocchi_in_coda.IN_SCAMBIO)), None)
    percorso = None if approvato is None else _percorso_di(connessione, uno(
        connessione, "SELECT file_id FROM tagli WHERE scatto_id = ?",
        approvato["scatto_id"])["file_id"])
    return ANNULLO_FERMATO.format(nome=percorso.name if percorso else "un taglio",
                                  motivo=errore.messaggio)


def ritocchi_del_salvataggio(archivio, salvataggio_id: int) -> list[int]:
    with archivio.lettura() as connessione:
        riga = uno(connessione, "SELECT dati FROM tagli_salvataggi WHERE id = ?", salvataggio_id)
    return [] if riga is None else json.loads(riga["dati"]).get("ritocchi", [])


def _annulla(archivio, salvataggio_id: int) -> dict:
    with archivio.lettura() as connessione:
        quali = [riga[0] for riga in tutti(
            connessione, "SELECT da_scatto_id FROM tagli_salvataggi WHERE id = ? UNION "
            "SELECT scatto_id FROM tagli WHERE da_scatto_id = (SELECT da_scatto_id FROM "
            "tagli_salvataggi WHERE id = ?)", salvataggio_id, salvataggio_id)]
    with presta_gli_scatti(archivio, quali):
        return _annulla_i_prestati(archivio, salvataggio_id)


def _annulla_i_prestati(archivio, salvataggio_id: int) -> dict:
    with archivio.lettura() as connessione:
        riga = uno(connessione, "SELECT * FROM tagli_salvataggi WHERE id = ?", salvataggio_id)
        if riga is None:
            raise taglio.TaglioFermato(NON_SI_ANNULLA)
        if riga["annullato_il"] is not None:
            raise taglio.TaglioFermato(GIA_ANNULLATO)
        ultimo = ultimo_salvataggio(connessione, riga["da_scatto_id"])
        if ultimo is None or ultimo["id"] != salvataggio_id:
            raise taglio.TaglioFermato(NON_SI_ANNULLA)
        dati = json.loads(riga["dati"])
    coperti = dati.get("ritocchi", [])
    with _disfatti_per_prova(archivio, coperti) as connessione:
        ancora = []
        for scatto_id in dati.get("fatti", []):
            c_e = uno(connessione, "SELECT t.file_id FROM tagli t WHERE t.scatto_id = ?",
                      scatto_id)
            if c_e is None:
                continue
            motivo = tolti.perche_no(connessione, scatto_id, True)
            if motivo:
                nome = next((n for s, n in zip(dati.get("fatti", []), dati.get("nomi", []),
                                               strict=False) if s == scatto_id), "un taglio")
                raise taglio.TaglioFermato(ANNULLO_FERMATO.format(
                    nome=nome, motivo=f"{motivo[0].lower()}{motivo[1:]}"))
            ancora.append((scatto_id, _percorso_di(connessione, c_e["file_id"]),
                           migliorata_di(connessione, c_e["file_id"])))
        cifrati = {s for s, _, _ in ancora if _resta_cifrato(connessione, s)}
    da_rifare = dati.get("sostituiti", [])
    fonte = None
    rifatte: list[Uscita] = []
    avvisi: list[str] = []
    if da_rifare:
        try:
            fonte = sorgente(archivio, riga["da_scatto_id"])
        except taglio.TaglioFermato as errore:
            raise taglio.TaglioFermato(SENZA_ORIGINALE) from errore
        chiavi = taglio.chiavi(fonte.percorso)
        rifatte = [Uscita(s["genere"], _a_coppie(s["pezzi"]), etichette=s["etichette"],
                          rivisto_il=s["rivisto_il"],
                          scelte=list(_dissolte(s.get("dissolvenze"))) or None)
                   for s in da_rifare]
        lavoro = _cartella_di_lavoro(archivio, fonte)
        _scrivi_i_file(fonte, chiavi, rifatte, lavoro)
        _scrivi_le_coppie(fonte, chiavi, rifatte, lavoro)
    with archivio.scrittura() as connessione:
        buttare, toppe = (ritocchi_in_coda.disfa(connessione, coperti) if coperti
                          else ([], []))
        for scatto_id, _, _ in ancora:
            tolti.togli(connessione, scatto_id, migliorie_rifacibili=True)
        connessione.execute("UPDATE tagli_salvataggi SET annullato_il = ? WHERE id = ?",
                            (adesso(), salvataggio_id))
    if coperti:
        ritocchi_in_coda.butta_i_disfatti(archivio, buttare, toppe)
    for scatto_id, percorso, migliorata in ancora:
        if scatto_id in cifrati:
            avvisi.append(RESTA_CIFRATO.format(nome=percorso.name if percorso else "Un taglio"))
        elif not _butta_coi_migliorati(percorso, migliorata):
            avvisi.append(f"{percorso.name if percorso else 'Un taglio'} è rimasto nella "
                          "cartella: non sono riuscito a metterlo nel cestino, quindi non "
                          "l'ho cancellato. Nel programma non c'è più.")
    rimessi: list[int] = []
    if rifatte:
        for uscita, vecchio in zip(rifatte, da_rifare, strict=True):
            uscita.numero = vecchio["numero"]
        with archivio.lettura() as connessione:
            restano = vivi(connessione, fonte.scatto_id)
        usati = _numera(fonte, rifatte, restano)
        rifatte, non_entrati = _al_suo_posto(archivio, fonte, rifatte, usati)
        avvisi.extend(non_entrati)
        in_ordine = sorted(rifatte, key=lambda u: -u.numero)
        try:
            with archivio.scrittura() as connessione:
                scatto, principale = _principale(connessione, fonte.scatto_id)
                quando = adesso()
                vecchio_salvataggio = uno(
                    connessione, "SELECT id FROM tagli_salvataggi WHERE da_scatto_id = ? "
                    "AND annullato_il IS NULL ORDER BY id DESC LIMIT 1", fonte.scatto_id)
                for uscita in in_ordine:
                    rimessi.append(_registra_uno(
                        connessione, fonte, scatto, principale, uscita,
                        vecchio_salvataggio["id"] if vecchio_salvataggio else None, quando))
        except BaseException:
            for uscita in rifatte:
                _via_il_chiaro(uscita)
            raise
        _butta_il_chiaro(archivio, in_ordine, rimessi)
        _miniature(archivio, rimessi)
        avvisi.extend(da_migliorare(archivio, fonte.file_id,
                                    [s for u, s in zip(in_ordine, rimessi, strict=True)
                                     if u.migliorata is None]))
    registro.evento("taglio.annullato", tolti=len(ancora), rimessi=len(rimessi))
    return {"tolti": len(ancora), "rimessi": [u.finale.name for u in rifatte],
            "avvisi": avvisi}


def segna_rivisto(connessione, scatto_id: int) -> bool:
    return connessione.execute("UPDATE tagli SET rivisto_il = ? WHERE scatto_id = ? "
                               "AND rivisto_il IS NULL", (adesso(), scatto_id)).rowcount > 0


def da_rivedere(connessione, scatto_id: int) -> bool:
    return uno(connessione, "SELECT 1 FROM tagli WHERE scatto_id = ? AND rivisto_il IS NULL",
               scatto_id) is not None


def da_dove(connessione, scatto_id: int) -> dict | None:
    riga = uno(connessione, "SELECT da_scatto_id, pezzi, numero, genere, fonti FROM tagli "
               "WHERE scatto_id = ?", scatto_id)
    if riga is None:
        return None
    fonti = []
    for fonte in json.loads(riga["fonti"] or "[]"):
        c_e = uno(connessione, "SELECT 1 FROM scatti WHERE id = ?", fonte["scatto"])
        fonti.append({**fonte, "c_e": c_e is not None})
    return {"scatto_id": riga["da_scatto_id"], "pezzi": json.loads(riga["pezzi"]),
            "numero": riga["numero"], "genere": riga["genere"], "fonti": fonti}


def tagliati_da(connessione, scatto_id: int) -> list[int]:
    return [r["scatto_id"] for r in tutti(
        connessione, "SELECT scatto_id FROM tagli WHERE da_scatto_id = ? "
        "ORDER BY numero IS NULL, numero, id", scatto_id)]


def _origine(connessione, scatto_id: int) -> int:
    riga = uno(connessione, "SELECT da_scatto_id FROM tagli WHERE scatto_id = ?", scatto_id)
    return riga["da_scatto_id"] if riga is not None and riga["da_scatto_id"] else scatto_id


def _nome_breve(fonte: Sorgente) -> str:
    return fonte.dove.name


def _base_dell_unione(archivio, prima: Sorgente) -> Sorgente:
    if prima.nell_archivio:
        return prima
    with archivio.lettura() as connessione:
        origine = _origine(connessione, prima.scatto_id)
        if origine == prima.scatto_id:
            return prima
        try:
            _, riga = _principale(connessione, origine)
        except taglio.TaglioFermato:
            return prima
        percorso = _percorso_di(connessione, riga["id"])
    if percorso is None or not percorso.parent.is_dir():
        return prima
    return Sorgente(origine, riga["id"], percorso.with_suffix(prima.dove.suffix),
                    riga["impronta"])


def prova_l_unione(archivio, scatti_ids: list[int]) -> dict:
    if len(scatti_ids) < 2:
        return {"si": False, "perche": POCHI_DA_UNIRE, "no": []}
    prima = sorgente(archivio, scatti_ids[0])
    try:
        sua = compatibili.scheda(prima.percorso)
    except (OSError, ValueError, struct.error):
        return {"si": False, "perche": NON_SI_UNISCONO.format(
            nome=prima.dove.name, perche=compatibili.ILLEGGIBILE), "no": [
            {"scatto": prima.scatto_id, "perche": compatibili.ILLEGGIBILE}]}
    schede, no, nomi = [sua], [], {}
    for scatto_id in scatti_ids[1:]:
        try:
            fonte = sorgente(archivio, scatto_id)
            nomi[scatto_id] = fonte.dove.name
            scheda = compatibili.scheda(fonte.percorso)
        except taglio.TaglioFermato as errore:
            no.append({"scatto": scatto_id, "perche": errore.messaggio})
            continue
        except (OSError, ValueError, struct.error):
            no.append({"scatto": scatto_id, "perche": compatibili.ILLEGGIBILE})
            continue
        esito = compatibili.confronta([sua, scheda])
        if not esito.si:
            no.append({"scatto": scatto_id, "perche": esito.perche})
            continue
        schede.append(scheda)
    if no:
        nome = nomi.get(no[0]["scatto"], "Un video")
        return {"si": False, "no": no, "perche": NON_SI_UNISCONO.format(
            nome=nome, perche=no[0]["perche"])}
    esito = compatibili.confronta(schede)
    return {"si": esito.si, "perche": esito.perche, "no": [], "lasciate": esito.lasciate}


def unisci(archivio, scatti_ids: list[int], giunte: list[dict] | None = None) -> dict:
    if not _uno_alla_volta.acquire(blocking=False):
        raise taglio.TaglioFermato(OCCUPATO)
    try:
        return _unisci(archivio, [int(s) for s in scatti_ids], giunte)
    finally:
        _uno_alla_volta.release()


@con_gli_scatti
def _unisci(archivio, scatti_ids: list[int], giunte: list[dict] | None = None) -> dict:
    if len(scatti_ids) < 2:
        raise taglio.TaglioFermato(POCHI_DA_UNIRE)
    fonti, mappe, inizi, totale = _le_fonti(archivio, scatti_ids)
    divisi = [(i, [(0.0, m.durata)]) for i, m in enumerate(mappe)]
    return _scrivi_l_unione(archivio, [(fonti[i], parti, mappe[i].durata) for i, parti in divisi],
                            _scelte_dell_unione(giunte, divisi, mappe, inizi, totale))


def _scelte_dell_unione(giunte, divisi, mappe, inizi: list[float],
                        totale: float) -> list[bool]:
    punti = sorted({round(i + k, 6) for i, m in zip(inizi, mappe, strict=True)
                    for k in m.chiavi} | set(inizi) | {totale})
    in_fila = [(round(inizi[i] + da, 6), round(inizi[i] + a, 6))
               for i, parti in divisi for da, a in parti]
    return scelte_delle_giunte(giunte, giunte_vere(in_fila), punti)


def _scrivi_l_unione(archivio, scelte: list[tuple[Sorgente, list, float]],
                     dissolvenze: list[bool] | None = None) -> dict:
    fonti = [f for f, _, _ in scelte]
    esito = compatibili.si_uniscono([f.percorso for f in fonti])
    if not esito.si:
        raise taglio.TaglioFermato(
            prova_l_unione(archivio, [f.scatto_id for f in fonti])["perche"] or esito.perche)
    base = _base_dell_unione(archivio, next((f for f in fonti if f.nell_archivio), fonti[0]))
    with archivio.lettura() as connessione:
        gia = vivi(connessione, base.scatto_id)
        etichette, viste = [], set()
        for fonte in fonti:
            for nodo_id, stato in _etichette_utente(connessione, fonte.scatto_id):
                if nodo_id not in viste:
                    viste.add(nodo_id)
                    etichette.append([nodo_id, stato])
    lunga = round(sum(a - da for _, pezzi, _ in scelte for da, a in pezzi), 6)
    uscita = Uscita("unione", [(0.0, lunga)], etichette=etichette,
                    scelte=list(_dissolte(dissolvenze)) or None)
    uscita.provvisorio = _provvisorio(base.dove, 1, _cartella_di_lavoro(archivio, base))
    try:
        if uscita.scelte:
            fatta = dissolvenza.scrivi([(f.percorso, pezzi) for f, pezzi, _ in scelte],
                                       esito.tracce, uscita.provvisorio, uscita.scelte)
            lasciate, uscita.giunte = fatta.lasciate, fatta.giunte
            lunga = round(lunga - sum(g.get("secondi", 0.0) for g in fatta.giunte), 6)
            uscita.pezzi = [(0.0, lunga)]
        else:
            lasciate = taglio.unisci([(f.percorso, pezzi) for f, pezzi, _ in scelte],
                                     esito.tracce, uscita.provvisorio)
        _metti_le_date(fonti[0], uscita.provvisorio)
    except taglio.TaglioFermato:
        _togli_i_provvisori([uscita])
        raise
    except OSError as errore:
        _togli_i_provvisori([uscita])
        registro.avviso("taglio.unione_non_scritta", motivo=registro.tipo_di(errore))
        raise taglio.TaglioFermato(NON_SCRITTO) from errore
    except BaseException:
        _togli_i_provvisori([uscita])
        raise
    uscita.fatto = taglio.Fatto([], esito.lasciate + lasciate)
    usati = _numera(base, [uscita], gia)
    _al_suo_posto(archivio, base, [uscita], usati)
    descritte = [{"scatto": f.scatto_id, "impronta": f.impronta, "nome": f.dove.name,
                  "durata": d, "pezzi": [[round(x, 3), round(y, 3)] for x, y in pezzi]}
                 for f, pezzi, d in scelte]
    try:
        with archivio.scrittura() as connessione:
            scatto, riga = _principale(connessione, fonti[0].scatto_id)
            nuovo = _registra_uno(connessione, base, scatto, riga, uscita, None, adesso(),
                                  descritte)
    except BaseException:
        _togli_i_provvisori([uscita])
        _via_il_chiaro(uscita)
        raise
    _butta_il_chiaro(archivio, [uscita], [nuovo])
    _miniature(archivio, [nuovo])
    if uscita.fatto.lasciate:
        registro.avviso("taglio.tracce_lasciate", quante=len(uscita.fatto.lasciate))
    registro.evento("taglio.unione", quanti=len(fonti))
    return {"scatto": nuovo, "nome": uscita.finale.name, "numero": uscita.numero,
            "durata": lunga, "giunte": uscita.giunte or []}


ANTEPRIME = "anteprime-tagli"
ANTEPRIME_TENUTE = 3
_CHIAVE_ANTEPRIMA = re.compile(r"^[0-9a-f]{32}$")
_anteprime = threading.Lock()


def _cartella_anteprime(archivio) -> Path:
    return compatibile.di_passaggio(archivio.dove) / ANTEPRIME


def percorso_anteprima(archivio, chiave: str) -> Path | None:
    if not _CHIAVE_ANTEPRIMA.fullmatch(chiave or ""):
        return None
    percorso = _cartella_anteprime(archivio) / f"{chiave}.mp4"
    if cache_cifrata.copie_aperte(archivio.dove):
        return cache_cifrata.copia_da_guardare(archivio.dove, percorso)
    return percorso if percorso.is_file() else None


def _fai_l_anteprima(archivio, percorso: Path, scrivi) -> None:
    dove = archivio.dove
    percorso.parent.mkdir(parents=True, exist_ok=True)
    if not cache_cifrata.copie_aperte(dove):
        scrivi(percorso)
        compatibile.rendi_guardabile(percorso)
        return
    pronta = _una_copia(dove, percorso, scrivi)
    if compatibile.serve(quicktime.codec_video(pronta)) and compatibile.si_puo_fare():
        try:
            _una_copia(dove, percorso, lambda verso: compatibile._ricodifica(pronta, verso))
        except (OSError, ValueError, fotogrammi.decodificatore().FFmpegError) as errore:
            registro.avviso("copia_video_non_riuscita", **registro.dove_si_e_rotto(errore))


def _una_copia(dove, percorso: Path, scrivi) -> Path:
    fatta = cache_cifrata.copia_da_fare(dove, percorso)
    fatta.parent.mkdir(parents=True, exist_ok=True)
    try:
        scrivi(fatta)
        return cache_cifrata.copia_salva(dove, percorso, fatta)
    finally:
        fatta.unlink(missing_ok=True)


def _sfoltisci(cartella: Path, tieni: Path) -> None:
    try:
        altre = [v for v in cartella.iterdir() if v.name.endswith((".mp4", ".mp4" + cache_cifrata.CODA))
                 and v not in (tieni, cache_cifrata.cifrato(tieni))
                 and v.is_file() and not v.is_symlink()]
    except OSError:
        return
    altre.sort(key=lambda v: v.stat().st_mtime, reverse=True)
    for vecchia in altre[ANTEPRIME_TENUTE - 1:]:
        with contextlib.suppress(OSError):
            vecchia.unlink()


def _le_fonti(archivio, scatti_ids: list[int]):
    if len(scatti_ids) < 2:
        raise taglio.TaglioFermato(POCHI_DA_UNIRE)
    fonti = [sorgente(archivio, s) for s in scatti_ids]
    mappe = [taglio.chiavi(f.percorso) for f in fonti]
    inizi, fatto = [], 0.0
    for mappa_ in mappe:
        inizi.append(round(fatto, 6))
        fatto += mappa_.durata
    return fonti, mappe, inizi, round(fatto, 6)


def anteprima(archivio, scatti_ids: list[int]) -> dict:
    fonti, mappe, inizi, totale = _le_fonti(archivio, scatti_ids)
    esito = compatibili.si_uniscono([f.percorso for f in fonti])
    if not esito.si:
        raise taglio.TaglioFermato(prova_l_unione(archivio, scatti_ids)["perche"]
                                   or esito.perche)
    chiave = hashlib.sha256("|".join(f"{f.scatto_id}:{f.impronta}" for f in fonti)
                            .encode()).hexdigest()[:32]
    cartella = _cartella_anteprime(archivio)
    percorso = cartella / f"{chiave}.mp4"
    with _anteprime:
        if percorso_anteprima(archivio, chiave) is None:
            _fai_l_anteprima(archivio, percorso, lambda verso: taglio.unisci(
                [(f.percorso, [(0.0, m.durata)]) for f, m in zip(fonti, mappe, strict=True)],
                esito.tracce, verso))
        os.utime(percorso if percorso.is_file() else cache_cifrata.cifrato(percorso))
        _sfoltisci(cartella, percorso)
    base = _base_dell_unione(archivio, fonti[0])
    persone = []
    with archivio.lettura() as connessione:
        gia = vivi(connessione, base.scatto_id)
        for fonte, inizio in zip(fonti, inizi, strict=True):
            persone += [{**v, "istante": round(v["istante"] + inizio, 3)}
                        for v in persone_viste(connessione, fonte.scatto_id)]
    usati = numeri_usati(base.dove.parent, base.dove.stem, base.dove.suffix, gia)
    chiavi_unite = sorted({round(inizio + k, 6) for inizio, m in zip(inizi, mappe, strict=True)
                           for k in m.chiavi} | set(inizi))
    return {"chiave": chiave, "durata": totale, "chiavi": chiavi_unite,
            "passo": mappe[0].passo, "nome": " + ".join(f.dove.name for f in fonti),
            "nell_archivio": any(f.nell_archivio for f in fonti),
            "radice": base.dove.stem, "estensione": base.dove.suffix,
            "prossimo": max(usati, default=0) + 1,
            "pezzi": [[inizio, round(inizio + m.durata, 6)] for inizio, m in
                      zip(inizi, mappe, strict=True)],
            "tagli": [], "salvataggio": None, "persone": persone,
            "fonti": [{"scatto": f.scatto_id, "file": f.file_id, "nome": f.dove.name,
                       "da": inizio, "a": round(inizio + m.durata, 6)}
                      for f, m, inizio in zip(fonti, mappe, inizi, strict=True)]}


def dividi(pezzi, inizi: list[float], durate: list[float]) -> list[tuple[int, list]]:
    fuori: list[tuple[int, list]] = []
    for da, a in pezzi:
        for indice, (inizio, lunga) in enumerate(zip(inizi, durate, strict=True)):
            fine = inizio + lunga
            sotto, sopra = max(da, inizio), min(a, fine)
            if sopra - sotto < taglio.PIU_CORTO:
                continue
            locale = (round(sotto - inizio, 6), round(min(sopra - inizio, lunga), 6))
            if fuori and fuori[-1][0] == indice:
                fuori[-1][1].append(locale)
            else:
                fuori.append((indice, [locale]))
    return fuori


@con_gli_scatti
def salva_dall_anteprima(archivio, scatti_ids: list[int], pezzi,
                         giunte: list[dict] | None = None) -> dict:
    if not _uno_alla_volta.acquire(blocking=False):
        raise taglio.TaglioFermato(OCCUPATO)
    try:
        fonti, mappe, inizi, totale = _le_fonti(archivio, [int(s) for s in scatti_ids])
        unite = sorted({round(i + k, 6) for i, m in zip(inizi, mappe, strict=True)
                        for k in m.chiavi} | set(inizi))
        try:
            scelti = taglio.sistema(pezzi, taglio.Chiavi(totale, unite))
        except taglio.TaglioFermato as errore:
            if errore.messaggio != taglio.TUTTO:
                raise
            scelti = [(0.0, totale)]
        divisi = dividi(scelti, inizi, [m.durata for m in mappe])
        if not divisi:
            raise taglio.TaglioFermato(taglio.SENZA_PEZZI)
        return _scrivi_l_unione(archivio, [(fonti[i], parti, mappe[i].durata)
                                           for i, parti in divisi],
                                _scelte_dell_unione(giunte, divisi, mappe, inizi, totale))
    finally:
        _uno_alla_volta.release()


def _giorno(istante: str | None) -> str:
    qui = ora_di_qui(istante)
    return f"{qui.day} {MESI[qui.month - 1]} {qui.year}" if qui is not None else ""


def _dida(taglio_: dict, pezzi_numerati: list[tuple[int, list]]) -> str:
    if taglio_["genere"] == "unione":
        quanti = len(taglio_["fonti"])
        return "da un video" if quanti == 1 else f"unisce {quanti} video"
    if taglio_["genere"] == "pezzo":
        return "un pezzo"
    dentro = [numero for numero, pezzi in pezzi_numerati
              if all(any(a[0] - UGUALE <= b[0] and b[1] <= a[1] + UGUALE
                         for a in taglio_["pezzi"]) for b in pezzi)]
    if dentro and len(dentro) == len(taglio_["pezzi"]):
        return "pezzi " + "+".join(str(n) for n in dentro)
    return f"{len(taglio_['pezzi'])} pezzi"


def galleria(connessione) -> list[dict]:
    righe = tutti(
        connessione,
        "SELECT t.scatto_id, t.da_scatto_id, t.da_impronta, t.numero, t.genere, t.pezzi, "
        "t.fonti, t.fatto_il, s.durata_ms, f.id AS file_id, "
        "(SELECT p.nome FROM percorsi p WHERE p.file_id = f.id "
        "ORDER BY p.presente DESC, p.id LIMIT 1) AS nome "
        "FROM tagli t JOIN scatti s ON s.id = t.scatto_id "
        "LEFT JOIN file_media f ON f.scatto_id = t.scatto_id AND f.ruolo = 'principale' "
        "ORDER BY t.numero IS NULL, t.numero, t.id")
    gruppi: dict[str, dict] = {}
    for riga in righe:
        chiave = f"s{riga['da_scatto_id']}" if riga["da_scatto_id"] else f"i{riga['da_impronta']}"
        gruppo = gruppi.get(chiave)
        if gruppo is None:
            gruppo = gruppi[chiave] = {"scatto": riga["da_scatto_id"], "tagli": [],
                                       "fatto_il": riga["fatto_il"]}
        gruppo["fatto_il"] = max(gruppo["fatto_il"], riga["fatto_il"])
        gruppo["tagli"].append({
            "scatto": riga["scatto_id"], "file_id": riga["file_id"], "numero": riga["numero"],
            "genere": riga["genere"], "nome": riga["nome"],
            "pezzi": _a_coppie(json.loads(riga["pezzi"])),
            "fonti": json.loads(riga["fonti"] or "[]"),
            "durata": scatti.durata_a_parole(riga["durata_ms"])})
    fuori = []
    for gruppo in gruppi.values():
        originale = None
        if gruppo["scatto"]:
            originale = uno(
                connessione,
                "SELECT s.durata_ms, (SELECT p.nome FROM percorsi p JOIN file_media f "
                "ON f.id = p.file_id WHERE f.scatto_id = s.id AND f.ruolo = 'principale' "
                "ORDER BY p.presente DESC, p.id LIMIT 1) AS nome FROM scatti s WHERE s.id = ?",
                gruppo["scatto"])
        numerati = [(t["numero"], t["pezzi"]) for t in gruppo["tagli"]
                    if t["genere"] == "pezzo" and t["numero"]]
        conti = {g: sum(1 for t in gruppo["tagli"] if t["genere"] == g)
                 for g in ("pezzo", "unico", "unione")}
        for taglio_ in gruppo["tagli"]:
            taglio_["dida"] = _dida(taglio_, numerati)
            del taglio_["pezzi"]
        fuori.append({
            "scatto": gruppo["scatto"] if originale is not None else None,
            "nome": (originale["nome"] if originale is not None else None)
            or "Un video che non c'è più",
            "durata": scatti.durata_a_parole(originale["durata_ms"]) if originale else "",
            "tagliato_il": _giorno(gruppo["fatto_il"]), "fatto_il": gruppo["fatto_il"],
            "conti": conti, "tagli": gruppo["tagli"]})
    fuori.sort(key=lambda g: g["fatto_il"], reverse=True)
    return fuori
