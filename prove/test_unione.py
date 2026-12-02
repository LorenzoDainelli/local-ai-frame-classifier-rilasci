from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy
import pytest

from officina.archivio.database import adesso, inserisci, tutti, uno
from officina.ritocco import compatibili, tagli, taglio

AL_SECONDO = 10
OGNI = 10
QUANTI = 30


def _video(dove: Path, larga: int = 96, alta: int = 64, con_il_suono: bool = True,
           tinta: int = 0, codifica: str = "libx264") -> Path:
    av = pytest.importorskip("av")
    dove.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(dove), "w") as fuori:
        immagini = fuori.add_stream(codifica, rate=AL_SECONDO)
        immagini.width, immagini.height, immagini.pix_fmt = larga, alta, "yuv420p"
        immagini.options = {"g": str(OGNI), "keyint_min": str(OGNI), "sc_threshold": "0",
                            "bf": "0"}
        suono = fuori.add_stream("aac", rate=16000) if con_il_suono else None
        for numero in range(QUANTI):
            tela = numpy.full((alta, larga, 3), (tinta + numero * 4) % 256, dtype=numpy.uint8)
            tela[:, numero % larga] = 255
            for pacchetto in immagini.encode(av.VideoFrame.from_ndarray(tela, format="rgb24")):
                fuori.mux(pacchetto)
        if suono is not None:
            campioni = 16000 * QUANTI // AL_SECONDO
            onda = (numpy.sin(numpy.arange(campioni) / 8) * 0.2).astype(numpy.float32)
            for inizio in range(0, campioni, 1024):
                quadro = av.AudioFrame.from_ndarray(onda[inizio:inizio + 1024].reshape(1, -1),
                                                    format="fltp", layout="mono")
                quadro.sample_rate = 16000
                quadro.pts = inizio
                for pacchetto in suono.encode(quadro):
                    fuori.mux(pacchetto)
            for pacchetto in suono.encode():
                fuori.mux(pacchetto)
        for pacchetto in immagini.encode():
            fuori.mux(pacchetto)
    return dove


def _quadri(percorso: Path) -> list[str]:
    import av

    with av.open(str(percorso)) as dentro:
        return [hashlib.sha256(q.to_ndarray(format="rgb24").tobytes()).hexdigest()
                for q in dentro.decode(video=0)]


def test_due_video_fatti_allo_stesso_modo_si_uniscono(tmp_path):
    uno = _video(tmp_path / "uno.mp4")
    due = _video(tmp_path / "due.mp4", tinta=100)
    esito = compatibili.si_uniscono([uno, due])
    assert esito.si, esito.perche
    assert esito.lasciate == []
    assert esito.tracce == [{0: 0, 1: 1}, {0: 0, 1: 1}]


@pytest.mark.parametrize(("altro", "perche"), [
    ({"larga": 128}, compatibili.DIVERSE_IMMAGINI.format(motivo="misure diverse")),
    ({"con_il_suono": False}, compatibili.SENZA_SUONO),
    ({"codifica": "mpeg4"}, compatibili.DIVERSE_IMMAGINI.format(motivo="codifiche diverse")),
])
def test_due_video_fatti_in_modo_diverso_non_si_uniscono_e_si_dice_perche(tmp_path, altro, perche):
    uno = _video(tmp_path / "uno.mp4")
    due = _video(tmp_path / "due.mp4", **altro)
    esito = compatibili.si_uniscono([uno, due])
    assert not esito.si
    assert esito.perche == perche


def test_formati_diversi_non_si_uniscono(tmp_path):
    uno = _video(tmp_path / "uno.mp4")
    due = _video(tmp_path / "due.mov")
    esito = compatibili.si_uniscono([uno, due])
    assert not esito.si
    assert esito.perche == compatibili.DIVERSO_FORMATO.format(uno="mp4", altro="mov")


def test_un_file_che_non_e_un_video_non_si_unisce(tmp_path):
    uno = _video(tmp_path / "uno.mp4")
    rotto = tmp_path / "rotto.mp4"
    rotto.write_bytes(b"\x00\x00\x00\x08free")
    esito = compatibili.si_uniscono([uno, rotto])
    assert not esito.si
    assert esito.perche == compatibili.ILLEGGIBILE


def test_l_unione_mette_i_video_in_fila_senza_toccare_un_fotogramma(tmp_path):
    import av

    uno = _video(tmp_path / "uno.mp4")
    due = _video(tmp_path / "due.mp4", tinta=100)
    esito = compatibili.si_uniscono([uno, due])
    durate = [taglio.chiavi(p).durata for p in (uno, due)]
    uscita = tmp_path / "unione.mp4"
    lasciate = taglio.unisci([(uno, [(0.0, durate[0])]), (due, [(0.0, durate[1])])],
                             esito.tracce, uscita)
    assert lasciate == []
    assert _quadri(uscita) == _quadri(uno) + _quadri(due)
    with av.open(str(uscita)) as dentro:
        assert len(dentro.streams.audio) == 1
        assert dentro.duration / 1_000_000 == pytest.approx(sum(durate), abs=0.15)
        ultimo = None
        for pacchetto in dentro.demux(dentro.streams.audio[0]):
            if pacchetto.dts is None:
                continue
            assert ultimo is None or pacchetto.dts > ultimo
            ultimo = pacchetto.dts
    assert not uscita.with_name(uscita.name + taglio.PARZIALE).exists()


def test_l_unione_di_pezzi_tiene_solo_i_pezzi_scelti(tmp_path):
    uno = _video(tmp_path / "uno.mp4")
    due = _video(tmp_path / "due.mp4", tinta=100)
    esito = compatibili.si_uniscono([uno, due])
    uscita = tmp_path / "unione.mp4"
    taglio.unisci([(uno, [(1.0, 2.0)]), (due, [(0.0, 1.0), (2.0, 3.0)])], esito.tracce, uscita)
    prima, seconda = _quadri(uno), _quadri(due)
    assert _quadri(uscita) == prima[10:20] + seconda[0:10] + seconda[20:30]


def _esds(media: int, configurazione: bytes) -> bytes:
    dentro = bytes([0x40, 0x15]) + (6144).to_bytes(3, "big") + (media * 2).to_bytes(4, "big") \
        + media.to_bytes(4, "big") + bytes([0x05, len(configurazione)]) + configurazione
    decodifica = bytes([0x04, 0x80, 0x80, 0x80, len(dentro)]) + dentro
    voce = (1).to_bytes(2, "big") + b"\x00" + decodifica + bytes([0x06, 0x01, 0x02])
    return bytes(4) + bytes([0x03, len(voce)]) + voce


def test_nel_suono_conta_come_e_fatto_non_quanti_dati_ha_avuto():
    stereo, mono = bytes([0x12, 0x10]), bytes([0x12, 0x08])
    assert compatibili._esds_pulito(_esds(128000, stereo)) == compatibili._esds_pulito(
        _esds(96000, stereo))
    assert compatibili._esds_pulito(_esds(128000, stereo)) != compatibili._esds_pulito(
        _esds(128000, mono))
    with pytest.raises(ValueError):
        compatibili._esds_pulito(bytes(4) + b"\x05\x00")


def _importa(archivio, cartella: Path) -> None:
    from officina.importazione.motore import Motore

    motore = Motore(archivio)
    motore.prepara([cartella])
    motore.esegui()


def _originali(archivio) -> dict[str, int]:
    with archivio.lettura() as connessione:
        return {Path(r["percorso"]).name: r["scatto_id"] for r in tutti(
            connessione, "SELECT p.percorso, f.scatto_id FROM percorsi p "
            "JOIN file_media f ON f.id = p.file_id")}


def test_i_tagli_si_uniscono_in_un_video_nuovo_numerato_con_l_originale(archivio, tmp_path):
    cartella = tmp_path / "foto"
    video = _video(cartella / "IMG_0001.MP4")
    _importa(archivio, cartella)
    originale = _originali(archivio)["IMG_0001.MP4"]
    with archivio.scrittura() as connessione:
        connessione.execute("UPDATE scatti SET data_locale = '2026-08-01T10:00:00', "
                            "giorno = '2026-08-01' WHERE id = ?", (originale,))
    fatti = tagli.fai(archivio, originale, [(0, 1), (2, 3)], "separati")["fatti"]
    with archivio.scrittura() as connessione:
        mare = inserisci(connessione, "INSERT INTO nodi (nome, creato_il) VALUES ('A', ?)",
                         adesso())
        sole = inserisci(connessione, "INSERT INTO nodi (nome, creato_il) VALUES ('B', ?)",
                         adesso())
        for scatto, nodo in ((fatti[0], mare), (fatti[1], mare), (fatti[1], sole)):
            connessione.execute(
                "INSERT OR IGNORE INTO etichette (scatto_id, nodo_id, stato, origine, "
                "creata_il) VALUES (?, ?, 'si', 'utente', ?)", (scatto, nodo, adesso()))

    prova = tagli.prova_l_unione(archivio, [fatti[1], fatti[0]])
    assert prova["si"] and prova["no"] == []
    esito = tagli.unisci(archivio, [fatti[1], fatti[0]])
    assert esito["nome"] == "IMG_0001 (3).MP4"
    unione = cartella / "IMG_0001 (3).MP4"
    tutti_i_quadri = _quadri(video)
    assert _quadri(unione) == tutti_i_quadri[20:30] + tutti_i_quadri[0:10]
    assert not [n for n in (p.name for p in cartella.iterdir())
                if n.endswith((tagli.IN_PREPARAZIONE, taglio.PARZIALE))]
    with archivio.lettura() as connessione:
        dove = tagli.da_dove(connessione, esito["scatto"])
        assert dove["scatto_id"] == originale and dove["genere"] == "unione"
        assert dove["numero"] == 3 and dove["pezzi"] == []
        assert [f["scatto"] for f in dove["fonti"]] == [fatti[1], fatti[0]]
        assert all(f["c_e"] for f in dove["fonti"])
        assert [f["nome"] for f in dove["fonti"]] == ["IMG_0001 (2).MP4", "IMG_0001 (1).MP4"]
        nodi = {r["nodo_id"] for r in tutti(
            connessione, "SELECT nodo_id FROM etichette WHERE scatto_id = ?", esito["scatto"])}
        assert nodi == {mare, sole}
        assert tagli.tagliati_da(connessione, originale) == [*fatti, esito["scatto"]]
        ordine = [r["id"] for r in tutti(
            connessione, "SELECT id FROM scatti ORDER BY per_ordinare DESC, id DESC")]
        assert ordine == [fatti[0], fatti[1], esito["scatto"], originale]
        assert uno(connessione, "SELECT durata_ms FROM scatti WHERE id = ?",
                   esito["scatto"])["durata_ms"] == pytest.approx(2000, abs=150)
        assert tagli.ricordati(connessione, originale) == [(0.0, 1.0), (2.0, 3.0)]


def test_video_che_non_si_uniscono_dicono_quale_e_perche(archivio, tmp_path):
    cartella = tmp_path / "foto"
    _video(cartella / "IMG_0001.MP4")
    _video(cartella / "IMG_0002.MP4", larga=128)
    _importa(archivio, cartella)
    nomi = _originali(archivio)
    primo, secondo = nomi["IMG_0001.MP4"], nomi["IMG_0002.MP4"]
    prova = tagli.prova_l_unione(archivio, [primo, secondo])
    assert not prova["si"]
    assert prova["no"] == [{"scatto": secondo, "perche": compatibili.DIVERSE_IMMAGINI.format(
        motivo="misure diverse")}]
    with pytest.raises(taglio.TaglioFermato, match="IMG_0002.MP4: le immagini"):
        tagli.unisci(archivio, [primo, secondo])
    with pytest.raises(taglio.TaglioFermato, match="almeno due"):
        tagli.unisci(archivio, [primo])
    assert sorted(p.name for p in cartella.iterdir()) == ["IMG_0001.MP4", "IMG_0002.MP4"]


def test_le_strade_dell_unione_provano_e_uniscono(archivio, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from officina.archivio import accesso
    from officina.web.server import app

    cartella = tmp_path / "foto"
    _video(cartella / "IMG_0001.MP4")
    _video(cartella / "IMG_0002.MP4", tinta=50)
    _video(cartella / "IMG_0003.MP4", larga=128)
    _importa(archivio, cartella)
    nomi = _originali(archivio)
    uno_, due, tre = (nomi[f"IMG_000{n}.MP4"] for n in (1, 2, 3))
    monkeypatch.setattr(accesso, "aperto", lambda: archivio)
    cliente = TestClient(app, client=("127.0.0.1", 51000))

    risposta = cliente.post("/api/tagli/prova-l-unione", json={"scatti": [uno_, due, tre, 9999]})
    assert risposta.status_code == 200
    prova = risposta.json()
    assert not prova["si"]
    assert [n["scatto"] for n in prova["no"]] == [tre, 9999]
    assert prova["no"][1]["perche"] == tagli.NON_VIDEO

    for male in ({"scatti": [uno_, uno_]}, {"scatti": "x"}, {"scatti": [True, 2]},
                 {"scatti": [-1, 2]}, []):
        assert cliente.post("/api/tagli/unisci", json=male).status_code >= 400

    fatto = cliente.post("/api/tagli/unisci", json={"scatti": [due, uno_]})
    assert fatto.status_code == 200
    assert fatto.json()["nome"] == "IMG_0002 (1).MP4"
    assert fatto.json()["indirizzo"] == f"/scatto/{fatto.json()['scatto']}"
    pagina = cliente.get(fatto.json()["indirizzo"])
    assert pagina.status_code == 200
    assert "Unione di tagli" in pagina.text and "IMG_0001.MP4" in pagina.text
    no = cliente.post("/api/tagli/unisci", json={"scatti": [uno_, tre]})
    assert no.status_code >= 400
    assert "IMG_0003.MP4: le immagini" in no.text

    mappa = cliente.post("/api/tagli/anteprima", json={"scatti": [due, uno_]})
    assert mappa.status_code == 200
    chiave = mappa.json()["chiave"]
    filmato = cliente.get(f"/anteprima-tagli/{chiave}")
    assert filmato.status_code == 200
    assert filmato.headers["content-type"] == "video/mp4"
    assert filmato.content == tagli.percorso_anteprima(archivio, chiave).read_bytes()
    onda = cliente.get(f"/api/tagli/anteprima/{chiave}/onda?quante=50")
    assert onda.status_code == 200 and len(onda.json()["picchi"]) <= 50
    assert cliente.get("/anteprima-tagli/" + "0" * 32).status_code == 404
    assert cliente.get("/api/tagli/anteprima/" + "0" * 32 + "/onda").status_code >= 400


def test_i_pezzi_dell_anteprima_si_dividono_fra_i_video():
    inizi, durate = [0.0, 3.0, 5.0], [3.0, 2.0, 4.0]
    assert tagli.dividi([(1.0, 4.0), (6.0, 9.0)], inizi, durate) == [
        (0, [(1.0, 3.0)]), (1, [(0.0, 1.0)]), (2, [(1.0, 4.0)])]
    assert tagli.dividi([(0.0, 1.0), (2.0, 3.0)], inizi, durate) == [(0, [(0.0, 1.0), (2.0, 3.0)])]
    assert tagli.dividi([(3.0, 5.0)], inizi, durate) == [(1, [(0.0, 2.0)])]


def test_l_anteprima_mette_in_fila_e_salva_solo_i_pezzi_tenuti(archivio, tmp_path):
    from officina.immagini import compatibile

    cartella = tmp_path / "foto"
    video = _video(cartella / "IMG_0001.MP4")
    altro = _video(cartella / "IMG_0002.MP4", tinta=100)
    _importa(archivio, cartella)
    nomi = _originali(archivio)
    uno_ = tagli.fai(archivio, nomi["IMG_0001.MP4"], [(0, 2)])["scatto"]
    due = tagli.fai(archivio, nomi["IMG_0002.MP4"], [(1, 3)])["scatto"]
    prima_della_prova = sorted(p.name for p in cartella.iterdir())

    mappa = tagli.anteprima(archivio, [due, uno_])
    assert mappa["durata"] == pytest.approx(4.0, abs=0.15)
    assert [f["scatto"] for f in mappa["fonti"]] == [due, uno_]
    assert mappa["fonti"][1]["da"] == mappa["fonti"][0]["a"]
    assert mappa["pezzi"] == [[f["da"], f["a"]] for f in mappa["fonti"]]
    assert mappa["fonti"][0]["a"] in mappa["chiavi"]
    assert mappa["nome"] == "IMG_0002 (1).MP4 + IMG_0001 (1).MP4"
    assert mappa["radice"] == "IMG_0002" and mappa["prossimo"] == 2
    provvisoria = tagli.percorso_anteprima(archivio, mappa["chiave"])
    assert provvisoria is not None
    assert provvisoria.parent.parent == compatibile.di_passaggio(archivio.dove)
    tutti_e_due, primo, secondo = _quadri(provvisoria), _quadri(altro), _quadri(video)
    assert tutti_e_due == primo[10:30] + secondo[0:20]
    assert sorted(p.name for p in cartella.iterdir()) == prima_della_prova
    assert tagli.percorso_anteprima(archivio, "../../x") is None
    assert tagli.percorso_anteprima(archivio, "0" * 32) is None
    assert tagli.anteprima(archivio, [due, uno_])["chiave"] == mappa["chiave"]

    confine = mappa["fonti"][0]["a"]
    esito = tagli.salva_dall_anteprima(archivio, [due, uno_],
                                       [(0.2, 0.8), (confine + 1.0, confine + 1.4)])
    assert esito["nome"] == "IMG_0002 (2).MP4"
    assert _quadri(cartella / esito["nome"]) == primo[10:20] + secondo[10:20]
    with archivio.lettura() as connessione:
        dove = tagli.da_dove(connessione, esito["scatto"])
    assert [(f["scatto"], f["pezzi"]) for f in dove["fonti"]] == [
        (due, [[0.0, 1.0]]),
        (uno_, [[1.0, round(mappa["fonti"][1]["a"] - mappa["fonti"][1]["da"], 3)]])]

    tutto = tagli.salva_dall_anteprima(archivio, [due, uno_], mappa["pezzi"])
    assert _quadri(cartella / tutto["nome"]) == tutti_e_due
    with pytest.raises(taglio.TaglioFermato, match="almeno un pezzo"):
        tagli.salva_dall_anteprima(archivio, [due, uno_], [])

    sfumata = tagli.salva_dall_anteprima(
        archivio, [due, uno_], mappa["pezzi"],
        [{"fine": confine, "inizio": confine, "dissolvenza": True}])
    assert [g["dissolvenza"] for g in sfumata["giunte"]] == [True]
    fatti = _quadri(cartella / sfumata["nome"])
    assert fatti[0] == tutti_e_due[0] and fatti[-1] == tutti_e_due[-1]
    assert len(fatti) < len(tutti_e_due)
    assert sfumata["durata"] == pytest.approx(
        mappa["durata"] - sfumata["giunte"][0]["secondi"], abs=0.001)
    with archivio.lettura() as connessione:
        assert tagli.da_dove(connessione, sfumata["scatto"])["genere"] == "unione"
        riga = uno(connessione, "SELECT giunte FROM tagli WHERE scatto_id = ?",
                   sfumata["scatto"])
    assert json.loads(riga["giunte"])[0]["dissolvenza"] is True


def test_negli_ultimi_istanti_del_video_si_vede_l_ultimo_fotogramma(tmp_path):
    from officina.immagini import fotogrammi

    video = _video(tmp_path / "v.mp4")
    ultimo = fotogrammi.uno(video, 0, 2900, 96, None)
    for istante in (2950, 2999):
        quadro = fotogrammi.uno(video, 0, istante, 96, None)
        assert quadro is not None
        assert quadro.tobytes() == ultimo.tobytes()
