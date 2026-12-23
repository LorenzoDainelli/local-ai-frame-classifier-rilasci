from __future__ import annotations

import importlib
import json
import os
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

SERVONO = ("webview", "fastapi", "uvicorn", "jinja2", "PIL", "pillow_heif", "numpy",
           "cryptography", "sqlcipher3", "multipart", "pynvml", "pip")

SOLO_WINDOWS = ("clr_loader", "pythonnet", "pymobiledevice3")


def _prova(nome: str, funzione) -> dict:
    inizio = time.monotonic()
    try:
        dettaglio = funzione()
        esito = {"ok": True, "dettaglio": dettaglio}
    except Exception as guasto:
        esito = {"ok": False, "guasto": f"{type(guasto).__name__}: {guasto}",
                 "traccia": traceback.format_exc()[-2000:]}
    esito["secondi"] = round(time.monotonic() - inizio, 2)
    esito["nome"] = nome
    return esito


def _librerie() -> dict:
    trovate = {}
    for nome in SERVONO + (SOLO_WINDOWS if sys.platform == "win32" else ()):
        modulo = importlib.import_module(nome)
        trovate[nome] = getattr(modulo, "__version__", "si")
    return trovate


def _cavo() -> dict:
    from officina.errori import ErroreOfficina
    from officina.telefono import cavo

    try:
        cavo.collega().chiudi()
    except ErroreOfficina as detto:
        if detto.codice not in ("cavo_nessuno", "cavo_fidati", "cavo_senza_app"):
            raise
        return {"risposta": detto.codice}
    return {"risposta": "collegato"}


def _scheda() -> dict:
    from officina.programma import scheda

    esame = scheda.esamina()
    return {**esame.come_dati(),
            "candidate": [v.etichetta for v in scheda.candidate(esame)]}


def _server() -> dict:
    import http.cookiejar
    import urllib.error
    import urllib.request

    from officina.archivio import accesso
    from officina.impostazioni import REALE
    from officina.programma.servitore import Servitore, porta_libera
    from officina.web import origine

    accesso.apri(REALE)
    servitore = Servitore(porta=porta_libera(0))
    servitore.parti()
    try:
        try:
            urllib.request.build_opener().open(servitore.indirizzo + "benvenuto",
                                               timeout=20).close()
            senza_chiave = 200
        except urllib.error.HTTPError as rifiuto:
            senza_chiave = rifiuto.code
        if senza_chiave != 403:
            raise AssertionError(f"senza la chiave della finestra risponde {senza_chiave}")
        con_la_chiave = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        entrata = origine.indirizzo_per_entrare(servitore.indirizzo, "/benvenuto")
        with con_la_chiave.open(entrata, timeout=20) as risposta:
            corpo = risposta.read()
            return {"stato": risposta.status, "byte": len(corpo), "senza_chiave": senza_chiave}
    finally:
        servitore.ferma()
        accesso.chiudi()


def _segreti() -> dict:
    from officina.programma import segreti

    nome = "Local AI Frame Classifier/collaudo"
    valore = "hf_" + "c0llaud0" * 5
    scritto = segreti.custodisci(nome, valore)
    letto = segreti.leggi(nome)
    tolto = segreti.togli(nome)
    if letto != valore:
        raise AssertionError("la chiave riletta non è quella scritta")
    return {"nel_sistema": scritto, "tolto": tolto, "dopo": segreti.leggi(nome)}


def _istanza() -> dict:
    from officina.programma import istanza

    prima = istanza.Istanza()
    if not prima.prendi():
        raise AssertionError("la prima apertura non ha preso il blocco")
    seconda = istanza.Istanza()
    try:
        preso_due_volte = seconda.prendi()
    finally:
        seconda.lascia()
        prima.lascia()
    if preso_due_volte:
        raise AssertionError("una seconda apertura avrebbe potuto partire")
    return {"seconda_bloccata": True}


def _pagine() -> dict:
    from officina.programma import pagine

    return {"finestrina": len(pagine.finestrina("collaudo")),
            "attesa": len(pagine.attesa("x"))}


def _aggiornamenti() -> dict:
    from officina.programma import aggiornamenti

    return {"versione": aggiornamenti.versione_attuale(),
            "canale": aggiornamenti.canale_attuale(),
            "costruzione": aggiornamenti.costruzione()}


IMPORTA_I_MOTORI = r"""
import json, sys
sys.path.extend(sys.argv[1:])
import torch, torchvision, transformers, cv2, av, onnxruntime, huggingface_hub, safetensors
import accelerate, bitsandbytes
from transformers import AutoModelForImageTextToText, BitsAndBytesConfig, Qwen3_5ForConditionalGeneration
uno = torch.ones((32, 32))
print(json.dumps({
    "torch": torch.__version__, "torchvision": torchvision.__version__,
    "transformers": transformers.__version__, "cv2": cv2.__version__,
    "av": av.__version__, "onnxruntime": onnxruntime.__version__,
    "bitsandbytes": bitsandbytes.__version__,
    "conto": float((uno @ uno).sum().item()),
    "da_dove_numpy": __import__("numpy").__file__,
}))
"""


def _motori() -> dict:
    import subprocess

    from officina.programma import librerie

    lavoratore = librerie.Installatore()
    visti: list[str] = []
    fine = threading.Event()

    def guarda() -> None:
        while not fine.is_set():
            stato = lavoratore.stato.come_dati()
            riga = f"{stato['fase']} {stato['file']} {stato['percento']}%"
            if not visti or visti[-1] != riga:
                visti.append(riga)
            time.sleep(1.0)

    threading.Thread(target=guarda, name="collaudo", daemon=True).start()
    try:
        lavoratore.installa()
    finally:
        fine.set()
    fatto = subprocess.run(
        [librerie.python_per_i_comandi(), "-c", IMPORTA_I_MOTORI,
         str(librerie.cartella("torch")), str(librerie.cartella("modelli"))],
        capture_output=True, text=True, timeout=600)
    if fatto.returncode != 0:
        raise AssertionError("i motori installati non si importano: "
                             + (fatto.stderr or "")[-1500:])
    return {
        "piano": lavoratore.piano.come_dati() if lavoratore.piano else None,
        "scritto": librerie.stato_scritto(),
        "manca_dopo": librerie.cosa_manca(),
        "importati": json.loads(fatto.stdout.strip().splitlines()[-1]),
        "conto": lavoratore.stato.conto.come_va() if lavoratore.stato.conto else None,
        "avanzamento": visti[-40:],
        "pip_ultime_righe": lavoratore.stato.righe[-15:],
    }


PROVA_I_CORPI = r"""
import io, json, os, sys, tempfile, time, urllib.request
sys.path.extend(sys.argv[1:])
from pathlib import Path
from PIL import Image
from officina.corpi import Rilevatore, scaricamento
from officina.descrittori import SCHEDE, scaricamento as scarica_descrittore
casa = Path(tempfile.mkdtemp(prefix="modelli-corpi-"))
inizio = time.monotonic()
chiave = os.environ.get("OFFICINA_CHIAVE_COLLAUDO") or None
scaricamento.scarica(casa, al_passo=lambda riga: print(riga, file=sys.stderr), chiave=chiave)
scarica_descrittore.scarica(SCHEDE["siglip2"], casa, chiave=chiave,
                            al_passo=lambda riga: print(riga, file=sys.stderr))
scaricati = round(time.monotonic() - inizio)
rilevatore = Rilevatore(casa)
foto = {}
for nome in ("000000000139.jpg", "000000001000.jpg"):
    with urllib.request.urlopen("http://images.cocodataset.org/val2017/" + nome, timeout=60) as risposta:
        immagine = Image.open(io.BytesIO(risposta.read())).convert("RGB")
    partito = time.monotonic()
    corpi = rilevatore.guarda(immagine)
    foto[nome] = {
        "persone": len(corpi), "secondi": round(time.monotonic() - partito, 1),
        "sicurezze": [round(c.sicurezza, 2) for c in corpi],
        "punti_visti": [sum(1 for p in c.punti if p[2] >= 0.3) for c in corpi],
        "naso_nel_riquadro": [c.riquadro[0] <= c.punti[0][0] <= c.riquadro[0] + c.riquadro[2]
                              and c.riquadro[1] <= c.punti[0][1] <= c.riquadro[1] + c.riquadro[3]
                              for c in corpi],
        "maschera_byte": [len(c.maschera) for c in corpi],
        "aspetto": [{nome: [int(v.shape[0]), int(vis.sum()),
                            round(float(max([abs(float((r * r).sum()) - 1) for r, si in zip(v, vis) if si] or [0])), 5)]
                     for nome, (v, vis) in sorted(c.aspetto.items())} for c in corpi],
        "vestiti": [len(c.vestiti or []) for c in corpi],
    }
rilevatore.spegni()
print(json.dumps({"scaricati_in_secondi": scaricati, "tutti_accesi": rilevatore.tutti_accesi,
                  "sha256": scaricamento.impronte_sha256(casa), "foto": foto}))
"""


def _corpi() -> dict:
    import subprocess

    import officina
    from officina.programma import librerie

    if not os.environ.get("OFFICINA_CHIAVE_COLLAUDO"):
        raise AssertionError("manca la chiave di Hugging Face per SAM 3: va messa nei "
                             "segreti di GitHub come HF_TOKEN")
    fatto = subprocess.run(
        [librerie.python_per_i_comandi(), "-c", PROVA_I_CORPI,
         str(librerie.cartella("torch")), str(librerie.cartella("modelli")),
         str(Path(officina.__file__).resolve().parent.parent)],
        capture_output=True, text=True, timeout=2400)
    if fatto.returncode != 0:
        raise AssertionError("i modelli del corpo non girano: " + (fatto.stderr or "")[-3000:])
    esito = json.loads(fatto.stdout.strip().splitlines()[-1])
    trovate = sum(riga["persone"] for riga in esito["foto"].values())
    if not trovate:
        raise AssertionError("SAM 3 non ha trovato nessuna persona nelle foto di prova: "
                             + json.dumps(esito))
    for riga in esito["foto"].values():
        for aspetto, vestiti in zip(riga["aspetto"], riga["vestiti"], strict=True):
            if len(aspetto) != 3 or any(fuori > 1e-3 for _, _, fuori in aspetto.values()):
                raise AssertionError("KPR non ha descritto bene una persona: " + json.dumps(esito))
            if vestiti not in (0, 1152):
                raise AssertionError("SigLIP 2 non ha descritto i vestiti: " + json.dumps(esito))
    esito["passi"] = (fatto.stderr or "").splitlines()[-20:]
    return esito


PROVA_LA_MIGLIORIA = r"""
import json, sys, tempfile, time
sys.path.extend(sys.argv[1:])
from pathlib import Path
import numpy as np
from officina.miglioria import gimmvfi, ldfvfi, scaricamento
casa = Path(tempfile.mkdtemp(prefix="modelli-miglioria-"))
quadri = []
for numero in range(3):
    quadro = np.zeros((128, 192, 3), np.uint8)
    quadro[..., 0] = np.linspace(0, 255, 192, dtype=np.uint8)[None, :]
    quadro[..., 1] = np.linspace(0, 255, 128, dtype=np.uint8)[:, None]
    quadro[40:72, 20 + 30 * numero:52 + 30 * numero] = 255
    quadri.append(quadro)
esito = {}
for nome, fai in (("gimmvfi", lambda: gimmvfi.GimmVFI(str(casa))),
                  ("ldfvfi", lambda: ldfvfi.LdfVFI(str(casa), passi=1))):
    inizio = time.monotonic()
    scaricamento.scarica(casa, nome=nome, al_passo=lambda riga: print(riga, file=sys.stderr))
    scaricati = round(time.monotonic() - inizio)
    motore = fai()
    partito = time.monotonic()
    usciti = list(motore.video(iter(quadri), 2))
    motore.spegni()
    esito[nome] = {"scaricati_in_secondi": scaricati,
                   "secondi": round(time.monotonic() - partito, 1),
                   "usciti": len(usciti),
                   "forme": sorted({tuple(int(x) for x in q.shape) for q in usciti}),
                   "tipi": sorted({str(q.dtype) for q in usciti}),
                   "medie": [round(float(q.mean()), 1) for q in usciti]}
print(json.dumps(esito))
"""


def _miglioria() -> dict:
    import subprocess

    import officina
    from officina.miglioria.lavoro import percorsi_della_stanza
    from officina.programma import librerie

    if librerie.manca_la_miglioria():
        librerie.Installatore().installa(["miglioria"])
    fatto = subprocess.run(
        [librerie.python_per_i_comandi(), "-c", PROVA_LA_MIGLIORIA,
         *percorsi_della_stanza(), str(Path(officina.__file__).resolve().parent.parent)],
        capture_output=True, text=True, timeout=5400)
    if fatto.returncode != 0:
        raise AssertionError("i motori dei 120 FPS non girano: "
                             + (fatto.stderr or "")[-3000:])
    esito = json.loads(fatto.stdout.strip().splitlines()[-1])
    for nome, riga in esito.items():
        giusti = riga["forme"] == [[128, 192, 3]] and riga["tipi"] == ["uint8"]
        if riga["usciti"] != 6 or not giusti:
            raise AssertionError(f"{nome} non ha dato i quadri giusti: " + json.dumps(esito))
    esito["passi"] = (fatto.stderr or "").splitlines()[-20:]
    return esito


def _finestra(entro: float) -> dict:
    from officina.programma import avvio, carta, ponti

    carta.aggiorna(obblighi_sospesi=True)
    visto: dict = {}
    programma = avvio.Programma()

    def guida() -> None:
        try:
            scade = time.monotonic() + entro
            while programma.finestrina is None and time.monotonic() < scade:
                time.sleep(0.2)
            visto["finestrina_caricata"] = programma.finestrina.events.loaded.wait(entro)
            ponte = ponti.PonteFinestrina(programma)
            visto["primo_passo"] = ponte.stato()["passo"]
            visto["archivio"] = ponte.comincia_da_zero().get("stato", {}).get("passo")
            if visto["archivio"] == "motori":
                visto["dopo_i_motori"] = programma.fai(programma.motori_piu_tardi).get("stato", {}).get("passo")
            visto["dopo_la_chiave"] = programma.fai(programma.salta_la_chiave).get("stato", {}).get("passo")
            while programma.principale is None and time.monotonic() < scade:
                time.sleep(0.2)
            while time.monotonic() < scade:
                principale = programma.principale
                indirizzo = principale.get_current_url() if principale else None
                if indirizzo and indirizzo.startswith("http"):
                    titolo = principale.evaluate_js("document.title")
                    if titolo:
                        visto["indirizzo"] = indirizzo
                        visto["titolo"] = titolo
                        time.sleep(0.5)
                        visto["tasti_del_browser"] = programma.tasti_del_browser_accesi()
                        visto["guasto_dei_tasti"] = programma.guasto_dei_tasti
                        visto["richieste_libere"] = programma._richieste_libere
                        base = indirizzo.split("/benvenuto")[0].rstrip("/")
                        principale.load_url(base + "/impostazioni")
                        fine_giro = time.monotonic() + 30
                        while time.monotonic() < fine_giro:
                            dopo = principale.evaluate_js("document.title") or ""
                            if dopo.startswith("Impostazioni"):
                                visto["seconda_pagina"] = dopo
                                visto["sezione_programma_visibile"] = principale.evaluate_js(
                                    "!document.getElementById('programma').hidden")
                                break
                            time.sleep(0.3)
                        visto["impostazioni_della_finestra"] = programma.impostazioni_della_finestra()
                        if sys.platform == "win32":
                            visto["pagina_nostra"] = _non_risponde(principale)
                            visto["windows"] = [programma.avanzamento(40), programma.avanzamento(-1),
                                                programma.avanzamento(None),
                                                programma.avvisa("Collaudo", "Ha finito.")]
                        break
                time.sleep(0.3)
            visto["carta"] = sorted(carta.leggi())
        except Exception as guasto:
            visto["guasto"] = f"{type(guasto).__name__}: {guasto}"
        finally:
            if programma.principale is not None:
                programma._sta_chiudendo = True
                programma._chiudi_con_calma(senza_chiedere=True)
            elif programma.finestrina is not None:
                programma.finestrina.destroy()

    threading.Thread(target=guida, name="collaudo", daemon=True).start()
    programma.avvia()
    if "titolo" not in visto:
        raise AssertionError(f"la finestra grande non ha mostrato la pagina: {visto}")
    if sys.platform == "win32" and visto.get("tasti_del_browser") is not True:
        raise AssertionError(f"Ctrl+F e indietro non sono accesi: {visto}")
    if not visto.get("seconda_pagina"):
        raise AssertionError(f"dopo la prima pagina non se ne apre un'altra: {visto}")
    if sys.platform == "win32":
        attese = {"tasti": True, "zoom": False, "menu": False, "strumenti": False,
                  "barra": False, "pagina_di_edge": False}
        if visto.get("impostazioni_della_finestra") != attese:
            raise AssertionError(f"la finestra fa ancora il browser: {visto}")
        if visto.get("pagina_nostra") is not True:
            raise AssertionError(f"senza risposta si vede la pagina di Edge: {visto}")
        if visto.get("windows") != [True, True, True, True]:
            raise AssertionError(f"barra o avvisi di Windows non vanno: {visto}")
    return visto


def _non_risponde(principale, entro: float = 30.0) -> bool:
    import socket

    from officina.programma import finestre

    with socket.socket() as presa:
        presa.bind(("127.0.0.1", 0))
        porta = presa.getsockname()[1]
    principale.load_url(f"http://127.0.0.1:{porta}/")
    scade = time.monotonic() + entro
    while time.monotonic() < scade:
        testo = principale.evaluate_js("document.body ? document.body.innerText : ''") or ""
        if finestre.NON_RISPONDE in testo:
            return True
        time.sleep(0.3)
    return False


PAROLA_DI_PROVA = "una password di collaudo"


def _finestra_col_forziere(entro: float) -> dict:
    from officina import forziere
    from officina.archivio import accesso
    from officina.impostazioni import REALE, posizione
    from officina.programma import avvio, carta, ponti, sigillo

    sigillo.come_si_puo = lambda: None
    carta.comincia_da_zero()
    carta.aggiorna(obblighi_sospesi=True, chiave_chiesta=True, motori_rimandati=True)
    accesso.apri(REALE)
    accesso.chiudi(con_copia=False)
    forziere.per(posizione(REALE)).accendi(PAROLA_DI_PROVA)

    visto: dict = {}
    programma = avvio.Programma()

    def guida() -> None:
        try:
            scade = time.monotonic() + entro
            while programma.finestrina is None and time.monotonic() < scade:
                time.sleep(0.2)
            visto["finestrina_caricata"] = programma.finestrina.events.loaded.wait(entro)
            ponte = ponti.PonteFinestrina(programma)
            visto["primo_passo"] = ponte.stato()["passo"]
            visto["sbagliata"] = ponte.apri_il_forziere("non è questa").get("errore")
            visto["giusta"] = ponte.apri_il_forziere(PAROLA_DI_PROVA).get("stato", {}).get("passo")
            visto["aperto_dentro"] = forziere.per(posizione(REALE)).aperto
            visto["sempre_cifrato"] = forziere.per(posizione(REALE)).sempre_cifrato
            while time.monotonic() < scade:
                principale = programma.principale
                indirizzo = principale.get_current_url() if principale else None
                if indirizzo and indirizzo.startswith("http"):
                    visto["titolo"] = principale.evaluate_js("document.title")
                    if visto["titolo"]:
                        break
                time.sleep(0.3)
            visto["dalla_x"] = True
            programma.principale.destroy()
        except Exception as guasto:
            visto["guasto"] = f"{type(guasto).__name__}: {guasto}"
            if programma.principale is not None:
                programma._chiusura_consentita = True
                programma.principale.destroy()
            elif programma.finestrina is not None:
                programma.finestrina.destroy()

    threading.Thread(target=guida, name="collaudo", daemon=True).start()
    programma.avvia()
    visto["richiuso"] = not forziere.per(posizione(REALE)).aperto
    visto["finestra_ricordata"] = "finestra" in carta.leggi()
    if (visto.get("guasto") or not visto.get("titolo") or not visto["richiuso"]
            or not visto.get("sempre_cifrato")):
        raise AssertionError(f"il giro col forziere non è andato: {visto}")
    if visto["sbagliata"] != "La password non è giusta.":
        raise AssertionError(f"la password sbagliata non è stata respinta: {visto}")
    return visto


def esegui(dove_scrivere: Path, con_la_finestra: bool = False, entro: float = 120.0,
           con_i_motori: bool = False, con_il_forziere: bool = False,
           con_i_corpi: bool = False, con_la_miglioria: bool = False) -> int:
    casa = Path(tempfile.mkdtemp(prefix="collaudo-"))
    os.environ["OFFICINA_CASA_PROGRAMMA"] = str(casa / "casa")
    os.environ["OFFICINA_ARCHIVIO"] = str(casa / "archivio")
    os.environ.pop("HF_TOKEN", None)
    risultati = [
        _prova("librerie", _librerie),
        _prova("pagine", _pagine),
        _prova("scheda", _scheda),
        _prova("segreti", _segreti),
        _prova("istanza", _istanza),
        _prova("aggiornamenti", _aggiornamenti),
        _prova("server", _server),
    ]
    if sys.platform == "win32":
        risultati.append(_prova("cavo", _cavo))
    if con_la_finestra:
        os.environ.pop("OFFICINA_ARCHIVIO", None)
        risultati.append(_prova("finestra", lambda: _finestra(entro)))
    if con_il_forziere:
        os.environ.pop("OFFICINA_ARCHIVIO", None)
        risultati.append(_prova("finestra_col_forziere", lambda: _finestra_col_forziere(entro)))
    if con_i_motori:
        risultati.append(_prova("motori", _motori))
        if con_i_corpi:
            risultati.append(_prova("corpi", _corpi))
        if con_la_miglioria:
            risultati.append(_prova("miglioria", _miglioria))
    tutto = {"python": sys.version, "eseguibile": sys.executable,
             "piattaforma": sys.platform, "prove": risultati,
             "ok": all(r["ok"] for r in risultati)}
    dove_scrivere.write_text(json.dumps(tutto, indent=2, ensure_ascii=True), encoding="utf-8")
    return 0 if tutto["ok"] else 1


def principale(argomenti: list[str]) -> int:
    dove = Path(argomenti[0]) if argomenti else Path("collaudo.json")
    return esegui(dove, con_la_finestra="--finestra" in argomenti,
                  con_i_motori="--motori" in argomenti,
                  con_il_forziere="--forziere" in argomenti,
                  con_i_corpi="--corpi" in argomenti,
                  con_la_miglioria="--miglioria" in argomenti)
