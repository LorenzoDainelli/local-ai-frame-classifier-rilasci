from __future__ import annotations

import json
import os
from pathlib import Path

import numpy
import pytest

from officina.archivio.database import adesso, inserisci, tutti, uno
from officina.importazione import impronta, quicktime
from officina.importazione.motore import Motore
from officina.miglioria import attesa, scambio
from officina.miglioria import coda as miglioria_coda
from officina.miglioria import video as miglioria_video
from officina.modello import file_media
from officina.ritocco import (
    coda,
    coperte,
    elenco,
    lavoro,
    maschere,
    seguiti,
    tagli,
    taglio,
)
from officina.web import coda_ritocco, lavori
from prove import test_tagli_dall_archivio as dall_archivio
from prove.test_miglioria_dall_archivio import _letto
from prove.test_tagli_editor import CestinoFinto
from prove.test_video_specchiati import MATRICI, _atteso
from prove.test_video_specchiati import _gira as _gira_il_video

costo_leggero = dall_archivio.costo_leggero
casa = dall_archivio.casa
nell_archivio = dall_archivio.nell_archivio

LARGA, ALTA = 160, 96
QUANTI, OGNI, AL_SECONDO = 60, 10, 10
LATO, IN_ALTO = 24, 30
GRIGIO = 90


@pytest.fixture(autouse=True)
def turno_pulito(monkeypatch):
    monkeypatch.setattr(lavoro, "ASPETTA_IL_SEGUITO", 0.05)
    yield
    if lavori.turno.chi is not None:
        lavori.turno.lascia(lavori.turno.chi)
    coda_ritocco.ferma(5.0)
    coda_ritocco._ritoccatore = None


@pytest.fixture
def cestino(monkeypatch, tmp_path):
    finto = CestinoFinto(tmp_path / "cestino")
    monkeypatch.setattr(tagli, "_cestino", lambda: finto)
    return finto


def _x(numero: int) -> int:
    return 8 + numero * 2


def _tela(numero: int, larga: int = LARGA, alta: int = ALTA):
    tela = numpy.full((alta, larga, 3), GRIGIO, dtype=numpy.uint8)
    for colonna in range(LATO):
        tela[IN_ALTO:IN_ALTO + LATO, _x(numero) + colonna] = 250 if colonna % 2 else 10
    return tela


def _video(dove: Path, chiavi_aperte: bool = False, codec: str = "libx264") -> Path:
    av = pytest.importorskip("av")
    dove.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(dove), "w") as fuori:
        traccia = fuori.add_stream(codec, rate=AL_SECONDO)
        traccia.width, traccia.height, traccia.pix_fmt = LARGA, ALTA, "yuv420p"
        traccia.options = {"g": str(OGNI), "keyint_min": str(OGNI), "sc_threshold": "0",
                           "bf": "2", "crf": "4",
                           **({"x264-params": "open-gop=1"} if chiavi_aperte else {})}
        if codec == "libvpx-vp9":
            traccia.options = {"g": str(OGNI), "keyint_min": str(OGNI), "lag-in-frames": "0"}
        for numero in range(QUANTI):
            quadro = av.VideoFrame.from_ndarray(_tela(numero), format="rgb24")
            for pacchetto in traccia.encode(quadro):
                fuori.mux(pacchetto)
        for pacchetto in traccia.encode():
            fuori.mux(pacchetto)
    return dove


def _importato(archivio, cartella: Path) -> tuple[int, int]:
    motore = Motore(archivio)
    motore.prepara([cartella])
    motore.esegui()
    with archivio.lettura() as connessione:
        riga = uno(connessione, "SELECT s.id AS scatto, f.id AS file FROM scatti s "
                   "JOIN file_media f ON f.scatto_id = s.id WHERE s.genere = 'video'")
    return riga["scatto"], riga["file"]


def _quadri(percorso: Path) -> list:
    import av

    with av.open(str(percorso)) as dentro:
        return [quadro.to_ndarray(format="rgb24") for quadro in dentro.decode(video=0)]


def _sotto(quadro, numero: int) -> float:
    x = _x(numero)
    return quadro[IN_ALTO + 4:IN_ALTO + LATO - 4, x + 4:x + LATO - 4, 0].astype(float).std()


def _quadrato(numero: int) -> bytes:
    piena = numpy.zeros((ALTA, LARGA), dtype=bool)
    x = _x(numero)
    piena[IN_ALTO:IN_ALTO + LATO, x:x + LATO] = True
    return maschere.comprimi(piena, (0, 0), LARGA, ALTA)


@pytest.fixture
def originale(archivio, tmp_path):
    cartella = tmp_path / "foto"
    _video(cartella / "IMG_0200.MP4")
    return *_importato(archivio, cartella), cartella


def _seguito(archivio, file_id: int, presente=range(QUANTI), scelti=(0,),
             finito: bool = True, maschera=None, misura=(LARGA, ALTA)) -> int:
    maschera = maschera or _quadrato
    with archivio.scrittura() as connessione:
        media = file_media.per_id(connessione, file_id)
        percorso = Path(uno(connessione, "SELECT percorso FROM percorsi WHERE file_id = ? "
                            "ORDER BY presente DESC", file_id)["percorso"])
        seguito = seguiti.nuovo(connessione, file_id, cosa=elenco.OGGETTO,
                                impronta=quicktime.col_verso(
                                    percorso, media["impronta"]),
                                larghezza=misura[0], altezza=misura[1],
                                quanti=QUANTI,
                                istanti_ms=[numero * 1000 // AL_SECONDO
                                            for numero in range(QUANTI)])
        versioni = {numero: seguiti.metti_scelta(connessione, seguito, numero, maschera(numero))
                    for numero in scelti}
        if finito:
            seguiti.scrivi(connessione, seguito, [
                (numero, min(scelti, key=lambda scelta: abs(scelta - numero)),
                 maschera(numero) if numero in presente else b"", 0.9)
                for numero in range(QUANTI)], versioni)
            seguiti.segna(connessione, seguito, seguiti.SEGUITO)
    return seguito


def _parte(seguito: int, genere: str = elenco.PIXELA) -> dict:
    return {"seguito": seguito, "cosa": elenco.OGGETTO, "quadretto": 12, "genere": genere}


def _gira(archivio) -> None:
    ritoccatore = lavoro.Ritoccatore(archivio, a_parte=False)
    assert ritoccatore.parti()
    assert ritoccatore.lavoro.aspetta_che_finisca(60)
    assert not ritoccatore.lavoro.guasto, ritoccatore.lavoro.guasto


def _pronte(archivio, lavori_ids) -> dict[str, Path]:
    fuori = {}
    with archivio.lettura() as connessione:
        for lavoro_id in lavori_ids:
            riga = coda.per_id(connessione, lavoro_id)
            assert riga["stato"] == coda.DA_RIVEDERE, dict(riga)
            for pronto in coda.pronti(connessione, lavoro_id):
                nome = uno(connessione, "SELECT nome FROM percorsi WHERE file_id = ? "
                           "AND presente = 1", pronto["file_id"])["nome"]
                fuori[nome] = Path(pronto["pronta"])
    return fuori


def _coperto(percorso: Path, vecchi) -> None:
    quadri = _quadri(percorso)
    vecchi = list(vecchi)
    assert len(quadri) == len(vecchi)
    scoperti = [(nuovo, vecchio) for nuovo, vecchio in enumerate(vecchi)
                if _sotto(quadri[nuovo], vecchio) > 25]
    assert not scoperti


DUE = [(1.2, 1.8), (3.1, 3.9)]


def test_tagli_e_parti_coperte_separati_e_unico_ognuno_coperto(archivio, originale):
    scatto, file_id, cartella = originale
    intero = impronta.del_file(cartella / "IMG_0200.MP4")
    seguito = _seguito(archivio, file_id)
    esito = tagli.fai(archivio, scatto, DUE, "entrambi", parti=[_parte(seguito)])
    assert esito["nomi"] == ["IMG_0200 (1).MP4", "IMG_0200 (2).MP4", "IMG_0200 (3).MP4"]
    assert esito["coperte"]["quante"] == 3 and len(esito["coperte"]["lavori"]) == 3
    prima = _quadri(cartella / "IMG_0200.MP4")
    assert all((a == b).all() for a, b in zip(_quadri(cartella / "IMG_0200 (2).MP4"),
                                              prima[30:40], strict=True))
    _gira(archivio)
    pronte = _pronte(archivio, esito["coperte"]["lavori"])
    _coperto(pronte["IMG_0200 (1).MP4"], range(10, 20))
    _coperto(pronte["IMG_0200 (2).MP4"], range(30, 40))
    _coperto(pronte["IMG_0200 (3).MP4"], [*range(10, 20), *range(30, 40)])
    assert impronta.del_file(cartella / "IMG_0200.MP4") == intero


def test_con_la_dissolvenza_restano_coperte_le_due_immagini_mescolate(archivio, originale):
    scatto, file_id, cartella = originale
    seguito = _seguito(archivio, file_id)
    giunte = [{"fine": 2.0, "inizio": 3.0, "dissolvenza": True}]
    esito = tagli.fai(archivio, scatto, DUE, "unico", giunte=giunte, parti=[_parte(seguito)])
    _gira(archivio)
    [pronta] = _pronte(archivio, esito["coperte"]["lavori"]).values()
    scoperti = _quadri(cartella / esito["nomi"][0])
    coperti = _quadri(pronta)
    quanti = len(scoperti)
    assert len(coperti) == quanti < 20
    mescolati = visti = 0
    for numero, quadro in enumerate(coperti):
        dentro = [vecchio for vecchio, si in ((numero + 10, numero < 10),
                                              (numero + 40 - quanti, numero >= quanti - 10))
                  if si]
        mescolati += len(dentro) == 2
        visti += len(dentro) == 2 and all(_sotto(scoperti[numero], v) > 25 for v in dentro)
        assert all(_sotto(quadro, vecchio) < 25 for vecchio in dentro), (numero, dentro)
    assert mescolati == 20 - quanti and visti


def test_la_parte_scelta_fuori_dal_pezzo_si_copre_lo_stesso(archivio, originale):
    scatto, file_id, _ = originale
    seguito = _seguito(archivio, file_id, scelti=(3, 55))
    esito = tagli.fai(archivio, scatto, [(3.0, 4.0)], "unico", parti=[_parte(seguito)])
    with archivio.lettura() as connessione:
        nuovo = uno(connessione, "SELECT * FROM seguiti ORDER BY id DESC")
        scelte = seguiti.scelte(connessione, nuovo["id"])
        assert nuovo["file_id"] != file_id and nuovo["quanti"] == 10
        assert seguiti.tratti_da_fare(connessione, nuovo["id"]) == []
    assert len(scelte) == 1
    [(numero, (_, maschera))] = scelte.items()
    aperta = maschere.apri(maschera)
    assert aperta.x == _x(30 + numero)
    _gira(archivio)
    [pronta] = _pronte(archivio, esito["coperte"]["lavori"]).values()
    _coperto(pronta, range(30, 40))


def test_se_in_un_pezzo_la_parte_non_si_vede_si_chiede_prima(archivio, originale):
    scatto, file_id, cartella = originale
    seguito = _seguito(archivio, file_id, presente=range(25), scelti=(12,))
    parti = [_parte(seguito)]
    domanda = tagli.fai(archivio, scatto, DUE, "separati", parti=parti)
    assert domanda == {"chiedi_coperte": [{"seguito": seguito, "da": 3.0, "a": 4.0}]}
    assert [p.name for p in cartella.iterdir()] == ["IMG_0200.MP4"]
    with archivio.lettura() as connessione:
        assert not tutti(connessione, "SELECT 1 FROM tagli")
        assert not tutti(connessione, "SELECT 1 FROM ritocchi_lavori")
    esito = tagli.fai(archivio, scatto, DUE, "separati", parti=parti,
                      senza=domanda["chiedi_coperte"])
    assert len(esito["fatti"]) == 2 and esito["coperte"]["quante"] == 1


def test_se_l_ia_non_ha_finito_non_si_salva_niente(archivio, originale):
    scatto, file_id, cartella = originale
    seguito = _seguito(archivio, file_id, finito=False)
    with pytest.raises(taglio.TaglioFermato, match="non ha ancora finito"):
        tagli.fai(archivio, scatto, DUE, "separati", parti=[_parte(seguito)])
    assert [p.name for p in cartella.iterdir()] == ["IMG_0200.MP4"]


def test_i_soli_tagli_restano_identici_byte_per_byte(archivio, originale, monkeypatch):
    scatto, file_id, cartella = originale
    _seguito(archivio, file_id)
    monkeypatch.setattr(coperte, "leggi", lambda *a: pytest.fail("non servono parti"))
    esito = tagli.fai(archivio, scatto, DUE, "entrambi")
    assert "coperte" not in esito
    chiavi = taglio.chiavi(cartella / "IMG_0200.MP4")
    diretto = cartella.parent / "diretto.MP4"
    taglio.taglia(cartella / "IMG_0200.MP4", taglio.sistema([DUE[0]], chiavi), diretto, chiavi)
    assert (impronta.del_file(cartella / "IMG_0200 (1).MP4") == impronta.del_file(diretto))
    with archivio.lettura() as connessione:
        assert not tutti(connessione, "SELECT 1 FROM ritocchi")
        [riga] = tutti(connessione, "SELECT dati FROM tagli_salvataggi")
        assert "ritocchi" not in json.loads(riga["dati"])


def test_annulla_toglie_tagli_e_ritocchi_in_coda(archivio, originale, cestino):
    scatto, file_id, cartella = originale
    seguito = _seguito(archivio, file_id)
    esito = tagli.fai(archivio, scatto, DUE, "separati", parti=[_parte(seguito)])
    tagli.annulla(archivio, esito["salvataggio"])
    assert sorted(cestino.buttati) == ["IMG_0200 (1).MP4", "IMG_0200 (2).MP4"]
    with archivio.lettura() as connessione:
        assert not tutti(connessione, "SELECT 1 FROM tagli")
        assert not tutti(connessione, "SELECT 1 FROM ritocchi")
        assert not tutti(connessione, "SELECT 1 FROM ritocchi_lavori")
        assert [r["id"] for r in tutti(connessione, "SELECT id FROM seguiti")] == [seguito]
    assert (cartella / "IMG_0200.MP4").is_file()


def test_annulla_toglie_anche_i_ritocchi_da_rivedere_coi_loro_file(archivio, originale, cestino):
    scatto, file_id, _ = originale
    seguito = _seguito(archivio, file_id)
    esito = tagli.fai(archivio, scatto, DUE, "separati", parti=[_parte(seguito)])
    _gira(archivio)
    pronte = list(_pronte(archivio, esito["coperte"]["lavori"]).values())
    assert len(pronte) == 2 and all(p.is_file() for p in pronte)
    tagli.annulla(archivio, esito["salvataggio"])
    assert not any(p.exists() for p in pronte)
    with archivio.lettura() as connessione:
        assert not tutti(connessione, "SELECT 1 FROM ritocchi_lavori")


def test_un_ritocco_gia_approvato_ferma_l_annulla_e_non_tocca_niente(archivio, originale,
                                                                     cestino):
    scatto, file_id, cartella = originale
    seguito = _seguito(archivio, file_id)
    esito = tagli.fai(archivio, scatto, DUE, "separati", parti=[_parte(seguito)])
    _gira(archivio)
    coda.approva(archivio, esito["coperte"]["lavori"][0])
    with pytest.raises(taglio.TaglioFermato):
        tagli.annulla(archivio, esito["salvataggio"])
    assert cestino.buttati == []
    assert len(list(cartella.glob("IMG_0200 (*).MP4"))) == 2
    with archivio.lettura() as connessione:
        assert len(tutti(connessione, "SELECT 1 FROM ritocchi_lavori")) == 2


def test_i_tagli_gia_fatti_si_coprono_dove_sono_e_non_due_volte(archivio, originale, cestino):
    scatto, file_id, cartella = originale
    fatti = tagli.fai(archivio, scatto, DUE, "separati")
    seguito = _seguito(archivio, file_id)
    parti = [_parte(seguito)]
    esito = tagli.fai(archivio, scatto, DUE, "separati", parti=parti)
    assert esito["gia_fatti"] == fatti["nomi"] and esito["fatti"] == []
    assert esito["coperte"]["quante"] == 2
    with pytest.raises(taglio.TaglioFermato):
        tagli.fai(archivio, scatto, DUE, "separati", parti=parti)
    _gira(archivio)
    pronte = _pronte(archivio, esito["coperte"]["lavori"])
    _coperto(pronte["IMG_0200 (2).MP4"], range(30, 40))
    tagli.annulla(archivio, esito["salvataggio"])
    assert len(list(cartella.glob("IMG_0200 (*).MP4"))) == 2
    with archivio.lettura() as connessione:
        assert not tutti(connessione, "SELECT 1 FROM ritocchi_lavori")
        assert len(tutti(connessione, "SELECT 1 FROM tagli")) == 2


def test_i_tempi_che_non_tornano_fermano_tutto():
    vecchi = [numero * 100 for numero in range(60)]
    giusti = [numero * 100 for numero in range(20)]
    posti = [(0.0, 1.0, 2.0), (1.0, 3.0, 4.0)]
    assert coperte.abbina(vecchi, giusti, posti, 0.0) == [
        (numero,) for numero in [*range(10, 20), *range(30, 40)]]
    with pytest.raises(coperte.NonTorna):
        coperte.abbina(vecchi, giusti[:12], posti, 0.0)
    a_doppio = [numero * 50 for numero in range(40)]
    insieme = coperte.abbina(vecchi, a_doppio, posti, 0.0)
    assert insieme[0] == (10,) and insieme[1] == (10, 11)


def test_un_file_diverso_dai_pezzi_chiesti_non_passa(archivio, originale):
    _, _, cartella = originale
    sorgente = cartella / "IMG_0200.MP4"
    chiavi = taglio.chiavi(sorgente)
    fatto = cartella.parent / "tagliato.MP4"
    taglio.taglia(sorgente, [(1.0, 2.0)], fatto, chiavi)
    coperte.controlla_i_pacchetti(sorgente, fatto, [(0.0, 1.0, 2.0)])
    with pytest.raises(coperte.NonTorna):
        coperte.controlla_i_pacchetti(sorgente, fatto, [(0.0, 2.0, 3.0)])


@pytest.mark.parametrize("verso", ["90", "180", "270", "specchio", "specchio e 90"])
def test_un_video_girato_o_specchiato_resta_coperto_nel_posto_giusto(archivio, tmp_path, verso):
    cartella = tmp_path / "foto"
    matrice = MATRICI[verso]
    _gira_il_video(_video(cartella / "IMG_0200.MOV"), matrice)
    scatto, file_id = _importato(archivio, cartella)

    def come_si_vede(numero: int) -> bytes:
        piena = numpy.zeros((ALTA, LARGA, 3), dtype=numpy.uint8)
        x = _x(numero)
        piena[IN_ALTO:IN_ALTO + LATO, x:x + LATO] = 1
        girata = _atteso(piena, matrice)[:, :, 0] > 0
        return maschere.comprimi(girata, (0, 0), girata.shape[1], girata.shape[0])

    misura = (ALTA, LARGA) if matrice[0] == 0 else (LARGA, ALTA)
    seguito = _seguito(archivio, file_id, scelti=(3,), maschera=come_si_vede, misura=misura)
    esito = tagli.fai(archivio, scatto, DUE, "unico", parti=[_parte(seguito)])
    _gira(archivio)
    [pronta] = _pronte(archivio, esito["coperte"]["lavori"]).values()
    _coperto(pronta, [*range(10, 20), *range(30, 40)])


def test_coi_gruppi_aperti_si_copre_anche_il_pezzetto_in_piu(archivio, tmp_path):
    cartella = tmp_path / "foto"
    _video(cartella / "IMG_0200.MP4", chiavi_aperte=True)
    assert taglio.chiavi(cartella / "IMG_0200.MP4").aperte
    scatto, file_id = _importato(archivio, cartella)
    seguito = _seguito(archivio, file_id)
    esito = tagli.fai(archivio, scatto, DUE, "entrambi", parti=[_parte(seguito)])
    _gira(archivio)
    pronte = _pronte(archivio, esito["coperte"]["lavori"])
    tutti_i_quadri = _quadri(cartella / "IMG_0200.MP4")
    for nome, pronta in pronte.items():
        scoperti = _quadri(cartella / nome)
        coperti = _quadri(pronta)
        assert len(scoperti) == len(coperti)
        for prima, dopo in zip(scoperti, coperti, strict=True):
            vecchio = min(range(QUANTI), key=lambda n: numpy.abs(
                tutti_i_quadri[n].astype(int) - prima).sum())
            assert _sotto(dopo, vecchio) < 25


def test_i_tagli_a_coppia_coprono_il_migliorato_che_si_guarda(archivio, tmp_path, cestino):
    cartella = tmp_path / "foto"
    originale = _video(cartella / "IMG_0200.MP4")
    scatto, file_id = _importato(archivio, cartella)
    seguito = _seguito(archivio, file_id)
    prima = impronta.del_file(originale)
    spostato = attesa.dove_va_l_originale(originale)
    spostato.parent.mkdir(parents=True)
    os.replace(originale, spostato)
    miglioria_video.lavora(spostato, originale, LARGA, ALTA, lambda quadri: quadri)
    with archivio.scrittura() as connessione:
        scambio.cambia_il_percorso(connessione, file_id, originale, spostato)
        inserisci(connessione,
                  "INSERT INTO migliorie (file_id, scatto_id, stato, impronta_originale, "
                  "percorso_originale, percorso_spostato, percorso_migliorata, "
                  "impronta_migliorata, messa_il) VALUES (?,?,?,?,?,?,?,?,?)",
                  file_id, scatto, miglioria_coda.APPROVATA, prima, str(originale),
                  str(spostato), str(originale), "migliorata", adesso())
    esito = tagli.fai(archivio, scatto, [(3.0, 4.0)], "unico", parti=[_parte(seguito)])
    assert any("già migliorati" in avviso for avviso in esito["avvisi"])
    _gira(archivio)
    [pronta] = _pronte(archivio, esito["coperte"]["lavori"]).values()
    _coperto(pronta, range(30, 40))
    tagli.annulla(archivio, esito["salvataggio"])
    assert not pronta.exists() and originale.exists() and spostato.exists()


def test_dall_archivio_cifrato_niente_in_chiaro_in_piu(nell_archivio, tmp_path):
    pronta = nell_archivio
    larga, alta, quanti = 64, 48, dall_archivio.QUANTI
    with pronta.archivio.scrittura() as connessione:
        media = uno(connessione, "SELECT * FROM file_media WHERE scatto_id = ?", pronta.scatto)

        def maschera(numero: int) -> bytes:
            piena = numpy.zeros((alta, larga), dtype=bool)
            piena[8:24, numero:numero + 16] = True
            return maschere.comprimi(piena, (0, 0), larga, alta)

        seguito = seguiti.nuovo(
            connessione, media["id"], cosa=elenco.OGGETTO, impronta=media["impronta"],
            larghezza=larga, altezza=alta, quanti=quanti,
            istanti_ms=[round(n * 1000 / dall_archivio.AL_SECONDO) for n in range(quanti)])
        versione = seguiti.metti_scelta(connessione, seguito, 0, maschera(0))
        seguiti.scrivi(connessione, seguito, [(n, 0, maschera(n), 0.9) for n in range(quanti)],
                       {0: versione})
        seguiti.segna(connessione, seguito, seguiti.SEGUITO)
    with pytest.raises(taglio.TaglioFermato, match="solo pixelare|non togliere"):
        tagli.fai(pronta.archivio, pronta.scatto, dall_archivio.PEZZI, "entrambi",
                  parti=[_parte(seguito, elenco.TOGLI)])

    def in_chiaro() -> list[Path]:
        dentro = Path(pronta.casa.cestino.dentro)
        return sorted(p for p in tmp_path.rglob("*") if p.is_file() and not p.is_symlink()
                      and dentro not in p.parents and p.suffix != ".avif" and b"ftyp" in _letto(p)[:32])

    prima = in_chiaro()
    esito = tagli.fai(pronta.archivio, pronta.scatto, dall_archivio.PEZZI, "entrambi",
                      parti=[_parte(seguito)])
    assert esito["coperte"]["quante"] == 3
    for scatto_id in esito["fatti"]:
        for percorso, presente in dall_archivio._percorsi(pronta.archivio, scatto_id):
            assert presente == 0 and not Path(percorso).exists()
    assert in_chiaro() == prima
