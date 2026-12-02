import io
from pathlib import Path
from types import SimpleNamespace

import pytest

PIL = pytest.importorskip("PIL")
import numpy as np
from PIL import Image

from officina.errori import ErroreOfficina
from officina.miglioria import gara_motori as gm
from officina.miglioria import gara_motori_stanza as gs
from officina.miglioria import misura, motori
from prove.test_stampa_veloce import SostaFinta, TurnoFinto

FACCIA = (0.35, 0.3, 0.3, 0.4)
ARRIVO = misura.di_arrivo(320, 240, tetto="fhd")


class Ingranditore:

    def __init__(self, nome, rotto=False):
        self.nome = nome
        self.rotto = rotto
        self.misure = []

    def foto(self, immagine, larghezza, altezza):
        if self.rotto:
            raise RuntimeError("CUDA out of memory")
        self.misure.append((larghezza, altezza))
        return immagine.convert("RGB").resize((larghezza, altezza), Image.Resampling.BICUBIC)

    def spegni(self):
        pass


class Volti:

    def __init__(self, nome):
        self.nome = nome
        self.persone = []

    def sistema(self, immagine, persone=None):
        self.persone.append(list(persone or []))
        return immagine

    def spegni(self):
        pass


class Occhio:

    def guarda(self, immagine):
        return [SimpleNamespace(riquadro=FACCIA)]

    def spegni(self):
        pass


def _jpeg(larghezza, altezza, seme=0):
    caso = np.random.default_rng(seme)
    pixel = np.clip(caso.normal(128, 30, (altezza, larghezza, 3)), 0, 255).astype(np.uint8)
    fuori = io.BytesIO()
    Image.fromarray(pixel).save(fuori, "JPEG", quality=95)
    fuori.seek(0)
    return fuori


@pytest.fixture
def gara(tmp_path, monkeypatch):
    accesi = {}
    rotti = set()

    def motore_di(nome, opzioni):
        accesi[nome] = Ingranditore(nome, rotto=nome in rotti)
        return accesi[nome]

    volti = {}

    def apri(elenco, nome, **_k):
        volti[nome] = Volti(nome)
        return volti[nome]

    monkeypatch.setattr(gs, "_motore", motore_di)
    monkeypatch.setattr(gs, "_il_rilevatore", lambda _c: Occhio())
    monkeypatch.setattr(motori, "apri", apri)
    monkeypatch.setattr(motori, "spegni_tutti", lambda: None)
    monkeypatch.setattr(gm.GaraMotori, "_tetto", lambda self: "fhd")
    monkeypatch.setattr(gm.GaraMotori, "_scarica_i_mancanti", lambda self: None)
    persone = [{"persona_id": 1, "riquadri": [list(FACCIA)], "riferimenti": [{"file": "x"}]}]
    monkeypatch.setattr(gm.GaraMotori, "_persone", lambda self, posto: (persone, True))
    lanciati = []

    def lancia(lavoro, al_passo):
        lanciati.append({k: v for k, v in lavoro.items() if k in ("motori", "fase")})
        return {"fatto": gs.corri(lavoro, al_passo)}

    archivio = SimpleNamespace(dove=SimpleNamespace(modelli=tmp_path),
                               impostazione=lambda chiave: None)
    sosta = SostaFinta()
    fatta = gm.GaraMotori(archivio, cartella=tmp_path / "g", lancia=lancia,
                          turno=TurnoFinto(), pronta=lambda: True, sosta=sosta)
    monkeypatch.setattr(gm.GaraMotori, "_la_sosta", lambda self: sosta)
    return SimpleNamespace(gara=fatta, accesi=accesi, volti=volti, rotti=rotti,
                           lanciati=lanciati, persone=persone)


def test_le_lettere_sono_mescolate_sempre_uguali_e_complete():
    nomi = gm.concorrenti(gm.VOLTO)
    assert len(nomi) == 15 and len(gm.concorrenti(gm.INTERA)) == 5
    uno = gm.lettere_di("1|volto", nomi)
    assert uno == gm.lettere_di("1|volto", list(reversed(nomi)))
    assert sorted(uno.values()) == sorted(nomi) and sorted(uno) == list("ABCDEFGHIJKLMNO")
    assert list(uno.values()) != sorted(nomi)
    assert gm.lettere_di("2|volto", nomi) != uno


def test_il_ritaglio_del_volto_e_quadrato_e_dentro_la_foto():
    assert gs.riquadro_del_volto([], 100, 100) is None
    sinistra, sopra, destra, sotto = gs.riquadro_del_volto([FACCIA], 1000, 600)
    assert destra - sinistra == sotto - sopra == round(max(0.3 * 1000, 0.4 * 600) * gs.LARGO_DEL_VOLTO)
    assert 0 <= sinistra and destra <= 1000 and 0 <= sopra and sotto <= 600
    bordo = gs.riquadro_del_volto([(0.9, 0.0, 0.1, 0.1), (0.0, 0.0, 0.01, 0.01)], 1000, 600)
    assert bordo[2] == 1000 and bordo[1] == 0


def test_dalla_foto_alle_quindici_versioni_e_al_voto(gara):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    grande = g.aggiungi("grande.jpg", _jpeg(1920, 1440, 1))
    assert grande["arrivo"] is None and uno["arrivo"] == list(ARRIVO)
    g._gira()
    assert gara.lanciati == [{"motori": list(gs.PRIMA_DI_KANDINSKY)},
                             {"motori": list(gs.SOLO_KANDINSKY)}, {"fase": "volti"}]
    cartella = g.cartella_di(uno)
    for base in gs.BASI:
        for volti in gs.VOLTI:
            with Image.open(gs.file_fatto(cartella, base, volti)) as fatta:
                assert fatta.size == ARRIVO
            assert gs.file_volto(cartella, base, volti).is_file()
    assert gara.accesi["7b"].misure == [ARRIVO]
    assert gara.accesi["lucidflux"].misure == [ARRIVO]
    assert gara.volti[motori.FACEME].persone == [gara.persone] * len(gs.BASI)
    assert gara.volti[motori.CODEFORMER].persone == [[]] * len(gs.BASI)
    pagina = {f["id"]: f for f in g.come_va()["foto"]}
    assert pagina[uno["id"]]["fatte"] == {"intera": 5, "volto": 15}
    assert pagina[uno["id"]]["con_riferimenti"] and not pagina[uno["id"]]["senza_volto"]
    assert pagina[grande["id"]]["fatte"] == {"intera": 0, "volto": 0}

    domande = g.domande()
    assert [(d["foto_id"], d["domanda"], len(d["lettere"])) for d in domande] == [
        (uno["id"], "intera", 5), (uno["id"], "volto", 15)]
    vista = g.immagine(uno["id"], "intera", "C")
    with Image.open(vista) as aperta:
        assert aperta.format == "JPEG" and aperta.size == ARRIVO
    assert g.immagine(uno["id"], "volto", "originale").is_file()
    assert g.immagine(uno["id"], "intera", "Z") is None
    assert g.immagine(uno["id"], "../x", "A") is None
    with pytest.raises(ErroreOfficina):
        g.vota(uno["id"], "intera", "N")
    assert g.conto()["classifiche"] is None
    g.vota(uno["id"], "intera", "B")
    assert g.conto() == {"finita": False, "votate": 1, "domande": 2, "classifiche": None}
    g.vota(uno["id"], "volto", "K")
    conto = g.conto()
    lettere = g.voto()["lettere"]
    vince_intera = lettere[f"{uno['id']}|intera"]["B"]
    vince_volto = lettere[f"{uno['id']}|volto"]["K"]
    assert conto["finita"]
    assert conto["classifiche"]["intera"][0] == [vince_intera, 1]
    assert conto["classifiche"]["volto"][0] == [vince_volto, 1]
    assert vince_intera.endswith("+niente")


def test_lucidflux_sopra_il_2k_finisce_col_7b_come_nel_programma(tmp_path):
    originale = tmp_path / "o.jpg"
    originale.write_bytes(_jpeg(320, 240).getvalue())
    arrivo = misura.di_arrivo(320, 240, tetto="4k")
    uno = {"cartella": str(tmp_path / "f"), "originale": str(originale), "tetto": "4k",
           "larghezza": arrivo[0], "altezza": arrivo[1]}
    mezzo = gs.file_base(tmp_path / "f", gs.MEZZO_LUCIDFLUX)
    assert gs._da_fare("lucidflux", uno) == [
        (originale, mezzo, misura.di_lucidflux(320, 240, "4k"))]
    assert misura.di_lucidflux(320, 240, "4k") != arrivo
    mezzo.parent.mkdir(parents=True)
    Image.new("RGB", misura.di_lucidflux(320, 240, "4k")).save(mezzo)
    assert gs._da_fare("lucidflux", uno) == []
    assert gs._da_fare("7b", uno) == [
        (originale, gs.file_base(tmp_path / "f", "7b"), arrivo),
        (mezzo, gs.file_base(tmp_path / "f", "lucidflux"), arrivo)]
    assert [verso for _s, verso, _m in gs._da_fare("3b", uno)] == [
        gs.file_base(tmp_path / "f", "3b")]


def test_un_motore_che_si_rompe_non_ferma_gli_altri(gara):
    g = gara.gara
    gara.rotti.add("kandinsky")
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    pagina = g.come_va()["foto"][0]
    assert pagina["non_riusciti"] == ["kandinsky"]
    assert pagina["fatte"] == {"intera": 4, "volto": 12}
    assert gs.leggi_json(g.cartella_di(uno) / gs.GUASTI, {}) == {
        "kandinsky": "memoria_scheda_finita"}


def test_ripartendo_non_rifa_le_gia_fatte(gara):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    prima = gs.file_fatto(g.cartella_di(uno), "3b", "faceme").stat().st_mtime_ns
    gara.accesi.clear()
    g._gira()
    assert gara.accesi == {}
    assert gs.file_fatto(g.cartella_di(uno), "3b", "faceme").stat().st_mtime_ns == prima


def test_l_ibrido_prende_il_volto_dal_3b(gara, monkeypatch):
    g = gara.gara

    def motore_di(nome, opzioni):
        motore = Ingranditore(nome)
        if nome == "3b":
            motore.foto = lambda immagine, l, a: Image.new("RGB", (l, a), (250, 250, 250))
        else:
            motore.foto = lambda immagine, l, a: Image.new("RGB", (l, a), (10, 10, 10))
        return motore

    monkeypatch.setattr(gs, "_motore", motore_di)
    monkeypatch.setattr("officina.miglioria.finitura.rifinisci",
                        lambda originale, fatta, facce: (fatta, False))
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    with Image.open(gs.file_base(g.cartella_di(uno), gs.IBRIDO)) as ibrida:
        pixel = np.asarray(ibrida)
    x, y, w, h = FACCIA
    centro = pixel[int((y + h / 2) * ARRIVO[1]), int((x + w / 2) * ARRIVO[0])]
    assert (centro == 250).all() and (pixel[5, 5] == 10).all()


def test_togli_e_svuota(gara):
    g = gara.gara
    uno = g.aggiungi("a.jpg", _jpeg(320, 240))
    g._gira()
    g.domande()
    g.togli(uno["id"])
    assert g.come_va()["foto"] == [] and g.voto() == {"lettere": {}, "voti": {}}
    assert not g.cartella_di(uno).exists()
    g.svuota()
    assert not Path(g.cartella).exists()


def test_al_massimo_quindici_foto(gara):
    g = gara.gara
    for numero in range(gm.MASSIMO):
        g.aggiungi(f"{numero}.jpg", _jpeg(64, 48))
    with pytest.raises(ErroreOfficina):
        g.aggiungi("troppe.jpg", _jpeg(64, 48))


def test_il_3b_e_kandinsky_si_scaricano_solo_se_mancano(tmp_path, monkeypatch):
    from officina.miglioria import kandinsky_pesi, seedvr2

    scaricati = []
    in_casa = {"3b": False, "kandinsky": True}
    monkeypatch.setattr(seedvr2, "e_in_casa_3b", lambda _m: in_casa["3b"])
    monkeypatch.setattr(kandinsky_pesi, "e_in_casa", lambda _m: in_casa["kandinsky"])
    monkeypatch.setattr(seedvr2, "scarica_il_3b", lambda m, al_passo: scaricati.append("3b"))
    monkeypatch.setattr(kandinsky_pesi, "scarica",
                        lambda m, al_passo: scaricati.append("kandinsky"))
    archivio = SimpleNamespace(dove=SimpleNamespace(modelli=tmp_path),
                               impostazione=lambda chiave: None)
    g = gm.GaraMotori(archivio, cartella=tmp_path / "g", pronta=lambda: True)
    g._scarica_i_mancanti()
    assert scaricati == ["3b"]
    in_casa["kandinsky"] = False
    in_casa["3b"] = True
    g._scarica_i_mancanti()
    assert scaricati == ["3b", "kandinsky"]
