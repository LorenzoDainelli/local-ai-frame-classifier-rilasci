from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from officina import forziere
from officina.archivio import accesso
from officina.archivio.database import uno
from officina.errori import ErroreOfficina
from officina.miglioria import coda
from officina.ritocco import copia
from officina.sicuro import figli
from prove import test_miglioria as base_miglioria
from prove import test_ritocco as base_ritocco
from prove.figli_finti import aspetta
from prove.ricevuti_finti import PAROLA, in_chiaro, nel_forziere
from prove.test_ricevuti_operazioni import _contenuti, _primo, _riapri

pytest.importorskip("sqlcipher3")
RADICE = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def a_parte(monkeypatch):
    from officina.web import in_disparte

    monkeypatch.setattr(in_disparte, "A_PARTE", True)
    yield in_disparte
    in_disparte.chiudi(1.0)
    accesso.chiudi(con_copia=False)
    forziere.dimentica_tutte_le_chiavi()


@pytest.fixture
def in_chiaro_o_no(archivio, tmp_path):
    dove = tmp_path / "foto"
    base_miglioria._jpeg(dove / "piccola.jpg", (640, 480), "2016:02:03 04:05:06")
    base_miglioria.importato.__wrapped__(archivio, dove)
    return archivio


@pytest.fixture
def chiuso(in_chiaro_o_no):
    return nel_forziere(in_chiaro_o_no)


@pytest.fixture(params=["spento", "acceso"])
def tutti_e_due(request, in_chiaro_o_no):
    return nel_forziere(in_chiaro_o_no) if request.param == "acceso" else in_chiaro_o_no


def _lancia(in_disparte, archivio, avvio: str, argomenti: tuple = (), **altro):
    from officina.web.lavori import Lavoro

    lavoro = Lavoro("finto")
    assert in_disparte.lancia(lavoro, "miglioramento", archivio.dove.nome,
                              "prove.figli_finti:" + avvio, argomenti, **altro)
    return lavoro


def _in_coda(archivio) -> int:
    scatto = _primo(archivio, "immagine")["scatto_id"]
    with archivio.scrittura() as connessione:
        coda.metti(connessione, [scatto])
    return scatto


def _finisce(che, entro: float = 20.0) -> bool:
    scadenza = time.monotonic() + entro
    while not che():
        if time.monotonic() > scadenza:
            return False
        time.sleep(0.05)
    return True


def _morto(file: Path) -> bool:
    pid = int(file.read_text(encoding="utf-8"))
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = ctypes.c_void_p
        maniglia = kernel.OpenProcess(figli.ASPETTA_E_BASTA, False, pid)
        if not maniglia:
            return True
        finito = kernel.WaitForSingleObject(ctypes.c_void_p(maniglia), 0) == 0
        kernel.CloseHandle(ctypes.c_void_p(maniglia))
        return finito
    stato = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True,
                           text=True, check=False).stdout.strip()
    return not stato or stato.startswith("Z")


def _intero(archivio) -> None:
    from officina.archivio import chiusura

    assert archivio.e_aperto and accesso.aperto() is archivio
    assert (archivio.dove.radice / chiusura.SEGNO).exists()
    with archivio.lettura() as connessione:
        assert uno(connessione, "PRAGMA quick_check")[0] == "ok"
    if forziere.per(archivio.dove).acceso:
        assert forziere.per(archivio.dove).aperto


def test_l_intelligenza_gira_di_la_col_forziere_acceso_e_spento(tutti_e_due, a_parte):
    from officina.web.strade import intelligenza

    a_parte.ponte("finto", ["volti"], "prove.figli_finti:conta_nella_fila")
    sotto = intelligenza.sotto_lavoro_ia("volti")
    assert list(sotto.righe)[-1].startswith("pid ") and sotto.numeri["fatti"] == 1
    assert tutti_e_due.stato("di_la") == 7
    _intero(tutti_e_due)


def test_i_doppioni_girano_di_la_col_forziere_acceso_e_spento(tutti_e_due):
    from fastapi.testclient import TestClient

    from officina.web.server import app
    from officina.web.strade import comune

    cliente = TestClient(app, client=("127.0.0.1", 51000))
    for strada in ("/doppioni/conta", "/doppioni/cerca"):
        cliente.post(strada, follow_redirects=False)
        assert comune.lavoro_doppioni.aspetta_che_finisca(90)
        assert comune.lavoro_doppioni.guasto == ""
    _intero(tutti_e_due)


def test_il_miglioramento_gira_di_la_col_forziere_acceso_e_spento(tutti_e_due, a_parte):
    archivio = tutti_e_due
    acceso = forziere.per(archivio.dove).acceso
    _in_coda(archivio)
    lavoro = _lancia(a_parte, archivio, "migliora", ferma_con="prove.figli_finti:ferma")
    assert lavoro.aspetta_che_finisca(120) and lavoro.guasto == ""
    [riga] = base_miglioria._riga(archivio, coda.DA_RIVEDERE)
    if acceso:
        assert in_chiaro(archivio) == [] and len(_contenuti(archivio)) == 2
        assert not Path(riga["in_revisione"]).exists()
    else:
        assert Path(riga["in_revisione"]).exists()
    _intero(archivio)
    assert not list(archivio.dove.radice.parent.glob("*.vivo"))


def test_ucciso_il_figlio_il_padre_richiude_e_non_perde_niente(chiuso, a_parte, tmp_path):
    prima = _contenuti(chiuso)
    _in_coda(chiuso)
    lavoro = _lancia(a_parte, chiuso, "migliora_senza_fine", (str(tmp_path),))
    aspetta(tmp_path / "nipote")
    assert len(in_chiaro(chiuso)) >= 2
    a_parte._processi["miglioramento"]["processo"].kill()
    assert lavoro.aspetta_che_finisca(60)
    assert lavoro.guasto == a_parte.SI_E_CHIUSA
    assert _morto(tmp_path / "nipote")
    assert in_chiaro(chiuso) == []
    dopo = _contenuti(chiuso)
    assert all(dopo[impronta] == quanti for impronta, quanti in prima.items())
    assert not list(chiuso.dove.radice.glob(".prestito-*"))
    time.sleep(0.5)
    assert in_chiaro(chiuso) == []
    assert not [file for file in chiuso.dove.radice.rglob("*")
                if file.is_file() and b"SEGRETO" in file.read_bytes()]
    _intero(chiuso)


def test_padre_e_figlio_sullo_stesso_scatto_non_si_tolgono_i_file(chiuso, a_parte, tmp_path):
    file = _primo(chiuso, "immagine")
    _in_coda(chiuso)
    lavoro = _lancia(a_parte, chiuso, "migliora_con_calma", (str(tmp_path),))
    aspetta(tmp_path / "dentro")
    try:
        copia.metti(chiuso, file["id"], [base_ritocco._volto(base_ritocco.ZONA_A, misura=1)])
        ritoccato = True
    except ErroreOfficina:
        ritoccato = False
    assert in_chiaro(chiuso) != []
    (tmp_path / "via").write_text("si", encoding="utf-8")
    assert lavoro.aspetta_che_finisca(120) and lavoro.guasto == ""
    assert in_chiaro(chiuso) == []
    dentro = _contenuti(chiuso)
    assert dentro[file["impronta"]] == 1 and set(dentro.values()) == {1}
    assert len(dentro) == 2 + ritoccato and ritoccato
    [riga] = base_miglioria._riga(chiuso)
    assert riga["stato"] in (coda.DA_RIVEDERE, coda.FALLITA)
    _intero(_riapri())


def test_chiudere_l_archivio_ferma_il_figlio_e_chiude_tutto(chiuso, a_parte, tmp_path):
    prima = _contenuti(chiuso)
    _in_coda(chiuso)
    _lancia(a_parte, chiuso, "migliora_senza_fine", (str(tmp_path),))
    aspetta(tmp_path / "nipote")
    accesso.chiudi(con_copia=False)
    assert not a_parte.sta_girando("miglioramento")
    assert _finisce(lambda: _morto(tmp_path / "nipote"))
    assert forziere.chiave_aperta(chiuso.dove.radice) is None
    archivio = accesso.apri("finto", password=PAROLA)
    assert in_chiaro(archivio) == []
    dopo = _contenuti(archivio)
    assert all(dopo[impronta] == quanti for impronta, quanti in prima.items())


def test_ucciso_il_padre_muoiono_anche_figlio_e_nipote_e_al_riavvio_si_richiude(
        chiuso, tmp_path):
    prima = _contenuti(chiuso)
    _in_coda(chiuso)
    accesso.chiudi(con_copia=False)
    segni = tmp_path / "segni"
    segni.mkdir()
    padre = subprocess.Popen([sys.executable, "-m", "prove.figli_finti", str(segni)],
                             stdin=subprocess.PIPE, cwd=str(RADICE), text=True)
    padre.stdin.write(PAROLA + "\n")
    padre.stdin.flush()
    aspetta(segni / "figlio")
    padre.kill()
    padre.wait()
    archivio = accesso.apri("finto", password=PAROLA)
    assert _morto(segni / "figlio") and _morto(segni / "nipote")
    assert in_chiaro(archivio) == []
    time.sleep(0.5)
    assert in_chiaro(archivio) == []
    dopo = _contenuti(archivio)
    assert all(dopo[impronta] == quanti for impronta, quanti in prima.items())
    _intero(archivio)


def test_con_un_figlio_ancora_vivo_non_si_riapre_e_non_si_tocca_niente(chiuso, monkeypatch):
    accesso.chiudi(con_copia=False)
    monkeypatch.setattr(figli, "ATTESA", 0.3)
    segno = str(chiuso.dove.radice.parent / ".finto.figlio-prova.vivo")
    altro = subprocess.Popen(
        [sys.executable, "-c",
         ("import sys, time\nfrom officina.sicuro import figli\nfigli.segna(sys.argv[1])\n"
          "print('si', flush=True)\ntime.sleep(60)"), segno],
        stdout=subprocess.PIPE, cwd=str(RADICE), text=True)
    try:
        assert altro.stdout.readline().strip() == "si"
        with pytest.raises(ErroreOfficina) as preso:
            accesso.apri("finto", password=PAROLA)
        assert preso.value.codice == "figlio_vivo"
    finally:
        altro.kill()
        altro.wait()
    assert accesso.apri("finto", password=PAROLA).e_aperto
    assert not Path(segno).exists()


@pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="serve /proc")
def test_la_chiave_non_si_vede_da_nessuna_parte(chiuso, a_parte, tmp_path):
    chiave = forziere.chiave_aperta(chiuso.dove.radice)
    assert chiave.hex() not in repr(accesso.legame("finto"))
    _in_coda(chiuso)
    lavoro = _lancia(a_parte, chiuso, "migliora_senza_fine", (str(tmp_path),))
    aspetta(tmp_path / "nipote")
    figlio = a_parte._processi["miglioramento"]["processo"].pid
    nipote = int((tmp_path / "nipote").read_text(encoding="utf-8"))
    forme = (chiave.hex(), repr(chiave), PAROLA)
    for pid in (figlio, nipote):
        visto = (Path(f"/proc/{pid}/cmdline").read_bytes()
                 + Path(f"/proc/{pid}/environ").read_bytes())
        assert chiave not in visto
        assert not any(forma.encode() in visto for forma in forme)
    for file in tmp_path.rglob("*"):
        if file.is_file():
            dati = file.read_bytes()
            assert chiave not in dati and chiave.hex().encode() not in dati
    a_parte._processi["miglioramento"]["processo"].kill()
    lavoro.aspetta_che_finisca(60)
