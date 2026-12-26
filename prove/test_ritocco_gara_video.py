from __future__ import annotations

import json
from pathlib import Path

import numpy
import pytest
from PIL import Image

from officina.ritocco import gara_video, togliere
from prove.test_ritocco_coda import ALTA, ALTEZZA_Y, LARGA, LATO, _righe, _x

QUANTI = 12


class _Turno:

    def __init__(self):
        self.chi = None

    def prendi_se_libera(self, lavoro) -> bool:
        if self.chi is None:
            self.chi = lavoro
        return self.chi is lavoro

    def lascia(self, lavoro) -> None:
        if self.chi is lavoro:
            self.chi = None


def _scrivi(dove: Path, quadri) -> None:
    av = pytest.importorskip("av")

    with av.open(str(dove), "w") as fuori:
        traccia = fuori.add_stream("ffv1", rate=10)
        traccia.width, traccia.height, traccia.pix_fmt = LARGA, ALTA, "bgr0"
        for tela in quadri:
            quadro = av.VideoFrame.from_ndarray(tela, format="rgb24").reformat(format="bgr0")
            for pacchetto in traccia.encode(quadro):
                fuori.mux(pacchetto)
        for pacchetto in traccia.encode():
            fuori.mux(pacchetto)


def _clip(cartella: Path, nome: str) -> None:
    dove = cartella / "prove" / nome
    dove.mkdir(parents=True)
    senza = [numpy.full((ALTA, LARGA, 3), 90, dtype=numpy.uint8) for _ in range(QUANTI)]
    con, buchi = [], []
    for numero in range(QUANTI):
        tela = senza[numero].copy()
        _righe(tela, _x(numero))
        con.append(tela)
        buco = numpy.zeros((ALTA, LARGA, 3), dtype=numpy.uint8)
        buco[ALTEZZA_Y:ALTEZZA_Y + LATO, _x(numero):_x(numero) + LATO] = 255
        buchi.append(buco)
    _scrivi(dove / gara_video.CON, con)
    _scrivi(dove / gara_video.SENZA, senza)
    _scrivi(dove / gara_video.BUCO, buchi)


class _Lasciato(togliere.Finto):

    def togli(self, immagine, maschera):
        return immagine.convert("RGB")


def _apri(nome: str, **opzioni):
    if nome == "finto":
        return togliere.Finto()
    if nome == "pigro":
        return _Lasciato()
    raise togliere.MotoreSconosciuto(nome)


def _gara(archivio, cartella: Path, **altro) -> gara_video.Gara:
    altro.setdefault("candidati", ("pigro", "manca", "finto"))
    return gara_video.Gara(archivio, cartella, apri=_apri, turno=_Turno(), **altro)


def _corri(gara: gara_video.Gara) -> None:
    assert gara.parti()
    assert gara.lavoro.aspetta_che_finisca(120)
    assert not gara.lavoro.guasto, gara.lavoro.guasto


def test_la_gara_mette_primo_chi_toglie_davvero(archivio, tmp_path):
    cartella = tmp_path / "gara"
    for nome in ("uno", "due"):
        _clip(cartella, nome)
    gara = _gara(archivio, cartella)
    _corri(gara)

    voti = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))
    assert voti["candidati"]["manca"]["non_pronto"] == gara_video.NON_PRONTO
    assert voti["finita"]["primi"] == ["finto", "pigro"]
    [primo, secondo] = voti["finita"]["classifica"]
    assert primo["uguale"] > secondo["uguale"]
    assert json.loads(archivio.impostazione(gara_video.SCELTI)) == ["finto", "pigro"]
    assert not (cartella / "prove").exists() and not (cartella / "fatti").exists()
    assert gara.come_va()["finita"]["primi"] == ["finto", "pigro"]


def test_fermata_riprende_da_dove_era(archivio, tmp_path):
    cartella = tmp_path / "gara"
    for nome in ("uno", "due"):
        _clip(cartella, nome)
    gara = _gara(archivio, cartella, candidati=("finto",))
    vero = gara._una
    contati = []

    def una_e_basta(motore, prova, fatti, freno):
        esito = vero(motore, prova, fatti, freno)
        contati.append(prova.name)
        gara.ferma()
        return esito

    gara._una = una_e_basta
    _corri(gara)
    assert contati == ["due"]
    voti = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))
    assert list(voti["candidati"]["finto"]["clip"]) == ["due"]
    assert "finita" not in voti

    gara._una = vero
    _corri(gara)
    voti = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))
    assert sorted(voti["candidati"]["finto"]["clip"]) == ["due", "uno"]
    assert voti["finita"]["primi"] == ["finto"]


def test_senza_prove_non_parte(archivio, tmp_path):
    gara = _gara(archivio, tmp_path / "vuota")
    assert not gara.pronta()
    assert not gara.parti()
    assert not gara.lavoro.sta_lavorando and not gara.lavoro.guasto


def test_se_lo_scarico_non_porta_video_lo_dice(archivio, tmp_path):
    gara = _gara(archivio, tmp_path / "vuota", scarica=lambda cartella: None)
    assert gara.pronta()
    assert gara.parti()
    assert gara.lavoro.aspetta_che_finisca(30)
    assert gara.lavoro.guasto == gara_video.SENZA_PROVE


def test_senza_modelli_installati_non_e_pronta(archivio, tmp_path):
    cartella = tmp_path / "gara"
    _clip(cartella, "uno")
    assert not _gara(archivio, cartella, candidati=("manca", "pigro")).pronta()
    assert _gara(archivio, cartella).pronta()
    assert not gara_video.Gara(archivio, cartella).pronta()


def test_parte_solo_quando_ci_sono_tutti_i_modelli_previsti(archivio, tmp_path, monkeypatch):
    from officina.ritocco import pesi_gara

    cartella = tmp_path / "gara"
    _clip(cartella, "uno")
    in_casa = {"svor"}
    monkeypatch.setattr(pesi_gara, "e_in_casa", lambda _dove, chi: chi in in_casa)
    gara = gara_video.Gara(archivio, cartella)
    for chi in gara_video.NECESSARI:
        monkeypatch.setitem(togliere.MOTORI, chi, togliere.MOTORI[togliere.FINTO])
    assert not gara.pronta()
    in_casa.add("effecterase")
    assert gara.pronta()
    monkeypatch.delitem(togliere.MOTORI, "effecterase")
    assert not gara.pronta()


def test_lo_stato_dice_a_che_video_e_con_quanti_passi_mentre_lavora(archivio, tmp_path):
    cartella = tmp_path / "gara"
    for nome in ("uno", "due"):
        _clip(cartella, nome)
    gara = _gara(archivio, cartella, candidati=("pigro", "finto"))
    vero = gara._una
    viste = []

    def una_guardata(motore, prova, fatti, freno):
        viste.append(gara.come_va())
        return vero(motore, prova, fatti, freno)

    gara._una = una_guardata
    _corri(gara)
    assert [(v["prova_n"], v["prova_di"]) for v in viste] == [(n, 4) for n in range(1, 5)]
    assert [v["passi_fatti"] for v in viste] == [0, 1, 2, 3]
    assert all(v["passi_totali"] == 4 and v["unita"] == "video" for v in viste)
    assert all(1 <= v["tutto"] <= 99 and "manca" in v for v in viste)
    assert viste[0]["tutto"] < viste[-1]["tutto"]


def test_un_giro_di_foto_e_poi_i_video(archivio, tmp_path):
    cartella = tmp_path / "gara"
    for nome in ("uno", "due"):
        _clip(cartella, nome)
    gara = _gara(archivio, cartella, candidati=("finto",), foto=("pigro", "finto"))
    gara._ci_sono_tutti = lambda _giro: True
    _corri(gara)
    voti = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))
    assert voti["foto"]["finita"]["primi"] == ["finto", "pigro"]
    [primo, secondo] = voti["foto"]["finita"]["classifica"]
    assert primo["uguale"] > secondo["uguale"] and primo["quante"] == 2
    assert voti["finita"]["primi"] == ["finto"]
    assert json.loads(archivio.impostazione(gara_video.SCELTI_FOTO)) == ["finto", "pigro"]
    assert json.loads(archivio.impostazione(gara_video.SCELTI)) == ["finto"]
    assert gara.come_va()["primi"] == {"foto": ["finto", "pigro"], "video": ["finto"]}
    letti = gara.come_va()["voti"]
    assert [voce["titolo"] for voce in letti["foto"]] == ["finto", "pigro"]
    assert letti["video"][0]["uguale"] == voti["finita"]["classifica"][0]["uguale"]
    assert "difficili" in letti["foto"][0]
    assert gara_video.titolo("qwen") == "Qwen-Image 2.1 con Pruna"
    assert not (cartella / "prove").exists()


class _Grigio(togliere.Finto):

    def togli(self, immagine, maschera):
        return Image.new("RGB", immagine.size, (90, 90, 90))


class _Chiaro(togliere.Finto):

    def togli(self, immagine, maschera):
        return Image.new("RGB", immagine.size, (110, 110, 110))


def test_per_le_foto_live_vince_la_coppia_che_non_fa_saltare_lo_sfondo(archivio, tmp_path):
    cartella = tmp_path / "gara"
    for nome in ("uno", "due"):
        _clip(cartella, nome)
    motori = {"grigio": _Grigio, "chiaro": _Chiaro}
    gara = gara_video.Gara(archivio, cartella, candidati=("chiaro",), foto=("grigio", "chiaro"),
                           apri=lambda nome, **_: motori[nome](), turno=_Turno())
    gara._pronti = lambda: list(gara.giri)
    _corri(gara)
    voti = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))
    assert voti["foto"]["finita"]["primi"] == ["grigio", "chiaro"]
    [prima, seconda] = voti["live"]
    assert (prima["foto"], prima["video"], prima["quante"]) == ("chiaro", "chiaro", 2)
    assert prima["salto"] < 2 and 15 < seconda["salto"] < 25
    assert json.loads(archivio.impostazione(gara_video.SCELTI_LIVE)) == ["chiaro", "chiaro"]
    stato = gara.come_va()
    assert stato["live"] == ["chiaro + chiaro"] and len(stato["voti"]["live"]) == 2
    assert not (cartella / "fatti").exists()


def test_i_pezzi_delle_live_aspettano_il_giro_dei_video(archivio, tmp_path):
    cartella = tmp_path / "gara"
    _clip(cartella, "uno")
    gara = _gara(archivio, cartella, candidati=("finto",), foto=("finto",))
    gara._pronti = lambda: gara.giri[:1]
    _corri(gara)
    assert "live" not in json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))
    assert len(list((cartella / "fatti" / "live" / "uno").glob("foto-finto-*.png"))) == 3
    _clip(cartella, "uno")
    gara._pronti = lambda: list(gara.giri)
    _corri(gara)
    [riga] = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))["live"]
    assert (riga["foto"], riga["video"], riga["quante"]) == ("finto", "finto", 1)
    assert not (cartella / "fatti").exists()


def test_le_foto_non_mangiano_il_tempo_dei_video(archivio, tmp_path):
    cartella = tmp_path / "gara"
    for numero in range(6):
        _clip(cartella, f"v{numero}")
    orologio = _Orologio()
    gara, contati = _a_tempo(archivio, cartella, orologio, 100.0, limite=900.0,
                             candidati=("finto",), foto=("pigro", "finto"))
    gara._ci_sono_tutti = lambda _giro: True
    una, giri = gara._una, []

    def segnata(*tutto):
        giri.append(gara._giro.chi)
        return una(*tutto)

    gara._una = segnata
    _corri(gara)
    assert 2 <= giri.count("foto") <= 3 and giri.count("video") >= 5
    assert giri == sorted(giri) and len(contati) == len(giri)
    assert orologio.adesso <= 900.0


def test_con_i_soli_modelli_delle_foto_corrono_solo_le_foto(archivio, tmp_path):
    cartella = tmp_path / "gara"
    _clip(cartella, "uno")
    gara = _gara(archivio, cartella, candidati=("finto",), foto=("finto",))
    gara._ci_sono_tutti = lambda giro: giro.chi == "foto"
    _corri(gara)
    stato = gara.come_va()
    assert stato["foto"]["primi"] == ["finto"] and stato["finita"] is None


def test_le_foto_si_prendono_dove_c_e_qualcosa_da_togliere(tmp_path):
    from officina.ritocco import pellicola

    _clip(tmp_path, "uno")
    strato = gara_video.strato_del_buco(tmp_path / "prove" / "uno" / gara_video.BUCO)
    scelti = gara_video._dove_le_foto(strato)
    assert scelti == [2, 6, 10]
    corto = pellicola.Strato(strato.larghezza, strato.altezza, QUANTI,
                             {7: strato.maschere[7]}, strato.cosa)
    assert gara_video._dove_le_foto(corto) == [7]


class _Orologio:

    def __init__(self):
        self.adesso = 0.0

    def __call__(self) -> float:
        return self.adesso


def _a_tempo(archivio, cartella, orologio, quanto, **altro):
    gara = _gara(archivio, cartella, orologio=orologio, **altro)
    contati = []

    def una(motore, prova, fatti, freno):
        contati.append((type(motore).__name__, prova.name))
        orologio.adesso += quanto
        return {"resta": False, "tremola": False, "uguale": 30.0, "resto": 40.0,
                "ombre": 0.5, "bordo": False, "secondi": quanto}

    gara._una = una
    return gara, contati


def test_si_ferma_prima_delle_ore_date_e_confronta_gli_stessi_video(archivio, tmp_path):
    cartella = tmp_path / "gara"
    for numero in range(6):
        _clip(cartella, f"v{numero}")
    orologio = _Orologio()
    gara, contati = _a_tempo(archivio, cartella, orologio, 100.0, limite=700.0,
                             candidati=("pigro", "finto"))
    _corri(gara)
    voti = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))
    assert orologio.adesso <= 700.0
    assert voti["quanti"] == 3 and voti["finita"]["video"] == 3
    assert {riga["quante"] for riga in voti["finita"]["classifica"]} == {3}
    assert len(contati) == 6


def test_il_tempo_gia_speso_resta_contato_dopo_una_fermata(archivio, tmp_path):
    cartella = tmp_path / "gara"
    for numero in range(4):
        _clip(cartella, f"v{numero}")
    orologio = _Orologio()
    gara, contati = _a_tempo(archivio, cartella, orologio, 100.0, limite=350.0,
                             candidati=("finto",))
    una = gara._una

    def e_ferma(*tutto):
        gara.ferma()
        return una(*tutto)

    gara._una = e_ferma
    _corri(gara)
    gara._una = una
    orologio.adesso = 5000.0
    _corri(gara)
    voti = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))
    assert len(contati) <= 3
    assert voti["secondi"] <= 350.0 and voti["finita"]["primi"] == ["finto"]


def test_chi_non_regge_esce_e_gli_altri_continuano(archivio, tmp_path):
    cartella = tmp_path / "gara"
    for nome in ("uno", "due"):
        _clip(cartella, nome)

    class _Pesante(togliere.Finto):
        def togli(self, immagine, maschera):
            raise RuntimeError("CUDA out of memory")

    gara = _gara(archivio, cartella, candidati=("pesante", "finto"))
    gara._apri = lambda nome, **_altro: _Pesante() if nome == "pesante" else togliere.Finto()
    _corri(gara)
    finita = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))["finita"]
    assert finita["primi"] == ["finto"] and finita["video"] == 2
    assert gara_video.NON_REGGE in finita["fuori"]["pesante"]


def test_la_classifica_guarda_i_difficili():
    buono, cattivo = ({"resta": resta, "tremola": False, "uguale": 30.0, "resto": 40.0,
                       "ombre": 0.5, "bordo": False, "secondi": 9.0} for resta in (False, True))
    [primo, _] = gara_video.riassumi({
        "facile": {"clip": {"M_0001": buono, "M_0002": buono, "M_0061": cattivo}},
        "bravo": {"clip": {"M_0001": cattivo, "M_0002": cattivo, "M_0061": buono}},
    })["classifica"]
    assert primo["chi"] == "bravo" and primo["difficili"]["quante"] == 1


def test_le_ombre_lontane_dalla_sagoma_si_contano():
    vero = numpy.full((80, 80, 3), 120, dtype=numpy.uint8)
    con = vero.copy()
    con[50:70, 10:40] = 40
    fuori = numpy.ones((80, 80), dtype=bool)
    tolta, lasciata = gara_video._Ombre(), gara_video._Ombre()
    tolta.guarda(vero, vero, con, fuori)
    lasciata.guarda(con, vero, con, fuori)
    assert tolta.voto() == 1.0 and lasciata.voto() == 0.0
    assert gara_video._Ombre().voto() is None


def test_un_video_di_prova_cambiato_non_si_usa(tmp_path, monkeypatch):
    from officina.descrittori.scaricamento import ScaricamentoFallito
    from officina.ritocco import gara_raccolta

    nome = next(iter(gara_raccolta.VIDEO))
    monkeypatch.setattr(gara_raccolta, "VIDEO", {nome: gara_raccolta.VIDEO[nome]})

    def prendi(_repo, file, _revisione, cartella, _chiave, _tipo):
        posto = Path(cartella) / file
        posto.parent.mkdir(parents=True, exist_ok=True)
        posto.write_bytes(b"altro")
        return posto

    with pytest.raises(ScaricamentoFallito):
        gara_raccolta.scarica(tmp_path, prendi=prendi)
    assert not gara_video.prove(tmp_path)


def test_i_video_scelti_sono_quasi_tutti_difficili():
    from officina.ritocco import gara_raccolta

    difficili = [nome for nome in gara_raccolta.VIDEO if gara_raccolta.difficile(nome)]
    assert len(gara_raccolta.VIDEO) == 30 and len(difficili) >= 20
    assert all(len(impronta) == 64 for _casi, impronte in gara_raccolta.VIDEO.values()
               for impronta in impronte)


@pytest.mark.parametrize("scheda", [True, False])
def test_i_pesi_guasti_tolgono_un_modello_e_la_scheda_assente_ferma(archivio, tmp_path, monkeypatch,
                                                                   scheda):
    from officina.ritocco import togli_wan

    cartella = tmp_path / "gara"
    _clip(cartella, "uno")

    class _Guasto(togliere.Finto):
        def togli(self, immagine, maschera):
            raise togli_wan.MancaWan("I pesi non combaciano.")

    gara = _gara(archivio, cartella, candidati=("guasto", "finto"))
    gara._apri = lambda nome, **_altro: _Guasto() if nome == "guasto" else togliere.Finto()
    monkeypatch.setattr(gara, "_scheda_pronta", lambda: scheda)
    if scheda:
        _corri(gara)
        finita = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))["finita"]
        assert finita["primi"] == ["finto"]
        assert finita["fuori"]["guasto"] == "I pesi non combaciano."
        assert gara.come_va()["voti"]["video"][-1] == {"titolo": "guasto",
                                                       "fuori": "I pesi non combaciano."}
        return
    assert gara.parti() and gara.lavoro.aspetta_che_finisca(120)
    voti = json.loads((cartella / gara_video.VOTI).read_text(encoding="utf-8"))
    assert gara.lavoro.guasto and "finita" not in voti
    assert "non_pronto" not in voti["candidati"]["guasto"]
