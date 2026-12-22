from __future__ import annotations

import sqlite3
import subprocess
from types import SimpleNamespace

import pytest

from officina.sicuro import bitlocker


def _database_finto(percorso) -> None:
    finto = sqlite3.connect(percorso)
    with finto:
        finto.execute("CREATE TABLE finta (testo TEXT)")
        finto.execute("INSERT INTO finta VALUES ('un archivio finto')")
    finto.close()


@pytest.fixture(autouse=True)
def niente_ricordi():
    bitlocker.dimentica()
    yield
    bitlocker.dimentica()


def _risponde(testo: str, codice: int = 0):
    chiesti = []

    def esegui(comando, **opzioni):
        chiesti.append((comando, opzioni))
        return SimpleNamespace(returncode=codice, stdout=testo)

    return esegui, chiesti


@pytest.mark.parametrize(("detto", "atteso"), [
    ("1\r\n", bitlocker.PROTETTO), ("6", bitlocker.PROTETTO), ("3", bitlocker.PROTETTO),
    ("2", bitlocker.SPENTO), ("4", bitlocker.SPENTO), ("8", bitlocker.SPENTO),
    ("5", bitlocker.NON_SO), ("0", bitlocker.NON_SO), ("", bitlocker.NON_SO),
    ("strano", bitlocker.NON_SO)])
def test_le_risposte_di_windows_si_leggono_senza_indovinare(detto, atteso):
    esegui, chiesti = _risponde(detto)
    assert bitlocker.stato(r"D:\Officina\reale", sistema="win32", esegui=esegui) == atteso
    comando, opzioni = chiesti[0]
    assert comando[0] == "powershell.exe" and "NameSpace('D:\\')" in comando[-1]
    assert "BitLockerProtection" in comando[-1]
    assert "manage-bde" not in " ".join(comando) and "runas" not in " ".join(comando).lower()
    assert opzioni["timeout"] == bitlocker.ATTESA


def test_fuori_da_windows_o_su_disco_di_rete_non_si_avvisa_mai():
    esegui, chiesti = _risponde("2")
    assert bitlocker.stato("/home/qualcuno/archivio", sistema="linux", esegui=esegui) == bitlocker.NON_SO
    assert bitlocker.stato("/Users/qualcuno", sistema="darwin", esegui=esegui) == bitlocker.NON_SO
    assert bitlocker.stato(r"\\server\condivisa", sistema="win32", esegui=esegui) == bitlocker.NON_SO
    assert chiesti == []


def test_se_powershell_non_risponde_si_scrive_non_so():
    def esegui(comando, **opzioni):
        raise subprocess.TimeoutExpired(comando, 20)

    assert bitlocker.stato(r"C:\a", sistema="win32", esegui=esegui) == bitlocker.NON_SO
    esegui_male, _ = _risponde("2", codice=1)
    bitlocker.dimentica()
    assert bitlocker.stato(r"C:\a", sistema="win32", esegui=esegui_male) == bitlocker.NON_SO


def test_si_chiede_una_volta_sola_per_disco():
    esegui, chiesti = _risponde("2")
    bitlocker.stato(r"C:\a", sistema="win32", esegui=esegui)
    bitlocker.stato(r"c:\b", sistema="win32", esegui=esegui)
    assert len(chiesti) == 1
    assert bitlocker.gia_saputo(r"C:\z") == bitlocker.SPENTO
    assert bitlocker.gia_saputo(r"E:\z") == bitlocker.NON_SO


def test_l_avviso_e_in_italiano_semplice_e_dice_dove_accenderla():
    assert "Crittografia del dispositivo" in bitlocker.AVVISO
    assert "recuperare" in bitlocker.AVVISO


def test_il_programma_avvisa_solo_se_il_disco_e_spento_e_non_troppo_spesso(
        tmp_path, monkeypatch):
    from officina import forziere
    from officina.impostazioni import Posizione
    from officina.programma import avvio, carta

    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path / "casa"))
    radice = tmp_path / "reale"
    radice.mkdir()
    _database_finto(radice / "archivio.sqlite")
    dove = Posizione(radice, "reale")
    forziere.Forziere(dove).accendi("tre parole lunghe")
    programma = avvio.Programma.__new__(avvio.Programma)
    detti = []
    monkeypatch.setattr(programma, "avvisa", lambda titolo, testo: detti.append(testo) or True,
                        raising=False)
    monkeypatch.setattr(bitlocker, "stato", lambda percorso: bitlocker.SPENTO)
    programma._guarda_la_cifratura_del_disco(dove)
    programma._guarda_la_cifratura_del_disco(dove)
    assert detti == [bitlocker.AVVISO]
    assert carta.leggi().get(avvio.BITLOCKER_AVVISATO_IL)

    monkeypatch.setattr(bitlocker, "stato", lambda percorso: bitlocker.NON_SO)
    carta.aggiorna(**{avvio.BITLOCKER_AVVISATO_IL: None})
    programma._guarda_la_cifratura_del_disco(dove)
    assert len(detti) == 1
