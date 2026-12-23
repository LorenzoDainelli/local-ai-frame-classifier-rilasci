from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field

from officina.archivio import memoria
from officina.archivio.database import tutti
from officina.descrittori import vettori
from officina.insiemi import InsiemiUniti
from officina.modello import persone

INSIEME = 0.62

FORSE = 0.48

SICURO = 0.70

MINIMO_PER_UN_GRUPPO = 2


@dataclass
class Raccolto:
    gruppi_nuovi: int = 0
    volti_raggruppati: int = 0
    assegnati_in_silenzio: int = 0
    di_ignorati: int = 0
    volti_soli: int = 0
    forse: int = 0

    def a_parole(self) -> str:
        pezzi = []
        if self.assegnati_in_silenzio:
            pezzi.append(f"{self.assegnati_in_silenzio} volti assegnati a "
                         "persone che conosci già")
        if self.di_ignorati:
            pezzi.append(f"{self.di_ignorati} volti di persone che hai ignorato")
        if self.gruppi_nuovi:
            pezzi.append(f"{self.gruppi_nuovi} gruppi nuovi da guardare")
        if self.forse:
            pezzi.append(f"{self.forse} forse-doppioni messi da parte")
        if self.volti_soli:
            pezzi.append(f"{self.volti_soli} volti che non somigliano a nessuno")
        return " · ".join(pezzi) if pezzi else "niente di nuovo"


@dataclass
class _Piano:
    nessuno_libero: bool = False
    assegnazioni: list = field(default_factory=list)
    di_ignorati: list = field(default_factory=list)
    gruppi: list = field(default_factory=list)


def raggruppa(connessione: sqlite3.Connection, insieme: float = INSIEME,
              sicuro: float = SICURO) -> Raccolto:
    return _applica(connessione, _prepara(connessione, insieme, sicuro))


def raggruppa_nell_archivio(archivio, insieme: float = INSIEME,
                            sicuro: float = SICURO) -> Raccolto:
    dove = str(archivio.dove.database)
    for _ in range(TENTATIVI_SENZA_FERMARE):
        prima = memoria.versione_dell_archivio(dove)
        if prima is None:
            break
        with archivio.lettura() as connessione:
            piano = _prepara(connessione, insieme, sicuro)
        with archivio.scrittura() as connessione:
            if memoria.versione_dell_archivio(dove) == prima:
                return _applica(connessione, piano)
    with archivio.scrittura() as connessione:
        return raggruppa(connessione, insieme, sicuro)


TENTATIVI_SENZA_FERMARE = 2


def _prepara(connessione: sqlite3.Connection, insieme: float, sicuro: float) -> _Piano:
    liberi = [dict(riga) for riga in tutti(
        connessione,
        "SELECT id, impronta, scatto_id FROM volti "
        "WHERE persona_id IS NULL AND impronta IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM persone_tolte t "
        "WHERE t.dove = 'volto' AND t.riga_id = volti.id) ORDER BY id")]
    if not liberi:
        return _Piano(nessuno_libero=True)

    assegnazioni, liberi = _chi_attaccare_ai_conosciuti(connessione, liberi, sicuro)
    di_ignorati, liberi = _chi_e_gia_ignorato(connessione, liberi, sicuro)
    piano = _Piano(assegnazioni=assegnazioni, di_ignorati=di_ignorati)
    if not liberi:
        return piano

    tabella = vettori.matrice([v["impronta"] for v in liberi])
    piano.gruppi = [[liberi[i]["id"] for i in insieme_di_indici]
                    for insieme_di_indici in _amici_degli_amici(tabella, insieme)]
    return piano


def _applica(connessione: sqlite3.Connection, piano: _Piano) -> Raccolto:
    fuori = Raccolto()
    if piano.nessuno_libero:
        return fuori

    for volto_id, persona in piano.assegnazioni:
        connessione.execute(
            "UPDATE volti SET persona_id = ? WHERE id = ?", (persona, volto_id))
        fuori.assegnati_in_silenzio += 1
    for volto_id, persona in piano.di_ignorati:
        connessione.execute(
            "UPDATE volti SET persona_id = ? WHERE id = ?", (persona, volto_id))
        fuori.di_ignorati += 1

    for volti in piano.gruppi:
        if len(volti) < MINIMO_PER_UN_GRUPPO:
            fuori.volti_soli += len(volti)
            continue
        persona = persone.crea(connessione)
        segnaposti = ",".join("?" * len(volti))
        connessione.execute(
            f"UPDATE volti SET persona_id = ? WHERE id IN ({segnaposti})",
            (persona, *volti))
        fuori.gruppi_nuovi += 1
        fuori.volti_raggruppati += len(volti)

    _cerca_i_forse(connessione, fuori)
    return fuori


def _chi_attaccare_ai_conosciuti(connessione: sqlite3.Connection, liberi: list[dict],
                                 sicuro: float) -> tuple[list, list[dict]]:
    conosciuti = Conosciuti(connessione, sicuro)
    if not conosciuti:
        return [], liberi
    return _uno_per_scatto(connessione, liberi, conosciuti.chi_e_e_quanto)


def _chi_e_gia_ignorato(connessione: sqlite3.Connection, liberi: list[dict],
                        sicuro: float) -> tuple[list, list[dict]]:
    if not liberi:
        return [], liberi
    impronte: dict[int, list[bytes]] = {}
    for riga in tutti(
            connessione,
            "SELECT v.persona_id, v.impronta FROM persone p "
            "CROSS JOIN volti v ON v.persona_id = p.id "
            "WHERE p.stato = 'ignora' AND v.impronta IS NOT NULL ORDER BY v.persona_id, v.id"):
        impronte.setdefault(riga["persona_id"], []).append(riga["impronta"])
    if not impronte:
        return [], liberi
    numpy = vettori.numpy_o_spiega()
    numeri = sorted(impronte)
    centri = numpy.asarray([_centro(impronte[n]) for n in numeri], dtype=numpy.float32)
    conosciuti = Conosciuti(connessione, sicuro)

    def chi(impronta: bytes) -> tuple[int, float] | None:
        somiglianze = centri @ numpy.frombuffer(impronta, dtype="<f4")
        quale = int(numpy.argmax(somiglianze))
        quanto = float(somiglianze[quale])
        if quanto < sicuro or quanto - conosciuti.la_piu_alta(impronta) < MARGINE:
            return None
        return numeri[quale], quanto

    return _uno_per_scatto(connessione, liberi, chi)


def _uno_per_scatto(connessione: sqlite3.Connection, liberi: list[dict],
                    chi_e_e_quanto) -> tuple[list, list[dict]]:
    occupati = {(riga["scatto_id"], riga["persona_id"]) for riga in tutti(
        connessione,
        "SELECT DISTINCT scatto_id, persona_id FROM volti WHERE persona_id IS NOT NULL "
        "AND scatto_id IN (SELECT value FROM json_each(?))",
        json.dumps(sorted({volto["scatto_id"] for volto in liberi})))}
    trovati = []
    for volto in liberi:
        trovato = chi_e_e_quanto(volto["impronta"])
        if trovato is not None:
            trovati.append((-trovato[1], volto["id"], trovato[0], volto["scatto_id"]))
    assegnazioni = []
    assegnati = set()
    for _, volto_id, persona, scatto_id in sorted(trovati):
        if (scatto_id, persona) in occupati:
            continue
        occupati.add((scatto_id, persona))
        assegnazioni.append((volto_id, persona))
        assegnati.add(volto_id)
    return assegnazioni, [volto for volto in liberi if volto["id"] not in assegnati]


MARGINE = 0.08


class Conosciuti:
    def __init__(self, connessione: sqlite3.Connection, sicuro: float = SICURO,
                 margine: float = MARGINE):
        self.sicuro = sicuro
        self.margine = margine
        nominate = {riga["id"] for riga in tutti(
            connessione,
            "SELECT id FROM persone WHERE stato = 'attiva' AND nome IS NOT NULL")}
        confermati: dict[int, list[bytes]] = {}
        for riga in tutti(connessione, _VOLTI_CONFERMATI):
            if riga["persona_id"] in nominate:
                confermati.setdefault(riga["persona_id"], []).append(riga["impronta"])
        insegnati: dict[int, list[bytes]] = {}
        for riga in tutti(connessione,
                          "SELECT persona_id, impronta FROM volti_riferimento ORDER BY id"):
            if riga["persona_id"] in nominate:
                insegnati.setdefault(riga["persona_id"], []).append(riga["impronta"])
        centri, numeri = [], []
        for gruppo in (confermati, insegnati):
            for persona, impronte in sorted(gruppo.items()):
                centri.append(_centro(impronte))
                numeri.append(persona)
        self.persone = sorted(set(numeri))
        if not centri:
            self._centri = None
            return
        numpy = vettori.numpy_o_spiega()
        self._centri = numpy.asarray(centri, dtype=numpy.float32)
        dove = {persona: posto for posto, persona in enumerate(self.persone)}
        self._di_chi = numpy.asarray([dove[persona] for persona in numeri])

    def __bool__(self) -> bool:
        return self._centri is not None

    def chi_e(self, impronta: bytes) -> int | None:
        trovato = self.chi_e_e_quanto(impronta)
        return None if trovato is None else trovato[0]

    def la_piu_alta(self, impronta: bytes) -> float:
        if self._centri is None:
            return -1.0
        numpy = vettori.numpy_o_spiega()
        return float((self._centri @ numpy.frombuffer(impronta, dtype="<f4")).max())

    def chi_e_e_quanto(self, impronta: bytes) -> tuple[int, float] | None:
        if self._centri is None:
            return None
        numpy = vettori.numpy_o_spiega()
        mio = numpy.frombuffer(impronta, dtype="<f4")
        somiglianze = self._centri @ mio
        per_persona = numpy.full(len(self.persone), -1.0, dtype=numpy.float32)
        numpy.maximum.at(per_persona, self._di_chi, somiglianze)
        ordine = numpy.argsort(-per_persona)
        primo = float(per_persona[ordine[0]])
        secondo = float(per_persona[ordine[1]]) if len(ordine) > 1 else -1.0
        if primo >= self.sicuro and primo - secondo >= self.margine:
            return self.persone[int(ordine[0])], primo
        return None


_VOLTI_CONFERMATI = (
    "SELECT persona_id, impronta FROM volti "
    "WHERE deciso_da = 'utente' AND persona_id IS NOT NULL AND impronta IS NOT NULL "
    "UNION ALL "
    "SELECT v.persona_id, v.impronta FROM persone_negli_scatti n CROSS "
    "JOIN volti v ON v.scatto_id = n.scatto_id AND v.persona_id = n.persona_id "
    "WHERE v.deciso_da = 'sistema' AND v.impronta IS NOT NULL "
    "UNION ALL "
    "SELECT v.persona_id, r.impronta FROM volti_riflessi r "
    "JOIN volti v ON v.id = r.volto_id "
    "WHERE v.deciso_da = 'utente' AND v.persona_id IS NOT NULL AND r.impronta IS NOT NULL")


def _centro(impronte: list[bytes]):
    numpy = vettori.numpy_o_spiega()
    tabella = vettori.matrice(impronte)
    media = tabella.mean(axis=0)
    lunghezza = float(numpy.linalg.norm(media)) or 1.0
    return media / lunghezza


QUANTI_ALLA_VOLTA = 256


def _amici_degli_amici(tabella, soglia: float) -> list[list[int]]:
    numpy = vettori.numpy_o_spiega()
    quanti = tabella.shape[0]
    insiemi = InsiemiUniti()

    for principio in range(0, quanti, QUANTI_ALLA_VOLTA):
        fetta = tabella[principio:principio + QUANTI_ALLA_VOLTA]
        vicini = (fetta @ tabella.T) >= soglia
        mie, loro = numpy.nonzero(vicini)
        mie = mie + principio
        sopra = loro > mie
        for uno, altro in zip(mie[sopra].tolist(), loro[sopra].tolist(), strict=True):
            insiemi.unisci(uno, altro)
        for quale in range(fetta.shape[0]):
            insiemi.aggiungi(principio + quale)

    return insiemi.gruppi(anche_i_soli=True)


def _impronte_per_persona(connessione: sqlite3.Connection) -> dict[int, list[bytes]]:
    fatte: dict[int, list[bytes]] = {}
    for riga in connessione.execute(
            "SELECT persona_id, impronta FROM volti "
            "WHERE persona_id IS NOT NULL AND impronta IS NOT NULL "
            "ORDER BY persona_id, area DESC, id"):
        fatte.setdefault(riga["persona_id"], []).append(riga["impronta"])
    return fatte


def _cerca_i_forse(connessione: sqlite3.Connection, fuori: Raccolto,
                   soglia: float = FORSE, insieme: float = INSIEME) -> None:
    voci = [voce for voce in persone.elenco(connessione) if voce["volti"]]
    if len(voci) < 2:
        return

    per_persona = _impronte_per_persona(connessione)
    centri, numeri = [], []
    for voce in voci:
        impronte = per_persona.get(voce["id"], [])
        if impronte:
            centri.append(_centro(impronte))
            numeri.append(voce["id"])
    if len(centri) < 2:
        return

    numpy = vettori.numpy_o_spiega()
    tabella = numpy.asarray(centri, dtype=numpy.float32)
    somiglianze = tabella @ tabella.T
    for una in range(len(numeri)):
        for altra in range(una + 1, len(numeri)):
            quanto = float(somiglianze[una][altra])
            if soglia <= quanto < insieme:
                persone.segna_forse(connessione, numeri[una], numeri[altra],
                                    quanto)
                fuori.forse += 1
