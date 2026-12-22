from __future__ import annotations

import hashlib
import json
import os
import site
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from officina.programma import recinto
from officina.programma.recinto import ProvaRifiutata

RADICE = Path(__file__).resolve().parents[1]


def fotografia(cartella: Path) -> dict:
    fuori = {}
    for file in sorted(cartella.rglob("*")):
        letto = file.lstat()
        contenuto = hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else ""
        fuori[file.relative_to(cartella).as_posix()] = (contenuto, letto.st_size,
                                                        letto.st_mtime_ns, letto.st_mode)
    return fuori


@pytest.fixture
def computer(tmp_path):
    casa_utente = tmp_path / "utente"
    windows = sys.platform == "win32"
    vera = (casa_utente / "AppData" / "Local" / "Local AI Frame Classifier" if windows
            else casa_utente / ".local" / "share" / "local-ai-frame-classifier")
    dati = tmp_path / "disco" / "Le mie foto"
    foto = tmp_path / "disco" / "Rullino"
    for cartella in (vera / "registro", vera / "finestra", dati / "reale" / "miniature", foto):
        cartella.mkdir(parents=True)
    (vera / "programma.json").write_text(json.dumps(
        {"cartella_dati": str(dati), "modo": "schermo", "porta": 47260}), encoding="utf-8")
    (vera / "registro" / "oggi.txt").write_text("righe vere", encoding="utf-8")
    (dati / "reale" / "archivio.sqlite").write_bytes(b"SQLite format 3\0" + b"vero" * 500)
    (dati / "reale" / "forziere.json").write_text('{"sale": "vero"}', encoding="utf-8")
    (dati / "reale" / "miniature" / "a.jpg").write_bytes(b"miniatura")
    (foto / "IMG_0001.HEIC").write_bytes(b"foto vera")
    ambiente = {"PATH": os.environ["PATH"], "HOME": str(casa_utente), "PYTHONPATH": str(RADICE),
                "PYTHONUSERBASE": site.getuserbase(),
                "HF_TOKEN": "hf_vero", "OFFICINA_PASSWORD": "password vera"}
    if windows:
        ambiente = {**os.environ, **ambiente, "USERPROFILE": str(casa_utente),
                    "LOCALAPPDATA": str(vera.parent), "PYTHONUTF8": "1"}
        for nome in recinto.VARIABILI_DELL_UTENTE:
            ambiente.pop(nome, None)
    return {"radice": tmp_path, "vera": vera, "dati": dati, "foto": foto, "ambiente": ambiente,
            "prova": tmp_path / "prove" / "Officina prova", "casa": casa_utente}


def lancia(computer, codice: str, **ambiente):
    return subprocess.run([sys.executable, "-c", textwrap.dedent(codice)], capture_output=True,
                          text=True, env={**computer["ambiente"], **ambiente}, cwd=RADICE,
                          timeout=180, check=False)


def comando(computer, *argomenti, **ambiente):
    return subprocess.run([sys.executable, "-m", "officina.programma.officina_prova",
                           "--nel-browser", *map(str, argomenti)], capture_output=True, text=True,
                          env={**computer["ambiente"], **ambiente}, cwd=RADICE, timeout=120,
                          check=False)


APRI_E_GIRA = """
import json, os, sys, time, urllib.request, http.cookiejar, threading
from pathlib import Path
from officina.programma import officina_prova, recinto
prova = Path({prova!r})
esito = {{}}
def gira(programma, entrata):
    scatola = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    scatola.addheaders = [("Accept", "text/html")]
    base = entrata.split("/entra")[0]
    scatola.open(entrata).read()
    def chiedi(strada, dati=None):
        richiesta = urllib.request.Request(base + strada, data=dati, headers={{
            "Origin": base, "Accept": "text/html"}})
        try:
            with scatola.open(richiesta) as r:
                return r.status, r.url, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.url, e.read().decode("utf-8", "replace")
    esito["casa"] = chiedi("/")[1]
    esito["prova"] = 'action="/prova/prepara"' in chiedi("/prova")[2]
    programma.preparazione._pronto = True
    esito["pagine"] = {{s: chiedi(s)[0] for s in (
        "/", "/persone", "/luoghi", "/tempo", "/officina", "/sistemare", "/stato",
        "/impostazioni", "/intelligenza", "/miglioramento", "/ritocco", "/fuori", "/telefono",
        "/importazione", "/albero", "/lavoro", "/prova/autori")}}
    esito["chiusi"] = {{s: chiedi(s, b"") for s in {chiusi!r}}}
    esito["aggiungi"] = chiedi("/importazione/cartella", ("percorso=" + {foto!r}).encode())
    esito["butta"] = chiedi("/prova/butta", b"parola=no")
vero = officina_prova.ProgrammaDiProva.accendi
def accendi(self, password=None):
    entrata = vero(self, password)
    try:
        gira(self, entrata)
    finally:
        self.uscita.set()
    return entrata
officina_prova.ProgrammaDiProva.accendi = accendi
codice = officina_prova.principale(["--nel-browser", "--porta", "0", *{argomenti!r}])
from officina.programma import carta, segreti, sigillo
from officina.impostazioni import posizione, REALE
esito.update(codice=codice, casa_programma=str(carta.casa()), archivio=str(posizione(REALE).radice),
             chiave=segreti.leggi_la_chiave_hf() if hasattr(segreti, "leggi_la_chiave_hf") else "",
             token=os.environ.get("HF_TOKEN"), password=os.environ.get("OFFICINA_PASSWORD"),
             torch=sys.modules.get("torch"))
print("ESITO" + json.dumps(esito))
sys.stdout.flush()
os._exit(0)
"""

CHIUSI = ("/forziere/accendi", "/chiavi/aggiungi", "/schermo/apri", "/telefono/nuovo",
          "/sincronia/costruisci", "/copia-esterna/parti", "/raccolta/parti", "/modelli/scarica",
          "/intelligenza/avvia", "/miglioramento/avvia", "/miglioramento/modelli",
          "/persone/trova", "/parole/leggi", "/ritocco/avvia", "/api/sagome/1/guarda",
          "/api/riaddestra", "/api/prova-sul-video/avvia", "/giro/parti")


@pytest.mark.parametrize("ambiente", [{}, {"OFFICINA_ARCHIVIO": "dati"},
                                      {"OFFICINA_CASA_PROGRAMMA": "vera"},
                                      {"OFFICINA_ARCHIVIO": "dati",
                                       "OFFICINA_CASA_PROGRAMMA": "vera"}])
def test_il_vero_resta_identico_byte_per_byte(computer, ambiente):
    vere = {nome: str(computer[quale]) for nome, quale in ambiente.items()}
    prima = {c: fotografia(computer[c]) for c in ("vera", "dati", "foto")}
    codice = APRI_E_GIRA.format(prova=str(computer["prova"]), foto=str(computer["foto"]),
                                chiusi=CHIUSI, argomenti=["--cartella", str(computer["prova"])])
    fatto = lancia(computer, codice, **vere)
    riga = next((r for r in fatto.stdout.splitlines() if r.startswith("ESITO")), None)
    assert riga, fatto.stdout + fatto.stderr
    esito = json.loads(riga[5:])
    assert {c: fotografia(computer[c]) for c in prima} == prima
    assert esito["codice"] == 0
    assert esito["casa"].endswith("/prova") and esito["prova"]
    assert set(esito["pagine"].values()) == {200}, esito["pagine"]
    for strada, (stato, _, testo) in esito["chiusi"].items():
        assert stato == 400, strada
        assert "rchivio di prova" in testo, strada
    assert esito["aggiungi"][0] == 400 and "da-aggiungere" in esito["aggiungi"][2]
    assert esito["butta"][0] == 400
    assert Path(esito["casa_programma"]) == computer["prova"]
    assert Path(esito["archivio"]).is_relative_to(computer["prova"])
    assert esito["token"] is None and esito["password"] is None and esito["torch"] is None
    assert not (computer["prova"] / "dati" / "reale" / "forziere.json").exists()


def test_il_vero_non_viene_mai_aperto(computer):
    codice = APRI_E_GIRA.format(prova=str(computer["prova"]), foto=str(computer["foto"]),
                                chiusi=(), argomenti=["--cartella", str(computer["prova"])])
    spia = f"""
import sys, os
VERE = {[str(computer["vera"]), str(computer["dati"])]!r}
toccati = set()
def spia(evento, argomenti):
    if evento in ("open", "os.listdir", "os.scandir", "sqlite3.connect", "os.rename",
                  "os.remove", "os.mkdir"):
        for a in argomenti[:2]:
            if isinstance(a, (str, bytes, os.PathLike)):
                testo = os.fsdecode(a)
                if any(testo == v or testo.startswith(v + os.sep) for v in VERE):
                    toccati.add((evento, testo))
sys.addaudithook(spia)
"""
    fatto = lancia(computer, spia + codice.replace(
        'print("ESITO"', 'print("TOCCATI" + json.dumps(sorted(toccati)))\nprint("ESITO"'))
    riga = next((r for r in fatto.stdout.splitlines() if r.startswith("TOCCATI")), None)
    assert riga, fatto.stdout + fatto.stderr
    assert json.loads(riga[7:]) == [["open", str(computer["vera"] / "programma.json")]]


@pytest.mark.parametrize("dove", ["vera", "dati", "foto-nei-dati", "sopra-la-vera", "casa"])
def test_si_rifiuta_se_tocca_il_vero(computer, dove):
    posti = {"vera": computer["vera"], "dati": computer["dati"],
             "foto-nei-dati": computer["dati"] / "prova",
             "sopra-la-vera": computer["vera"].parent, "casa": computer["casa"]}
    prima = fotografia(computer["radice"])
    fatto = comando(computer, "--cartella", posti[dove])
    assert fatto.returncode == 2, fatto.stdout + fatto.stderr
    assert "Non ho toccato niente" in fatto.stderr
    assert fotografia(computer["radice"]) == prima


@pytest.mark.parametrize("nome", ["OFFICINA_ARCHIVIO", "OFFICINA_CASA_PROGRAMMA"])
def test_si_rifiuta_anche_coi_valori_d_ambiente(computer, nome):
    altro = computer["radice"] / "altrove"
    (altro / "reale").mkdir(parents=True)
    prima = fotografia(computer["radice"])
    for cartella in (altro, altro / "dentro", computer["radice"]):
        fatto = comando(computer, "--cartella", cartella, **{nome: str(altro)})
        assert fatto.returncode == 2, cartella
    assert fotografia(computer["radice"]) == prima


@pytest.mark.parametrize("forma", ["lui", "dentro", "sopra"])
def test_si_rifiuta_sui_collegamenti(computer, forma):
    giro = computer["radice"] / "giro"
    if forma == "lui":
        giro.symlink_to(computer["dati"], target_is_directory=True)
        cartella = giro
    elif forma == "sopra":
        giro.symlink_to(computer["dati"], target_is_directory=True)
        cartella = giro / "nuova"
    else:
        cartella = giro
        recinto.metti_il_segno(giro)
        (giro / "scatti").symlink_to(computer["foto"], target_is_directory=True)
    prima = fotografia(computer["dati"]), fotografia(computer["foto"])
    for argomenti in ((), ("--butta",)):
        fatto = comando(computer, "--cartella", cartella, *argomenti)
        assert fatto.returncode in (1, 2), fatto.stdout
    assert (fotografia(computer["dati"]), fotografia(computer["foto"])) == prima


def test_se_non_sa_dove_sta_il_vero_si_ferma(computer):
    foglio = computer["vera"] / "programma.json"
    foglio.write_text('{"cartella_dati": ', encoding="utf-8")
    prima = fotografia(computer["radice"])
    fatto = comando(computer, "--cartella", computer["prova"])
    assert fatto.returncode == 2 and "Non riesco a leggere dove sta" in fatto.stderr
    assert fotografia(computer["radice"]) == prima


def test_non_usa_una_cartella_piena_di_altro(tmp_path):
    (tmp_path / "piena").mkdir()
    (tmp_path / "piena" / "tesi.txt").write_text("cara", encoding="utf-8")
    with pytest.raises(ProvaRifiutata):
        recinto.controlla(tmp_path / "piena", ())
    with pytest.raises(ProvaRifiutata):
        recinto.metti_il_segno(tmp_path / "piena")
    assert [f.name for f in (tmp_path / "piena").iterdir()] == ["tesi.txt"]


def prova_piena(tmp_path) -> Path:
    prova = tmp_path / "a" / "b" / "prova"
    recinto.metti_il_segno(prova)
    (prova / "dati" / "reale").mkdir(parents=True)
    (prova / "dati" / "reale" / "archivio.sqlite").write_bytes(b"x")
    (prova / "scatti").mkdir()
    (prova / "scatti" / "a.jpg").write_bytes(b"x")
    return prova


def test_butta_cancella_solo_la_prova(tmp_path):
    prova = prova_piena(tmp_path)
    vicino = prova.parent / "vicino"
    vicino.mkdir()
    (vicino / "mio.txt").write_text("mio", encoding="utf-8")
    assert recinto.butta(prova, (tmp_path / "vera",)) == ""
    assert not prova.exists()
    assert (vicino / "mio.txt").read_text(encoding="utf-8") == "mio"


@pytest.mark.parametrize("dubbio", ["segno_mancante", "segno_di_altri", "segno_spostato",
                                    "estraneo", "collegamento", "vera"])
def test_butta_nel_dubbio_non_cancella(tmp_path, dubbio):
    prova = prova_piena(tmp_path)
    vere: tuple = (tmp_path / "vera",)
    segno = prova / recinto.FILE_DEL_SEGNO
    if dubbio == "segno_mancante":
        segno.rename(tmp_path / "segno")
    elif dubbio == "segno_di_altri":
        segno.write_text('{"tipo": "altro", "versione": 1}', encoding="utf-8")
    elif dubbio == "segno_spostato":
        nuova = tmp_path / "a" / "b" / "copia"
        prova.rename(nuova)
        prova = nuova
    elif dubbio == "estraneo":
        (prova / "tesi.docx").write_text("cara", encoding="utf-8")
    elif dubbio == "collegamento":
        (tmp_path / "fuori").mkdir()
        (prova / "scatti" / "via").symlink_to(tmp_path / "fuori", target_is_directory=True)
    else:
        vere = (prova / "dati",)
    prima = fotografia(tmp_path)
    with pytest.raises(ProvaRifiutata):
        recinto.butta(prova, vere)
    assert fotografia(tmp_path) == prima


@pytest.mark.skipif(sys.platform == "win32", reason="usa comandi che ci sono solo su Linux")
def test_il_recinto_ferma_ogni_strada(computer):
    vera, foto = str(computer["dati"]), str(computer["foto"])
    codice = f"""
    import os, shutil, socket, sqlite3, subprocess, sys
    from pathlib import Path
    from officina.programma import recinto
    prova = Path({str(computer["prova"])!r}); recinto.metti_il_segno(prova)
    vera = Path({vera!r}); foto = Path({foto!r})
    r = recinto.Recinto(prova, (vera,), siti=("esempio.invalid",)).accendi()
    db = vera / "reale" / "archivio.sqlite"
    def niente():
        raise recinto.FuoriDalRecinto()
    def prova_a(nome, cosa):
        try:
            cosa()
        except recinto.FuoriDalRecinto:
            return
        except Exception as e:
            print("STRADA", nome, type(e).__name__, e); return
        print("STRADA", nome, "passata")
    os.chdir(prova)
    storto = os.path.relpath(db, prova)
    for nome, cosa in dict(
        legge=lambda: open(db, "rb"), scrive=lambda: open(vera / "nuovo", "w"),
        storto=lambda: open(storto, "rb"), elenca=lambda: os.listdir(vera),
        gira=lambda: list(os.scandir(vera)), glob=lambda: list(vera.rglob("*")) or niente(),
        sqlite=lambda: sqlite3.connect(db),
        uri=lambda: sqlite3.connect(db.as_uri() + "?mode=ro", uri=True),
        toglie=lambda: os.remove(db), rinomina=lambda: os.rename(vera, vera.parent / "x"),
        porta_via=lambda: shutil.move(str(db), str(prova / "x")),
        copia=lambda: shutil.copyfile(db, prova / "x"), crea=lambda: (vera / "y").mkdir(),
        data=lambda: os.utime(db, (1, 1)), permessi=lambda: os.chmod(db, 0o600),
        collega=lambda: os.symlink(vera, prova / "via"),
        fuori=lambda: open(foto / "nuovo", "w"), sposta_fuori=lambda: (foto / "z").mkdir(),
        rete=lambda: socket.create_connection(("93.184.216.34", 80), 1),
        nome=lambda: socket.getaddrinfo("example.org", 443),
        porta=lambda: socket.socket().bind(("0.0.0.0", 0)),
        programma=lambda: subprocess.run(["true"]), sistema=lambda: os.system("true"),
        figlio=lambda: os.posix_spawn("/bin/true", ["true"], {{}}),
    ).items():
        prova_a(nome, cosa)
    (prova / "dati").mkdir(); (prova / "dati" / "a").write_text("si")
    os.rename(prova / "dati" / "a", prova / "dati" / "b")
    socket.socket().bind(("127.0.0.1", 0))
    print("FINITO", flush=True)
    """
    prima = fotografia(computer["dati"]), fotografia(computer["foto"])
    fatto = lancia(computer, codice)
    assert "FINITO" in fatto.stdout, fatto.stderr
    assert "STRADA" not in fatto.stdout, fatto.stdout
    assert (fotografia(computer["dati"]), fotografia(computer["foto"])) == prima


@pytest.mark.parametrize("scritto, atteso", [
    ("\\\\?\\C:\\foto\\a.jpg", "C:\\foto\\a.jpg"), ("\\??\\C:\\foto", "C:\\foto"),
    ("\\\\.\\C:\\foto", "C:\\foto"), ("//?/C:/foto", "C:\\foto"),
    ("\\\\?\\UNC\\fisso\\foto", "\\\\fisso\\foto"), ("C:/foto", "C:/foto"),
    ("\\\\.\\pipe\\uno", "\\\\.\\pipe\\uno"), ("/casa/foto", "/casa/foto")])
def test_i_percorsi_lunghi_di_windows_non_aggirano_il_recinto(scritto, atteso):
    assert recinto.senza_prefisso(scritto) == atteso


@pytest.mark.skipif(sys.platform != "win32", reason="i percorsi lunghi ci sono solo su Windows")
def test_su_windows_il_recinto_vede_anche_i_percorsi_lunghi(computer):
    lungo = "\\\\?\\" + str(computer["dati"] / "reale" / "archivio.sqlite")
    codice = f"""
    from pathlib import Path
    from officina.programma import recinto
    prova = Path({str(computer["prova"])!r}); recinto.metti_il_segno(prova)
    recinto.Recinto(prova, (Path({str(computer["dati"])!r}),)).accendi()
    try:
        open({lungo!r}, "rb")
    except recinto.FuoriDalRecinto:
        print("FERMATO")
    with open("\\\\\\\\?\\\\" + str(prova / "a"), "w") as file:
        file.write("si")
    print("SCRITTO", flush=True)
    """
    fatto = lancia(computer, codice)
    assert "FERMATO" in fatto.stdout and "SCRITTO" in fatto.stdout, fatto.stdout + fatto.stderr


def test_due_prove_insieme_no_e_la_vera_non_c_entra(computer):
    from officina.programma import istanza

    prova = istanza.Istanza(computer["prova"])
    vera = istanza.Istanza(computer["radice"] / "vera-istanza")
    assert vera.prendi() and prova.prendi()
    assert not istanza.Istanza(computer["prova"]).prendi()
    prova.lascia()
    vera.lascia()


def test_ogni_comando_nuovo_va_deciso():
    from officina.finto import prova_regole
    from officina.web import server

    da_decidere = []
    for strada in server.tutte_le_strade():
        percorso, metodi = strada.path, strada.methods or ()
        if "POST" not in metodi:
            continue
        intero = __import__("re").sub(r"\{[^}]*\}", "1", percorso)
        parole = ("scarica", "avvia", "trova", "forziere", "chiavi", "schermo", "telefono",
                  "sincronia", "copia-esterna", "segui", "guarda", "raccolta", "giro")
        if (any(p in intero.strip("/").replace("-", "/").split("/") or p in intero.split("/")
                for p in parole) and not prova_regole.perche_no("POST", intero)):
            da_decidere.append(percorso)
    assert da_decidere == ["/doppioni/guarda", "/persone/trova/ferma"]
