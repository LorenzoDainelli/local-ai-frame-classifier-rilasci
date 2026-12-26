from __future__ import annotations

import hashlib
import io
import random
import shutil
import threading
from pathlib import Path

from officina.errori import ErroreOfficina
from officina.miglioria import gara_motori_file as gs
from officina.miglioria import gara_motori_resoconto as rs
from officina.miglioria import stampa
from officina.sicuro import cassetto
from officina.sicuro.dall_archivio import in_lettura

CARTELLA = "gara-motori"
ORIGINALI = "originali"
FATTE = "fatte"
VISTE = "viste"
STATO = "stato.json"
VOTO = "voto.json"
DIARIO = "diario.json"
QUANTE_VOCI = 60
INTERA = "intera"
VOLTO = "volto"
DOMANDE = (INTERA, VOLTO)
LETTERE = tuple("ABCDEFGHIJKLMNO")
ORIGINALE = "originale"
UNITI = "="
LIVELLI = {"migliore": 3, "buona": 2, "decente": 1}
QUALITA_VISTA = 95
GIRO_DELLE_VISTE = 2


def concorrenti(domanda: str) -> list[str]:
    if domanda == INTERA:
        return [gs.nome_di(base, gs.NIENTE) for base in gs.BASI]
    return [gs.nome_di(base, volti) for base in gs.BASI for volti in gs.VOLTI]


def lettere_di(chiave: str, presenti: list[str]) -> dict[str, str]:
    giro = sorted(presenti)
    random.Random(int(hashlib.sha256(chiave.encode()).hexdigest()[:12], 16)).shuffle(giro)
    return dict(zip(LETTERE, giro, strict=False))


def chiave_di(foto_id: int, domanda: str) -> str:
    return f"{int(foto_id)}|{domanda}"


def risposta_di(valore) -> dict:
    if isinstance(valore, str):
        return {"livelli": {valore: "migliore"}, "fatta": True}
    if not isinstance(valore, dict):
        return {"livelli": {}, "fatta": False}
    livelli = valore.get("livelli") if isinstance(valore.get("livelli"), dict) else {}
    return {"livelli": {str(chi): livello for chi, livello in livelli.items()
                        if livello in LIVELLI},
            "fatta": bool(valore.get("fatta"))}


def _livello_di(voce) -> str | None:
    livello = voce.get("livello") if isinstance(voce, dict) else voce
    return livello if livello in LIVELLI else None


def _piu_alto(dove: dict, nome: str, voce) -> None:
    if _livello_di(voce) and (LIVELLI[_livello_di(voce)]
                              > LIVELLI.get(_livello_di(dove.get(nome)), 0)):
        dove[nome] = voce


def _ricordo_dei_volti(lettere: dict, valore, ricordo: dict, differenze: dict | None,
                      rifatti: tuple[str, ...], impronte: dict | None = None) -> dict:
    sparsi = {}
    for nome, voce in (ricordo or {}).items():
        _piu_alto(sparsi, str(nome), voce)
    for lettera, livello in risposta_di(valore)["livelli"].items():
        nomi = [ORIGINALE] if lettera == ORIGINALE else str(lettere.get(lettera, "")).split(UNITI)
        for nome in nomi:
            if nome:
                _piu_alto(sparsi, nome, livello)
    tenuti = {}
    for nome, voce in sparsi.items():
        base, _, volti = nome.partition("+")
        if nome != ORIGINALE and not volti:
            continue
        if isinstance(voce, str) and volti in rifatti:
            come_niente = differenze is None or (
                differenze.get(f"{base}_{volti}_cambiati_pct") == 0
                and differenze.get(f"{base}_{volti}_media_pct") == 0)
            impronta = (impronte or {}).get(nome)
            if not come_niente and not impronta:
                continue
            voce = {"livello": voce, "impronta": impronta, "niente": come_niente}
        _piu_alto(tenuti, nome, voce)
    return tenuti


def _sciolti(nomi) -> set[str]:
    return {nome for uniti in nomi for nome in str(uniti).split(UNITI)}


def _dal_ricordo(ricordo: dict, lettere: dict, impronta_di) -> tuple[dict, dict]:
    risolti, attesa = {}, {}
    for nome, voce in ricordo.items():
        livello = _livello_di(voce)
        if livello is None:
            continue
        if isinstance(voce, dict):
            ora = impronta_di(nome)
            if ora is None:
                attesa[nome] = voce
                continue
            if voce.get("impronta") and ora == voce["impronta"]:
                dove = nome
            elif voce.get("niente"):
                dove = gs.nome_di(nome.partition("+")[0], gs.NIENTE)
            else:
                continue
        else:
            dove = nome
        _piu_alto(risolti, dove, livello)
    livelli = {}
    if risolti.get(ORIGINALE):
        livelli[ORIGINALE] = risolti[ORIGINALE]
    for lettera, uniti in lettere.items():
        for nome in uniti.split(UNITI):
            _piu_alto(livelli, lettera, risolti.get(nome))
    return livelli, attesa


def _quante_fatte(voto: dict) -> int:
    return sum(1 for chiave, valore in voto["voti"].items()
               if chiave in voto["lettere"] and risposta_di(valore)["fatta"])


class GaraMotori:

    DOMANDE = DOMANDE
    CARTELLA = CARTELLA
    TITOLO = "Gara dei motori"

    def concorrenti(self, domanda: str) -> list[str]:
        return concorrenti(domanda)

    def __init__(self, archivio, cartella: Path | None = None):
        self.archivio = archivio
        self.cartella = Path(cartella or Path(archivio.dove.modelli) / self.CARTELLA)
        self._serratura = threading.RLock()

    def _stato(self) -> dict:
        dati = self._leggi(STATO)
        foto = [uno for uno in dati.get("foto") or [] if isinstance(uno, dict)]
        return {"foto": foto, "prossimo": int(dati.get("prossimo") or 1)}

    def _leggi(self, nome: str) -> dict:
        try:
            return gs.leggi_json_severo(self._posto(self.cartella / nome), {})
        except (OSError, ValueError, TypeError) as guasto:
            raise ErroreOfficina("Non riesco a leggere i dati della gara: non li tocco. "
                                 "Riprova tra poco.", codice="gara_motori_illeggibile") from guasto

    @property
    def _dove(self):
        return getattr(self.archivio, "dove", None)

    def _posto(self, file: Path) -> Path:
        return cassetto.posto(self._dove, self.cartella, file)

    def _scrivi(self, file: Path, dati) -> None:
        cassetto.scrivi(self._dove, self.cartella, file, stampa._testo_json(dati))

    def _butta(self, file: Path) -> None:
        cassetto.butta(self._dove, self.cartella, file)

    def cartella_di(self, uno: dict) -> Path:
        return self.cartella / FATTE / str(int(uno["id"]))

    def svuota(self) -> None:
        with self._serratura:
            shutil.rmtree(self.cartella, ignore_errors=True)

    def _fatte_di(self, uno: dict) -> dict:
        return {domanda: [nome for nome in self.concorrenti(domanda)
                          if self._file_della(uno, domanda, nome).is_file()]
                for domanda in self.DOMANDE}

    def _da_votare(self, uno: dict, domanda: str, nomi: list[str]) -> list[str]:
        if domanda != VOLTO:
            return nomi
        gruppi = gs.leggi_json(self._posto(self.cartella_di(uno) / gs.UGUALI), [])
        presenti = set(nomi)
        insieme = {}
        for gruppo in gruppi:
            if not isinstance(gruppo, list):
                continue
            dentro = sorted(n for n in gruppo if n in presenti)
            if len(dentro) > 1:
                for nome in dentro:
                    insieme[nome] = UNITI.join(dentro)
        return sorted({insieme.get(nome, nome) for nome in nomi})

    def _file_della(self, uno: dict, domanda: str, nome: str) -> Path:
        base, volti = nome.split(UNITI)[0].split("+")
        if domanda == INTERA:
            return self._posto(gs.file_fatto(self.cartella_di(uno), base, volti))
        return self._posto(gs.file_volto(self.cartella_di(uno), base, volti))

    def _per_la_pagina(self, uno: dict) -> dict:
        fatte = self._fatte_di(uno)
        guasti = gs.leggi_json(self._posto(self.cartella_di(uno) / gs.GUASTI), {})
        return {"id": uno["id"], "nome": uno["nome"], "arrivo": uno.get("arrivo"),
                "larghezza": uno["larghezza"], "altezza": uno["altezza"],
                "nell_archivio": bool(uno.get("nell_archivio")),
                "con_riferimenti": any(p.get("riferimenti") for p in uno.get("persone") or []),
                "fatte": {domanda: len(nomi) for domanda, nomi in fatte.items()},
                "da_fare": {domanda: len(self.concorrenti(domanda)) for domanda in self.DOMANDE},
                "senza_volto": gs.leggi_json(
                    self._posto(self.cartella_di(uno) / gs.RIQUADRO), [0]) is None,
                "non_riusciti": sorted(guasti)}

    def come_va(self) -> dict:
        return {"foto": [self._per_la_pagina(uno) for uno in self._stato()["foto"]],
                "voto": self.a_che_punto()}

    def voto(self) -> dict:
        dati = self._leggi(VOTO)
        return {"lettere": dict(dati.get("lettere") or {}), "voti": dict(dati.get("voti") or {}),
                "ricordi": dict(dati.get("ricordi") or {})}

    def _salva_il_voto(self, dati: dict) -> None:
        self._scrivi(self.cartella / VOTO, dati)

    def _pronte(self) -> list[tuple[dict, str, list[str]]]:
        pronte = []
        for uno in self._stato()["foto"]:
            fatte = self._fatte_di(uno)
            for domanda in self.DOMANDE:
                nomi = self._da_votare(uno, domanda, fatte[domanda])
                if len(nomi) >= 2:
                    pronte.append((uno, domanda, nomi))
        return pronte

    def _lettere(self) -> dict:
        with self._serratura:
            voto = self.voto()
            cambiato = False
            for uno, domanda, nomi in self._pronte():
                chiave = chiave_di(uno["id"], domanda)
                vecchie = voto["lettere"].get(chiave, {})
                if sorted(vecchie.values()) == sorted(nomi):
                    pass
                elif chiave not in voto["voti"]:
                    voto["lettere"][chiave] = lettere_di(chiave, nomi)
                    cambiato = True
                elif (not risposta_di(voto["voti"][chiave])["fatta"]
                      and _sciolti(vecchie.values()) <= _sciolti(nomi)):
                    ricordo = _ricordo_dei_volti(vecchie, voto["voti"].pop(chiave),
                                                 voto["ricordi"].pop(chiave, None), {}, ())
                    if ricordo:
                        voto["ricordi"][chiave] = ricordo
                    voto["lettere"][chiave] = lettere_di(chiave, nomi)
                    cambiato = True
                ricordo = voto["ricordi"].get(chiave)
                if not isinstance(ricordo, dict) or (
                        chiave in voto["voti"] and risposta_di(voto["voti"][chiave])["fatta"]):
                    continue
                livelli, attesa = _dal_ricordo(ricordo, voto["lettere"][chiave],
                                               lambda nome, uno=uno: self._impronta_di(uno, nome))
                gia = risposta_di(voto["voti"].get(chiave))["livelli"]
                for lettera, livello in livelli.items():
                    _piu_alto(gia, lettera, livello)
                voto["voti"][chiave] = {"livelli": gia, "fatta": False}
                if attesa:
                    voto["ricordi"][chiave] = attesa
                else:
                    voto["ricordi"].pop(chiave)
                cambiato = True
            if cambiato:
                self._salva_il_voto(voto)
            return voto

    def a_che_punto(self) -> dict:
        voto = self._lettere()
        return {"domande": len(voto["lettere"]), "votate": _quante_fatte(voto)}

    def domande(self) -> list[dict]:
        voto = self._lettere()
        nomi = {int(uno["id"]): uno["nome"] for uno in self._stato()["foto"]}
        svelate = bool(voto["lettere"]) and _quante_fatte(voto) == len(voto["lettere"])
        elenco = []
        for chiave, lettere in voto["lettere"].items():
            foto_id, domanda = chiave.split("|")
            elenco.append({"foto_id": int(foto_id), "nome": nomi.get(int(foto_id), ""),
                           "domanda": domanda, "lettere": sorted(lettere),
                           "motori": ({lettera: str(uniti).split(UNITI)
                                       for lettera, uniti in lettere.items()}
                                      if svelate else None),
                           **risposta_di(voto["voti"].get(chiave)),
                           "riquadro": (self._riquadro(int(foto_id)) if domanda == VOLTO
                                        else None)})
        elenco.sort(key=lambda d: (d["foto_id"], self.DOMANDE.index(d["domanda"])))
        return elenco

    def segna(self, foto_id: int, domanda: str, lettera: str, livello: str | None) -> dict:
        if livello is not None and livello not in LIVELLI:
            raise ErroreOfficina("Livello sconosciuto.", codice="gara_motori_livello")
        with self._serratura:
            voto = self.voto()
            chiave = chiave_di(foto_id, domanda)
            if lettera != ORIGINALE and lettera not in voto["lettere"].get(chiave, {}):
                raise ErroreOfficina("Questa lettera non c'è.", codice="gara_motori_lettera")
            if chiave not in voto["lettere"]:
                raise ErroreOfficina("Questa domanda non c'è.", codice="gara_motori_lettera")
            risposta = risposta_di(voto["voti"].get(chiave))
            if livello is None:
                risposta["livelli"].pop(lettera, None)
            else:
                risposta["livelli"][lettera] = livello
            voto["voti"][chiave] = risposta
            self._salva_il_voto(voto)
            return {"domande": len(voto["lettere"]), "votate": _quante_fatte(voto), **risposta}

    def finisci(self, foto_id: int, domanda: str, fatta: bool = True) -> dict:
        with self._serratura:
            voto = self.voto()
            chiave = chiave_di(foto_id, domanda)
            if chiave not in voto["lettere"]:
                raise ErroreOfficina("Questa domanda non c'è.", codice="gara_motori_lettera")
            risposta = risposta_di(voto["voti"].get(chiave))
            risposta["fatta"] = bool(fatta)
            voto["voti"][chiave] = risposta
            self._salva_il_voto(voto)
            return {"domande": len(voto["lettere"]), "votate": _quante_fatte(voto), **risposta}

    def _una(self, foto_id: int) -> dict | None:
        return next((uno for uno in self._stato()["foto"]
                     if int(uno["id"]) == int(foto_id)), None)

    def _riquadro(self, foto_id: int) -> list[float] | None:
        uno = self._una(foto_id)
        if uno is None:
            return None
        riquadro = gs.leggi_json(self._posto(self.cartella_di(uno) / gs.RIQUADRO), [])
        larghezza, altezza = uno.get("arrivo") or (uno["larghezza"], uno["altezza"])
        if len(riquadro) != 4 or not larghezza or not altezza:
            return None
        sinistra, sopra, destra, sotto = (float(v) for v in riquadro)
        return [sinistra / larghezza, sopra / altezza, destra / larghezza, sotto / altezza]

    def immagine(self, foto_id: int, domanda: str, lettera: str,
                 tutta: bool = False) -> Path | None:
        uno = self._una(foto_id)
        if uno is None or domanda not in self.DOMANDE:
            return None
        intera = domanda == INTERA or tutta
        if lettera == "originale":
            sorgente = (self.cartella / ORIGINALI / uno["file"] if intera
                        else gs.file_volto(self.cartella_di(uno), None, None))
        else:
            nome = self.voto()["lettere"].get(chiave_di(foto_id, domanda), {}).get(lettera)
            if nome is None:
                return None
            sorgente = (gs.file_fatto(self.cartella_di(uno), *nome.split(UNITI)[0].split("+"))
                        if intera
                        else self._file_della(uno, domanda, nome))
        sorgente = self._posto(sorgente)
        if not sorgente.is_file():
            return None
        quale = f"{domanda}-tutta" if tutta and domanda != INTERA else domanda
        verso = (self.cartella / VISTE / str(int(uno["id"]))
                 / f"{quale}-{sorgente.stem}-{GIRO_DELLE_VISTE}.jpg")
        verso = self._posto(verso)
        if not verso.is_file() or verso.stat().st_mtime < sorgente.stat().st_mtime:
            self._vista(uno, sorgente, Path(verso))
        return self._posto(Path(verso))

    def _vista(self, uno: dict, sorgente: Path, verso: Path) -> None:
        from PIL import Image, ImageOps

        from officina.miglioria import metadati

        icc = metadati.apri(self._posto(self.cartella / ORIGINALI / uno["file"])).metadati.icc
        with in_lettura(sorgente) as dentro, Image.open(dentro) as aperta:
            immagine = stampa.in_srgb(ImageOps.exif_transpose(aperta).convert("RGB"), icc)
        fuori = io.BytesIO()
        immagine.save(fuori, "JPEG", quality=QUALITA_VISTA, subsampling=0)
        cassetto.scrivi(self._dove, self.cartella, verso, fuori.getvalue())

    def conto(self) -> dict:
        voto = self.voto()
        votate = _quante_fatte(voto)
        finita = bool(voto["lettere"]) and votate == len(voto["lettere"])
        return {"finita": finita, "votate": votate, "domande": len(voto["lettere"]),
                "classifiche": ({domanda: self._classifica(voto, domanda) for domanda in self.DOMANDE}
                                if finita else None),
                "sorprese": ({domanda: self._sorprese(voto, domanda) for domanda in self.DOMANDE}
                             if finita else None)}

    @staticmethod
    def _risposte(voto: dict, domanda: str):
        for chiave, lettere in voto["lettere"].items():
            if chiave.split("|")[1] != domanda:
                continue
            risposta = risposta_di(voto["voti"].get(chiave))
            if risposta["fatta"]:
                yield {ORIGINALE: ORIGINALE, **lettere}, risposta["livelli"]

    def _classifica(self, voto: dict, domanda: str) -> list[dict]:
        righe = {nome: {"nome": nome, "punti": 0, "migliore": 0, "buona": 0, "decente": 0,
                        "niente": 0, "domande": 0}
                 for nome in [ORIGINALE, *self.concorrenti(domanda)]}
        for lettere, livelli in self._risposte(voto, domanda):
            for lettera, uniti in lettere.items():
                for nome in uniti.split(UNITI):
                    if nome not in righe:
                        continue
                    riga = righe[nome]
                    riga["domande"] += 1
                    livello = livelli.get(lettera)
                    if livello is None:
                        riga["niente"] += 1
                    else:
                        riga[livello] += 1
                        riga["punti"] += LIVELLI[livello]
        return sorted(righe.values(), key=lambda c: (-c["punti"], -c["migliore"], -c["buona"],
                                                     -c["decente"], c["nome"]))

    def _sorprese(self, voto: dict, domanda: str) -> dict:
        nessuna = meglio = 0
        for lettere, livelli in self._risposte(voto, domanda):
            versioni = [LIVELLI.get(livelli.get(lettera), 0) for lettera in lettere
                        if lettera != ORIGINALE]
            if not any(versioni):
                nessuna += 1
            if LIVELLI.get(livelli.get(ORIGINALE), 0) > max(versioni, default=0):
                meglio += 1
        return {"nessuna_decente": nessuna, "originale_meglio": meglio}

    def _impronta_di(self, uno: dict, nome: str) -> str | None:
        base, _, volti = nome.partition("+")
        if not volti:
            return None
        posto = self._posto(gs.file_fatto(self.cartella_di(uno), base, volti))
        return gs.impronta_del_file(posto) if posto.is_file() else None

    def _programma(self) -> tuple[object, object]:
        try:
            from officina.programma import aggiornamenti

            versione = (aggiornamenti.versione_attuale(), aggiornamenti.canale_attuale())
        except (OSError, ValueError, ImportError):
            versione = None
        try:
            from officina.programma import librerie

            nome = librerie.nome_della_scheda_scritta()
        except (OSError, ValueError, ImportError):
            nome = None
        return versione, nome

    def resoconto(self) -> str:
        versione, nome = self._programma()
        righe = [f"{self.TITOLO} · dettagli tecnici",
                 ("(niente nomi di foto, di persone o di cartelle: "
                  "solo numeri e pezzi del programma)"),
                 "Versione: " + (f"{rs.versione(versione[0])} · {rs.parola(versione[1])}"
                                 if versione else "-"),
                 f"Scheda: {rs.scheda(nome)}",
                 f"Intensità della scheda: {rs.parola(self.archivio.impostazione('intensita_scheda'))}"]
        voto = self.a_che_punto()
        righe.append(f"Voto: {rs.parola(voto['domande'])} domande, {rs.parola(voto['votate'])} votate")
        righe.extend(self._resoconto_del_voto())
        for posto, uno in enumerate(self._stato()["foto"], start=1):
            righe.extend(self._resoconto_di(posto, uno))
        diario = gs.leggi_json(self.cartella / DIARIO, [])
        righe.append("Diario:" if diario else "Diario: vuoto")
        for voce in diario:
            righe.extend(rs.voce(voce))
        return "\n".join(righe)

    def _resoconto_del_voto(self) -> list[str]:
        conto = self.conto()
        if not conto["finita"]:
            return []
        righe = []
        for domanda in self.DOMANDE:
            sorprese = conto["sorprese"][domanda]
            righe.append(f"Classifica {domanda}: nessuna decente {sorprese['nessuna_decente']}"
                         f" · originale meglio di tutte {sorprese['originale_meglio']}")
            righe.extend(f"  {c['nome']}: {c['punti']} punti · migliore {c['migliore']}"
                         f" · buona {c['buona']} · decente {c['decente']}"
                         f" · niente {c['niente']} · su {c['domande']}"
                         for c in conto["classifiche"][domanda])
        return righe

    def _resoconto_di(self, posto: int, uno: dict) -> list[str]:
        pagina = self._per_la_pagina(uno)
        persone = [p for p in uno.get("persone") or [] if isinstance(p, dict)]
        fatte, da_fare = pagina["fatte"], pagina["da_fare"]
        testa = " · ".join([
            (f"Foto {posto}: {rs.misura([uno.get('larghezza'), uno.get('altezza')])}"
             f" → {rs.misura(uno.get('arrivo'))}"),
            f"tetto {rs.parola(uno.get('tetto'))}",
            f"nell'archivio {rs.parola(pagina['nell_archivio'])}",
            f"persone {len(persone)} (con riferimenti {sum(1 for p in persone if p.get('riferimenti'))})",
            f"senza volto {rs.parola(pagina['senza_volto'])}",
            f"intera {fatte[INTERA]}/{da_fare[INTERA]}",
            f"volti {fatte[VOLTO]}/{da_fare[VOLTO]}"])
        righe = [testa]
        guasti = gs.leggi_json(self._posto(self.cartella_di(uno) / gs.GUASTI), {})
        passi = gs.leggi_json(self._posto(self.cartella_di(uno) / gs.PASSI), {})
        for chi in sorted(guasti):
            righe.append(f"  non riuscito {rs.parola(chi)}: {rs.parola(guasti[chi])}")
            righe.extend(rs.passi(passi.get(chi), "    "))
        for chi in sorted(k for k in passi if k not in guasti and "-tentativo-" in str(k)):
            righe.append(f"  tentativo andato male {rs.parola(chi)}:")
            righe.extend(rs.passi(passi.get(chi), "    "))
        tempi = gs.leggi_json(self._posto(self.cartella_di(uno) / gs.TEMPI), {})
        if tempi:
            righe.append(f"  secondi: {rs.numeri(dict(sorted(tempi.items())))}")
        differenze = gs.leggi_json(self._posto(self.cartella_di(uno) / gs.DIFFERENZE), {})
        if differenze:
            righe.append("  volti diversi da quello senza ritocco: "
                         f"{rs.numeri(dict(sorted(differenze.items())))}")
        uguali = gs.leggi_json(self._posto(self.cartella_di(uno) / gs.UGUALI), [])
        if uguali:
            righe.append("  volti identici, uniti in una lettera: "
                         + " · ".join(UNITI.join(g) for g in uguali if isinstance(g, list)))
        for chi, volte in sorted(gs.leggi_json(
                self._posto(self.cartella_di(uno) / gs.SCHEDA), {}).items()):
            for numeri in volte if isinstance(volte, list) else []:
                righe.append(f"  scheda {rs.parola(chi)}: {rs.numeri(numeri)}")
        in_corso = gs.leggi_json(self._posto(self.cartella_di(uno) / gs.IN_CORSO), {})
        if in_corso:
            chi = in_corso.pop("chi", None)
            righe.append(f"  mentre lavorava {rs.parola(chi)}: {rs.numeri(in_corso)}")
        return righe



__all__ = ["DOMANDE", "INTERA", "LIVELLI", "ORIGINALE", "VOLTO", "GaraMotori",
           "concorrenti", "lettere_di", "risposta_di"]
