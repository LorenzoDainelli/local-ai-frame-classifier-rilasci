from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
from types import SimpleNamespace

import numpy
import pytest

from officina.importazione.motore import Motore
from officina.miglioria import attesa
from officina.modello import file_media
from officina.programma import archivio_sicuro
from officina.ritocco import in_chiaro, taglio, tagli
from officina.sicuro.dall_archivio import CHIUSO
from prove import test_miglioria_coda_dall_archivio as coda_di_prova
from prove.test_miglioria_dall_archivio import _letto
from prove.test_miglioria_scambio_dall_archivio import _estrai
from prove.test_sicuro_dall_archivio import _impronta, _Situazione
from prove.test_sicuro_servizio import LEGGERO, PAROLA, _finche

av = pytest.importorskip("av")

costo_leggero = coda_di_prova.costo_leggero
casa = coda_di_prova.casa
cartella = coda_di_prova.cartella
importato = coda_di_prova.importato

GIRO = "s/giro.mp4"
AL_SECONDO = 12
QUANTI = 36
PEZZI = [(0.5, 1.0), (2.0, 2.5)]


def _filmato() -> bytes:
    fuori = io.BytesIO()
    with av.open(fuori, "w", format="mp4") as contenitore:
        traccia = contenitore.add_stream("mpeg4", rate=AL_SECONDO)
        traccia.width, traccia.height, traccia.pix_fmt = 64, 48, "yuv420p"
        traccia.options = {"g": "6"}
        for quale in range(QUANTI):
            tela = numpy.full((48, 64, 3), (10, 20 + quale * 6, 200), dtype=numpy.uint8)
            tela[8:24, quale:quale + 16] = (240, 60, 40)
            for pacchetto in traccia.encode(av.VideoFrame.from_ndarray(tela, format="rgb24")):
                contenitore.mux(pacchetto)
        for pacchetto in traccia.encode():
            contenitore.mux(pacchetto)
    return fuori.getvalue()


@pytest.fixture
def nell_archivio(archivio, casa, monkeypatch):
    dati = _filmato()
    casa.metti(GIRO, dati)
    motore = Motore(archivio)
    motore.prepara([casa.foto])
    motore.esegui()
    casa.archivio.crea(PAROLA, costo=LEGGERO)
    casa.archivio.copia_tutto([casa.foto])
    _finche(casa.copiato)
    casa.con_la_chiavetta()
    misure = os.stat(casa.foto / GIRO)
    (casa.foto / GIRO).unlink()
    situazione = _Situazione(casa)
    monkeypatch.setattr(archivio_sicuro, "per_le_foto", situazione.per_le_foto)
    monkeypatch.setattr(archivio_sicuro, "il_cestino", lambda: casa.cestino)
    with archivio.lettura() as connessione:
        scatto = connessione.execute(
            "SELECT scatto_id FROM file_media WHERE genere = 'video'").fetchone()["scatto_id"]
    return SimpleNamespace(archivio=archivio, casa=casa, dati=dati, misure=misure,
                           situazione=situazione, scatto=scatto)


def _pacchetti(dati_o_percorso) -> list[str]:
    sorgente = io.BytesIO(dati_o_percorso) if isinstance(dati_o_percorso, bytes) \
        else str(dati_o_percorso)
    with av.open(sorgente) as dentro:
        return [hashlib.sha256(bytes(p)).hexdigest()
                for p in dentro.demux(dentro.streams.video[0]) if p.size]


def _di_disco(cartella: Path, escluse: tuple[Path, ...]) -> list[bytes]:
    return [_letto(p) for p in cartella.rglob("*")
            if p.is_file() and not p.is_symlink()
            and not any(str(p).startswith(str(e)) for e in escluse)]


def _percorsi(archivio, scatto_id: int) -> list[tuple[str, int]]:
    with archivio.lettura() as connessione:
        file_id = connessione.execute("SELECT file_id FROM tagli WHERE scatto_id = ?",
                                      (scatto_id,)).fetchone()["file_id"]
        return [(r["percorso"], r["presente"]) for r in file_media.percorsi_di(connessione,
                                                                                 file_id)]


def test_l_editor_apre_un_video_che_sta_solo_nell_archivio(nell_archivio):
    mappa = tagli.mappa(nell_archivio.archivio, nell_archivio.scatto)
    assert mappa["nell_archivio"] is True
    assert mappa["nome"] == "giro.mp4" and mappa["prossimo"] == 1
    assert mappa["chiavi"][:3] == [0.0, 0.5, 1.0]
    assert mappa["durata"] == pytest.approx(QUANTI / AL_SECONDO)
    fonte = tagli.sorgente(nell_archivio.archivio, nell_archivio.scatto)
    assert taglio.onda(fonte.percorso, 10) == []
    assert fonte.casa == nell_archivio.casa.foto / GIRO


def test_il_taglio_entra_cifrato_e_non_lascia_niente_in_chiaro(nell_archivio, tmp_path):
    pronta = nell_archivio
    esito = tagli.fai(pronta.archivio, pronta.scatto, PEZZI, "entrambi")
    nomi = ["giro (1).mp4", "giro (2).mp4", "giro (3).mp4"]
    assert esito["nomi"] == nomi and esito["avvisi"] == []
    dentro = pronta.casa.cestino.dentro
    rimasti = _di_disco(tmp_path, (Path(dentro),))
    for scatto_id, nome in zip(esito["fatti"], nomi, strict=True):
        verso = pronta.casa.foto / "s" / nome
        assert _percorsi(pronta.archivio, scatto_id) == [(str(verso), 0)]
        assert not os.path.lexists(verso)
    assert len(pronta.casa.cestino.mosse) == 3
    assert all(attesa.e_dentro(Path(m)) and not os.path.lexists(m)
               for m in pronta.casa.cestino.mosse)
    with pronta.archivio.lettura() as connessione:
        assert in_chiaro.rimaste(connessione) == []

    estratti = _estrai(pronta, tmp_path / "fuori")
    for dati in rimasti:
        assert pronta.dati not in dati
        for nome in nomi:
            assert estratti[f"foto/s/{nome}"] not in dati
    riferimento = tmp_path / "riferimento"
    riferimento.mkdir()
    originale = riferimento / "giro.mp4"
    originale.write_bytes(pronta.dati)
    attesi = []
    for numero, pezzi in enumerate([[PEZZI[0]], [PEZZI[1]], PEZZI], 1):
        fatto = riferimento / f"{numero}.mp4"
        taglio.taglia(originale, pezzi, fatto)
        attesi.append(_pacchetti(fatto))
    for nome, attesi_qui, scatto_id in zip(nomi, attesi, esito["fatti"], strict=True):
        letti = estratti[f"foto/s/{nome}"]
        assert _pacchetti(letti) == attesi_qui
        with pronta.archivio.lettura() as connessione:
            impronta = connessione.execute(
                "SELECT f.impronta FROM file_media f JOIN tagli t ON t.file_id = f.id "
                "WHERE t.scatto_id = ?", (scatto_id,)).fetchone()["impronta"]
        assert impronta == _impronta(letti)
    date = pronta.casa.archivio.date(_impronta(estratti["foto/s/giro (1).mp4"]), None,
                                     str(pronta.casa.foto / "s" / nomi[0]))
    assert date["modifica"] == pronta.misure.st_mtime_ns
    assert estratti["foto/s/giro.mp4"] == pronta.dati


def test_un_nome_gia_preso_nell_archivio_passa_al_numero_dopo(nell_archivio):
    pronta = nell_archivio
    primo = tagli.fai(pronta.archivio, pronta.scatto, [PEZZI[0]], "separati")
    assert primo["nomi"] == ["giro (1).mp4"]
    annullato = tagli.annulla(pronta.archivio, primo["salvataggio"])
    assert annullato["avvisi"] == [tagli.RESTA_CIFRATO.format(nome="giro (1).mp4")]
    secondo = tagli.fai(pronta.archivio, pronta.scatto, [PEZZI[1]], "separati")
    assert secondo["nomi"] == ["giro (2).mp4"]
    assert _percorsi(pronta.archivio, secondo["fatti"][0]) == [
        (str(pronta.casa.foto / "s" / "giro (2).mp4"), 0)]


def test_sostituire_un_taglio_nell_archivio_lo_lascia_cifrato_e_avvisa(nell_archivio):
    pronta = nell_archivio
    primo = tagli.fai(pronta.archivio, pronta.scatto, [PEZZI[0]], "separati")
    esito = tagli.fai(pronta.archivio, pronta.scatto, [(0.5, 1.5)], "separati",
                      sostituisci=True)
    assert esito["avvisi"] == [tagli.RESTA_CIFRATO.format(nome="giro (1).mp4")]
    assert esito["nomi"] == ["giro (2).mp4"]
    with pronta.archivio.lettura() as connessione:
        vivi = [t["scatto"] for t in tagli.vivi(connessione, pronta.scatto)]
    assert vivi == esito["fatti"] and len(vivi) == 1 and len(primo["fatti"]) == 1


def test_con_l_archivio_chiuso_non_si_taglia(nell_archivio):
    nell_archivio.situazione.forzata = CHIUSO
    with pytest.raises(taglio.TaglioFermato) as preso:
        tagli.mappa(nell_archivio.archivio, nell_archivio.scatto)
    assert str(preso.value) == tagli.ARCHIVIO_CHIUSO


def test_se_l_archivio_non_prende_il_taglio_non_resta_niente(nell_archivio, monkeypatch):
    pronta = nell_archivio
    servizio = pronta.casa.archivio

    def rifiuta(richiesta, *altro):
        return {"stato": "errore", "errore": "Spazio finito.", "codice": "spazio_archivio",
                "scritto": False, "esito": None}

    monkeypatch.setattr(servizio, "accogli", rifiuta)
    with pytest.raises(taglio.TaglioFermato) as preso:
        tagli.fai(pronta.archivio, pronta.scatto, [PEZZI[0]], "separati")
    assert str(preso.value) == tagli.NON_PRESO.format(perche="Spazio finito.")
    with pronta.archivio.lettura() as connessione:
        assert connessione.execute("SELECT count(*) AS n FROM tagli").fetchone()["n"] == 0
    assert not [p for p in pronta.casa.foto.rglob("taglio-*") if p.is_file()]
