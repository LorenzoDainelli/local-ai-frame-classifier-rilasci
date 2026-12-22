from __future__ import annotations

import argparse
import contextlib
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

QUI = Path(__file__).resolve().parent
CASA = QUI.parent
PAROLA = "tre parole che ricordo bene"
NOME = "finto"
PRIMA = "uno"
DOPO = "due"
VERSIONI = (PRIMA, DOPO)
QUESTO = "questo"
ALTRO = "altro"
MINIATURA = "/miniatura/*"
QUANTE = 45_000
MINIATURE = 4_000
CALDE = 100
PER_GIRO = 20
FREDDE = 6
DOPO_UNA_SCRITTURA = 60
SOGLIA_MS = 1.0
RICAMPIONI = 2000
SPENTI = ("pagella", "proposte")


def ambiente(radice: Path) -> dict:
    return {**os.environ, "OFFICINA_ARCHIVIO": str(radice),
            "OFFICINA_CASA_PROGRAMMA": str(radice.parent / f"casa-{radice.name}"),
            "HF_HUB_OFFLINE": "1", "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


def prepara_il_codice(codice: Path) -> None:
    for cartella in (QUI, codice):
        with contextlib.suppress(ValueError):
            sys.path.remove(str(cartella))
        sys.path.insert(0, str(cartella))


def resta_alla_versione_uno() -> None:
    from officina import forziere

    if hasattr(forziere, "_cifrato_sempre_possibile"):
        forziere._cifrato_sempre_possibile = lambda: False


def costruisci(radice: Path, quante: int, miniature: int) -> None:
    import cronometro

    from officina.archivio import accesso, database

    archivio = cronometro.costruisci(radice, quante)
    caso = random.Random(3)
    with archivio.scrittura() as connessione:
        connessione.executemany(
            "INSERT INTO impronte (scatto_id, file_id, descrittore, versione, inquadratura, "
            "metodo, dimensione, valori, calcolata_il) VALUES (?, ?, 'grande', '1', 'intera', "
            "'pieno', 768, ?, '2024-01-01T00:00:00Z')",
            [(s, s, caso.randbytes(3072)) for s in range(1, quante + 1)])
        righe = [tuple(r) for r in connessione.execute(
            "SELECT id, impronta FROM file_media ORDER BY id LIMIT ?", (miniature,))]
    nomi = []
    for file_id, impronta in righe:
        nome = archivio.nome_miniatura(impronta, 256)
        archivio.scrivi_miniatura(nome, b"\x00\x00\x00\x1cftypavif" + caso.randbytes(9000))
        nomi.append((nome, file_id))
    with archivio.scrittura() as connessione:
        connessione.executemany("UPDATE file_media SET miniatura = ? WHERE id = ?", nomi)
        database.impara_com_e_fatto(connessione)
    accesso.chiudi(con_copia=False)


def accendi(versione: str) -> None:
    from officina import forziere
    from officina.impostazioni import posizione

    if versione == PRIMA:
        resta_alla_versione_uno()
    cassa = forziere.per(posizione(NOME))
    cassa.accendi(PAROLA)
    voluta = 1 if versione == PRIMA else 2
    if getattr(cassa, "versione", 1) != voluta:
        raise SystemExit(f"Il Forziere è alla versione {cassa.versione} e non alla {voluta}: "
                         "manca sqlcipher3-wheels?")


def _senza_i_lavori_dietro() -> None:
    parti = threading.Thread.start

    def parti_se_serve(filo):
        if filo.name.startswith(SPENTI):
            filo._target = lambda *_, **__: None
        return parti(filo)

    threading.Thread.start = parti_se_serve


def servi(versione: str) -> None:
    risposte = sys.stdout
    sys.stdout = sys.stderr

    def rispondi(cosa) -> None:
        risposte.write(json.dumps(cosa) + "\n")
        risposte.flush()

    _senza_i_lavori_dietro()
    if versione == PRIMA:
        resta_alla_versione_uno()
    from fastapi.testclient import TestClient

    from officina.archivio import accesso
    from officina.web import in_disparte, origine
    from officina.web.server import app

    in_disparte.A_PARTE = False
    cliente = TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 51000))
    cliente.cookies.set(origine.BISCOTTO_DELLA_FINESTRA, origine.chiave_della_finestra())
    rispondi({"pronto": True})
    for riga in sys.stdin:
        cosa = json.loads(riga)
        if cosa["fai"] == "apri":
            inizio = time.perf_counter()
            accesso.apri(NOME, password=PAROLA)
            rispondi({"ms": (time.perf_counter() - inizio) * 1000})
        elif cosa["fai"] == "scalda":
            rispondi({"ms": _aspetta_la_memoria()})
        elif cosa["fai"] == "scrivi":
            _scrivi(cosa["dove"])
            rispondi({"ms": 0.0})
        elif cosa["fai"] == "pagina":
            inizio = time.perf_counter()
            risposta = cliente.get(cosa["dove"])
            rispondi({"ms": (time.perf_counter() - inizio) * 1000,
                      "codice": risposta.status_code, "peso": len(risposta.content)})
        else:
            break
    for connessione in _un_altro:
        connessione.close()
    accesso.chiudi(con_copia=False)
    rispondi({"chiuso": True})


_un_altro: list = []


def _scrivi(chi: str) -> None:
    from officina.archivio import accesso, database

    archivio = accesso.aperto()
    if chi == QUESTO:
        archivio.salva_stato("gara_cifrato", random.random())
        return
    if not _un_altro:
        _un_altro.append(database.connetti(archivio.dove.database))
    database.scrivi_stato(_un_altro[0], "gara_cifrato", random.random())


def _aspetta_la_memoria() -> float:
    inizio = time.perf_counter()
    try:
        from officina.archivio import in_memoria
    except ImportError:
        return 0.0
    from officina.archivio import accesso, motore

    if hasattr(motore, "e_cifrata") and motore.e_cifrata(accesso.aperto().connessione):
        while not in_memoria.pronto() and time.perf_counter() - inizio < 600:
            time.sleep(0.02)
    return (time.perf_counter() - inizio) * 1000


class Servitore:

    def __init__(self, radice: Path, versione: str, codice: Path, scarti):
        self.versione = versione
        self._processo = subprocess.Popen(
            [sys.executable, "-W", "ignore", str(Path(__file__).resolve()), "--servi", versione,
             "--codice", str(codice)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=scarti, text=True,
            encoding="utf-8", env=ambiente(radice), cwd=str(codice))
        self._leggi()

    def _leggi(self) -> dict:
        riga = self._processo.stdout.readline()
        if not riga:
            raise SystemExit(f"Il programma della versione {self.versione} si è fermato: "
                             "guarda il file «errori.txt» nella cartella della gara.")
        return json.loads(riga)

    def chiedi(self, fai: str, dove: str = "") -> dict:
        self._processo.stdin.write(json.dumps({"fai": fai, "dove": dove}) + "\n")
        self._processo.stdin.flush()
        return self._leggi()

    def chiudi(self) -> None:
        self.chiedi("chiudi")
        self._processo.stdin.close()
        self._processo.wait(timeout=600)


def _indirizzo(pagina: str, numero: int, miniature: int) -> str:
    return pagina.replace("*", str(1 + (numero * 211) % miniature))


def p95(valori: list[float]) -> float:
    ordinati = sorted(valori)
    return ordinati[round(0.95 * (len(ordinati) - 1))]


def incertezza(prima: list[float], dopo: list[float], quale, blocco: int) -> tuple:
    caso = random.Random(1)
    lati = [[lato[i:i + blocco] for i in range(0, len(lato), blocco)] for lato in (prima, dopo)]
    differenze = []
    for _ in range(RICAMPIONI):
        a, b = ([valore for pezzo in caso.choices(pezzi, k=len(pezzi))
                 for valore in caso.choices(pezzo, k=len(pezzo))] for pezzi in lati)
        differenze.append(quale(b) - quale(a))
    differenze.sort()
    return differenze[int(0.025 * RICAMPIONI)], differenze[int(0.975 * RICAMPIONI) - 1]


def a_freddo(radici: dict, codici: dict, pagine: list[str], giri: int, miniature: int,
             scarti) -> dict:
    tempi = {v: {"sblocco": [], "sblocco e prima pagina": [], **{p: [] for p in pagine}}
             for v in VERSIONI}
    for giro in range(giri):
        for versione in (VERSIONI if giro % 2 == 0 else VERSIONI[::-1]):
            servitore = Servitore(radici[versione], versione, codici[versione], scarti)
            suoi = tempi[versione]
            suoi["sblocco"].append(servitore.chiedi("apri")["ms"])
            for numero, pagina in enumerate(pagine):
                suoi[pagina].append(servitore.chiedi(
                    "pagina", _indirizzo(pagina, 0, miniature))["ms"])
                if numero == 0:
                    suoi["sblocco e prima pagina"].append(suoi["sblocco"][-1] + suoi[pagina][-1])
            servitore.chiudi()
        print(f"a freddo: giro {giro + 1} di {giri}", flush=True)
    return tempi


def a_caldo(radici: dict, codici: dict, pagine: list[str], volte: int, miniature: int,
            scarti, scrive: str | None = None) -> tuple[dict, list[str]]:
    tempi = {v: {p: [] for p in pagine} for v in VERSIONI}
    risposte: dict[str, dict[str, int]] = {}
    giri = max(1, round(volte / PER_GIRO))
    for giro in range(giri):
        for versione in (VERSIONI if giro % 2 == 0 else VERSIONI[::-1]):
            servitore = Servitore(radici[versione], versione, codici[versione], scarti)
            servitore.chiedi("apri")
            servitore.chiedi("scalda")
            for pagina in pagine:
                for numero in range(2):
                    servitore.chiedi("pagina", _indirizzo(pagina, numero, miniature))
            for pagina in pagine:
                for numero in range(giro * PER_GIRO, (giro + 1) * PER_GIRO):
                    dove = _indirizzo(pagina, numero + 2, miniature)
                    if scrive:
                        servitore.chiedi("scrivi", scrive)
                    avuta = servitore.chiedi("pagina", dove)
                    tempi[versione][pagina].append(avuta["ms"])
                    risposte.setdefault(dove, {})[versione] = avuta["codice"]
            servitore.chiudi()
        print(f"{'dopo una scrittura' if scrive else 'a caldo'}: giro {giro + 1} di {giri}",
              flush=True)
    guasti = [f"{dove}: {avute}" for dove, avute in sorted(risposte.items())
              if len(set(avute.values())) != 1 or max(avute.values()) >= 400]
    return tempi, guasti


def tabella(titolo: str, tempi: dict, blocco: int = 1) -> list[str]:
    print(f"\n{titolo} (millisecondi; versione 1 = Forziere di prima aperto, "
          "versione 2 = sempre cifrato)")
    print(f"{'pagina':26} {'n':>4} {'v1 med':>8} {'v2 med':>8} {'diff':>7} "
          f"{'95% della diff':>17} {'v1 p95':>8} {'v2 p95':>8} {'diff':>7} {'95% della diff':>17}")
    peggiorate = []
    for pagina, prima in tempi[PRIMA].items():
        dopo = tempi[DOPO][pagina]
        diff = statistics.median(dopo) - statistics.median(prima)
        diff95 = p95(dopo) - p95(prima)
        da, a = incertezza(prima, dopo, statistics.median, blocco)
        da95, a95 = incertezza(prima, dopo, p95, blocco)
        segno = ""
        if diff >= SOGLIA_MS:
            segno = " PEGGIO" if da > 0 else " forse"
            peggiorate.append(pagina + ("" if da > 0 else " (non è certo)"))
        elif diff95 >= SOGLIA_MS and da95 > 0:
            segno = " PEGGIO nel p95"
            peggiorate.append(pagina + " (p95)")
        print(f"{pagina[:26]:26} {len(dopo):>4} {statistics.median(prima):8.2f} "
              f"{statistics.median(dopo):8.2f} {diff:+7.2f} {f'{da:+.2f}..{a:+.2f}':>17} "
              f"{p95(prima):8.2f} {p95(dopo):8.2f} {diff95:+7.2f} "
              f"{f'{da95:+.2f}..{a95:+.2f}':>17}{segno}")
    print("Peggiorate di 1 ms o più:", ", ".join(peggiorate) or "nessuna")
    return peggiorate


def _da_solo(codice: Path, radice: Path, *cosa: str) -> None:
    subprocess.run([sys.executable, "-W", "ignore", str(Path(__file__).resolve()),
                    "--codice", str(codice), *cosa], env=ambiente(radice), cwd=str(codice),
                   check=True)


def prepara(casa: Path, codici: dict, quante: int, miniature: int,
            col_forziere: bool = True) -> dict:
    base = casa / "base"
    radici = {versione: casa / f"versione-{versione}" for versione in VERSIONI}
    inizio = time.perf_counter()
    if not (base / NOME).exists():
        _da_solo(CASA, base, "--costruisci", str(base), "--quante", str(quante),
                 "--miniature", str(miniature))
    for versione, radice in radici.items():
        if not radice.exists():
            shutil.copytree(base, radice)
            if col_forziere:
                _da_solo(codici[versione], radice, "--accendi", versione)
    print(f"Archivio finto pronto in {time.perf_counter() - inizio:.0f} secondi: "
          f"{quante} scatti, {miniature} miniature.", flush=True)
    return radici


def _domande() -> argparse.Namespace:
    leggi = argparse.ArgumentParser(
        description="Confronta le pagine con il Forziere versione 1 aperto e con la versione 2.")
    leggi.add_argument("--quante", type=int, default=QUANTE)
    leggi.add_argument("--miniature", type=int, default=MINIATURE)
    leggi.add_argument("--calde", type=int, default=CALDE)
    leggi.add_argument("--fredde", type=int, default=FREDDE)
    leggi.add_argument("--dopo-una-scrittura", type=int, default=DOPO_UNA_SCRITTURA)
    leggi.add_argument("--chi-scrive", choices=(ALTRO, QUESTO), default=ALTRO,
                       help="«altro»: un lavoro in un altro processo; «questo»: il programma")
    leggi.add_argument("--pagine", nargs="*")
    leggi.add_argument("--pezzo", default="1/1", help="quali pagine: 2/5 = il secondo di cinque")
    leggi.add_argument("--senza-forziere", action="store_true",
                       help="confronta i due codici con l'archivio senza password")
    leggi.add_argument("--cartella", type=Path)
    leggi.add_argument("--codice-di-prima", type=Path)
    leggi.add_argument("--uscita", type=Path)
    leggi.add_argument("--codice", type=Path, default=CASA, help=argparse.SUPPRESS)
    leggi.add_argument("--servi", choices=VERSIONI, help=argparse.SUPPRESS)
    leggi.add_argument("--accendi", choices=VERSIONI, help=argparse.SUPPRESS)
    leggi.add_argument("--costruisci", type=Path, help=argparse.SUPPRESS)
    return leggi.parse_args()


def del_pezzo(pagine: list[str], pezzo: str) -> list[str]:
    numero, quanti = (int(parte) for parte in pezzo.split("/"))
    if not 1 <= numero <= quanti:
        raise SystemExit(f"Il pezzo {pezzo} non esiste.")
    return pagine[numero - 1::quanti]


def gara(scelte: argparse.Namespace, casa: Path) -> None:
    import cronometro

    codici = {PRIMA: (scelte.codice_di_prima or CASA).resolve(), DOPO: CASA}
    miniature = max(1, min(scelte.miniature, scelte.quante))
    radici = prepara(casa, codici, scelte.quante, miniature, not scelte.senza_forziere)
    pagine = del_pezzo(scelte.pagine or [*cronometro.PAGINE, MINIATURA], scelte.pezzo)
    if scelte.senza_forziere:
        print("Senza password: versione 1 = codice di prima, versione 2 = codice di adesso.")
    risultati = {}
    with open(casa / "errori.txt", "a", encoding="utf-8") as scarti:
        if scelte.fredde:
            risultati["freddo"] = a_freddo(radici, codici, pagine, scelte.fredde, miniature,
                                           scarti)
        guasti = []
        if scelte.calde:
            risultati["caldo"], guasti = a_caldo(radici, codici, pagine, scelte.calde,
                                                 miniature, scarti)
        if scelte.dopo_una_scrittura:
            risultati["dopo una scrittura"], altri = a_caldo(
                radici, codici, pagine, scelte.dopo_una_scrittura, miniature, scarti,
                scelte.chi_scrive)
            guasti += altri
    if "freddo" in risultati:
        tabella("A FREDDO, la prima volta dopo lo sblocco", risultati["freddo"])
    if "caldo" in risultati:
        tabella(f"A CALDO, giri alternati di {PER_GIRO} richieste per pagina", risultati["caldo"],
                PER_GIRO)
    if "dopo una scrittura" in risultati:
        tabella("DOPO UNA SCRITTURA, la prima volta che si apre la pagina dopo una modifica",
                risultati["dopo una scrittura"], PER_GIRO)
    if guasti:
        print("Risposte diverse o con errore:", "; ".join(guasti[:20]))
    if scelte.uscita:
        scelte.uscita.write_text(json.dumps(risultati), encoding="utf-8")


def main() -> None:
    for uscita in (sys.stdout, sys.stderr):
        uscita.reconfigure(encoding="utf-8", errors="replace")
    scelte = _domande()
    prepara_il_codice(scelte.codice.resolve())
    if scelte.servi:
        servi(scelte.servi)
    elif scelte.accendi:
        accendi(scelte.accendi)
    elif scelte.costruisci:
        costruisci(scelte.costruisci, scelte.quante, scelte.miniature)
    elif scelte.cartella:
        scelte.cartella.mkdir(parents=True, exist_ok=True)
        gara(scelte, scelte.cartella.resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="gara-cifrato-",
                                         ignore_cleanup_errors=True) as casa:
            gara(scelte, Path(casa).resolve())


if __name__ == "__main__":
    main()
