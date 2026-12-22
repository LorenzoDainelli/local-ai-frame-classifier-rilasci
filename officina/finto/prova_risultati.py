from __future__ import annotations

import collections
import json
import zipfile
from pathlib import Path

from PIL import Image, ImageFilter

from officina import parole, registro
from officina.archivio.database import adesso, tutti, uno
from officina.corpi import maschere as maschere_corpi
from officina.corpi import oggetti as corpi_oggetti
from officina.corpi import parti as corpi_parti
from officina.corpi import rilevatore as corpi_rilevatore
from officina.descrittori import SCHEDE
from officina.finto import prova_impronte as finte
from officina.finto import prova_nomi as nomi
from officina.finto import prova_scatti
from officina.importazione import impronta
from officina.miglioria import attesa, coda, fedelta
from officina.modello import (
    corpi,
    etichette,
    impronte,
    nodi,
    oggetti,
    parti,
    persone,
    posti,
    sagome,
    scatti,
)
from officina.parole import magazzino as scritte
from officina.ritocco import maschere
from officina.volti import gruppi
from officina.volti import rilevatore as volti_rilevatore
from officina.volti.rilevatore import LATO_MINIMO

FILE_DELLE_SAGOME = Path(__file__).with_name("sagome_pubbliche.zip")

CONFERMATE = 0.60
NEGATIVE_PER_NODO = 6
CONFERMATE_MINIME = 4
CON_UN_LUOGO = 0.65
ISTANTI_PER_VIDEO = 8
VOLTI_PER_PERSONA = 5
VOLTI_SOLI = 0.18
CORPI_AL_MASSIMO = 25
STESSO_CORPO = 0.65
MIGLIORIE_FATTE = 4
MIGLIORIE_IN_CODA = 6
DATE_ASSENTI = 0.6

PAESI = {"Milano": "Italia", "Roma": "Italia", "Napoli": "Italia", "Trieste": "Italia",
         "Firenze": "Italia", "Verona": "Italia", "Venezia": "Italia", "Torino": "Italia",
         "Bari": "Italia", "Cagliari": "Italia", "Siena": "Italia", "Bologna": "Italia",
         "Palermo": "Italia", "Genova": "Italia"}

NOTE = ("Da stampare.", "Bella luce, tenerla per il muro.",
        ("Una nota di prova più lunga del solito, per vedere come va a capo quando il testo "
         "non sta in una riga sola e il pannello deve allungarsi."),
        "Chiedere una copia.", "Prova: àèìòù, «virgolette» & simboli <b>.")


def gira(riquadro, rotazione: int) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = riquadro
    if rotazione == 270:
        x0, y0, x1, y1 = 1 - y1, x0, 1 - y0, x1
    elif rotazione == 90:
        x0, y0, x1, y1 = y0, 1 - x1, y1, 1 - x0
    elif rotazione == 180:
        x0, y0, x1, y1 = 1 - x1, 1 - y1, 1 - x0, 1 - y0
    return x0, y0, x1, y1


def riquadro_di(voce: dict, rotazione: int) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = gira((voce["x0"], voce["y0"], voce["x1"], voce["y1"]), rotazione or 0)
    x0, y0 = max(0.0, x0), max(0.0, y0)
    return round(x0, 5), round(y0, 5), round(min(1.0, x1) - x0, 5), round(min(1.0, y1) - y0, 5)


def quanto_si_coprono(uno, altro) -> float:
    larga = min(uno[0] + uno[2], altro[0] + altro[2]) - max(uno[0], altro[0])
    alta = min(uno[1] + uno[3], altro[1] + altro[3]) - max(uno[1], altro[1])
    if larga <= 0 or alta <= 0:
        return 0.0
    comune = larga * alta
    return comune / (uno[2] * uno[3] + altro[2] * altro[3] - comune)


class Risultati:

    def __init__(self, archivio, elenco: dict, pezzi: list, cartella: Path, al_passo=None,
                 solo_i_nuovi: bool = False):
        self.archivio = archivio
        self.pezzi = pezzi
        self.solo_i_nuovi = solo_i_nuovi
        self.cartella = Path(cartella)
        self.al_passo = al_passo or (lambda _parte: None)
        self.foto = {f["id"]: f for f in elenco["foto"]}
        self.video = {v["sha1"]: v for v in elenco["video"]}
        self.live = {f"live-{n:02d}": v for n, v in enumerate(elenco["live"])}
        self._url = {v["url"]: v for v in elenco["video"]}
        conta = collections.Counter(nome for f in elenco["foto"]
                                    for nome in {e["nome"] for e in f["etichette"]})
        self.finte = finte.Impronte(conta, len(self.foto))
        self.scatti: list[dict] = []

    def tutto(self) -> dict:
        with zipfile.ZipFile(FILE_DELLE_SAGOME) as self._sagome:
            self._nomi_delle_sagome = frozenset(self._sagome.namelist())
            with self.archivio.scrittura() as connessione:
                self.scatti = self._trova_gli_scatti(connessione)
                passi = (self._impronte, self._date, self._volti, self._corpi, self._parti,
                         self._oggetti, self._nodi, self._le_sagome, self._posti,
                         self._parole, self._segni)
                for numero, passo in enumerate(passi):
                    passo(connessione)
                    self.al_passo((numero + 1) / (len(passi) + 1))
        if not self.solo_i_nuovi:
            self._migliorie()
        self.al_passo(1.0)
        return {"scatti": len(self.scatti)}

    def _trova_gli_scatti(self, connessione) -> list[dict]:
        per_nome = {}
        for riga in tutti(connessione,
                          "SELECT p.percorso, f.id AS file_id, f.scatto_id, f.genere, "
                          "s.genere AS tipo, s.durata_ms, s.origine_data, s.data_locale, "
                          "s.latitudine FROM percorsi p JOIN file_media f ON f.id = p.file_id "
                          "JOIN scatti s ON s.id = f.scatto_id"):
            per_nome[Path(riga["percorso"]).resolve().as_posix()] = dict(riga)
        fuori, visti = [], set()
        if self.solo_i_nuovi:
            visti = {r["scatto_id"] for r in tutti(
                connessione, "SELECT DISTINCT scatto_id FROM impronte")}
        for pezzo in self.pezzi:
            if pezzo.tipo == "rotto":
                continue
            trovata = per_nome.get((self.cartella / pezzo.file[0]).resolve().as_posix())
            if trovata is None or trovata["scatto_id"] in visti:
                continue
            visti.add(trovata["scatto_id"])
            fuori.append({"id": trovata["scatto_id"], "file": trovata["file_id"],
                          "origine": trovata["origine_data"], "data": trovata["data_locale"],
                          "durata": trovata["durata_ms"] or 0, "gps": trovata["latitudine"],
                          "percorso": self.cartella / pezzo.file[0],
                          "pezzo": pezzo, **self._cosa_c_e(pezzo)})
        return fuori

    def _cosa_c_e(self, pezzo) -> dict:
        if pezzo.tipo in ("foto", "doppione"):
            foto = self.foto[pezzo.chiave]
            rotazione = foto["rotazione"] or 0
            riquadri = [{"id": r.get("id_riquadro"), "nome": r["etichetta"],
                         "gruppo": bool(r["gruppo"]), "dove": riquadro_di(r, rotazione)}
                        for r in foto["riquadri"]]
            for sagoma in foto["sagome"]:
                dove = riquadro_di(sagoma, rotazione)
                gemello = max((r for r in riquadri if r["nome"] == sagoma["etichetta"]),
                              key=lambda r: quanto_si_coprono(r["dove"], dove), default=None)
                if gemello is None or quanto_si_coprono(gemello["dove"], dove) < 0.5:
                    gemello = {"nome": sagoma["etichetta"], "gruppo": False, "dove": dove}
                    riquadri.append(gemello)
                gemello["id"] = sagoma["id_riquadro"]
            return {"foto": foto, "luogo": foto["luogo"], "riquadri": riquadri,
                    "etichette": [e["nome"] for e in foto["etichette"]],
                    "fermo": f"foto-{foto['id']}", "titolo": foto["titolo"]}
        voce = (self.video[pezzo.chiave] if pezzo.tipo == "video"
                else self._url[self.live[pezzo.chiave]["video"]])
        dati = voce if pezzo.tipo == "video" else self.live[pezzo.chiave]
        return {"foto": None, "luogo": dati.get("luogo"), "riquadri": [],
                "etichette": nomi.etichette_del_video(voce),
                "fermo": f"video-{voce['sha1']}", "titolo": Path(voce["titolo_file"]).stem}

    def _maschera(self, scatto: dict, riquadro: dict) -> bytes | None:
        if not scatto["foto"] or not riquadro.get("id"):
            return None
        nome = f"{scatto['foto']['id']}/{riquadro['id']}"
        return self._sagome.read(nome) if nome in self._nomi_delle_sagome else None

    def _maschera_nel_riquadro(self, scatto: dict, riquadro: dict) -> bytes:
        dati = self._maschera(scatto, riquadro)
        if not dati:
            return b""
        intera = maschere.intera(maschere.apri(dati))
        alta, larga = intera.shape
        x, y, w, h = riquadro["dove"]
        pezzo = maschere_corpi.ritaglia(intera, (x * larga, y * alta, (x + w) * larga,
                                                 (y + h) * alta))
        return maschere_corpi.comprimi(pezzo) if pezzo.any() else b""

    def _impronte(self, connessione) -> None:
        for scatto in self.scatti:
            e_video = scatto["pezzo"].tipo == "video"
            quanti = ISTANTI_PER_VIDEO if e_video else 1
            for nome in finte.DESCRITTORI:
                scheda = SCHEDE[nome]
                for fotogramma in range(quanti):
                    impronte.scrivi(
                        connessione, scatto["id"], scatto["file"], nome, scheda.versione,
                        "intera", "intera", None,
                        self.finte.di(nome, scheda.dimensione, scatto["fermo"],
                                      scatto["etichette"], fotogramma),
                        fotogramma=fotogramma,
                        istante_ms=(scatto["durata"] * fotogramma // quanti if e_video else None))

    def _date(self, connessione) -> None:
        for scatto in self.scatti:
            pezzo = scatto["pezzo"]
            if pezzo.tipo == "foto" and not pezzo.quando \
                    and finte.caso("data", scatto["fermo"]) < DATE_ASSENTI:
                connessione.execute(
                    "UPDATE scatti SET data_locale = NULL, giorno = NULL, istante_utc = NULL, "
                    "fuso_minuti = NULL, origine_data = 'assente' WHERE id = ?", (scatto["id"],))

    def _volti(self, connessione) -> None:
        modello, versione = volti_rilevatore.NOME, volti_rilevatore.VERSIONE
        usati: dict[str, collections.Counter] = {"donna": collections.Counter(),
                                                 "uomo": collections.Counter()}
        for scatto in self.scatti:
            quanti, presenti = 0, set()
            for posto, riquadro in enumerate(scatto["riquadri"]):
                x, y, w, h = riquadro["dove"]
                if riquadro["nome"] != "Human face" or riquadro["gruppo"] \
                        or min(w, h) < LATO_MINIMO:
                    continue
                chiave = f"{scatto['fermo']}-{posto}"
                chi, vicino = self._chi_e(scatto, riquadro, chiave, usati, presenti)
                presenti.add(chi)
                connessione.execute(
                    "INSERT INTO volti (scatto_id, file_id, fotogramma, riquadro, area, "
                    "nitidezza, sicurezza, impronta, modello, versione, trovato_il) "
                    "VALUES (?,?,0,?,?,?,?,?,?,?,?)",
                    (scatto["id"], scatto["file"], json.dumps([x, y, w, h]), w * h,
                     round(40 + 260 * finte.caso("nitidezza", chiave), 1),
                     round(0.72 + 0.27 * finte.caso("sicurezza", chiave), 3),
                     finte.vettori.a_byte(finte.volto(chi, chiave, vicino)),
                     modello, versione, adesso()))
                quanti += 1
            connessione.execute(
                "INSERT OR REPLACE INTO volti_guardati (scatto_id, modello, versione, quanti, "
                "guardato_il) VALUES (?,?,?,?,?)",
                (scatto["id"], modello, versione, quanti, adesso()))
        gruppi.raggruppa(connessione)
        if not self.solo_i_nuovi:
            self._dai_i_nomi(connessione)

    def _chi_e(self, scatto, riquadro, chiave, usati, presenti) -> tuple[str, str | None]:
        if finte.caso("solo", chiave) < VOLTI_SOLI:
            return f"solo-{chiave}", None
        dentro = [r["nome"] for r in scatto["riquadri"]
                  if r["nome"] in nomi.DEI_CORPI and _contiene(r["dove"], riquadro["dove"])]
        if any(n in nomi.DONNE for n in dentro) and any(n in nomi.UOMINI for n in dentro):
            genere = "donna" if finte.caso("genere", chiave) < 0.5 else "uomo"
        elif any(n in nomi.DONNE for n in dentro):
            genere = "donna"
        else:
            genere = "uomo"
        conta = usati[genere]
        numero = 0
        while conta[numero] >= VOLTI_PER_PERSONA + 3 * (numero % 3) \
                or f"{genere}-{numero}" in presenti:
            numero += 1
        conta[numero] += 1
        vicino = f"{genere}-{numero - 1}" if numero % 4 == 2 else None
        return f"{genere}-{numero}", vicino

    def _dai_i_nomi(self, connessione) -> None:
        da_dare = {"donna": list(nomi.NOMI_DONNE), "uomo": list(nomi.NOMI_UOMINI)}
        voci = tutti(connessione,
                     "SELECT p.id, count(*) AS quanti FROM persone p "
                     "JOIN volti v ON v.persona_id = p.id GROUP BY p.id ORDER BY quanti DESC, p.id")
        for posto, voce in enumerate(voci):
            if posto % 3 == 2:
                continue
            genere = "donna" if self._e_una_donna(connessione, voce["id"]) else "uomo"
            if not da_dare[genere]:
                continue
            persone.chiama(connessione, voce["id"], da_dare[genere].pop(0))
            connessione.execute(
                "UPDATE volti SET deciso_da = 'utente' WHERE id IN (SELECT id FROM volti "
                "WHERE persona_id = ? ORDER BY area DESC LIMIT 4)", (voce["id"],))

    def _e_una_donna(self, connessione, persona_id: int) -> bool:
        per_id = {s["id"]: s for s in self.scatti}
        voti = 0
        for riga in tutti(connessione, "SELECT scatto_id FROM volti WHERE persona_id = ?",
                          persona_id):
            nomi_qui = {r["nome"] for r in per_id[riga["scatto_id"]]["riquadri"]}
            voti += bool(nomi_qui.intersection(nomi.DONNE)) - bool(
                nomi_qui.intersection(nomi.UOMINI))
        return voti > 0

    def _corpi(self, connessione) -> None:
        for scatto in self.scatti:
            scelti: list[dict] = []
            for riquadro in sorted((r for r in scatto["riquadri"]
                                    if r["nome"] in nomi.DEI_CORPI and not r["gruppo"]),
                                   key=lambda r: -r["dove"][2] * r["dove"][3]):
                if riquadro["dove"][3] < corpi_rilevatore.ALTEZZA_MINIMA:
                    continue
                gia = next((s for s in scelti
                            if quanto_si_coprono(s["dove"], riquadro["dove"]) > STESSO_CORPO),
                           None)
                if gia is None:
                    scelti.append(dict(riquadro))
                elif not gia.get("id"):
                    gia["id"] = riquadro.get("id")
            trovati = [(0, corpi_rilevatore.Corpo(
                riquadro=r["dove"],
                sicurezza=round(0.70 + 0.29 * finte.caso("corpo", scatto["fermo"], n), 3),
                maschera=self._maschera_nel_riquadro(scatto, r)))
                for n, r in enumerate(scelti[:CORPI_AL_MASSIMO])]
            corpi.salva(connessione, scatto["id"], scatto["file"], trovati,
                        corpi_rilevatore.NOME, corpi_rilevatore.VERSIONE)

    def _parti(self, connessione) -> None:
        for nome, parola, etichetta in nomi.PARTI:
            parte_id = _id_di(connessione, "parti_del_corpo", nome) or parti.aggiungi(
                connessione, nome, parola)
            for scatto in self.scatti:
                trovate = [(0, r["dove"], round(0.6 + 0.39 * finte.caso("parte", scatto["fermo"],
                                                                        nome, n), 3))
                           for n, r in enumerate(scatto["riquadri"])
                           if r["nome"] == etichetta and not r["gruppo"]]
                parti.salva(connessione, scatto["id"], scatto["file"], parte_id, trovate,
                            corpi_parti.MODELLO, corpi_parti.VERSIONE)

    def _oggetti(self, connessione) -> None:
        self.oggetti: dict[str, int] = {}
        for nome, parola, _, _, genitore in nomi.OGGETTI:
            self.oggetti[nome] = _id_di(connessione, "oggetti", nome) or oggetti.aggiungi(
                connessione, nome, parola, self.oggetti.get(genitore))
        for nome, _, etichette_sue, _, _ in nomi.OGGETTI:
            for scatto in self.scatti:
                trovati = []
                for n, riquadro in enumerate(scatto["riquadri"]):
                    if riquadro["nome"] in etichette_sue:
                        trovati.append((0, riquadro["dove"], round(
                            0.62 + 0.37 * finte.caso("oggetto", scatto["fermo"], nome, n), 3),
                            self._maschera_nel_riquadro(scatto, riquadro) or None))
                oggetti.salva(connessione, scatto["id"], scatto["file"], self.oggetti[nome],
                              trovati, corpi_oggetti.MODELLO, corpi_oggetti.VERSIONE)
        miei = {s["id"] for s in self.scatti}
        for riga in tutti(connessione, "SELECT id, scatto_id FROM oggetti_trovati ORDER BY id"):
            if riga["scatto_id"] not in miei:
                continue
            sorte = finte.caso("deciso", riga["id"])
            if sorte < 0.45:
                oggetti.decidi(connessione, riga["id"], "si")
            elif sorte < 0.50:
                oggetti.decidi(connessione, riga["id"], "no")

    def _nodi(self, connessione) -> None:
        self.nodi: dict[str, int] = {}
        for ramo, foglie in nomi.ALBERO.items():
            self.nodi[ramo] = _id_di(connessione, "nodi", ramo) or nodi.crea(connessione, ramo)
            for foglia in foglie:
                self.nodi[foglia] = _id_di(connessione, "nodi", foglia) or nodi.crea(
                    connessione, foglia, self.nodi[ramo])
        for scatto in self.scatti:
            scatto["nodi"] = nomi.nodi_di(scatto["etichette"])
        for foglia in nomi.foglie():
            giusti = sorted((s for s in self.scatti if foglia in s["nodi"]),
                            key=lambda s: finte.caso("ordine", foglia, s["fermo"], s["id"]))
            quanti = max(CONFERMATE_MINIME, round(len(giusti) * CONFERMATE))
            for scatto in giusti[:quanti]:
                etichette.metti(connessione, scatto["id"], self.nodi[foglia])
                scatto.setdefault("confermati", set()).add(foglia)
            if self.solo_i_nuovi:
                continue
            sbagliati = sorted((s for s in self.scatti if foglia not in s["nodi"]),
                               key=lambda s: finte.caso("no", foglia, s["fermo"], s["id"]))
            for scatto in sbagliati[:NEGATIVE_PER_NODO]:
                etichette.metti(connessione, scatto["id"], self.nodi[foglia], "no")
        for nome, _, _, nodo, _ in nomi.OGGETTI:
            if nodo:
                oggetti.collega_nodo(connessione, self.oggetti[nome], self.nodi[nodo])

    def _le_sagome(self, connessione) -> None:
        foglie = nomi.foglie()
        for scatto in self.scatti:
            fatte = set()
            for riquadro in sorted(scatto["riquadri"],
                                   key=lambda r: -r["dove"][2] * r["dove"][3]):
                dati = self._maschera(scatto, riquadro)
                if not dati:
                    continue
                chiavi = [self.nodi[f] for f in scatto.get("confermati", ())
                          if riquadro["nome"] in foglie[f][1]]
                if not chiavi:
                    chiavi = [-self.oggetti[nome] for nome, _, sue, _, _ in nomi.OGGETTI
                              if riquadro["nome"] in sue]
                for chiave in chiavi[:1]:
                    if chiave in fatte:
                        continue
                    fatte.add(chiave)
                    sagome.salva(connessione, scatto_id=scatto["id"], file_id=scatto["file"],
                                 nodo_id=chiave, maschera=dati, come=sagome.CLIC, sicurezza=0.95)

    def _posti(self, connessione) -> None:
        fatti: dict[str, int] = {}
        for scatto in self.scatti:
            luogo = scatto["luogo"]
            if not luogo or finte.caso("posto", scatto["fermo"]) > CON_UN_LUOGO:
                continue
            nome = luogo["nome"]
            if nome not in fatti:
                paese = PAESI.get(nome, "All'estero")
                fatti[paese] = fatti.get(paese) or posti.crea(connessione, paese)
                fatti[nome] = posti.crea(connessione, nome, fatti[paese])
            posti.metti(connessione, scatto["id"], fatti[nome])

    def _parole(self, connessione) -> None:
        scheda = parole.SCHEDA
        italiani = {inglese: foglia for foglia, (_, sue) in nomi.foglie().items()
                    for inglese in sue}
        for scatto in self.scatti:
            quante = 0
            visti = set()
            for riquadro in scatto["riquadri"]:
                testo = nomi.SCRITTE.get(riquadro["nome"])
                if testo and testo not in visti:
                    visti.add(testo)
                    quante += scritte.scrivi(connessione, scatto["id"], scatto["file"], testo,
                                             scheda.nome, scheda.versione,
                                             riquadro=riquadro["dove"]) is not None
            cose = list(dict.fromkeys(italiani[e].lower() for e in scatto["etichette"]
                                      if e in italiani))[:4]
            come = "Video" if scatto["pezzo"].tipo == "video" else "Foto"
            testo = (f"{come} di prova con {', '.join(cose)}." if cose
                     else f"{come} di prova.")
            scritte.scrivi_descrizione(connessione, scatto["id"], scatto["file"], testo,
                                       scheda.nome, scheda.versione)
            scritte.segna_letto(connessione, scatto["id"], scheda.nome, scheda.versione, quante)

    def _segni(self, connessione) -> None:
        for posto, scatto in enumerate(self.scatti):
            if finte.caso("cuore", scatto["fermo"]) < 0.07:
                scatti.metti_cuore(connessione, scatto["id"])
            if finte.caso("stella", scatto["fermo"]) < 0.05:
                scatti.metti_stella(connessione, scatto["id"])
            if finte.caso("nota", scatto["fermo"]) < 0.03:
                scatti.scrivi_nota(connessione, scatto["id"], NOTE[posto % len(NOTE)])

    def _migliorie(self) -> None:
        piccole = [s for s in self.scatti if s["pezzo"].tipo == "foto"
                   and s["pezzo"].dettagli["lato"] <= 640]
        piccole.sort(key=lambda s: finte.caso("miglioria", s["fermo"]))
        scelte = piccole[:MIGLIORIE_FATTE + MIGLIORIE_IN_CODA]
        if not scelte:
            return
        with self.archivio.scrittura() as connessione:
            coda.metti(connessione, [s["id"] for s in scelte], False)
            righe = [dict(r) for r in tutti(
                connessione, "SELECT m.id, m.percorso_originale FROM migliorie m "
                "WHERE m.stato = ? ORDER BY m.id LIMIT ?", coda.IN_CODA, MIGLIORIE_FATTE)]
        for riga in righe:
            originale = Path(riga["percorso_originale"])
            with self.archivio.lettura() as connessione:
                dove = attesa.cartella(connessione, originale, self.archivio.dove.radice)
            attesa.prepara(dove)
            finale = dove / attesa.nome_in_attesa(riga["id"], originale, originale.suffix)
            misura = _ingrandisci(originale, finale)
            fedele = fedelta.controlla("immagine", originale, finale)
            with self.archivio.scrittura() as connessione:
                coda.segna(connessione, riga["id"], coda.DA_RIVEDERE, in_revisione=str(finale),
                           fedelta=json.dumps(fedele), impronta_migliorata=impronta.del_file(finale),
                           larghezza_dopo=misura[0], altezza_dopo=misura[1],
                           motori=json.dumps(["ingrandimento di prova"]), finita_il=adesso())
        registro.evento("prova.migliorie", quante=len(righe))


TROVA = {
    "nodi": "SELECT id FROM nodi WHERE nome = ? AND stato = 'attivo' ORDER BY id LIMIT 1",
    "oggetti": "SELECT id FROM oggetti WHERE nome = ? ORDER BY id LIMIT 1",
    "parti_del_corpo": "SELECT id FROM parti_del_corpo WHERE nome = ? ORDER BY id LIMIT 1",
}


def _id_di(connessione, tabella: str, nome: str) -> int | None:
    riga = uno(connessione, TROVA[tabella], nome)
    return int(riga["id"]) if riga else None


def _contiene(corpo, volto) -> bool:
    cx, cy = volto[0] + volto[2] / 2, volto[1] + volto[3] / 2
    return (corpo[0] <= cx <= corpo[0] + corpo[2]) and (corpo[1] <= cy <= corpo[1] + corpo[3])


def _ingrandisci(originale: Path, finale: Path) -> tuple[int, int]:
    with Image.open(originale) as aperta:
        exif = aperta.getexif()
        dritta = prova_scatti.dritta(aperta)
    grande = dritta.resize((dritta.width * 3, dritta.height * 3), Image.Resampling.LANCZOS)
    grande = grande.filter(ImageFilter.UnsharpMask(radius=3, percent=130, threshold=2))
    exif[prova_scatti.ORIENTAMENTO] = 1
    formato = "JPEG" if finale.suffix.upper() in (".JPG", ".JPEG") else "HEIF"
    grande.save(finale, format=formato, quality=92, exif=exif)
    return grande.size
