from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

from officina import registro
from officina.archivio.database import tutti, uno
from officina.corpi import gara_oggetti_conti as conti
from officina.corpi import gara_oggetti_rovine as rovine
from officina.corpi.gara_oggetti_pubbliche import (
    PESO_MEDIO_FOTO,
    Pubbliche,
    peso_degli_indici,
)
from officina.descrittori import torcia
from officina.descrittori.scaricamento import ScaricamentoFallito
from officina.errori import ErroreOfficina
from officina.modello import oggetti as elenco

CARTELLA = "gara-oggetti"
PUBBLICHE = "pubbliche"
SCELTE = "scelte.json"
RISPOSTE = "risposte.jsonl"
VELOCITA = "velocita.json"
FIGLI = "figli.json"
PARTE = ".parte"
COSA = "la gara degli oggetti"
VERSIONE = 1
SICUREZZA_PIU_BASSA = 0.05
STESSO_POSTO = 0.5
FOTOGRAMMI_DEL_VIDEO = 8
DECISE_AL_MASSIMO = 60
GALLERIA_AL_MASSIMO = 500
ORE_AL_MASSIMO = 6.0
SECONDI_VISTA = 0.5
SECONDI_PAROLA = 0.06
SECONDI_LETTURA = 0.4
SECONDI_PUBBLICA = 0.05
SECONDI_RITAGLIO = 0.03
PASSI_DI_PROVA = 12
SCRIVI_OGNI = 20
PROVA_OGNI = 5
LATO_MINIMO_PICCOLO = 16
MARGINE_DEL_RITAGLIO = 0.10 / 1.2
TROPPO_LUNGA = ("La gara durerebbe circa {ore} ore, più di {tetto}: non parto. Togli qualche "
                "oggetto o qualche foto dalla Galleria e riprova. Quello già fatto resta.")
SENZA_SAM3 = "Per la gara degli oggetti serve SAM 3, che arriva con i modelli del corpo."
SENZA_OGGETTI = "Scegli almeno un oggetto da mettere in gara."
NIENTE_DA_FARE = ("Gli oggetti scelti non hanno ancora foto: scegli una classe di Open Images "
                  "o metti delle foto dalla Galleria.")


class Fermata(Exception):
    pass


def impronta_di(parola: str | None) -> str:
    return hashlib.sha256(str(parola or "").encode()).hexdigest()[:8]


def _sovrapposti(uno_r, altro_r) -> float:
    return elenco.sovrapposti(uno_r, altro_r)


def _quadri_dello_scatto(archivio, scatto_id: int) -> list:
    from officina.corpi import oggetti as cercatore_oggetti

    _file_id, quadri = cercatore_oggetti.quadri_di(archivio, scatto_id)
    presi = []
    try:
        for numero, immagine in quadri:
            presi.append((numero, immagine))
            if len(presi) >= FOTOGRAMMI_DEL_VIDEO:
                break
    finally:
        chiudi = getattr(quadri, "close", None)
        if chiudi:
            chiudi()
    return presi


class GaraOggetti:

    def __init__(self, archivio, cartella: Path | None = None, cercatore=None,
                 descrittore=None, scarica_file=None, turno=None,
                 leggi_scatto: Callable[[int], list] | None = None,
                 leggi_quadri=None, orologio: Callable[[], float] = time.monotonic):
        from officina.web.lavori import Lavoro

        self.archivio = archivio
        modelli = Path(archivio.dove.modelli) if archivio is not None else None
        self.cartella = Path(cartella or modelli / CARTELLA)
        self.pubbliche = Pubbliche(self.cartella / PUBBLICHE, scarica_file)
        self._cercatore = cercatore
        self._cercatore_mio = cercatore is None
        self._memoria = {"seconda": 0, "saltate": 0}
        self._descrittore = descrittore
        self._turno = turno
        self._leggi_scatto = leggi_scatto or (lambda s: _quadri_dello_scatto(archivio, s))
        self._leggi_quadri = leggi_quadri
        self._orologio = orologio
        self.lavoro = Lavoro(COSA, avvisa=True)
        self._fermati = threading.Event()
        self._serratura = threading.RLock()
        self._nuove: list[str] = []

    @property
    def turno(self):
        if self._turno is None:
            from officina.web import lavori

            return lavori.turno
        return self._turno

    def _leggi(self, nome: str, vuoto):
        try:
            return json.loads((self.cartella / nome).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return vuoto

    def _scrivi(self, nome: str, dati) -> None:
        self.cartella.mkdir(parents=True, exist_ok=True)
        nuovo = self.cartella / (nome + PARTE)
        nuovo.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
        os.replace(nuovo, self.cartella / nome)

    def scelte(self) -> dict:
        dati = self._leggi(SCELTE, {})
        return {"oggetti": [int(o) for o in dati.get("oggetti") or []],
                "classi": {str(k): str(v) for k, v in (dati.get("classi") or {}).items()},
                "galleria": {str(k): {"si": [int(s) for s in (v or {}).get("si") or []],
                                      "no": [int(s) for s in (v or {}).get("no") or []]}
                             for k, v in (dati.get("galleria") or {}).items()}}

    def cercati(self) -> list[dict]:
        with self.archivio.lettura() as connessione:
            return [dict(r) for r in tutti(
                connessione,
                "SELECT id, nome, parola FROM oggetti WHERE parola IS NOT NULL ORDER BY id")]

    def _sta_lavorando(self) -> None:
        if self.lavoro.sta_lavorando:
            raise ErroreOfficina("La gara sta lavorando: fermala prima di cambiare le scelte.",
                                 codice="gara_oggetti_occupata")

    def scegli(self, oggetti: list[int]) -> dict:
        with self._serratura:
            self._sta_lavorando()
            validi = {r["id"] for r in self.cercati()}
            dati = self.scelte()
            dati["oggetti"] = sorted({int(o) for o in oggetti if int(o) in validi})
            self._scrivi(SCELTE, dati)
        return self.come_va()

    def metti_classe(self, oggetto_id: int, etichetta: str | None) -> dict:
        with self._serratura:
            self._sta_lavorando()
            dati = self.scelte()
            if etichetta is None:
                dati["classi"].pop(str(oggetto_id), None)
            else:
                etichetta = str(etichetta)
                if etichetta and etichetta not in dict(self.pubbliche.classi()):
                    raise ErroreOfficina("Questa classe non c'è nell'elenco di Open Images.",
                                         codice="gara_oggetti_classe")
                dati["classi"][str(oggetto_id)] = etichetta
            self._scrivi(SCELTE, dati)
        return self.come_va()

    def metti_dalla_galleria(self, oggetto_id: int, scatti: list[int], c_e: bool) -> dict:
        with self._serratura:
            self._sta_lavorando()
            with self.archivio.lettura() as connessione:
                cercato = elenco.cercato_da(connessione, int(oggetto_id))
                buoni = [int(s) for s in scatti
                         if uno(connessione, "SELECT id FROM scatti WHERE id = ?", int(s))]
            if cercato is None:
                raise ErroreOfficina("Questo oggetto non c'è più nell'elenco.",
                                     codice="gara_oggetti_oggetto")
            dati = self.scelte()
            voce = dati["galleria"].setdefault(str(cercato), {"si": [], "no": []})
            dove, altro = ("si", "no") if c_e else ("no", "si")
            voce[altro] = [s for s in voce[altro] if s not in buoni]
            voce[dove] = list(dict.fromkeys([*voce[dove], *buoni]))[:GALLERIA_AL_MASSIMO]
            self._scrivi(SCELTE, dati)
        return {"messe": len(buoni), "sbagliate": len(scatti) - len(buoni),
                "oggetto": cercato}

    def togli_dalla_galleria(self, oggetto_id: int) -> dict:
        with self._serratura:
            self._sta_lavorando()
            dati = self.scelte()
            dati["galleria"].pop(str(oggetto_id), None)
            self._scrivi(SCELTE, dati)
        return self.come_va()

    def _classe_di(self, oggetto: dict, scelte: dict, classi, riquadrabili) -> str:
        scelta = scelte["classi"].get(str(oggetto["id"]))
        if scelta is not None:
            return scelta
        return self.pubbliche.proponi(elenco.parole_di(oggetto["parola"]), classi,
                                      riquadrabili) or ""

    def _decise(self, oggetto_id: int, escluse: set[int]) -> dict:
        with self.archivio.lettura() as connessione:
            righe = tutti(
                connessione,
                "SELECT t.scatto_id, t.stato, t.riquadro, s.genere FROM oggetti_trovati t "
                "JOIN scatti s ON s.id = t.scatto_id WHERE t.oggetto_id = ? "
                "AND (t.stato != 'proposto' OR t.come = 'tuo')", int(oggetto_id))
        si: dict[int, list] = {}
        no: set[int] = set()
        for riga in righe:
            if riga["genere"] == "video" or riga["scatto_id"] in escluse:
                continue
            if riga["stato"] == "si":
                riquadro = json.loads(riga["riquadro"])
                si.setdefault(riga["scatto_id"], [])
                if list(riquadro) != [0.0, 0.0, 1.0, 1.0]:
                    si[riga["scatto_id"]].append(riquadro)
            elif riga["stato"] == "no":
                no.add(riga["scatto_id"])
        no -= set(si)

        def ordine(s: int, lato: str) -> str:
            return hashlib.sha256(f"{oggetto_id}|{lato}|{s}".encode()).hexdigest()

        scelti_si = sorted(si, key=lambda s: ordine(s, "si"))[:DECISE_AL_MASSIMO]
        scelti_no = sorted(no, key=lambda s: ordine(s, "no"))[:DECISE_AL_MASSIMO]
        return {"si": [(s, si[s] or None) for s in scelti_si], "no": scelti_no}

    def _generi(self, scatti: list[int]) -> dict[int, str]:
        fuori = {}
        with self.archivio.lettura() as connessione:
            for scatto in scatti:
                riga = uno(connessione, "SELECT genere FROM scatti WHERE id = ?", int(scatto))
                if riga:
                    fuori[int(scatto)] = riga["genere"]
        return fuori

    def piano(self, ricalcola: bool = False) -> tuple[list[dict], dict]:
        scelte = self.scelte()
        cercati = {r["id"]: r for r in self.cercati()}
        oggetti = [cercati[o] for o in scelte["oggetti"] if o in cercati]
        classi = self.pubbliche.classi()
        riquadrabili = self.pubbliche.riquadrabili()
        etichette = {o["id"]: self._classe_di(o, scelte, classi, riquadrabili) for o in oggetti}
        if ricalcola and any(etichette.values()):
            pubbliche = self.pubbliche.scegli(list(etichette.values())).get("classi", {})
        else:
            pubbliche = self.pubbliche.scelte().get("classi", {})
        casi: list[dict] = []
        numeri: dict = {}
        for oggetto in oggetti:
            oid = oggetto["id"]
            parole = elenco.parole_di(oggetto["parola"])
            impronta = impronta_di(oggetto["parola"])
            base = {"o": oid, "parole": parole, "impronta": impronta}
            pub = pubbliche.get(etichette[oid]) or {}
            for numero, riquadri in pub.get("si", []):
                casi.append({**base, "f": "pubbliche", "foto": f"oi:{numero}", "e": True,
                             "riquadri": riquadri})
            for numero in pub.get("no", []):
                casi.append({**base, "f": "pubbliche", "foto": f"oi:{numero}", "e": False,
                             "riquadri": None})
            galleria = scelte["galleria"].get(str(oid), {"si": [], "no": []})
            generi = self._generi(galleria["si"] + galleria["no"])
            for lato, c_e in (("si", True), ("no", False)):
                for scatto in galleria[lato]:
                    if scatto not in generi:
                        continue
                    fonte = "video" if generi[scatto] == "video" else "galleria"
                    casi.append({**base, "f": fonte, "foto": f"s:{scatto}", "e": c_e,
                                 "riquadri": None})
            decise = self._decise(oid, set(galleria["si"]) | set(galleria["no"]))
            for scatto, riquadri in decise["si"]:
                casi.append({**base, "f": "decise", "foto": f"s:{scatto}", "e": True,
                             "riquadri": riquadri})
            for scatto in decise["no"]:
                casi.append({**base, "f": "decise", "foto": f"s:{scatto}", "e": False,
                             "riquadri": None})
            numeri[oid] = {
                "classe": etichette[oid], "classe_scelta": str(oid) in scelte["classi"],
                "da_preparare": bool(etichette[oid]) and etichette[oid] not in pubbliche,
                "pubbliche": [len(pub.get("si", [])), len(pub.get("no", []))],
                "disponibili": [pub.get("ci_sono"), pub.get("mancano")] if pub else None,
                "galleria": [sum(1 for s in galleria["si"] if generi.get(s) not in (None, "video")),
                             sum(1 for s in galleria["no"] if generi.get(s) not in (None, "video"))],
                "video": [sum(1 for s in galleria["si"] if generi.get(s) == "video"),
                          sum(1 for s in galleria["no"] if generi.get(s) == "video")],
                "decise": [len(decise["si"]), len(decise["no"])]}
        return casi, numeri

    @staticmethod
    def chiave(caso: dict, condizione: str) -> str:
        return f"{caso['f']}|{caso['o']}|{caso['foto']}|{condizione}|{caso['impronta']}"

    def risposte(self) -> dict[str, dict]:
        fuori: dict[str, dict] = {}
        try:
            with open(self.cartella / RISPOSTE, encoding="utf-8") as dentro:
                for riga in dentro:
                    try:
                        voce = json.loads(riga)
                    except ValueError:
                        continue
                    if isinstance(voce, dict) and "k" in voce:
                        fuori[voce["k"]] = voce
        except OSError:
            return fuori
        return fuori

    def _salva(self, voci: list[dict]) -> None:
        if not voci:
            return
        self.cartella.mkdir(parents=True, exist_ok=True)
        with open(self.cartella / RISPOSTE, "a", encoding="utf-8") as scrivi:
            scrivi.writelines(json.dumps(voce) + "\n" for voce in voci)
            scrivi.flush()
            os.fsync(scrivi.fileno())

    def velocita(self) -> dict:
        dati = self._leggi(VELOCITA, {})
        return {"vista": float(dati.get("vista") or SECONDI_VISTA),
                "lettura": float(dati.get("lettura") or SECONDI_LETTURA),
                "misurata": bool(dati.get("misurata"))}

    def stima(self, casi: list[dict], fatte: dict | None = None) -> dict:
        fatte = self.risposte() if fatte is None else fatte
        passo = self.velocita()
        secondi = 0.0
        passi = 0
        foto_da_scaricare = 0
        for caso in casi:
            mancano = [c for c in conti.CONDIZIONI if self.chiave(caso, c) not in fatte]
            if not mancano:
                continue
            quadri = FOTOGRAMMI_DEL_VIDEO if caso["f"] == "video" else 1
            passi += len(mancano) * quadri
            secondi += len(mancano) * quadri * (passo["vista"]
                                                 + SECONDI_PAROLA * len(caso["parole"]))
            if caso["foto"].startswith("oi:"):
                secondi += SECONDI_PUBBLICA
                if not self.pubbliche.foto_di(caso["foto"][3:]).exists():
                    foto_da_scaricare += 1
            else:
                secondi += passo["lettura"] * quadri
        secondi += self._stima_dei_figli()
        byte = foto_da_scaricare * PESO_MEDIO_FOTO + self.pubbliche.da_scaricare()
        return {"passi": passi, "secondi": round(secondi), "ore": round(secondi / 3600, 1),
                "troppo": secondi > ORE_AL_MASSIMO * 3600, "misurata": passo["misurata"],
                "byte": byte, "gb": round(byte / 1e9, 2)}

    def _stima_dei_figli(self) -> float:
        secondi = 0.0
        with self.archivio.lettura() as connessione:
            for oggetto in self.scelte()["oggetti"]:
                if elenco.uno_solo(connessione, oggetto) is None:
                    continue
                esempi = len(elenco.esempi_di_figli(connessione, oggetto))
                if not esempi:
                    continue
                prova = max(1, esempi // PROVA_OGNI)
                secondi += (esempi + prova) * self.velocita()["lettura"]
                secondi += prova * len(conti.CONDIZIONI) * SECONDI_RITAGLIO
        return secondi

    def come_va(self) -> dict:
        stato = self.lavoro.come_va()
        try:
            cercati = self.cercati()
            casi, numeri = self.piano()
            stima = self.stima(casi)
        except ErroreOfficina as errore:
            stato["guasto"] = stato.get("guasto") or errore.messaggio
            cercati, numeri, stima = [], {}, None
        scelte = self.scelte()
        lettere = {o: conti.lettera(i) for i, o in enumerate(scelte["oggetti"])}
        nomi_classi = dict(self.pubbliche.classi())
        with self.archivio.lettura() as connessione:
            esempi = {r["id"]: len(elenco.esempi_di_figli(connessione, r["id"]))
                      for r in cercati}
        stato["oggetti"] = [{
            "id": r["id"], "nome": r["nome"], "parole": elenco.parole_di(r["parola"]),
            "scelto": r["id"] in lettere, "lettera": lettere.get(r["id"]),
            "esempi_dei_figli": esempi.get(r["id"], 0),
            "classe_nome": nomi_classi.get((numeri.get(r["id"]) or {}).get("classe", ""), ""),
            **(numeri.get(r["id"]) or {})} for r in cercati]
        stato["stima"] = stima
        stato["indici_pronti"] = self.pubbliche.indici_pronti(("classi", "riquadrabili"))
        stato["pubbliche_pronte"] = bool(self.pubbliche.scelte())
        stato["peso_indici_gb"] = round(peso_degli_indici() / 1e9, 2)
        stato["ore_al_massimo"] = ORE_AL_MASSIMO
        stato["risultati"] = self.risultati()
        return stato

    def risultati(self) -> dict | None:
        scelte = self.scelte()
        if not scelte["oggetti"]:
            return None
        righe = [v for v in self.risposte().values() if v.get("o") in scelte["oggetti"]]
        figli = self._leggi(FIGLI, {})
        if not righe and not figli:
            return None
        lettere = {o: conti.lettera(i) for i, o in enumerate(scelte["oggetti"])}
        tutto = conti.riassunto(righe, scelte["oggetti"])
        return {"tutto": tutto, "lettere": {str(o): l for o, l in lettere.items()},
                "figli": {k: v for k, v in figli.items() if int(k) in lettere}}

    def dettagli(self) -> str:
        scelte = self.scelte()
        lettere = {o: conti.lettera(i) for i, o in enumerate(scelte["oggetti"])}
        stato = self.lavoro.come_va()
        try:
            casi, numeri = self.piano()
            stima = self.stima(casi)
        except ErroreOfficina:
            casi, numeri, stima = [], {}, {}
        passo = self.velocita()
        conteggi = {"versione": VERSIONE, "oggetti": len(lettere),
                    "sta_lavorando": stato["sta_lavorando"],
                    "guasto": "si" if stato.get("guasto") else "no",
                    "passi_mancanti": (stima or {}).get("passi"),
                    "ore_stimate": (stima or {}).get("ore"),
                    "secondi_vista": round(passo["vista"], 3),
                    "secondi_lettura": round(passo["lettura"], 3),
                    "velocita_misurata": passo["misurata"]}
        parole = {r["id"]: len(elenco.parole_di(r["parola"])) for r in self.cercati()}
        for oggetto, voce in numeri.items():
            if oggetto not in lettere:
                continue
            conteggi[f"fonti {lettere[oggetto]}"] = (
                f"parole {parole.get(oggetto, 0)} · "
                f"classe {'si' if voce['classe'] else 'no'} · pubbliche {voce['pubbliche']} · "
                f"galleria {voce['galleria']} · video {voce['video']} · decise {voce['decise']}")
        risultati = self.risultati() or {}
        tutto = risultati.get("tutto")
        if tutto:
            tutto = json.loads(json.dumps(tutto))
            for voce in tutto["varianti"].values():
                voce["oggetti"] = {lettere.get(int(o), "?"): v for o, v in voce["oggetti"].items()}
        figli = {lettere.get(int(o), "?"): v for o, v in (risultati.get("figli") or {}).items()}
        return conti.dettagli(conteggi, tutto, figli)

    def ferma(self, aspetta: float = 0.0) -> None:
        self._fermati.set()
        self.turno.rinuncia(COSA)
        if aspetta:
            self.lavoro.aspetta_che_finisca(aspetta)

    @property
    def fermata(self) -> bool:
        return self._fermati.is_set()

    def _controlla(self) -> None:
        if self.fermata:
            raise Fermata()

    def prepara(self) -> bool:
        if self.lavoro.sta_lavorando:
            return False
        if not self.scelte()["oggetti"]:
            raise ErroreOfficina(SENZA_OGGETTI, codice="gara_oggetti_vuota")
        self._fermati.clear()
        return self.lavoro.parti(lambda: self._gira(solo_indici=True), nome=COSA)

    def parti(self) -> bool:
        if self.lavoro.sta_lavorando:
            return False
        scelte = self.scelte()
        if not scelte["oggetti"]:
            raise ErroreOfficina(SENZA_OGGETTI, codice="gara_oggetti_vuota")
        if self._cercatore is None and self.archivio is not None:
            from officina.corpi import oggetti as cercatore_oggetti

            manca = cercatore_oggetti.cosa_manca(self.archivio.dove.modelli)
            if manca:
                raise ErroreOfficina(SENZA_SAM3, codice="gara_oggetti_senza_sam3")
        casi, _ = self.piano()
        stima = self.stima(casi)
        if stima["troppo"]:
            raise ErroreOfficina(TROPPO_LUNGA.format(ore=stima["ore"], tetto=int(ORE_AL_MASSIMO)),
                                 codice="gara_oggetti_troppo_lunga")
        self._fermati.clear()
        return self.lavoro.parti(self._gira, nome=COSA)

    def _gira(self, solo_indici: bool = False) -> None:
        try:
            self._corri(solo_indici)
        except Fermata:
            self.lavoro.di("gara fermata: riprende da qui")
        finally:
            self.lavoro.senza_numeri()
            for voce in ("dove", "prova_n", "prova_di"):
                self.lavoro.numeri.pop(voce, None)
            self.turno.lascia(self.lavoro)

    def _al_byte(self, totale: int) -> Callable[[int], None]:
        fatti = [0]

        def avanti(quanti: int) -> None:
            fatti[0] += quanti
            self.lavoro.a_che_punto(fatti[0], max(totale, fatti[0]))

        return avanti

    def _scarica_gli_indici(self) -> None:
        mancano = self.pubbliche.da_scaricare()
        if mancano:
            self.lavoro.di(f"scarico gli elenchi di Open Images ({mancano / 1e9:.2f} GB)")
        self.pubbliche.scarica_gli_indici(self._al_byte(mancano), lambda: self.fermata)
        self._controlla()
        self.lavoro.senza_numeri()

    def _corri(self, solo_indici: bool) -> None:
        self.lavoro.fasi(scarico=5, gara=90, figli=5)
        self.lavoro.fase("scarico")
        self._scarica_gli_indici()
        self.lavoro.di("scelgo le foto pubbliche dagli elenchi controllati")
        casi, _ = self.piano(ricalcola=True)
        if solo_indici:
            self.lavoro.di("elenchi pronti: ora si vedono quante foto ci sono per oggetto")
            return
        if not casi:
            raise ErroreOfficina(NIENTE_DA_FARE, codice="gara_oggetti_senza_foto")
        self._scarica_le_foto(casi)
        stima = self.stima(casi)
        if stima["troppo"]:
            raise ErroreOfficina(TROPPO_LUNGA.format(ore=stima["ore"], tetto=int(ORE_AL_MASSIMO)),
                                 codice="gara_oggetti_troppo_lunga")
        self._prendi_la_scheda()
        self.lavoro.fase("gara")
        self._la_gara(casi)
        self.lavoro.numeri.pop("prova_n", None)
        self.lavoro.numeri.pop("prova_di", None)
        self.lavoro.fase("figli")
        self._i_figli()
        self.lavoro.di("gara finita")
        registro.evento("gara_oggetti.finita", oggetti=len(self.scelte()["oggetti"]))

    def _scarica_le_foto(self, casi: list[dict]) -> None:
        numeri = sorted({c["foto"][3:] for c in casi if c["foto"].startswith("oi:")})
        mancano = [n for n in numeri if not self.pubbliche.foto_pronta(n)]
        if not mancano:
            return
        self.lavoro.di(f"scarico {len(mancano)} foto pubbliche "
                       f"(circa {len(mancano) * PESO_MEDIO_FOTO / 1e9:.2f} GB)")
        rotte = 0
        for posto, numero in enumerate(mancano, start=1):
            self._controlla()
            self.lavoro.numeri["dove"] = f"foto pubblica {posto} di {len(mancano)}"
            self.lavoro.a_che_punto_a_pezzi(posto - 1, len(mancano))
            try:
                if not self.pubbliche.prendi_la_foto(numero, None, lambda: self.fermata):
                    rotte += 1
            except ScaricamentoFallito:
                rotte += 1
                if rotte > max(5, len(mancano) // 10):
                    raise
        self._controlla()
        self.lavoro.senza_numeri()
        if rotte:
            self.lavoro.di(f"{rotte} foto pubbliche non scaricate: la gara va avanti senza")

    def _prendi_la_scheda(self) -> None:
        self._controlla()
        if not self.turno.prendi(self.lavoro, COSA):
            raise Fermata()
        self._controlla()

    def _cercatore_acceso(self):
        if self._cercatore is None:
            from officina.corpi import oggetti as cercatore_oggetti

            self._cercatore = cercatore_oggetti.apri_il_cercatore(self.archivio.dove.modelli)
        return self._cercatore

    def _immagini(self, caso: dict) -> list:
        from PIL import Image

        from officina.corpi import parti

        if caso["foto"].startswith("oi:"):
            numero = caso["foto"][3:]
            if not self.pubbliche.foto_pronta(numero):
                raise ErroreOfficina("La foto pubblica non c'è.", codice="non_scaricata")
            with Image.open(self.pubbliche.foto_di(numero)) as foto:
                return [(0, parti._di_lavoro(foto.convert("RGB")))]
        return self._leggi_scatto(int(caso["foto"][2:]))

    def _cerca(self, immagine, parole: list[str]) -> dict:
        cercatore = self._cercatore_acceso()
        try:
            return cercatore.cerca(immagine, parole, SICUREZZA_PIU_BASSA)
        except RuntimeError as guasto:
            if not torcia.memoria_finita(guasto):
                raise
        torcia.libera()
        self._memoria["seconda"] += 1
        piccola = immagine.copy()
        piccola.thumbnail((max(16, immagine.width // 2), max(16, immagine.height // 2)))
        return cercatore.cerca(piccola, parole, SICUREZZA_PIU_BASSA)

    def _misura(self, caso: dict, condizione: str, immagini: list) -> dict:
        voce = {"k": self.chiave(caso, condizione), "f": caso["f"], "o": caso["o"],
                "c": condizione, "e": caso["e"], "p": 0.0, "t": 0.0, "l": None, "x": None}
        partito = self._orologio()
        posto = None
        for numero, immagine in immagini:
            seme = rovine.seme_di(caso["foto"], numero, condizione)
            coperte = (rovine.coperte_di(caso["riquadri"], immagine.width, immagine.height, seme)
                       if condizione == "coperto" else ())
            rovinata = rovine.rovina(immagine, condizione, seme, coperte)
            try:
                trovate = self._cerca(rovinata, caso["parole"])
            except RuntimeError as guasto:
                if not torcia.memoria_finita(guasto):
                    raise
                torcia.libera()
                voce["x"] = "memoria_finita"
                return voce
            prima = trovate.get(caso["parole"][0], [])
            tutte = [t for p in caso["parole"] for t in trovate.get(p, [])]
            voce["p"] = max(voce["p"], max((s for _, s in prima), default=0.0))
            voce["t"] = max(voce["t"], max((s for _, s in tutte), default=0.0))
            if caso["e"] and caso["f"] == "pubbliche" and caso["riquadri"] \
                    and condizione != "di_lato":
                giuste = [s for r, s in tutte
                          if any(_sovrapposti(r, v) >= STESSO_POSTO for v in caso["riquadri"])]
                posto = max(posto or 0.0, max(giuste, default=0.0))
        voce["l"] = None if posto is None else round(posto, 4)
        voce["p"], voce["t"] = round(voce["p"], 4), round(voce["t"], 4)
        voce["s"] = round(self._orologio() - partito, 3)
        voce["parole"] = len(caso["parole"])
        voce["quadri"] = len(immagini)
        return voce

    def _impara_la_velocita(self, misure: list[tuple[float, int, int]], letture: list[float]
                            ) -> None:
        if not misure:
            return
        vista = sum(max(0.01, s / max(1, q) - SECONDI_PAROLA * p) for s, p, q in misure)
        dati = {"vista": round(vista / len(misure), 4), "misurata": True,
                "lettura": round(sum(letture) / len(letture), 4) if letture
                else self.velocita()["lettura"]}
        self._scrivi(VELOCITA, dati)

    def _la_gara(self, casi: list[dict]) -> None:
        fatte = self.risposte()
        da_fare = [c for c in casi
                   if any(self.chiave(c, cond) not in fatte for cond in conti.CONDIZIONI)]
        oggetti = list(dict.fromkeys(c["o"] for c in casi))
        totale = sum(sum(self.chiave(c, cond) not in fatte for cond in conti.CONDIZIONI)
                     for c in da_fare)
        self._memoria = {"seconda": 0, "saltate": 0}
        misure: list[tuple[float, int, int]] = []
        letture: list[float] = []
        pronte: list[dict] = []
        fatti = 0
        controllata = False
        per_oggetto = {o: [c for c in da_fare if c["o"] == o] for o in oggetti}
        if totale:
            self.lavoro.numeri.update(prova_n=1, prova_di=totale)
            self.lavoro.a_che_punto_a_pezzi(0, totale)
        try:
            for posto_o, oggetto in enumerate(oggetti, start=1):
                proprie = per_oggetto[oggetto]
                for posto_f, caso in enumerate(proprie, start=1):
                    self._controlla()
                    self.lavoro.numeri["dove"] = (
                        f"oggetto {posto_o} di {len(oggetti)} · foto {posto_f} di {len(proprie)}")
                    mancano = [cond for cond in conti.CONDIZIONI
                               if self.chiave(caso, cond) not in fatte]
                    partito = self._orologio()
                    try:
                        immagini = self._immagini(caso)
                    except ErroreOfficina as errore:
                        for cond in mancano:
                            pronte.append({"k": self.chiave(caso, cond), "f": caso["f"],
                                           "o": caso["o"], "c": cond, "e": caso["e"],
                                           "x": errore.codice or "non_letto"})
                        fatti += len(mancano)
                        continue
                    if not caso["foto"].startswith("oi:"):
                        letture.append(self._orologio() - partito)
                    if not immagini:
                        for cond in mancano:
                            pronte.append({"k": self.chiave(caso, cond), "f": caso["f"],
                                           "o": caso["o"], "c": cond, "e": caso["e"],
                                           "x": "senza_quadri"})
                        fatti += len(mancano)
                        continue
                    for cond in mancano:
                        self._controlla()
                        voce = self._misura(caso, cond, immagini)
                        if voce["x"] == "memoria_finita":
                            self._memoria["saltate"] += 1
                        else:
                            misure.append((voce["s"], voce["parole"], voce["quadri"]))
                        pronte.append(voce)
                        fatti += 1
                        self.lavoro.numeri.update(prova_n=min(fatti + 1, totale), prova_di=totale)
                        self.lavoro.a_che_punto_a_pezzi(fatti, totale)
                        if len(pronte) >= SCRIVI_OGNI:
                            self._salva(pronte)
                            pronte = []
                        if not controllata and len(misure) >= PASSI_DI_PROVA:
                            controllata = True
                            self._impara_la_velocita(misure, letture)
                            stima = self.stima(casi)
                            if stima["troppo"]:
                                raise ErroreOfficina(
                                    TROPPO_LUNGA.format(ore=stima["ore"],
                                                        tetto=int(ORE_AL_MASSIMO)),
                                    codice="gara_oggetti_troppo_lunga")
        finally:
            self._salva(pronte)
            self._impara_la_velocita(misure, letture)
            if self._cercatore is not None:
                self._cercatore.spegni()
                if self._cercatore_mio:
                    self._cercatore = None
            registro.evento("gara_oggetti.passi", fatti=fatti, totale=totale,
                            seconda_prova=self._memoria["seconda"],
                            memoria_finita=self._memoria["saltate"])

    def _descrittore_acceso(self):
        if self._descrittore is None:
            from officina import descrittori
            from officina.corpi import figli_oggetti

            self._descrittore = descrittori.apri(figli_oggetti.DESCRITTORE,
                                                 self.archivio.dove.modelli)
        return self._descrittore

    def _i_figli(self) -> None:
        from officina.corpi import figli_oggetti

        scelte = self.scelte()
        risultati = self._leggi(FIGLI, {})
        oggetti = []
        with self.archivio.lettura() as connessione:
            for oggetto in scelte["oggetti"]:
                esempi = elenco.esempi_di_figli(connessione, oggetto)
                if esempi:
                    oggetti.append((oggetto, esempi))
        if not oggetti:
            return
        if self._descrittore is None and figli_oggetti.Riconoscimento.cosa_manca(
                self.archivio.dove.modelli):
            for oggetto, esempi in oggetti:
                risultati[str(oggetto)] = {"motivo": "senza_dinov3", "esempi": len(esempi)}
            self._scrivi(FIGLI, risultati)
            return
        try:
            for posto, (oggetto, esempi) in enumerate(oggetti, start=1):
                self._controlla()
                self.lavoro.numeri["dove"] = f"figli: oggetto {posto} di {len(oggetti)}"
                self.lavoro.a_che_punto_a_pezzi(posto - 1, len(oggetti))
                risultati[str(oggetto)] = self._figli_di(esempi)
                self._scrivi(FIGLI, risultati)
        finally:
            if self._descrittore is not None:
                self._descrittore.chiudi()

    def _leggi_i_quadri(self, scatto_id: int, file_id, fotogrammi: list[int]) -> dict:
        if self._leggi_quadri is not None:
            return self._leggi_quadri(scatto_id, file_id, fotogrammi)
        from officina.corpi import figli_oggetti

        return figli_oggetti.leggi_i_quadri(self.archivio, scatto_id, file_id, fotogrammi)

    def _ritagli(self, voci: list[dict]) -> dict[int, object]:
        from officina.corpi import figli_oggetti

        fuori = {}
        per_scatto: dict[tuple, list[dict]] = {}
        for voce in voci:
            per_scatto.setdefault((voce["scatto_id"], voce["file_id"]), []).append(voce)
        for (scatto_id, file_id), proprie in per_scatto.items():
            self._controlla()
            try:
                quadri = self._leggi_i_quadri(scatto_id, file_id,
                                              [v["fotogramma"] for v in proprie])
            except ErroreOfficina:
                continue
            for voce in proprie:
                immagine = quadri.get(voce["fotogramma"])
                pezzo = (figli_oggetti.ritaglio(immagine, voce["riquadro"])
                         if immagine is not None else None)
                if pezzo is not None:
                    fuori[voce["id"]] = pezzo
        return fuori

    def _descrivi(self, immagini: list) -> list[bytes]:
        from officina.descrittori import vettori

        fuori: list[bytes] = []
        for inizio in range(0, len(immagini), 32):
            gruppo = immagini[inizio:inizio + 32]
            try:
                numeri = self._descrittore_acceso().descrivi(gruppo)
            except RuntimeError as guasto:
                if not torcia.memoria_finita(guasto):
                    raise
                torcia.libera()
                numeri = [self._descrittore_acceso().descrivi([u])[0] for u in gruppo]
            fuori.extend(vettori.a_byte(v, gia_normalizzata=True) for v in numeri)
        return fuori

    def _figli_di(self, esempi: list[dict]) -> dict:
        from officina.corpi import figli_oggetti

        figli = {e["figlio_id"] for e in esempi}
        scatti = sorted({e["scatto_id"] for e in esempi})
        in_prova = {s for s in scatti
                    if int(hashlib.sha256(f"prova|{s}".encode()).hexdigest()[:8], 16)
                    % PROVA_OGNI == 0}
        addestra = [e for e in esempi if e["scatto_id"] not in in_prova]
        prova = [e for e in esempi if e["scatto_id"] in in_prova and e["figlio_id"] in {
            a["figlio_id"] for a in addestra}]
        base = {"esempi": len(esempi), "figli": len(figli), "prova": len(prova)}
        if len(figli) < figli_oggetti.FIGLI_ALMENO:
            return {**base, "motivo": "pochi_figli"}
        if not prova or not addestra:
            return {**base, "motivo": "pochi_esempi"}
        with self.archivio.lettura() as connessione:
            chiave = self._descrittore_acceso().scheda.chiave
            gia = figli_oggetti._vettori_di(connessione, [e["id"] for e in addestra], chiave)
        mancano = [e for e in addestra if e["id"] not in gia]
        if mancano:
            pezzi = self._ritagli(mancano)
            ordine = [i for i in pezzi]
            for numero, vettore in zip(ordine, self._descrivi([pezzi[i] for i in ordine]),
                                       strict=True):
                gia[numero] = vettore
        allenamento = [figli_oggetti.Esempio(e["scatto_id"], e["figlio_id"], gia[e["id"]])
                       for e in addestra if e["id"] in gia]
        ritagli = self._ritagli(prova)
        lista: list[tuple[int, dict]] = []
        for voce in prova:
            pezzo = ritagli.get(voce["id"])
            if pezzo is None:
                continue
            immagini = []
            for condizione in conti.CONDIZIONI:
                self._controlla()
                seme = rovine.seme_di("figlio", voce["id"], condizione)
                coperte = (rovine.coperte_di(
                    [(MARGINE_DEL_RITAGLIO, MARGINE_DEL_RITAGLIO, 1 - 2 * MARGINE_DEL_RITAGLIO,
                      1 - 2 * MARGINE_DEL_RITAGLIO)], pezzo.width, pezzo.height, seme)
                    if condizione == "coperto" else ())
                lato = max(LATO_MINIMO_PICCOLO, max(pezzo.size) // 4)
                immagini.append(rovine.rovina(pezzo, condizione, seme, coperte,
                                              lato_piccolo=lato))
            vettori = self._descrivi(immagini)
            lista.append((voce["figlio_id"], dict(zip(conti.CONDIZIONI, vettori, strict=True))))
        if not lista:
            return {**base, "motivo": "prova_illeggibile"}
        esito = conti.curva(allenamento, lista, figli_oggetti.tara, figli_oggetti.proponi)
        return {**base, "addestra": len(allenamento), "prova": len(lista), **esito}
