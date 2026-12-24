from __future__ import annotations

from pathlib import Path

from strumenti import blocco_commit

RADICE = Path(__file__).resolve().parents[1]
SAGOME = "officina/finto/sagome_pubbliche.zip"
FRASI = "officina/ritocco/frasi_wan.safetensors"
FRASE_FOTO = "officina/ritocco/frasi_flux.safetensors"


def test_passano_solo_i_tre_file_approvati():
    assert list(blocco_commit.AMMESSI_DALL_UTENTE) == [SAGOME, FRASI, FRASE_FOTO]
    for nome in (SAGOME, FRASI, FRASE_FOTO):
        assert blocco_commit.controlla(nome, (RADICE / nome).read_bytes(), []) == []


def test_un_altro_modello_resta_bloccato():
    dentro = (RADICE / FRASI).read_bytes()
    assert blocco_commit.controlla(FRASI, dentro + b"x", [])
    assert blocco_commit.controlla("officina/ritocco/altro.safetensors", dentro, [])


def test_se_cambia_un_byte_o_il_posto_si_blocca():
    dentro = (RADICE / SAGOME).read_bytes()
    assert blocco_commit.controlla(SAGOME, dentro + b"x", [])
    assert blocco_commit.controlla("officina/finto/altro.zip", dentro, [])


def test_foto_database_e_zip_restano_bloccati():
    for nome, dentro in (("a.zip", b"PK"), ("a.jpg", b""), ("foto.txt", b"\xff\xd8\xff"),
                         ("archivio.sqlite", b""), ("dati/a.txt", b"")):
        assert blocco_commit.controlla(nome, dentro, []), nome
