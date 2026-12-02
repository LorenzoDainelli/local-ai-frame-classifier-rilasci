from __future__ import annotations

import os
from pathlib import Path

import pytest

from officina.archivio.database import adesso, inserisci, tutti, uno
from officina.miglioria import attesa, coda, ordine, scambio, video as miglioria_video
from officina.ritocco import tagli
from prove.test_taglio import _importa, _quadri, _video
from prove.test_tagli_editor import CestinoFinto


def _l_originale(archivio, cartella: Path):
    _video(cartella / "IMG_0001.MP4")
    _importa(archivio, cartella)
    with archivio.lettura() as connessione:
        return uno(connessione, "SELECT s.id AS scatto, f.id AS file, f.impronta FROM scatti s "
                   "JOIN file_media f ON f.scatto_id = s.id WHERE s.genere = 'video'")


def _storto(da: Path, verso: Path) -> None:
    import av

    with av.open(str(da)) as dentro, av.open(str(verso), "w", format="mp4") as fuori:
        traccia = fuori.add_stream("libx264", rate=10)
        traccia.width, traccia.height, traccia.pix_fmt = 192, 128, "yuv420p"
        traccia.options = {"g": "7", "keyint_min": "7", "sc_threshold": "0"}
        for quadro in dentro.decode(video=0):
            nuovo = quadro.reformat(width=192, height=128, format="yuv420p")
            nuovo.pict_type = av.video.frame.PictureType.NONE
            for pacchetto in traccia.encode(nuovo):
                fuori.mux(pacchetto)
        for pacchetto in traccia.encode():
            fuori.mux(pacchetto)


def _migliorato(archivio, cartella: Path, riga, allineato: bool = True) -> tuple[Path, Path]:
    originale = cartella / "IMG_0001.MP4"
    spostato = attesa.dove_va_l_originale(originale)
    spostato.parent.mkdir(parents=True)
    os.replace(originale, spostato)
    if allineato:
        miglioria_video.lavora(spostato, originale, 192, 128,
                               lambda quadri: (q[::-1].copy() for q in quadri))
    else:
        _storto(spostato, originale)
    with archivio.scrittura() as connessione:
        scambio.cambia_il_percorso(connessione, riga["file"], originale, spostato)
        inserisci(connessione,
                  "INSERT INTO migliorie (file_id, scatto_id, stato, impronta_originale, "
                  "percorso_originale, percorso_spostato, percorso_migliorata, "
                  "impronta_migliorata, messa_il) VALUES (?,?,?,?,?,?,?,?,?)",
                  riga["file"], riga["scatto"], coda.APPROVATA, riga["impronta"],
                  str(originale), str(spostato), str(originale), "migliorata", adesso())
    return originale, spostato


def _in_coda(archivio) -> dict[int, int]:
    with archivio.lettura() as connessione:
        return {r["scatto_id"]: r["id"] for r in tutti(
            connessione, "SELECT id, scatto_id FROM migliorie WHERE stato = ?", coda.IN_CODA)}


def test_il_taglio_di_un_migliorato_storto_parte_dall_originale_e_va_in_coda(archivio,
                                                                             tmp_path):
    cartella = tmp_path / "foto"
    riga = _l_originale(archivio, cartella)
    migliorato, spostato = _migliorato(archivio, cartella, riga, allineato=False)
    prima = _quadri(spostato)
    fatto = tagli.fai(archivio, riga["scatto"], [(2.0, 4.0)], "unico")
    nome = fatto["nomi"][0]
    assert (cartella / nome).exists() and not (spostato.parent / nome).exists()
    assert _quadri(cartella / nome) == prima[20:40]
    assert set(_in_coda(archivio)) == {fatto["scatto"]}
    assert any("partendo dall'originale" in a for a in fatto["avvisi"])
    assert migliorato.exists() and spostato.exists()


def test_un_migliorato_allineato_si_taglia_a_coppia(archivio, tmp_path, monkeypatch):
    cestino = CestinoFinto(tmp_path / "cestino")
    monkeypatch.setattr(tagli, "_cestino", lambda: cestino)
    cartella = tmp_path / "foto"
    riga = _l_originale(archivio, cartella)
    migliorato, spostato = _migliorato(archivio, cartella, riga)
    originali, migliorati = _quadri(spostato), _quadri(migliorato)
    fatto = tagli.fai(archivio, riga["scatto"], [(2.0, 4.0), (5.0, 6.0)], "separati")
    assert _in_coda(archivio) == {}
    assert any("già migliorati" in a for a in fatto["avvisi"])
    with archivio.lettura() as connessione:
        righe = tutti(connessione, "SELECT m.*, p.percorso FROM migliorie m JOIN percorsi p "
                      "ON p.file_id = m.file_id WHERE m.scatto_id IN (SELECT value FROM "
                      "json_each(?)) ORDER BY m.scatto_id", __import__("json").dumps(
                          fatto["fatti"]))
    assert [r["stato"] for r in righe] == [coda.APPROVATA, coda.APPROVATA]
    attesi = [(20, 40), (50, 60)]
    for r, (da, a) in zip(sorted(righe, key=lambda r: r["percorso"]), attesi, strict=True):
        pezzo, suo = Path(r["percorso"]), Path(r["percorso_migliorata"])
        assert pezzo.parent == spostato.parent and suo.parent == cartella
        assert Path(r["percorso_spostato"]) == pezzo
        assert _quadri(pezzo) == originali[da:a]
        assert _quadri(suo) == migliorati[da:a]
    annullato = tagli.annulla(archivio, fatto["salvataggio"])
    assert annullato["tolti"] == 2
    for r in righe:
        assert not Path(r["percorso"]).exists()
        assert not Path(r["percorso_migliorata"]).exists()
    assert migliorato.exists() and spostato.exists()


def test_se_l_intero_era_in_coda_esce_e_entrano_i_tagli(archivio, tmp_path, monkeypatch):
    cestino = CestinoFinto(tmp_path / "cestino")
    monkeypatch.setattr(tagli, "_cestino", lambda: cestino)
    riga = _l_originale(archivio, tmp_path / "foto")
    with archivio.scrittura() as connessione:
        assert coda.metti(connessione, [riga["scatto"]], False).messi == 1
    assert set(_in_coda(archivio)) == {riga["scatto"]}
    fatto = tagli.fai(archivio, riga["scatto"], [(1.0, 2.0), (4.0, 5.0)], "separati")
    assert set(_in_coda(archivio)) == set(fatto["fatti"])
    assert any("uscito dalla coda" in a for a in fatto["avvisi"])
    tagli.annulla(archivio, fatto["salvataggio"])
    assert _in_coda(archivio) == {}


def test_un_video_coi_tagli_si_migliora_intero_solo_se_lo_chiedi(archivio, tmp_path):
    riga = _l_originale(archivio, tmp_path / "foto")
    fatto = tagli.fai(archivio, riga["scatto"], [(1.0, 3.0)], "unico")
    assert _in_coda(archivio) == {}
    with archivio.scrittura() as connessione:
        esito = coda.metti(connessione, [riga["scatto"]], False)
    assert esito.interi_coi_tagli == 1 and "1 video intero resta fuori" in esito.a_parole()
    assert set(_in_coda(archivio)) == {fatto["scatto"]}
    with archivio.scrittura() as connessione:
        assert coda.metti(connessione, [riga["scatto"]], False,
                          anche_gli_interi=True).messi == 1
        righe = ordine.in_coda(connessione)
    numeri = [r["scatto_id"] for r in righe]
    assert numeri == [fatto["scatto"], riga["scatto"]]
    assert [r["scatto_id"] for r in ordine.dopo_i_tagli(list(reversed(righe)))] == numeri
    messa = ordine.Ordine().in_fila(list(reversed(righe)), lambda r: "uno",
                                    lambda r: (None, 1.0))
    assert [r["scatto_id"] for r in messa] == [fatto["scatto"], riga["scatto"]]


def test_la_pagina_dell_originale_offre_l_intero(archivio, tmp_path):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    riga = _l_originale(archivio, tmp_path / "foto")
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    assert "Migliora anche l'originale intero" not in cliente.get(
        f"/scatto/{riga['scatto']}").text
    tagli.fai(archivio, riga["scatto"], [(1.0, 3.0)], "unico")
    pagina = cliente.get(f"/scatto/{riga['scatto']}").text
    assert "Migliora anche l'originale intero" in pagina and "data-interi" in pagina
    risposta = cliente.post("/api/miglioramento/metti",
                            json={"scatti": [riga["scatto"]], "interi": True,
                                  "ritoccati": False})
    assert risposta.json()["messi"] == 2
