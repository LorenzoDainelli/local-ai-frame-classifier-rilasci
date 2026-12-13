from __future__ import annotations

import os
import shutil
from pathlib import Path

from officina.errori import ErroreOfficina
from officina.miglioria import gara_motori as gm
from officina.miglioria import gara_motori_file as gs
from officina.miglioria import gara_motori_resoconto as rs
from officina.miglioria import stampa

CARTELLA = "confronto-pezzi"
QUARTO = "quarto"
META = "meta"
TRE_QUARTI = "tre_quarti"
MODI = {QUARTO: 0.25, META: 0.5, TRE_QUARTI: 0.75}
MASSIMO = 12
MISURE = "misure.json"


class ConfrontoPezzi(gm.GaraMotori):

    DOMANDE = (gm.INTERA,)
    CARTELLA = CARTELLA
    TITOLO = "Confronto pezzi"

    def concorrenti(self, domanda: str) -> list[str]:
        if domanda != gm.INTERA:
            return []
        return [gs.nome_di(modo, gs.NIENTE) for modo in MODI]

    def _salva(self, stato: dict) -> None:
        self.cartella.mkdir(parents=True, exist_ok=True)
        stampa._scrivi_json(self.cartella / gm.STATO, stato)

    def _per_la_pagina(self, uno: dict) -> dict:
        return {**super()._per_la_pagina(uno), "senza_volto": True,
                "con_riferimenti": False}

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
                    sbagliate.append(f"«{nome}» è un video: il confronto è solo per le foto.")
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
                if errore.codice == "confronto_pieno":
                    break
            except OSError:
                sbagliate.append(f"«{nome}»: non sono riuscito a leggere l'originale.")
        return {"aggiunte": aggiunte, "sbagliate": sbagliate}

    def aggiungi(self, nome: str, contenuto, scatto: int | None = None) -> dict:
        from officina.miglioria import metadati

        with self._serratura:
            stato = self._stato()
            if len(stato["foto"]) >= MASSIMO:
                raise ErroreOfficina(f"Il confronto tiene al massimo {MASSIMO} foto.",
                                     codice="confronto_pieno")
            numero = stato["prossimo"]
            pulito = stampa.nome_pulito(nome)
            file = f"{numero}-{pulito}"
            dove = self.cartella / gm.ORIGINALI / file
            dove.parent.mkdir(parents=True, exist_ok=True)
            provvisorio = dove.with_name(dove.name + ".in-corso")
            with open(provvisorio, "wb") as fuori:
                shutil.copyfileobj(contenuto, fuori, 2 ** 20)
            try:
                larghezza, altezza = metadati.apri(provvisorio).immagine.size
            except (OSError, ValueError, SyntaxError, ErroreOfficina) as guasto:
                provvisorio.unlink(missing_ok=True)
                raise ErroreOfficina(f"«{pulito}» non si apre come foto.",
                                     codice="confronto_non_foto") from guasto
            os.replace(provvisorio, dove)
            uno = {"id": numero, "nome": pulito, "file": file,
                   "larghezza": larghezza, "altezza": altezza, "arrivo": None}
            if scatto is not None:
                uno["scatto"] = int(scatto)
            stato["foto"].append(uno)
            stato["prossimo"] = numero + 1
            self._salva(stato)
            return self._per_la_pagina(uno)

    def togli(self, foto_id: int) -> None:
        with self._serratura:
            stato = self._stato()
            restano = []
            for uno in stato["foto"]:
                if int(uno["id"]) == int(foto_id):
                    (self.cartella / gm.ORIGINALI / uno["file"]).unlink(missing_ok=True)
                    shutil.rmtree(self.cartella_di(uno), ignore_errors=True)
                    shutil.rmtree(self.cartella / gm.VISTE / str(int(uno["id"])),
                                  ignore_errors=True)
                else:
                    restano.append(uno)
            stato["foto"] = restano
            self._salva(stato)
            voto = self.voto()
            chiave = gm.chiave_di(foto_id, gm.INTERA)
            for parte in ("lettere", "voti", "ricordi"):
                voto[parte].pop(chiave, None)
            self._salva_il_voto(voto)

    def originale_di(self, uno: dict) -> Path:
        return self.cartella / gm.ORIGINALI / uno["file"]

    def da_fare(self) -> list[tuple[dict, str]]:
        coppie = []
        for uno in self._stato()["foto"]:
            guasti = gs.leggi_json(self.cartella_di(uno) / gs.GUASTI, {})
            for modo in MODI:
                if modo in guasti:
                    continue
                if not gs.file_fatto(self.cartella_di(uno), modo, gs.NIENTE).is_file():
                    coppie.append((uno, modo))
        return coppie

    def parziale_di(self, uno: dict, modo: str) -> Path:
        suffisso = Path(uno["file"]).suffix
        return self.cartella_di(uno) / f"{modo}-in-corso{suffisso}"

    def salva(self, uno: dict, modo: str, parziale: Path, fatto: dict) -> None:
        from officina.miglioria import metadati

        cartella = self.cartella_di(uno)
        verso = gs.file_fatto(cartella, modo, gs.NIENTE)
        provvisorio = verso.with_name(verso.name + ".nuovo")
        immagine = metadati.apri(parziale).immagine
        immagine.save(provvisorio, "PNG")
        os.replace(provvisorio, verso)
        parziale.unlink(missing_ok=True)
        with self._serratura:
            misure = gs.leggi_json(cartella / MISURE, {})
            misure[modo] = _numeri_di(fatto)
            stampa._scrivi_json(cartella / MISURE, misure)

    def guasto(self, uno: dict, modo: str, codice: str) -> None:
        cartella = self.cartella_di(uno)
        cartella.mkdir(parents=True, exist_ok=True)
        with self._serratura:
            guasti = gs.leggi_json(cartella / gs.GUASTI, {})
            guasti[modo] = str(codice)
            stampa._scrivi_json(cartella / gs.GUASTI, guasti)

    def riprova(self) -> None:
        with self._serratura:
            for uno in self._stato()["foto"]:
                (self.cartella_di(uno) / gs.GUASTI).unlink(missing_ok=True)

    def _resoconto_di(self, posto: int, uno: dict) -> list[str]:
        pagina = self._per_la_pagina(uno)
        misura = rs.misura([uno.get("larghezza"), uno.get("altezza")])
        fatte = f"{pagina['fatte'][gm.INTERA]}/{pagina['da_fare'][gm.INTERA]}"
        righe = [f"Foto {posto}: {misura} · fatte {fatte}"]
        guasti = gs.leggi_json(self.cartella_di(uno) / gs.GUASTI, {})
        for modo in sorted(guasti):
            righe.append(f"  non riuscito {rs.parola(modo)}: {rs.parola(guasti[modo])}")
        misure = gs.leggi_json(self.cartella_di(uno) / MISURE, {})
        for modo, quanto in MODI.items():
            if isinstance(misure.get(modo), dict):
                righe.append(f"  {modo} ({quanto}): {rs.numeri(misure[modo])}")
        return righe


def _numeri_di(fatto: dict) -> dict:
    fatto = fatto if isinstance(fatto, dict) else {}
    fasi = fatto.get("fasi") if isinstance(fatto.get("fasi"), dict) else {}
    dati = {"secondi": fatto.get("secondi"), "carica": fatto.get("carica"),
            "larghezza": fatto.get("larghezza"), "altezza": fatto.get("altezza"),
            **{f"fase_{chiave}": valore for chiave, valore in fasi.items()}}
    return {chiave: valore for chiave, valore in dati.items()
            if isinstance(valore, (int, float)) and not isinstance(valore, bool)}


__all__ = ["CARTELLA", "MODI", "ConfrontoPezzi"]
