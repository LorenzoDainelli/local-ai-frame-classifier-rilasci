import subprocess
import sys
from pathlib import Path

import pytest

GUARDIANO = Path(__file__).resolve().parents[1] / "strumenti" / "blocco_commit.py"
FOTO = b"\xff\xd8\xff" + bytes(range(200))


@pytest.fixture
def deposito(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(tmp_path.parent / "niente"))
    for nome, valore in (("AUTHOR", "prova"), ("COMMITTER", "prova")):
        monkeypatch.setenv(f"GIT_{nome}_NAME", valore)
        monkeypatch.setenv(f"GIT_{nome}_EMAIL", "prova@example.com")
    git("init", "-q")
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "finto.bin").write_bytes(FOTO)
    git("add", "-A")
    git("commit", "-q", "--no-verify", "-m", "prima")
    return tmp_path


def git(*cosa):
    subprocess.run(["git", "-c", "core.hooksPath=/niente", *cosa], check=True)


def guardiano():
    git("add", "-A")
    return subprocess.run([sys.executable, str(GUARDIANO)], capture_output=True, text=True,
                          check=False, encoding="utf-8")


def test_un_file_solo_spostato_passa(deposito):
    (deposito / "b").mkdir()
    (deposito / "a" / "finto.bin").rename(deposito / "b" / "altro.bin")
    assert guardiano().returncode == 0


def test_spostato_e_cambiato_anche_di_un_byte_si_ferma(deposito):
    (deposito / "a" / "finto.bin").unlink()
    (deposito / "a" / "nuovo.bin").write_bytes(FOTO + b"x")
    assert guardiano().returncode == 1


def test_una_copia_in_piu_si_ferma(deposito):
    (deposito / "copia.bin").write_bytes(FOTO)
    assert guardiano().returncode == 1


def test_cambiare_estensione_si_ferma(deposito):
    (deposito / "a" / "finto.bin").rename(deposito / "a" / "finto.jpg")
    assert guardiano().returncode == 1


def test_spostato_in_una_cartella_di_dati_si_ferma(deposito):
    (deposito / "archivio").mkdir()
    (deposito / "a" / "finto.bin").rename(deposito / "archivio" / "finto.bin")
    assert guardiano().returncode == 1


@pytest.mark.parametrize("nome", ["caffè.jpg", "è sera.txt", "due\"virgolette.jpg"])
def test_un_nome_con_gli_accenti_non_sfugge(deposito, nome):
    (deposito / nome).write_bytes(FOTO)
    esito = guardiano()
    assert esito.returncode == 1 and "JPEG" in esito.stdout


def test_le_parole_vietate_valgono_anche_per_chi_si_sposta(deposito, monkeypatch, tmp_path_factory):
    casa = tmp_path_factory.mktemp("casa")
    (casa / "parole-vietate.txt").write_text("cavallo\n", encoding="utf-8")
    (deposito / "a" / "nota.txt").write_text("un cavallo", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "--no-verify", "-m", "seconda")
    monkeypatch.setenv("OFFICINA_ARCHIVIO", str(casa))
    (deposito / "a" / "nota.txt").rename(deposito / "a" / "altra.txt")
    assert guardiano().returncode == 1
