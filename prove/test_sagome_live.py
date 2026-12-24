from __future__ import annotations

from pathlib import Path

import numpy
import pytest
from PIL import Image, ImageFilter, ImageOps

from officina.archivio.database import tutti
from officina.modello import sagome
from officina.ritocco import maschere, riporto
from officina.web import live_sagome, seguire
from officina.web import seguire_sagome as seguire_sagome_web
from officina.web.strade import ritocco as ritocco_strade
from officina.web.strade import ritocco_video
from prove import test_sagome as base

RADICE = Path(__file__).resolve().parents[1]
LARGA_FOTO, ALTA_FOTO = 1200, 900


def _foto() -> Image.Image:
    caso = numpy.random.default_rng(7)
    trama = (caso.random((ALTA_FOTO // 10, LARGA_FOTO // 10)) * 255).astype(numpy.uint8)
    return (Image.fromarray(trama).resize((LARGA_FOTO, ALTA_FOTO), Image.BICUBIC)
            .filter(ImageFilter.GaussianBlur(2)).convert("RGB"))


def _scena(foto: Image.Image, scala: float, dx: float, dy: float, larga=480, alta=360,
           maschera: bool = False):
    vista_w, vista_h = LARGA_FOTO / scala, ALTA_FOTO / scala
    x0 = LARGA_FOTO / 2 - vista_w / 2 - dx * LARGA_FOTO / larga / scala
    y0 = ALTA_FOTO / 2 - vista_h / 2 - dy * ALTA_FOTO / alta / scala
    scatola = (round(x0), round(y0), round(x0 + vista_w), round(y0 + vista_h))
    return foto.crop(scatola).resize((larga, alta), Image.NEAREST if maschera else Image.BILINEAR)


def _piena() -> numpy.ndarray:
    piena = numpy.zeros((ALTA_FOTO, LARGA_FOTO), dtype=bool)
    piena[300:520, 450:800] = True
    return piena


def _video_finto():
    foto = _foto()
    mosse = {numero: (1.05 + 0.004 * numero, 2 * numero - 12, 6 - numero) for numero in range(12)}
    return foto, mosse, {numero: _scena(foto, *mossa) for numero, mossa in mosse.items()}


@pytest.fixture
def importato(archivio, tmp_path):
    return base.importato.__wrapped__(archivio, tmp_path)


@pytest.fixture
def pronto(importato):
    return base.pronto.__wrapped__(importato)


@pytest.fixture
def sam3(tmp_path) -> Path:
    return base.sam3.__wrapped__(tmp_path)


@pytest.fixture
def cliente(pronto, sam3, monkeypatch):
    yield from base.cliente.__wrapped__(pronto, sam3, monkeypatch)


def _sovrapposizione(a, b) -> float:
    return float((a & b).sum() / (a | b).sum())


def test_il_taglio_tiene_il_centro_della_foto():
    assert riporto.taglio_al_formato(1600, 1200, 4 / 3) == pytest.approx((0, 0, 1, 1))
    x0, y0, larga, alta = riporto.taglio_al_formato(1600, 1200, 16 / 9)
    assert (x0, larga) == (0, 1) and alta == pytest.approx(0.75) and y0 == pytest.approx(0.125)
    x0, _, larga, _ = riporto.taglio_al_formato(1920, 1080, 4 / 3)
    assert larga == pytest.approx(0.75) and x0 == pytest.approx(0.125)


def test_la_sagoma_della_foto_finisce_al_posto_giusto_nel_movimento():
    foto, mosse, fotogrammi = _video_finto()
    allineamento = riporto.allinea(foto, fotogrammi)
    assert allineamento.somiglianza > 0.8
    pezzo = maschere.apri(maschere.comprimi(_piena(), (0, 0), LARGA_FOTO, ALTA_FOTO))
    fatta = riporto.trasforma(pezzo, allineamento, 480, 360)
    vera = numpy.asarray(_scena(Image.fromarray(_piena()), *mosse[allineamento.fotogramma],
                                maschera=True))
    assert _sovrapposizione(fatta, vera) > 0.95


def _peggiora(immagine: Image.Image, come: str) -> Image.Image:
    caso = numpy.random.default_rng(3)
    numeri = numpy.asarray(immagine, dtype=float)
    if come == "buio":
        numeri = numeri * 0.18
    elif come == "mosso":
        numeri = numpy.mean([numpy.roll(numeri, passo, 1) for passo in range(9)], 0)
    elif come == "sfocato":
        numeri = numpy.asarray(immagine.filter(ImageFilter.GaussianBlur(3)), dtype=float)
    rumore = 45 if come == "rumore" else 6
    return Image.fromarray(numpy.clip(numeri + caso.normal(0, rumore, numeri.shape), 0, 255)
                           .astype(numpy.uint8))


@pytest.mark.parametrize("specchiato", [False, True])
@pytest.mark.parametrize("come", ["facile", "buio", "mosso", "sfocato", "rumore"])
def test_se_il_movimento_e_specchiato_la_sagoma_si_gira(come, specchiato):
    foto, mosse, fotogrammi = _video_finto()
    visti = {numero: _peggiora(ImageOps.mirror(uno) if specchiato else uno, come)
             for numero, uno in fotogrammi.items()}
    allineamento = riporto.allinea(foto, visti)
    assert allineamento.specchiato is specchiato and allineamento.sicuro
    pezzo = maschere.apri(maschere.comprimi(_piena(), (0, 0), LARGA_FOTO, ALTA_FOTO))
    fatta = riporto.trasforma(pezzo, allineamento, 480, 360)
    vera = numpy.asarray(_scena(Image.fromarray(_piena()), *mosse[allineamento.fotogramma],
                                maschera=True))
    assert _sovrapposizione(fatta, vera[:, ::-1] if specchiato else vera) > 0.9


@pytest.mark.parametrize("quale", ["altra scena", "simmetrica", "tinta unita"])
def test_nel_dubbio_non_si_riporta(quale):
    foto, _, fotogrammi = _video_finto()
    if quale == "altra scena":
        fotogrammi = {numero: uno.transpose(Image.Transpose.ROTATE_180)
                      for numero, uno in fotogrammi.items()}
    elif quale == "simmetrica":
        mezza = numpy.asarray(foto, dtype=float)
        foto = Image.fromarray(((mezza + mezza[:, ::-1]) / 2).astype(numpy.uint8))
        fotogrammi = {0: foto.resize((480, 360))}
    else:
        fotogrammi = {0: Image.new("RGB", (480, 360), (90, 90, 90))}
    assert not riporto.allinea(foto, fotogrammi).sicuro


def test_la_maschera_puo_avere_una_misura_diversa_dalla_foto():
    foto, mosse, fotogrammi = _video_finto()
    allineamento = riporto.allinea(foto, fotogrammi)
    piccola = numpy.asarray(Image.fromarray(_piena()).resize((600, 450), Image.NEAREST))
    pezzo = maschere.apri(maschere.comprimi(piccola, (0, 0), 600, 450))
    fatta = riporto.trasforma(pezzo, allineamento, 480, 360)
    vera = numpy.asarray(_scena(Image.fromarray(_piena()), *mosse[allineamento.fotogramma],
                                maschera=True))
    assert _sovrapposizione(fatta, vera) > 0.93


def test_senza_fotogrammi_non_si_riporta_niente():
    assert riporto.allinea(_foto(), {}) is None


def test_le_correzioni_nel_movimento_non_si_cancellano():
    assert live_sagome.si_puo_riportare([], None) == (True, None)
    mia = {"id": 5, "fotogramma": 3, "cambiata_il": "2026-12-14T10:00"}
    assert live_sagome.si_puo_riportare([mia], "5:2026-12-14T10:00") == (True, mia)
    assert live_sagome.si_puo_riportare([mia], "5:2026-12-14T09:00") == (False, None)
    assert live_sagome.si_puo_riportare([mia], None) == (False, None)
    assert live_sagome.si_puo_riportare([mia, {**mia, "id": 6}], "5:2026-12-14T10:00") == \
        (False, None)


def test_salvare_sulla_foto_chiede_il_riporto(cliente, pronto, monkeypatch):
    chieste = []
    monkeypatch.setattr(live_sagome.riportatore, "chiedi",
                        lambda *dati: chieste.append(dati))
    dati = cliente.post("/api/sagome/salva", json=base._da_salvare(pronto), headers=base.JSON).json()
    assert dati["id"]
    [(scatto, foto, nodo, come, maschera)] = chieste
    assert (scatto, foto, nodo, come) == (pronto["scatto_id"], pronto["file_id"], pronto["cosa"],
                                          sagome.MANO)
    assert maschere.apri(maschera) is not None
    chieste.clear()
    cliente.post("/api/sagome/salva", json=base._da_salvare(pronto, segui=False), headers=base.JSON)
    assert chieste == []


def test_il_riporto_salva_la_guida_e_fa_partire_il_seguito(pronto, sam3, monkeypatch):
    foto, _, fotogrammi = _video_finto()
    archivio = pronto["archivio"]
    movimento = pronto["file_id"]
    preparato = {"stato": seguire.PRONTO, "chiave": "k", "quanti": len(fotogrammi),
                 "larghezza": 480, "altezza": 360, "inizio": 100,
                 "istanti": [numero * 33 for numero in range(len(fotogrammi))]}
    partiti = []
    monkeypatch.setattr(ritocco_strade, "_cartella_di_sam3", lambda: sam3)
    monkeypatch.setattr(live_sagome, "movimento_di", lambda connessione, scatto: movimento)
    monkeypatch.setattr(ritocco_video, "_il_video", lambda file_id: (None, Path("finto"), "k"))
    monkeypatch.setattr(live_sagome, "_aspetta_il_video", lambda *dati: preparato)
    monkeypatch.setattr(live_sagome.fotogrammi, "tanti",
                        lambda percorso, richieste, lato, resa: iter(fotogrammi.items()))
    monkeypatch.setattr(live_sagome.copia, "base_da_guardare",
                        lambda archivio, file_id: (Path("foto"), None))
    monkeypatch.setattr(live_sagome.lettura, "copia_di_lavoro", lambda percorso, lato: foto)
    monkeypatch.setattr(seguire_sagome_web.seguitore, "parti",
                        lambda *dati, tutto=False: partiti.append((tutto, *dati)) or {})
    maschera = maschere.comprimi(_piena(), (0, 0), LARGA_FOTO, ALTA_FOTO)
    fatto = live_sagome.riporta(pronto["scatto_id"], movimento, pronto["cosa"], sagome.MANO,
                                maschera)
    assert fatto is not None
    with archivio.lettura() as connessione:
        [riga] = tutti(connessione, "SELECT * FROM sagome WHERE fotogramma >= 0")
    assert riga["fotogramma"] == fatto["fotogramma"] and riga["come"] == sagome.MANO
    assert riga["istante_ms"] == 100 + 33 * fatto["fotogramma"]
    salvata = maschere.apri(riga["maschera"])
    assert (salvata.larghezza, salvata.altezza) == (480, 360)
    assert partiti and partiti[0][-1] == fatto["fotogramma"]
    assert partiti[0][0] is True
    di_nuovo = live_sagome.riporta(pronto["scatto_id"], movimento, pronto["cosa"],
                                   sagome.MANO, maschera)
    assert di_nuovo is not None
    with archivio.scrittura() as connessione:
        connessione.execute("UPDATE sagome SET cambiata_il = '2099' WHERE fotogramma >= 0")
    assert live_sagome.riporta(pronto["scatto_id"], movimento, pronto["cosa"], sagome.MANO,
                               maschera) is None


def test_se_non_combacia_si_avvisa_e_non_si_salva(cliente, pronto, sam3, monkeypatch):
    foto, _, _ = _video_finto()
    movimento = pronto["file_id"]
    grigio = Image.new("RGB", (480, 360), (90, 90, 90))
    preparato = {"stato": seguire.PRONTO, "chiave": "k", "quanti": 1, "larghezza": 480,
                 "altezza": 360, "inizio": 0, "istanti": [0]}
    monkeypatch.setattr(ritocco_strade, "_cartella_di_sam3", lambda: sam3)
    monkeypatch.setattr(live_sagome, "movimento_di", lambda connessione, scatto: movimento)
    monkeypatch.setattr(ritocco_video, "_il_video", lambda file_id: (None, Path("finto"), "k"))
    monkeypatch.setattr(live_sagome, "_aspetta_il_video", lambda *dati: preparato)
    monkeypatch.setattr(live_sagome.fotogrammi, "tanti", lambda *dati: iter({0: grigio}.items()))
    monkeypatch.setattr(live_sagome.copia, "base_da_guardare",
                        lambda archivio, file_id: (Path("foto"), None))
    monkeypatch.setattr(live_sagome.lettura, "copia_di_lavoro", lambda percorso, lato: foto)
    maschera = maschere.comprimi(_piena(), (0, 0), LARGA_FOTO, ALTA_FOTO)
    assert live_sagome.riporta(pronto["scatto_id"], movimento, pronto["cosa"], sagome.MANO,
                               maschera) is None
    dati = cliente.get(f"/api/sagome/video/{movimento}/{pronto['cosa']}").json()
    assert dati["avviso"] == live_sagome.NON_COMBACIA and dati["fotogrammi"] == []
    live_sagome.riportatore.avvisa(movimento, pronto["cosa"], None)


def test_la_live_ha_una_schermata_sola():
    sagoma = (RADICE / "officina/web/statici/js/sagoma.js").read_text(encoding="utf-8")
    officina = (RADICE / "officina/web/statici/js/officina.js").read_text(encoding="utf-8")
    assert "Movimento della Live" not in sagoma and "Foto della Live" not in sagoma
    assert "disegnaSagoma(chi, !nelMovimento, fotogramma, daQui)" in officina
    assert "sagomaDi: (chi) => sagomaDi(chi, nelMovimento)" in officina


def test_un_archivio_che_non_risponde_non_ferma_le_sagome_dopo(monkeypatch):
    import sqlite3

    from officina.web import live_sagome

    fatte = []

    def riporta(scatto_id, *_):
        fatte.append(scatto_id)
        if scatto_id == 1:
            raise sqlite3.OperationalError("no such table: file_media")

    monkeypatch.setattr(live_sagome, "QUIETE", 0.0)
    monkeypatch.setattr(live_sagome, "riporta", riporta)
    chi = live_sagome.Riportatore()
    chi.chiedi(1, 1, 1, "mano", b"")
    chi.chiedi(2, 2, 1, "mano", b"")
    filo = chi._filo
    if filo is not None:
        filo.join(10.0)
    assert fatte == [1, 2]
