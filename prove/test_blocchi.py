from __future__ import annotations

import io
import random

import pytest

from officina.sicuro import blocchi

CHIAVE = b"k" * 32


@pytest.mark.parametrize("lungo", [0, 1, blocchi.BLOCCO - 1, blocchi.BLOCCO,
                                   blocchi.BLOCCO + 1, 3 * blocchi.BLOCCO + 77])
def test_ogni_lunghezza_torna_uguale(tmp_path, lungo):
    dati = random.Random(lungo).randbytes(lungo)
    blocchi.scrivi_tutto(tmp_path / "uno", CHIAVE, "nome", [dati], blocchi.DEL_SICURO)
    with blocchi.FileCifrato(tmp_path / "uno", CHIAVE, "nome") as dentro:
        assert dentro.dimensione == lungo
        assert dentro.read() == dati


def test_scritture_e_letture_a_caso_come_un_file_vero(tmp_path, monkeypatch):
    monkeypatch.setattr(blocchi, "BLOCCO", 64)
    monkeypatch.setattr(blocchi, "SUL_DISCO", 64 + blocchi.NUMERO + blocchi.MARCA)
    monkeypatch.setattr(blocchi, "TENUTI", 2)
    for seme in range(150):
        caso = random.Random(seme)
        vero = io.BytesIO()
        file = tmp_path / f"{seme}"
        with blocchi.FileCifrato(file, CHIAVE, "n", scrivi=True) as finto:
            for _ in range(caso.randrange(1, 40)):
                dove = caso.randrange(0, 1500)
                if caso.random() < 0.6:
                    dati = caso.randbytes(caso.randrange(1, 300))
                    for uno in (vero, finto):
                        uno.seek(dove)
                        uno.write(dati)
                else:
                    quanti = caso.randrange(1, 300)
                    vero.seek(dove)
                    finto.seek(dove)
                    assert finto.read(quanti) == vero.read(quanti)
            finto.finisci()
        with blocchi.FileCifrato(file, CHIAVE, "n") as dentro:
            assert dentro.read() == vero.getvalue(), seme


@pytest.mark.parametrize("come", ["byte", "corto", "scambiati", "nome", "chiave"])
def test_ogni_guasto_si_vede(tmp_path, come):
    file = tmp_path / "uno"
    blocchi.scrivi_tutto(file, CHIAVE, "nome", [b"SEGRETO" * 100000], blocchi.DEL_FORZIERE)
    grezzo = bytearray(file.read_bytes())
    assert b"SEGRETO" not in grezzo
    if come == "byte":
        grezzo[-3] ^= 1
    elif come == "corto":
        del grezzo[-10:]
    elif come == "scambiati":
        a, b, c = (blocchi.INIZIO + n * blocchi.SUL_DISCO for n in range(3))
        grezzo[a:b], grezzo[b:c] = grezzo[b:c], grezzo[a:b]
    file.write_bytes(bytes(grezzo))
    chiave = b"x" * 32 if come == "chiave" else CHIAVE
    with pytest.raises(OSError), blocchi.FileCifrato(
            file, chiave, "altro" if come == "nome" else "nome") as dentro:
        dentro.read()


def test_un_file_a_meta_non_si_apre(tmp_path):
    with blocchi.FileCifrato(tmp_path / "uno", CHIAVE, "nome", scrivi=True) as fuori:
        fuori.write(b"SEGRETO" * 200000)
    assert b"SEGRETO" not in (tmp_path / "uno").read_bytes()
    with pytest.raises(OSError):
        blocchi.FileCifrato(tmp_path / "uno", CHIAVE, "nome")
