from __future__ import annotations

import hashlib
import os
import random
import shutil
import time
from pathlib import Path
from typing import Callable

from officina.errori import ErroreOfficina
from officina.miglioria import gara_motori_resoconto as rs
from officina.miglioria import gara_motori_stanza as gs
from officina.miglioria import stampa

COSA = "gara_motori"
CARTELLA = "gara-motori"
MODULO = "officina.miglioria.gara_motori_stanza"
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
GIRO_DEI_VOLTI = 3
SEGNO_DEI_VOLTI = "giro_volti.json"
LIVELLI = {"migliore": 3, "buona": 2, "decente": 1}
QUALITA_VISTA = 95
GIRO_DELLE_VISTE = 2
MASSIMO = 15
SENZA_MOTORI = ("Per la gara dei motori servono SeedVR2 e LucidFlux pronti: preparali "
                "nelle Impostazioni del miglioramento. Il 3B e Kandinsky si scaricano da soli.")
GIRI = ({"motori": list(gs.PRIMA_DI_KANDINSKY)}, {"motori": list(gs.SOLO_KANDINSKY)},
        {"fase": "volti"})


def _con_riferimenti(persone) -> list:
    return sorted((int(p.get("persona_id") or 0), bool(p.get("riferimenti")))
                  for p in persone or [] if isinstance(p, dict))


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


class GaraMotori(stampa.Stampa):

    def __init__(self, archivio, cartella: Path | None = None,
                 lancia: Callable[[dict, Callable], dict] | None = None, turno=None,
                 pronta: Callable[[], bool] | None = None, sosta=None):
        super().__init__(archivio, Path(cartella or Path(archivio.dove.modelli) / CARTELLA),
                         lancia, turno, pronta or self._motori_pronti, sosta)
        from officina.web.lavori import Lavoro

        self.lavoro = Lavoro(COSA, scheda=True, avvisa=True)

    def _motori_pronti(self) -> bool:
        from officina.miglioria import lucidflux_pesi, preparazione

        modelli = Path(self.archivio.dove.modelli)
        return bool(preparazione.e_pronto(modelli) and lucidflux_pesi.e_in_casa(modelli))

    def _scarica_i_mancanti(self) -> None:
        from officina.miglioria import kandinsky_pesi, seedvr2

        modelli = Path(self.archivio.dove.modelli)
        if not seedvr2.e_in_casa_3b(modelli):
            self.lavoro.di("scarico SeedVR2 3B, circa 7 GB, una volta sola")
            seedvr2.scarica_il_3b(modelli, al_passo=self.lavoro.di,
                                  a_che_punto=self.lavoro.a_che_punto)
            self.lavoro.senza_numeri()
        if not kandinsky_pesi.e_in_casa(modelli):
            self.lavoro.di("scarico Kandinsky, circa 4 GB, una volta sola")
            kandinsky_pesi.scarica(modelli, al_passo=self.lavoro.di,
                                   a_che_punto=self.lavoro.a_che_punto)
            self.lavoro.senza_numeri()

    def _lancia_la_stanza(self, lavoro: dict, al_passo: Callable[[int, int], None]) -> dict:
        from officina.miglioria.lavoro import lancia_la_stanza

        return lancia_la_stanza(lavoro, al_passo, self._ricorda, MODULO,
                                al_dentro=self._al_dentro)

    def _al_dentro(self, dentro: dict) -> None:
        from officina.miglioria import gara_stima

        chiave = str(dentro.get("chiave") or "")
        self.lavoro.numeri["dentro"] = {
            "chi": gara_stima.NOMI.get(chiave, chiave), "chiave": chiave,
            "foto_id": dentro.get("foto_id"), "foto": int(dentro.get("foto") or 0),
            "di": int(dentro.get("di") or 0), "da": time.time(), "quota": 0.0,
            **({"pezzi_da": int(dentro["pezzi_da"])} if "pezzi_da" in dentro else {})}

    def _pezzi_per_la_stima(self) -> list:
        from officina.miglioria import gara_stima
        from officina.miglioria import misura as misure

        pezzi = []
        for uno in self._stato()["foto"]:
            if not uno.get("arrivo"):
                continue
            cartella = self.cartella_di(uno)
            tempi = gs.leggi_json(cartella / gs.TEMPI, {})
            guasti = gs.leggi_json(cartella / gs.GUASTI, {})
            arrivo = (int(uno["arrivo"][0]), int(uno["arrivo"][1]))
            grande = arrivo[0] * arrivo[1]
            prima = misure.di_lucidflux(int(uno["larghezza"]), int(uno["altezza"]),
                                        uno.get("tetto"))
            mezzo = gs.file_base(cartella, gs.MEZZO_LUCIDFLUX).is_file()
            finita = gs.file_base(cartella, gs.LUCIDFLUX).is_file()
            lavori = [(gs.MEZZO_LUCIDFLUX, prima[0] * prima[1], mezzo or finita,
                       gs.LUCIDFLUX)]
            if sorted(prima) != sorted(arrivo):
                lavori.append((gs.LUCIDFLUX, grande, finita, gs.SETTE))
            for nome in (gs.SETTE, gs.TRE, gs.KANDINSKY):
                lavori.append((nome, grande, gs.file_base(cartella, nome).is_file(), nome))
            for chiave, quanto, fatto, motore in lavori:
                if motore in guasti and not fatto:
                    continue
                pezzi.append(gara_stima.Pezzo(int(uno["id"]), chiave, quanto, fatto,
                                              tempi.get(chiave)))
            basi = [base for base in gs.BASI if base not in guasti]
            for volti, chiave in zip(gs.VOLTI, gara_stima.VOLTI, strict=True):
                if volti in guasti:
                    continue
                fatti = sum(gs.file_fatto(cartella, base, volti).is_file() for base in basi)
                pezzi.append(gara_stima.Pezzo(int(uno["id"]), chiave, fatti, True,
                                              tempi.get(chiave)))
                pezzi.append(gara_stima.Pezzo(int(uno["id"]), chiave, len(basi) - fatti, False))
        return pezzi

    def _stima(self) -> dict | None:
        from officina.miglioria import gara_stima

        try:
            pezzi = self._pezzi_per_la_stima()
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return None
        return gara_stima.stima(pezzi, self.lavoro.numeri.get("dentro"), time.time())

    def _stato(self) -> dict:
        dati = self._leggi(STATO)
        foto = [uno for uno in dati.get("foto") or [] if isinstance(uno, dict)]
        return {"foto": foto, "prossimo": int(dati.get("prossimo") or 1)}

    def _leggi(self, nome: str) -> dict:
        try:
            return gs.leggi_json_severo(self.cartella / nome, {})
        except (OSError, ValueError, TypeError) as guasto:
            raise ErroreOfficina("Non riesco a leggere i dati della gara: non li tocco. "
                                 "Riprova tra poco.", codice="gara_motori_illeggibile") from guasto

    def cartella_di(self, uno: dict) -> Path:
        return self.cartella / FATTE / str(int(uno["id"]))

    def _tetto(self) -> str:
        from officina.miglioria import misura

        return misura.dall_archivio(self.archivio)

    def _persone(self, posto: Path) -> tuple[list, bool]:
        from officina.archivio.database import uno as una_riga
        from officina.importazione import impronta
        from officina.miglioria import persone

        sua = impronta.del_file(posto)
        try:
            with self.archivio.lettura() as connessione:
                riga = una_riga(connessione, "SELECT id FROM file_media WHERE impronta = ?",
                                sua)
                if riga is None:
                    return [], False
                return persone.nella_foto(connessione, int(riga["id"])), True
        except ErroreOfficina:
            return [], False

    def aggiungi_scatti(self, scatti: list[int]) -> dict:
        from officina.modello import file_media
        from officina.sicuro.dall_archivio import per_av

        aggiunte, sbagliate = 0, []
        for scatto_id in dict.fromkeys(int(s) for s in scatti):
            if any(uno.get("scatto") == scatto_id for uno in self._stato()["foto"]):
                continue
            with self.archivio.lettura() as connessione:
                righe = file_media.di_scatto(connessione, scatto_id)
                principale = next((r for r in righe if r["ruolo"] == "principale"),
                                  righe[0] if righe else None)
                if principale is None:
                    sbagliate.append("Uno scatto scelto non c'è più.")
                    continue
                percorsi = file_media.percorsi_di(connessione, principale["id"])
                nome = (percorsi[0]["nome"] if percorsi and percorsi[0]["nome"]
                        else f"scatto-{scatto_id}")
                if principale["genere"] != "immagine":
                    sbagliate.append(f"«{nome}» è un video: la gara è solo per le foto.")
                    continue
                letto = file_media.percorso_migliore(connessione, principale["id"],
                                                     anche_dall_archivio=True)
            if letto is None or getattr(letto, "diversa", False):
                sbagliate.append(f"«{nome}»: l'originale non si trova, né sul disco né "
                                 "nell'Archivio sicuro.")
                continue
            try:
                with per_av(letto) as posto, open(posto, "rb") as dentro:
                    self.aggiungi(nome, dentro, scatto=scatto_id)
                aggiunte += 1
            except ErroreOfficina as errore:
                sbagliate.append(errore.messaggio)
                if errore.codice == "gara_motori_piena":
                    break
            except OSError:
                sbagliate.append(f"«{nome}»: non sono riuscito a leggere l'originale.")
        return {"aggiunte": aggiunte, "sbagliate": sbagliate}

    def aggiungi(self, nome: str, contenuto, scatto: int | None = None) -> dict:
        from officina.miglioria import metadati, misura

        with self._serratura:
            stato = self._stato()
            if len(stato["foto"]) >= MASSIMO:
                raise ErroreOfficina(f"La gara tiene al massimo {MASSIMO} foto.",
                                     codice="gara_motori_piena")
            numero = stato["prossimo"]
            pulito = stampa.nome_pulito(nome)
            file = f"{numero}-{pulito}"
            dove = self.cartella / ORIGINALI / file
            dove.parent.mkdir(parents=True, exist_ok=True)
            provvisorio = dove.with_name(dove.name + ".in-corso")
            with open(provvisorio, "wb") as fuori:
                shutil.copyfileobj(contenuto, fuori, 2 ** 20)
            try:
                aperta = metadati.apri(provvisorio)
            except Exception as guasto:
                provvisorio.unlink(missing_ok=True)
                raise ErroreOfficina(f"«{pulito}» non si apre come foto.",
                                     codice="gara_motori_non_foto") from guasto
            os.replace(provvisorio, dove)
            larghezza, altezza = aperta.immagine.size
            tetto = self._tetto()
            arrivo = (None if misura.e_gia_grande(larghezza, altezza, tetto)
                      else misura.di_arrivo(larghezza, altezza, tetto=tetto))
            chi, nell_archivio = self._persone(dove)
            uno = {"id": numero, "nome": pulito, "file": file,
                   "larghezza": larghezza, "altezza": altezza, "tetto": tetto,
                   "arrivo": list(arrivo) if arrivo else None, "persone": chi,
                   "nell_archivio": nell_archivio}
            if scatto is not None:
                uno["scatto"] = int(scatto)
            stato["foto"].append(uno)
            stato["prossimo"] = numero + 1
            self._salva(stato)
            return self._per_la_pagina(uno)

    def togli(self, foto_id: int) -> None:
        if self.lavoro.sta_lavorando:
            raise ErroreOfficina("Aspetta che il lavoro finisca o fermalo.",
                                 codice="gara_motori_al_lavoro")
        with self._serratura:
            stato = self._stato()
            restano = []
            for uno in stato["foto"]:
                if int(uno["id"]) == int(foto_id):
                    (self.cartella / ORIGINALI / uno["file"]).unlink(missing_ok=True)
                    shutil.rmtree(self.cartella_di(uno), ignore_errors=True)
                    shutil.rmtree(self.cartella / VISTE / str(int(uno["id"])),
                                  ignore_errors=True)
                else:
                    restano.append(uno)
            stato["foto"] = restano
            self._salva(stato)
            voto = self.voto()
            for domanda in DOMANDE:
                chiave = chiave_di(foto_id, domanda)
                voto["lettere"].pop(chiave, None)
                voto["voti"].pop(chiave, None)
                voto["ricordi"].pop(chiave, None)
            self._salva_il_voto(voto)

    def svuota(self) -> None:
        if self.lavoro.sta_lavorando:
            raise ErroreOfficina("Aspetta che il lavoro finisca o fermalo.",
                                 codice="gara_motori_al_lavoro")
        with self._serratura:
            shutil.rmtree(self.cartella, ignore_errors=True)

    def _fatte_di(self, uno: dict) -> dict:
        return {domanda: [nome for nome in concorrenti(domanda)
                          if self._file_della(uno, domanda, nome).is_file()]
                for domanda in DOMANDE}

    def _da_votare(self, uno: dict, domanda: str, nomi: list[str]) -> list[str]:
        if domanda != VOLTO:
            return nomi
        gruppi = gs.leggi_json(self.cartella_di(uno) / gs.UGUALI, [])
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
            return gs.file_fatto(self.cartella_di(uno), base, volti)
        return gs.file_volto(self.cartella_di(uno), base, volti)

    def _per_la_pagina(self, uno: dict) -> dict:
        fatte = self._fatte_di(uno)
        guasti = gs.leggi_json(self.cartella_di(uno) / gs.GUASTI, {})
        return {"id": uno["id"], "nome": uno["nome"], "arrivo": uno.get("arrivo"),
                "larghezza": uno["larghezza"], "altezza": uno["altezza"],
                "nell_archivio": bool(uno.get("nell_archivio")),
                "con_riferimenti": any(p.get("riferimenti") for p in uno.get("persone") or []),
                "fatte": {domanda: len(nomi) for domanda, nomi in fatte.items()},
                "da_fare": {domanda: len(concorrenti(domanda)) for domanda in DOMANDE},
                "senza_volto": gs.leggi_json(self.cartella_di(uno) / gs.RIQUADRO, [0]) is None,
                "non_riusciti": sorted(guasti)}

    def come_va(self) -> dict:
        stato = self.lavoro.come_va()
        stato["foto"] = [self._per_la_pagina(uno) for uno in self._stato()["foto"]]
        stato["pronta"] = bool(self._pronta())
        stato["voto"] = self.a_che_punto()
        if stato.get("sta_lavorando") and not stato.get("in_pausa") and isinstance(
                stato.get("dentro"), dict):
            stima = self._stima()
            if stima is not None:
                stato["manca"] = stima["manca"]
                stato["manca_almeno"] = stima["ignoti"]
                if "tutto" in stima:
                    stato["tutto"] = stima["tutto"]
        return stato

    def voto(self) -> dict:
        dati = self._leggi(VOTO)
        return {"lettere": dict(dati.get("lettere") or {}), "voti": dict(dati.get("voti") or {}),
                "ricordi": dict(dati.get("ricordi") or {})}

    def _salva_il_voto(self, dati: dict) -> None:
        self.cartella.mkdir(parents=True, exist_ok=True)
        stampa._scrivi_json(self.cartella / VOTO, dati)

    def _pronte(self) -> list[tuple[dict, str, list[str]]]:
        pronte = []
        for uno in self._stato()["foto"]:
            fatte = self._fatte_di(uno)
            for domanda in DOMANDE:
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
                if self.lavoro.sta_lavorando:
                    continue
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
        elenco = []
        for chiave, lettere in voto["lettere"].items():
            foto_id, domanda = chiave.split("|")
            elenco.append({"foto_id": int(foto_id), "nome": nomi.get(int(foto_id), ""),
                           "domanda": domanda, "lettere": sorted(lettere),
                           **risposta_di(voto["voti"].get(chiave)),
                           "riquadro": (self._riquadro(int(foto_id)) if domanda == VOLTO
                                        else None)})
        elenco.sort(key=lambda d: (d["foto_id"], DOMANDE.index(d["domanda"])))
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
        riquadro = gs.leggi_json(self.cartella_di(uno) / gs.RIQUADRO, [])
        larghezza, altezza = uno.get("arrivo") or (uno["larghezza"], uno["altezza"])
        if len(riquadro) != 4 or not larghezza or not altezza:
            return None
        sinistra, sopra, destra, sotto = (float(v) for v in riquadro)
        return [sinistra / larghezza, sopra / altezza, destra / larghezza, sotto / altezza]

    def immagine(self, foto_id: int, domanda: str, lettera: str,
                 tutta: bool = False) -> Path | None:
        uno = self._una(foto_id)
        if uno is None or domanda not in DOMANDE:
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
        if not sorgente.is_file():
            return None
        quale = f"{domanda}-tutta" if tutta and domanda != INTERA else domanda
        verso = (self.cartella / VISTE / str(int(uno["id"]))
                 / f"{quale}-{sorgente.stem}-{GIRO_DELLE_VISTE}.jpg")
        if not verso.is_file() or verso.stat().st_mtime < sorgente.stat().st_mtime:
            self._vista(uno, sorgente, verso)
        return verso

    def _vista(self, uno: dict, sorgente: Path, verso: Path) -> None:
        from PIL import Image, ImageOps

        from officina.miglioria import metadati

        icc = metadati.apri(self.cartella / ORIGINALI / uno["file"]).metadati.icc
        with Image.open(sorgente) as aperta:
            immagine = stampa.in_srgb(ImageOps.exif_transpose(aperta).convert("RGB"), icc)
        verso.parent.mkdir(parents=True, exist_ok=True)
        provvisorio = verso.with_name(verso.name + ".nuovo")
        immagine.save(provvisorio, "JPEG", quality=QUALITA_VISTA, subsampling=0)
        os.replace(provvisorio, verso)

    def conto(self) -> dict:
        voto = self.voto()
        votate = _quante_fatte(voto)
        finita = bool(voto["lettere"]) and votate == len(voto["lettere"])
        return {"finita": finita, "votate": votate, "domande": len(voto["lettere"]),
                "classifiche": ({domanda: self._classifica(voto, domanda) for domanda in DOMANDE}
                                if finita else None),
                "sorprese": ({domanda: self._sorprese(voto, domanda) for domanda in DOMANDE}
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
                 for nome in [ORIGINALE, *concorrenti(domanda)]}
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

    def _annota(self, cosa: str, **campi) -> None:
        voce = {"ora": time.strftime("%d/%m %H:%M"), "cosa": cosa,
                **{chiave: valore for chiave, valore in campi.items() if valore is not None}}
        with self._serratura:
            diario = gs.leggi_json(self.cartella / DIARIO, [])
            diario = [*diario, voce][-QUANTE_VOCI:]
            self.cartella.mkdir(parents=True, exist_ok=True)
            stampa._scrivi_json(self.cartella / DIARIO, diario)

    def _corri(self, sosta) -> None:
        from officina import registro

        try:
            self._corri_dentro(sosta)
        except stampa.Fermata:
            self._annota("fermata")
            raise
        except Exception as errore:
            self._annota("guasto", codice=getattr(errore, "codice", None),
                         passi=registro.passi_del_guasto(errore))
            raise

    def _ripassa_le_persone(self) -> dict:
        with self._serratura:
            stato = self._stato()
            cambiate = []
            for uno in stato["foto"]:
                try:
                    chi, nell_archivio = self._persone(self.cartella / ORIGINALI / uno["file"])
                except OSError:
                    continue
                if _con_riferimenti(chi) != _con_riferimenti(uno.get("persone")):
                    cambiate.append(uno)
                uno["persone"], uno["nell_archivio"] = chi, nell_archivio
            self._salva(stato)
        for uno in cambiate:
            self._via_faceme(uno)
        for uno in stato["foto"]:
            segno = self.cartella_di(uno) / SEGNO_DEI_VOLTI
            if gs.leggi_json(segno, 0) != GIRO_DEI_VOLTI:
                self._via_i_ritocchi(uno)
                segno.parent.mkdir(parents=True, exist_ok=True)
                stampa._scrivi_json(segno, GIRO_DEI_VOLTI)
        return stato

    def _via_i_ritocchi(self, uno: dict) -> None:
        self._via_i_volti(uno, (gs.FACEME, gs.CODEFORMER))

    def _via_i_volti(self, uno: dict, rifatti: tuple[str, ...]) -> None:
        cartella = self.cartella_di(uno)
        misurate = cartella / gs.DIFFERENZE
        try:
            differenze = gs.leggi_json_severo(misurate, {}) if misurate.exists() else None
        except (ValueError, TypeError):
            differenze = None
        self._ricorda_i_volti(uno, differenze, rifatti)
        for base in gs.BASI:
            for volti in rifatti:
                gs.file_fatto(cartella, base, volti).unlink(missing_ok=True)
                gs.file_volto(cartella, base, volti).unlink(missing_ok=True)
        misurate.unlink(missing_ok=True)
        (cartella / gs.UGUALI).unlink(missing_ok=True)

    def _impronta_di(self, uno: dict, nome: str) -> str | None:
        base, _, volti = nome.partition("+")
        if not volti:
            return None
        posto = gs.file_fatto(self.cartella_di(uno), base, volti)
        return gs._impronta_del_file(posto) if posto.is_file() else None

    def _ricorda_i_volti(self, uno: dict, differenze: dict | None, rifatti: tuple[str, ...]) -> None:
        impronte = {}
        for base in gs.BASI:
            for volti in rifatti:
                nome = gs.nome_di(base, volti)
                impronte[nome] = self._impronta_di(uno, nome)
        with self._serratura:
            voto = self.voto()
            chiave = chiave_di(uno["id"], VOLTO)
            ricordo = _ricordo_dei_volti(voto["lettere"].pop(chiave, {}),
                                         voto["voti"].pop(chiave, None),
                                         voto["ricordi"].pop(chiave, None), differenze, rifatti,
                                         impronte)
            if ricordo:
                voto["ricordi"][chiave] = ricordo
            self._salva_il_voto(voto)

    def _via_faceme(self, uno: dict) -> None:
        self._via_i_volti(uno, (gs.FACEME,))

    def _corri_dentro(self, sosta) -> None:
        stato = self._ripassa_le_persone()
        foto = []
        for uno in stato["foto"]:
            if not uno.get("arrivo"):
                continue
            cartella = self.cartella_di(uno)
            cartella.mkdir(parents=True, exist_ok=True)
            (cartella / gs.GUASTI).unlink(missing_ok=True)
            (cartella / gs.PASSI).unlink(missing_ok=True)
            (cartella / gs.SCHEDA).unlink(missing_ok=True)
            (cartella / gs.IN_CORSO).unlink(missing_ok=True)
            foto.append({"id": uno["id"], "cartella": str(cartella),
                         "originale": str(self.cartella / ORIGINALI / uno["file"]),
                         "larghezza": uno["arrivo"][0], "altezza": uno["arrivo"][1],
                         "tetto": uno.get("tetto"), "persone": uno.get("persone") or []})
        if not foto:
            self.lavoro.di("niente da fare: aggiungi delle foto")
            return
        intensita = int(self.archivio.impostazione("intensita_scheda") or 100)
        self._annota("partita", foto=len(foto), intensita=intensita)
        self._scarica_i_mancanti()
        self.lavoro.di("metto in pausa gli altri lavori dell'IA")
        sosta.subito()
        self._prendi_la_scheda()
        from officina.miglioria.lavoro import RAM_POCA, a_parole, percorsi_della_stanza

        base = {"foto": foto,
                "intensita": intensita,
                "opzioni": {"cartella_modelli": str(self.archivio.dove.modelli)},
                "percorsi": percorsi_della_stanza()}
        partito = time.monotonic()
        detti = ("SeedVR2 7B, il 3B e LucidFlux su tutte le foto",
                 "Kandinsky su tutte le foto, nel suo spazio a parte",
                 "i volti con FaceMe e CodeFormer, la pelle e i ritagli")
        self.lavoro.fasi(**{f"giro{numero}": 1 for numero in range(len(GIRI))})
        for numero, (giro, detto) in enumerate(zip(GIRI, detti, strict=True)):
            self.lavoro.fase(f"giro{numero}")
            self.lavoro.numeri.pop("dentro", None)
            self.lavoro.di(detto)
            inizio = time.monotonic()
            esito = self._lancia({**base, **giro}, self._al_passo)
            if esito.get("guasto") == RAM_POCA and not self._fermati.is_set():
                self.lavoro.di("la RAM non basta: riprendo da dove ero con una parte dei pesi sul disco")
                base["opzioni"]["disco"] = True
                esito = self._lancia({**base, **giro}, self._al_passo)
            minuti = round((time.monotonic() - inizio) / 60, 1)
            if self._fermati.is_set():
                self._annota("giro", numero=numero + 1, minuti=minuti, fermato_da_te=True)
                raise stampa.Fermata()
            self._annota("giro", numero=numero + 1, minuti=minuti,
                         **{chiave: esito[chiave] for chiave in ("guasto", "uscita", "tipo", "dove", "riga", "passi")
                            if chiave in esito})
            if "guasto" in esito:
                spiegato = str(esito.get("spiegazione") or "") or a_parole(str(esito["guasto"]))
                self.lavoro.di(f"questo giro si è fermato: {spiegato or esito['guasto']}")
        ore = (time.monotonic() - partito) / 3600
        self._annota("finita", ore=round(ore, 2))
        self.lavoro.di(f"finito in {ore:.1f} ore: ora puoi votare")

    def _al_passo(self, fatti: int, totale: int) -> None:
        if self._fermati.is_set():
            return
        self.lavoro.a_che_punto_a_pezzi(fatti, totale)
        dentro = self.lavoro.numeri.get("dentro")
        if isinstance(dentro, dict) and "pezzi_da" in dentro:
            dentro["quota"] = max(0.0, min(1.0, (fatti - dentro["pezzi_da"]) / gs.PEZZI_PER_FOTO))

    def _motori_in_casa(self) -> dict:
        from officina.miglioria import (
            kandinsky_pesi,
            lucidflux_pesi,
            preparazione,
            seedvr2,
        )

        modelli = Path(self.archivio.dove.modelli)
        prove = {"SeedVR2 7B": lambda: preparazione.e_pronto(modelli),
                 "SeedVR2 3B": lambda: seedvr2.e_in_casa_3b(modelli),
                 "LucidFlux": lambda: lucidflux_pesi.e_in_casa(modelli),
                 "Kandinsky": lambda: kandinsky_pesi.e_in_casa(modelli)}
        esiti = {}
        for nome, prova in prove.items():
            try:
                esiti[nome] = bool(prova())
            except (OSError, ValueError, ImportError, ErroreOfficina) as errore:
                esiti[nome] = type(errore).__name__
        return esiti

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
        lavoro = self.lavoro.come_va()
        righe = ["Gara dei motori · dettagli tecnici",
                 ("(niente nomi di foto, di persone o di cartelle: "
                  "solo numeri e pezzi del programma)"),
                 "Versione: " + (f"{rs.versione(versione[0])} · {rs.parola(versione[1])}"
                                 if versione else "-"),
                 f"Scheda: {rs.scheda(nome)}",
                 f"Intensità della scheda: {rs.parola(self.archivio.impostazione('intensita_scheda'))}",
                 "Motori: " + " · ".join(f"{chiave} {rs.parola(valore)}"
                                         for chiave, valore in self._motori_in_casa().items()),
                 f"Pronta: {rs.parola(bool(self._pronta()))}",
                 (f"Al lavoro: {rs.parola(bool(lavoro.get('sta_lavorando')))}"
                  f" · a che punto {rs.parola(lavoro.get('tutto'))}"
                  f" · fermata per un guasto {rs.parola(bool(lavoro.get('guasto')))}")]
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
        for domanda in DOMANDE:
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
        guasti = gs.leggi_json(self.cartella_di(uno) / gs.GUASTI, {})
        passi = gs.leggi_json(self.cartella_di(uno) / gs.PASSI, {})
        for chi in sorted(guasti):
            righe.append(f"  non riuscito {rs.parola(chi)}: {rs.parola(guasti[chi])}")
            righe.extend(rs.passi(passi.get(chi), "    "))
        for chi in sorted(k for k in passi if k not in guasti and "-tentativo-" in str(k)):
            righe.append(f"  tentativo andato male {rs.parola(chi)}:")
            righe.extend(rs.passi(passi.get(chi), "    "))
        tempi = gs.leggi_json(self.cartella_di(uno) / gs.TEMPI, {})
        if tempi:
            righe.append(f"  secondi: {rs.numeri(dict(sorted(tempi.items())))}")
        differenze = gs.leggi_json(self.cartella_di(uno) / gs.DIFFERENZE, {})
        if differenze:
            righe.append("  volti diversi da quello senza ritocco: "
                         f"{rs.numeri(dict(sorted(differenze.items())))}")
        uguali = gs.leggi_json(self.cartella_di(uno) / gs.UGUALI, [])
        if uguali:
            righe.append("  volti identici, uniti in una lettera: "
                         + " · ".join(UNITI.join(g) for g in uguali if isinstance(g, list)))
        for chi, volte in sorted(gs.leggi_json(self.cartella_di(uno) / gs.SCHEDA, {}).items()):
            for numeri in volte if isinstance(volte, list) else []:
                righe.append(f"  scheda {rs.parola(chi)}: {rs.numeri(numeri)}")
        in_corso = gs.leggi_json(self.cartella_di(uno) / gs.IN_CORSO, {})
        if in_corso:
            chi = in_corso.pop("chi", None)
            righe.append(f"  mentre lavorava {rs.parola(chi)}: {rs.numeri(in_corso)}")
        return righe

    def parti(self) -> bool:
        if self.lavoro.sta_lavorando:
            return False
        if not self._pronta():
            raise ErroreOfficina(SENZA_MOTORI, codice="gara_motori_senza_motori")
        self._fermati.clear()
        return self.lavoro.parti(self._gira, nome=COSA)


__all__ = ["COSA", "DOMANDE", "INTERA", "LIVELLI", "ORIGINALE", "VOLTO", "GaraMotori",
           "concorrenti", "lettere_di", "risposta_di"]
