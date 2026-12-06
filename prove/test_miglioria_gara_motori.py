import io
import time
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


class Segna(Volti):

    def sistema(self, immagine, persone=None):
        super().sistema(immagine, persone)
        pixel = np.asarray(immagine).copy()
        pixel[0, 0] = 255 if self.nome == motori.FACEME else 0
        return Image.fromarray(pixel)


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


def test_dalla_foto_alle_quindici_versioni_e_al_voto(gara, monkeypatch):
    g = gara.gara

    def apri(elenco, nome, **_k):
        gara.volti[nome] = Segna(nome)
        return gara.volti[nome]

    monkeypatch.setattr(motori, "apri", apri)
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
    lettera_volto = domande[1]["lettere"][0]
    with Image.open(g.immagine(uno["id"], "volto", lettera_volto)) as ritaglio:
        assert ritaglio.size[0] == ritaglio.size[1] < ARRIVO[0]
    with Image.open(g.immagine(uno["id"], "volto", lettera_volto, tutta=True)) as tutta:
        assert tutta.size == ARRIVO
    with Image.open(g.immagine(uno["id"], "volto", "originale", tutta=True)) as tutta:
        assert tutta.size[0] / tutta.size[1] == pytest.approx(ARRIVO[0] / ARRIVO[1], rel=0.01)
    riquadro = domande[1]["riquadro"]
    assert domande[0]["riquadro"] is None
    assert 0 <= riquadro[0] < riquadro[2] <= 1 and 0 <= riquadro[1] < riquadro[3] <= 1
    assert g.immagine(uno["id"], "intera", "Z") is None
    assert g.immagine(uno["id"], "../x", "A") is None
    with pytest.raises(ErroreOfficina):
        g.segna(uno["id"], "intera", "N", "migliore")
    with pytest.raises(ErroreOfficina):
        g.segna(uno["id"], "intera", "A", "bellissima")
    with pytest.raises(ErroreOfficina):
        g.finisci(999, "intera")
    assert g.conto()["classifiche"] is None
    g.segna(uno["id"], "intera", "B", "migliore")
    g.segna(uno["id"], "intera", "C", "buona")
    g.segna(uno["id"], "intera", "D", "decente")
    g.segna(uno["id"], "intera", "E", "buona")
    risposta = g.segna(uno["id"], "intera", "E", None)
    assert risposta["livelli"] == {"B": "migliore", "C": "buona", "D": "decente"}
    assert not risposta["fatta"] and g.conto()["votate"] == 0
    assert g.finisci(uno["id"], "intera")["fatta"]
    assert g.conto() == {"finita": False, "votate": 1, "domande": 2, "classifiche": None,
                         "sorprese": None}
    g.segna(uno["id"], "volto", "originale", "decente")
    g.finisci(uno["id"], "volto")
    conto = g.conto()
    lettere = g.voto()["lettere"]
    intera = lettere[f"{uno['id']}|intera"]
    assert conto["finita"]
    prima = conto["classifiche"]["intera"][0]
    assert prima == {"nome": intera["B"], "punti": 3, "migliore": 1, "buona": 0,
                     "decente": 0, "niente": 0, "domande": 1}
    assert [c["punti"] for c in conto["classifiche"]["intera"]] == [3, 2, 1, 0, 0, 0]
    sotto = {c["nome"]: c for c in conto["classifiche"]["intera"]}
    assert sotto[intera["A"]]["niente"] == 1 and sotto["originale"]["niente"] == 1
    assert conto["classifiche"]["volto"][0]["nome"] == "originale"
    assert all(c["punti"] == 0 for c in conto["classifiche"]["volto"][1:])
    assert len(conto["classifiche"]["volto"]) == 16
    assert conto["sorprese"] == {"intera": {"nessuna_decente": 0, "originale_meglio": 0},
                                 "volto": {"nessuna_decente": 1, "originale_meglio": 1}}
    righe = g.resoconto().splitlines()
    assert "Classifica volto: nessuna decente 1 · originale meglio di tutte 1" in righe
    assert (f"  {intera['B']}: 3 punti · migliore 1 · buona 0 · decente 0 · niente 0 · su 1"
            in righe)
    g.finisci(uno["id"], "volto", False)
    assert g.conto()["classifiche"] is None
    assert not any(r.startswith("Classifica") for r in g.resoconto().splitlines())
    assert intera["B"].endswith("+niente")


def test_un_voto_vecchio_conta_come_migliore():
    assert gm.risposta_di("C") == {"livelli": {"C": "migliore"}, "fatta": True}
    assert gm.risposta_di(None) == {"livelli": {}, "fatta": False}
    assert gm.risposta_di({"livelli": {"A": "buona", "B": "strana", "C": 3}, "fatta": 1}) == {
        "livelli": {"A": "buona"}, "fatta": True}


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
    assert g.come_va()["foto"] == [] and g.voto() == {"lettere": {}, "voti": {}, "ricordi": {}}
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
    monkeypatch.setattr(seedvr2, "scarica_il_3b",
                        lambda m, al_passo, a_che_punto: (scaricati.append("3b"),
                                                          a_che_punto(5, 10)))
    monkeypatch.setattr(kandinsky_pesi, "scarica",
                        lambda m, al_passo, a_che_punto: scaricati.append("kandinsky"))
    archivio = SimpleNamespace(dove=SimpleNamespace(modelli=tmp_path),
                               impostazione=lambda chiave: None)
    g = gm.GaraMotori(archivio, cartella=tmp_path / "g", pronta=lambda: True)
    visti = []
    vero = g.lavoro.a_che_punto
    monkeypatch.setattr(g.lavoro, "a_che_punto",
                        lambda fatti, attesi: (visti.append((fatti, attesi)), vero(fatti, attesi)))
    g._scarica_i_mancanti()
    assert scaricati == ["3b"]
    assert visti == [(5, 10)]
    assert "percento" not in g.lavoro.come_va()
    in_casa["kandinsky"] = False
    in_casa["3b"] = True
    g._scarica_i_mancanti()
    assert scaricati == ["3b", "kandinsky"]


def _nessun_dato_personale(testo, *vietati):
    for parola in ("ritratto", "Mario", "Users", "\\", "/tmp", "/home", ".jpg", *vietati):
        assert parola not in testo, parola


def test_il_resoconto_per_claude_dice_dove_si_e_rotto_senza_nomi(gara, tmp_path):
    g = gara.gara
    gara.rotti.add("kandinsky")
    g.aggiungi("ritratto Mario.jpg", _jpeg(320, 240))
    g._gira()
    testo = g.resoconto()
    righe = testo.splitlines()
    assert righe[0] == "Gara dei motori · dettagli tecnici"
    assert any(r.startswith("Foto 1: 320×240 → ") and "persone 1 (con riferimenti 1)" in r
               and "intera 4/5" in r and "volti 12/15" in r for r in righe)
    assert "  non riuscito kandinsky: memoria_scheda_finita" in righe
    assert "    Guasto: RuntimeError" in righe
    assert any(r.startswith("      gara_motori_stanza · gli_ingranditori · riga ") for r in righe)
    cose = [r.split(" · ")[1] for r in righe[righe.index("Diario:") + 1:] if not r.startswith("    ")]
    assert cose == ["partita", "giro", "giro", "giro", "finita"]
    assert any(" · partita · foto 1 · intensita 100" in r for r in righe)
    _nessun_dato_personale(testo, str(tmp_path))
    gara.rotti.clear()
    g._gira()
    assert "non riuscito" not in g.resoconto()


def test_il_resoconto_toglie_quello_che_non_e_un_pezzo_del_programma(gara):
    g = gara.gara
    g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    sporchi = ("Guasto: ValueError\n  seedvr2 · foto · riga 12\n"
               "C:\\Users\\Mario\\ritratto.jpg\n  Mario Rossi · x · riga 3")

    def lancia(lavoro, al_passo):
        return {"guasto": "rotto", "tipo": "ValueError", "dove": "C:\\Users\\Mario",
                "riga": 12, "passi": sporchi}

    g._lancia = lancia
    g._gira()
    testo = g.resoconto()
    assert "    Guasto: ValueError" in testo.splitlines()
    assert "      seedvr2 · foto · riga 12" in testo.splitlines()
    assert testo.count("<omesso>") >= 3 * 3
    assert "guasto rotto · tipo ValueError · dove <omesso> · riga 12" in testo
    _nessun_dato_personale(testo, "Rossi")


def test_un_guasto_fuori_dalla_stanza_finisce_nel_diario_senza_il_messaggio(gara, monkeypatch):
    g = gara.gara
    g.aggiungi("ritratto.jpg", _jpeg(320, 240))

    def rotto(self):
        raise ErroreOfficina("Non scarico per «Mario»", codice="rete_chiusa")

    monkeypatch.setattr(gm.GaraMotori, "_scarica_i_mancanti", rotto)
    with pytest.raises(ErroreOfficina):
        g._corri(gara.gara._la_sosta())
    testo = g.resoconto()
    assert any(" · guasto · codice rete_chiusa" in r for r in testo.splitlines())
    assert "    Guasto: ErroreOfficina" in testo.splitlines()
    assert any(r.startswith("      gara_motori · ") for r in testo.splitlines())
    _nessun_dato_personale(testo)


def test_le_parole_del_resoconto_sono_solo_codici():
    from officina.miglioria import gara_motori_resoconto as rs

    assert rs.parola("memoria_scheda_finita") == "memoria_scheda_finita"
    assert rs.parola("7b+faceme") == "7b+faceme"
    for sporco in ("Mario Rossi", "foto.jpg", "C:\\x", "a/b", "", "x" * 61, ["a"], {"a": 1}):
        assert rs.parola(sporco) == rs.OMESSO
    assert rs.parola(True) == "sì" and rs.parola(3) == "3" and rs.parola(1.5) == "1.5"
    assert rs.versione("2.264") == "2.264" and rs.versione("foto.jpg") == rs.OMESSO
    assert rs.scheda("NVIDIA GeForce RTX 3060") == "NVIDIA GeForce RTX 3060"
    assert rs.scheda("C:\\Users\\Mario") == rs.OMESSO
    assert rs.misura([3, 4]) == "3×4" and rs.misura(None) == "-" and rs.misura([True, 1]) == "-"
    assert rs.passi("Guasto: X\n  a · b · riga 1\n  (libreria) c · <omesso> · riga 2\nMario") == [
        "Guasto: X", "  a · b · riga 1", "  (libreria) c · <omesso> · riga 2", rs.OMESSO]
    assert rs.voce("x") == [f"  {rs.OMESSO}"]
    assert rs.voce({"ora": "Mario", "cosa": "giro", "Mario Rossi": "y"}) == [
        f"  {rs.OMESSO} · giro · {rs.OMESSO} y"]


def test_le_foto_si_prendono_dalla_galleria_una_volta_sola_e_mai_i_video(gara, tmp_path, monkeypatch):
    import contextlib

    from officina.modello import file_media

    g = gara.gara
    foto = tmp_path / "IMG_1.jpg"
    foto.write_bytes(_jpeg(320, 240).getvalue())
    righe = {
        7: [{"id": 70, "ruolo": "principale", "genere": "immagine"}],
        8: [{"id": 80, "ruolo": "principale", "genere": "video"}],
        9: [{"id": 90, "ruolo": "principale", "genere": "immagine"}],
    }
    nomi = {70: "IMG_1.jpg", 80: "IMG_2.mov", 90: "IMG_3.jpg"}
    monkeypatch.setattr(file_media, "di_scatto", lambda c, s: righe.get(s, []))
    monkeypatch.setattr(file_media, "percorsi_di", lambda c, f: [{"nome": nomi[f], "percorso": "x"}])
    monkeypatch.setattr(file_media, "percorso_migliore",
                        lambda c, f, anche_dall_archivio=False: foto if f == 70 else None)
    g.archivio.lettura = contextlib.nullcontext
    esito = g.aggiungi_scatti([7, 7, 8, 9, 99])
    assert esito["aggiunte"] == 1
    assert "«IMG_2.mov» è un video: la gara è solo per le foto." in esito["sbagliate"]
    assert any("IMG_3.jpg" in s and "non si trova" in s for s in esito["sbagliate"])
    assert "Uno scatto scelto non c'è più." in esito["sbagliate"]
    assert [uno["scatto"] for uno in g._stato()["foto"]] == [7]
    assert g.aggiungi_scatti([7])["aggiunte"] == 0
    assert len(g._stato()["foto"]) == 1


def test_se_la_ram_non_basta_il_giro_riparte_coi_pesi_anche_sul_disco(gara):
    from officina.miglioria.lavoro import RAM_POCA

    g = gara.gara
    g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    chiamate = []

    def lancia(lavoro, al_passo):
        chiamate.append((lavoro.get("motori"), lavoro.get("fase"), dict(lavoro["opzioni"])))
        if len(chiamate) == 1:
            return {"guasto": RAM_POCA}
        return {"fatto": True}

    g._lancia = lancia
    g._gira()
    assert chiamate[0][2].get("disco") is None
    assert chiamate[1][:2] == chiamate[0][:2]
    assert chiamate[1][2]["disco"] is True
    assert all(c[2]["disco"] is True for c in chiamate[1:])


def test_se_nel_frattempo_dai_il_nome_al_volto_faceme_si_rifa(gara):
    g = gara.gara
    nomi = list(gara.persone)
    gara.persone.clear()
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    fatto = gs.file_fatto(g.cartella_di(uno), "3b", "faceme")
    assert fatto.is_file()
    prima = fatto.stat().st_mtime_ns
    voto = g.voto()
    voto["voti"][gm.chiave_di(uno["id"], gm.VOLTO)] = "A"
    g._salva_il_voto(voto)
    gara.persone.extend(nomi)
    gara.accesi.clear()
    gara.volti.clear()
    g._gira()
    assert fatto.is_file()
    assert g._stato()["foto"][0]["persone"] == nomi
    assert not gm.risposta_di(g.voto()["voti"].get(gm.chiave_di(uno["id"], gm.VOLTO)))["fatta"]
    assert gara.accesi == {}
    assert "faceme" in gara.volti
    assert fatto.stat().st_mtime_ns != prima


def test_se_le_persone_non_cambiano_faceme_non_si_rifa(gara):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    prima = gs.file_fatto(g.cartella_di(uno), "3b", "faceme").stat().st_mtime_ns
    g._gira()
    assert gs.file_fatto(g.cartella_di(uno), "3b", "faceme").stat().st_mtime_ns == prima


def test_se_manca_la_memoria_della_scheda_riprova_una_volta_con_i_conti_rifatti(gara, monkeypatch):
    g = gara.gara
    creati = []
    cadute = {"lucidflux": 1}
    letture = iter(range(100))
    monkeypatch.setattr(gs, "numeri_della_scheda",
                        lambda: {"libera_mb": 100 + next(letture), "tutta_mb": 12288,
                                 "nostra_mb": 9000, "usata_mb": 8000})
    monkeypatch.setattr(gs, "numeri_della_ram",
                        lambda: {"ram_libera_mb": 900, "ram_tutta_mb": 32000,
                                 "scambio_usato_mb": 4000})

    def motore_di(nome, opzioni):
        motore = Ingranditore(nome)
        motore.dove_stanno = {"scheda": 6.5, "ram": 12.0, "disco": 5.3}
        vera = motore.foto

        def foto(immagine, larghezza, altezza):
            if cadute.get(nome, 0) > 0:
                cadute[nome] -= 1
                raise RuntimeError("CUDA error: out of memory")
            return vera(immagine, larghezza, altezza)

        motore.foto = foto
        creati.append(nome)
        return motore

    monkeypatch.setattr(gs, "_motore", motore_di)
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    assert creati.count("lucidflux") == 2
    assert gs.file_base(g.cartella_di(uno), gs.LUCIDFLUX).is_file()
    righe = g.resoconto().splitlines()
    assert not any("non riuscito" in r for r in righe)
    assert ("  scheda lucidflux: libera_mb 100 · tutta_mb 12288 · nostra_mb 9000 · usata_mb 8000"
            " · finita_la_scheda 1 · ram_libera_mb 900 · ram_tutta_mb 32000"
            " · scambio_usato_mb 4000"
            " · blocchi_scheda_gb 6.5 · blocchi_ram_gb 12 · blocchi_disco_gb 5.3 · tentativo 1"
            " · riuscito 0 · ram_libera_minima_mb 900 · scambio_massimo_mb 4000"
            in righe)
    assert any(r.startswith("  scheda lucidflux: ") and " · tentativo 2 · riuscito 1 · " in r
               for r in righe)
    assert "  tentativo andato male lucidflux-tentativo-1:" in righe
    assert "    Guasto: RuntimeError" in righe
    _nessun_dato_personale("\n".join(righe))


@pytest.mark.parametrize("errore, quale", [
    (RuntimeError("CUDA error: out of memory"), "scheda"),
    (type("OutOfMemoryError", (RuntimeError,), {})("Tried to allocate 2.00 GiB"), "scheda"),
    (RuntimeError("[enforce fail at alloc_cpu.cpp:117] DefaultCPUAllocator: "
                  "not enough memory: you tried to allocate 3221225472 bytes."), "ram"),
    (MemoryError(), "ram"),
    (RuntimeError("CUBLAS_STATUS_ALLOC_FAILED when calling cublasCreate"), "scheda"),
    (RuntimeError("CUDA error: an illegal memory access was encountered"), "altro"),
    (RuntimeError("CUDA error: unspecified launch failure"), "altro"),
    (type("AcceleratorError", (RuntimeError,), {"error_code": 2})("CUDA error"), "scheda"),
    (type("AcceleratorError", (RuntimeError,), {"error_code": 719})("CUDA error"), "altro"),
    (ValueError("altro"), "altro"),
    (None, ""),
])
def test_si_sa_quale_memoria_e_finita(errore, quale):
    assert gs.quale_memoria(errore) == quale


def test_la_memoria_che_manca_due_volte_e_un_guasto_e_gli_altri_guasti_non_si_riprovano(gara, monkeypatch):
    g = gara.gara
    creati = []
    monkeypatch.setattr(gs, "numeri_della_scheda", lambda: None)

    def motore_di(nome, opzioni):
        motore = Ingranditore(nome)
        if nome == "lucidflux":
            motore.foto = lambda *_a: (_ for _ in ()).throw(RuntimeError("CUDA error: out of memory"))
        if nome == "kandinsky":
            motore.foto = lambda *_a: (_ for _ in ()).throw(ValueError("rotto"))
        creati.append(nome)
        return motore

    monkeypatch.setattr(gs, "_motore", motore_di)
    g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    assert creati.count("lucidflux") == 2 and creati.count("kandinsky") == 1
    righe = g.resoconto().splitlines()
    assert "  non riuscito lucidflux: memoria_scheda_finita" in righe
    assert "  non riuscito kandinsky: ValueError" in righe
    assert not any(r.startswith("  scheda ") for r in righe)


def test_se_il_cercavolti_non_parte_i_volti_si_rifanno_al_giro_dopo(gara, monkeypatch):
    g = gara.gara

    def non_parte(_cartella):
        raise ErroreOfficina("mancano i modelli dei volti", codice="mancano_modelli_volti")

    monkeypatch.setattr(gs, "_il_rilevatore", non_parte)
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    cartella = g.cartella_di(uno)
    assert gs.leggi_json(cartella / gs.GUASTI, {}) == {gs.RILEVATORE: "mancano_modelli_volti"}
    assert not (cartella / gs.FACCE).exists()
    assert not (cartella / gs.RIQUADRO).exists()
    assert not gs.file_fatto(cartella, "3b", "faceme").exists()
    monkeypatch.setattr(gs, "_il_rilevatore", lambda _c: Occhio())
    g._gira()
    assert gs.leggi_json(cartella / gs.GUASTI, {}) == {}
    assert len(gs.leggi_json(cartella / gs.RIQUADRO, [])) == 4
    assert g.come_va()["foto"][0]["fatte"] == {"intera": 5, "volto": 15}


def test_il_resoconto_dice_quanti_secondi_ha_preso_ogni_motore(gara):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    tempi = gs.leggi_json(g.cartella_di(uno) / gs.TEMPI, {})
    for chi in ("carica_lucidflux", "carica_7b", "carica_3b", "carica_kandinsky",
                "lucidflux-mezzo", "7b", "3b", "kandinsky",
                "volti_niente", "volti_faceme", "volti_codeformer"):
        assert isinstance(tempi.get(chi), float), chi
    riga = next(r for r in g.resoconto().splitlines() if r.startswith("  secondi: "))
    assert "carica_7b " in riga and "volti_faceme " in riga


def test_l_originale_si_vede_dritto_come_le_versioni_dei_motori(gara):
    caso = np.random.default_rng(3)
    pixel = np.clip(caso.normal(128, 30, (240, 320, 3)), 0, 255).astype(np.uint8)
    exif = Image.Exif()
    exif[0x0112] = 6
    fuori = io.BytesIO()
    Image.fromarray(pixel).save(fuori, "JPEG", quality=95, exif=exif.tobytes())
    fuori.seek(0)
    g = gara.gara
    uno = g.aggiungi("girata.jpg", fuori)
    assert (uno["larghezza"], uno["altezza"]) == (240, 320)
    with Image.open(g.immagine(uno["id"], "intera", "originale")) as vista:
        assert vista.size == (240, 320)


@pytest.mark.parametrize("errore, quanti", [
    (type("OutOfMemoryError", (RuntimeError,), {})("Tried to allocate 2.00 GiB"), 2048),
    (RuntimeError("DefaultCPUAllocator: not enough memory: you tried to allocate "
                  "3221225472 bytes."), 3072),
    (RuntimeError("CUDA error: out of memory"), None),
    (None, None),
])
def test_si_sa_quanta_memoria_chiedeva(errore, quanti):
    assert gs.mb_chiesti(errore) == quanti


def test_la_sentinella_tiene_la_ram_piu_bassa_e_lo_scambio_piu_alto(monkeypatch):
    letture = iter([{"ram_libera_mb": 5000, "scambio_usato_mb": 10},
                    {"ram_libera_mb": 1200, "scambio_usato_mb": 900},
                    {"ram_libera_mb": 3000, "scambio_usato_mb": 400}])
    ultima = {"ram_libera_mb": 3000, "scambio_usato_mb": 400}
    monkeypatch.setattr(gs, "numeri_della_ram", lambda: next(letture, ultima))
    sentinella = gs.Sentinella(ogni=0.01)
    with sentinella:
        for _ in range(200):
            if sentinella.ram_minima == 1200:
                break
            time.sleep(0.01)
    assert sentinella.numeri() == {"ram_libera_minima_mb": 1200, "scambio_massimo_mb": 900}
    assert gs.Sentinella().numeri() == {}


def test_se_la_fermi_tu_il_diario_non_scrive_un_guasto(gara):
    g = gara.gara
    g.aggiungi("ritratto.jpg", _jpeg(320, 240))

    def lancia(lavoro, al_passo):
        g._fermati.set()
        return {"guasto": "stanza_caduta", "uscita": "0xC000013A"}

    g._lancia = lancia
    g._gira()
    righe = g.resoconto().splitlines()
    assert any(" · giro · numero 1 · " in r and r.endswith(" · fermato_da_te sì") for r in righe)
    assert not any("stanza_caduta" in r for r in righe)


def test_un_guasto_vero_della_stanza_dice_il_codice(gara):
    g = gara.gara
    g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._lancia = lambda lavoro, al_passo: {"guasto": "stanza_caduta", "uscita": "0xC0000409"}
    g._gira()
    righe = g.resoconto().splitlines()
    assert any(" · guasto stanza_caduta · uscita 0xC0000409" in r for r in righe)


def test_la_sentinella_misura_scheda_processore_e_disco(monkeypatch):
    stati = iter([{"uso": 98, "gradi": 70, "mhz": 1800, "watt": 160, "freni": 0x4,
                   "pcie_entrata_mb_s": 9000},
                  {"uso": 20, "gradi": 76, "mhz": 1500, "watt": 120, "freni": 0x20,
                   "pcie_entrata_mb_s": 3000}])
    monkeypatch.setattr(gs, "numeri_della_ram", dict)
    monkeypatch.setattr(gs, "stato_della_scheda", lambda: next(stati, {}))
    monkeypatch.setattr(gs, "uso_del_processore", lambda: 12.0)
    monkeypatch.setattr(gs, "letti_dal_disco", lambda: None)
    sentinella = gs.Sentinella()
    sentinella._guarda()
    sentinella._guarda()
    sentinella.processore = [0.0, 10.0, 21.0]
    sentinella.disco = [(0.0, 0), (2.0, 200 * gs.MEGA), (3.0, 500 * gs.MEGA)]
    assert sentinella.numeri() == {
        "uso_scheda_medio_pct": 59, "scheda_ferma_pct": 50, "gradi_massimi": 76,
        "mhz_medi": 1650, "mhz_minimi": 1500, "watt_medi": 140,
        "pcie_entrata_media_mb_s": 6000, "frenata_potenza_pct": 50, "frenata_calore_pct": 50,
        "processore_medio_pct": 16, "disco_letto_medio_mb_s": 167,
        "disco_letto_massimo_mb_s": 300}


def test_i_dettagli_della_scheda_portano_tempi_e_passi_del_motore(tmp_path, monkeypatch):
    monkeypatch.setattr(gs, "numeri_della_scheda", lambda: {"tutta_mb": 12287, "picco_mb": 13890})
    monkeypatch.setattr(gs, "numeri_della_ram", dict)
    motore = SimpleNamespace(
        picchi={"carica": 9000, "passi": 13890},
        misure={"tempo_passi_s": 512.4, "passo_medio_s": 25.6, "caricato_da_capo": 1,
                "strano": "no", 3: 4})
    gs._segna_la_scheda(tmp_path, "lucidflux", 1, motore)
    riga = gs.leggi_json(tmp_path / gs.SCHEDA, {})["lucidflux"][0]
    assert riga["picco_passi_mb"] == 13890 and riga["oltre_la_scheda_mb"] == 1603
    assert riga["tempo_passi_s"] == 512.4 and riga["passo_medio_s"] == 25.6
    assert riga["caricato_da_capo"] == 1 and "strano" not in riga


def test_la_pagina_sa_quale_motore_e_quale_foto_stanno_lavorando(gara):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    due = g.aggiungi("paesaggio.jpg", _jpeg(320, 240, 2))
    visti = []

    def al_dentro(dentro):
        g._al_dentro(dentro)
        visti.append({k: g.lavoro.numeri["dentro"][k] for k in ("chi", "foto", "di", "foto_id")})

    g._lancia = lambda lavoro, al_passo: {"fatto": gs.corri(lavoro, al_passo, al_dentro=al_dentro)}
    g._gira()
    assert visti[0] == {"chi": "LucidFlux", "foto": 1, "di": 2, "foto_id": uno["id"]}
    assert {"chi": "SeedVR2 3B", "foto": 2, "di": 2, "foto_id": due["id"]} in visti
    assert {"chi": "Kandinsky", "foto": 1, "di": 2, "foto_id": uno["id"]} in visti
    assert {"chi": "FaceMe", "foto": 2, "di": 2, "foto_id": due["id"]} in visti
    assert len(visti) == 2 * 4 + 2 * 3


def test_i_minuti_che_mancano_vengono_dai_tempi_veri_dei_motori(gara, monkeypatch):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    due = g.aggiungi("paesaggio.jpg", _jpeg(320, 240, 2))
    tempi = {"lucidflux-mezzo": 600.0, "7b": 120.0, "3b": 60.0, "kandinsky": 30.0,
             "volti_niente": 5.0, "volti_faceme": 10.0, "volti_codeformer": 5.0}
    gs._scrivi_json(tempi, g.cartella_di(uno) / gs.TEMPI)
    g._al_dentro({"chiave": "lucidflux-mezzo", "foto_id": due["id"], "foto": 2, "di": 2,
                  "pezzi_da": 100})
    g._al_passo(150, 1000)
    assert g.lavoro.numeri["dentro"]["quota"] == 0.5
    g.lavoro.numeri["dentro"]["da"] = time.time() - 300
    esito = g._stima()
    assert esito["ignoti"] == []
    assert esito["manca"] == pytest.approx(300 + 120 + 60 + 30 + 20, abs=2)
    assert esito["tutto"] == int((830 + 300) * 100 / (830 + 300 + 530))
    monkeypatch.setattr(type(g.lavoro), "sta_lavorando", property(lambda self: True))
    stato = g.come_va()
    assert stato["dentro"]["chi"] == "LucidFlux" and stato["manca_almeno"] == []
    assert stato["manca"] == pytest.approx(530, abs=2)


def test_mentre_lavora_la_sentinella_scrive_i_numeri_ogni_tanto(tmp_path, monkeypatch):
    monkeypatch.setattr(gs, "numeri_della_ram", lambda: {"ram_libera_mb": 700})
    monkeypatch.setattr(gs, "numeri_della_scheda", lambda: {"picco_mb": 13890})
    verso = tmp_path / gs.IN_CORSO
    sentinella = gs.Sentinella(ogni=0.01, verso=verso, chi="lucidflux", ogni_scrittura=0)
    with sentinella:
        for _ in range(500):
            if verso.is_file():
                break
            time.sleep(0.01)
        scritti = gs.leggi_json(verso, {})
    assert scritti["chi"] == "lucidflux" and scritti["picco_mb_ora"] == 13890
    assert scritti["ram_libera_mb"] == 700 and scritti["ram_libera_minima_mb"] == 700
    assert not verso.exists()


def test_i_dettagli_mostrano_i_numeri_della_foto_rimasta_a_meta(gara):
    g = gara.gara
    g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    uno = g._stato()["foto"][0]
    cartella = g.cartella_di(uno)
    cartella.mkdir(parents=True, exist_ok=True)
    gs._scrivi_json({"chi": "lucidflux", "secondi": 7200, "ram_libera_minima_mb": 410},
                    cartella / gs.IN_CORSO)
    righe = g.resoconto().splitlines()
    assert any(r.startswith("  mentre lavorava lucidflux: ") and "7200" in r and "410" in r
               for r in righe)


def test_una_domanda_senza_voto_si_allarga_quando_arrivano_altre_versioni(gara, monkeypatch):
    g = gara.gara
    monkeypatch.setattr(motori, "apri", lambda elenco, nome, **_k: Segna(nome))
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    cartella = g.cartella_di(uno)
    da_parte = cartella.parent / "da_parte"
    da_parte.mkdir()
    tolte = []
    for base in (gs.SETTE, gs.TRE, gs.IBRIDO, gs.LUCIDFLUX):
        for volti in gs.VOLTI:
            for posto in (gs.file_fatto(cartella, base, volti), gs.file_volto(cartella, base, volti)):
                verso = da_parte / f"{len(tolte)}{posto.suffix}"
                posto.rename(verso)
                tolte.append((verso, posto))
    assert [len(d["lettere"]) for d in g.domande()] == [3]
    for verso, posto in tolte:
        verso.rename(posto)
    assert [len(d["lettere"]) for d in g.domande()] == [5, 15]
    g.segna(uno["id"], "volto", "A", "buona")
    votata = dict(g.voto()["lettere"][f"{uno['id']}|volto"])
    for verso, posto in tolte[:2]:
        posto.rename(verso)
    g.domande()
    assert g.voto()["lettere"][f"{uno['id']}|volto"] == votata


def test_se_la_ram_non_basta_il_giro_riparte_col_disco(gara, monkeypatch):
    from officina.miglioria.seedvr2_blocchi import RamPoca

    g = gara.gara
    chiesti = []

    def motore_di(nome, opzioni):
        motore = Ingranditore(nome)
        chiesti.append((nome, bool(opzioni.get("disco"))))
        if nome == "7b" and not opzioni.get("disco"):
            motore.foto = lambda *_a: (_ for _ in ()).throw(RamPoca(30 * 2 ** 30, 20 * 2 ** 30))
        return motore

    def lancia(lavoro, al_passo):
        gara.lanciati.append({k: v for k, v in lavoro.items() if k in ("motori", "fase")})
        try:
            return {"fatto": gs.corri(lavoro, al_passo)}
        except ErroreOfficina as errore:
            return {"guasto": errore.codice}

    monkeypatch.setattr(gs, "_motore", motore_di)
    monkeypatch.setattr(g, "_lancia", lancia)
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    due = g.aggiungi("altro.jpg", _jpeg(320, 240, 1))
    g._gira()
    assert chiesti.count(("7b", False)) == 1 and ("7b", True) in chiesti
    for foto in (uno, due):
        cartella = g.cartella_di(foto)
        assert gs.leggi_json(cartella / gs.GUASTI, {}) == {}
        assert gs.file_base(cartella, gs.SETTE).is_file()


def test_il_resoconto_dice_quanto_ogni_volto_cambia(gara, monkeypatch):
    g = gara.gara

    class Schiarisce(Volti):
        def sistema(self, immagine, persone=None):
            pixel = np.asarray(immagine).copy()
            pixel[...] = 255
            return Image.fromarray(pixel)

    def apri(elenco, nome, **_k):
        return Schiarisce(nome) if nome == motori.FACEME else Volti(nome)

    monkeypatch.setattr(motori, "apri", apri)
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    differenze = gs.leggi_json(g.cartella_di(uno) / gs.DIFFERENZE, {})
    for base in gs.BASI:
        assert differenze[f"{base}_faceme_cambiati_pct"] > 50
        assert differenze[f"{base}_faceme_media_pct"] > 10
        assert differenze[f"{base}_codeformer_cambiati_pct"] == 0
        assert differenze[f"{base}_codeformer_media_pct"] == 0
    righe = g.resoconto().splitlines()
    assert any(r.startswith("  volti diversi da quello senza ritocco: 3b_codeformer_cambiati_pct 0")
               for r in righe)
    _nessun_dato_personale("\n".join(righe))


def test_i_volti_identici_al_pixel_diventano_una_lettera_e_il_voto_vale_per_tutti(gara):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    uniti = [sorted(gs.nome_di(base, volti) for volti in gs.VOLTI) for base in gs.BASI]
    assert gs.leggi_json(g.cartella_di(uno) / gs.UGUALI, []) == uniti
    domanda = next(d for d in g.domande() if d["domanda"] == gm.VOLTO)
    assert len(domanda["lettere"]) == len(gs.BASI)
    lettere = g.voto()["lettere"][gm.chiave_di(uno["id"], gm.VOLTO)]
    assert sorted(lettere.values()) == sorted(gm.UNITI.join(g_) for g_ in uniti)
    unita = next(lettera for lettera, nome in lettere.items()
                 if nome == gm.UNITI.join(uniti[0]))
    altra = next(lettera for lettera in lettere if lettera != unita)
    assert g.immagine(uno["id"], gm.VOLTO, unita) != g.immagine(uno["id"], gm.VOLTO, altra)
    with Image.open(g.immagine(uno["id"], gm.VOLTO, unita, tutta=True)) as tutta:
        assert tutta.size == ARRIVO
    g.finisci(uno["id"], gm.INTERA)
    g.segna(uno["id"], gm.VOLTO, unita, "migliore")
    g.finisci(uno["id"], gm.VOLTO)
    sotto = {c["nome"]: c for c in g.conto()["classifiche"]["volto"]}
    assert len(sotto) == 1 + len(gs.BASI) * len(gs.VOLTI)
    assert all(c["domande"] == 1 for c in sotto.values())
    for nome in uniti[0]:
        assert sotto[nome]["punti"] == 3 and sotto[nome]["migliore"] == 1
    for gruppo in uniti[1:]:
        for nome in gruppo:
            assert sotto[nome]["punti"] == 0 and sotto[nome]["niente"] == 1
    righe = g.resoconto().splitlines()
    assert ("  volti identici, uniti in una lettera: "
            + " · ".join(gm.UNITI.join(g_) for g_ in uniti)) in righe


def test_i_ritocchi_diversi_restano_lettere_separate(gara, monkeypatch):
    g = gara.gara

    monkeypatch.setattr(motori, "apri", lambda elenco, nome, **_k: Segna(nome))
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    assert gs.leggi_json(g.cartella_di(uno) / gs.UGUALI, ["mancante"]) == []
    domanda = next(d for d in g.domande() if d["domanda"] == gm.VOLTO)
    assert len(domanda["lettere"]) == len(gs.BASI) * len(gs.VOLTI)


def test_un_giro_vecchio_dei_volti_rifa_solo_faceme_e_codeformer(gara, monkeypatch):
    g = gara.gara
    chiesti = []

    def apri(elenco, nome, **opzioni):
        chiesti.append(opzioni)
        gara.volti[nome] = Volti(nome)
        return gara.volti[nome]

    monkeypatch.setattr(motori, "apri", apri)
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    assert chiesti and all(opzioni.get("anche_grandi") is True for opzioni in chiesti)
    cartella = g.cartella_di(uno)
    segno = cartella / gm.SEGNO_DEI_VOLTI
    assert gs.leggi_json(segno, 0) == gm.GIRO_DEI_VOLTI
    g._gira()
    assert set(gara.volti) == {motori.FACEME, motori.CODEFORMER}
    voto = g.voto()
    for domanda in gm.DOMANDE:
        voto["voti"][gm.chiave_di(uno["id"], domanda)] = "A"
    g._salva_il_voto(voto)
    tempi = {(base, volti): gs.file_fatto(cartella, base, volti).stat().st_mtime_ns
             for base in gs.BASI for volti in gs.VOLTI}
    segno.unlink()
    gara.accesi.clear()
    gara.volti.clear()
    g._gira()
    assert gara.accesi == {}
    assert set(gara.volti) == {motori.FACEME, motori.CODEFORMER}
    for (base, volti), prima in tempi.items():
        dopo = gs.file_fatto(cartella, base, volti).stat().st_mtime_ns
        assert (dopo == prima) == (volti == gs.NIENTE)
    voti = g.voto()["voti"]
    assert voti[gm.chiave_di(uno["id"], gm.INTERA)] == "A"
    assert not gm.risposta_di(voti.get(gm.chiave_di(uno["id"], gm.VOLTO)))["fatta"]
    assert gs.leggi_json(segno, 0) == gm.GIRO_DEI_VOLTI


def test_i_voti_del_volto_passano_alle_lettere_nuove_e_la_foto_intera_resta(gara, monkeypatch):
    g = gara.gara

    class Prima(Volti):
        def sistema(self, immagine, persone=None):
            if self.nome != motori.FACEME:
                return immagine
            pixel = np.asarray(immagine).copy()
            pixel[...] = 255
            return Image.fromarray(pixel)

    monkeypatch.setattr(motori, "apri", lambda elenco, nome, **_k: Prima(nome))
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    sette, tre = gs.BASI[0], gs.BASI[1]
    volto = gm.chiave_di(uno["id"], gm.VOLTO)
    intera = gm.chiave_di(uno["id"], gm.INTERA)
    g.domande()
    di = {nome: lettera for lettera, nome in g.voto()["lettere"][volto].items()}
    unita = gm.UNITI.join(sorted(gs.nome_di(sette, v) for v in (gs.NIENTE, gs.CODEFORMER)))
    g.segna(uno["id"], gm.VOLTO, di[unita], "buona")
    g.segna(uno["id"], gm.VOLTO, di[gs.nome_di(tre, gs.FACEME)], "migliore")
    g.segna(uno["id"], gm.VOLTO, gm.ORIGINALE, "decente")
    g.finisci(uno["id"], gm.VOLTO)
    g.segna(uno["id"], gm.INTERA, "A", "migliore")
    g.finisci(uno["id"], gm.INTERA)
    prima_intera = g.voto()["voti"][intera]
    (g.cartella_di(uno) / gm.SEGNO_DEI_VOLTI).unlink()
    monkeypatch.setattr(motori, "apri", lambda elenco, nome, **_k: Segna(nome))
    g._gira()
    g.domande()
    voto = g.voto()
    assert voto["voti"][intera] == prima_intera
    assert voto["ricordi"] == {}
    nuove = {nome: lettera for lettera, nome in voto["lettere"][volto].items()}
    assert len(nuove) == len(gs.BASI) * len(gs.VOLTI)
    assert gm.risposta_di(voto["voti"][volto]) == {
        "livelli": {nuove[gs.nome_di(sette, gs.NIENTE)]: "buona", gm.ORIGINALE: "decente"},
        "fatta": False}


def test_dare_un_nome_al_volto_non_toglie_i_voti_della_foto_intera(gara):
    g = gara.gara
    nomi = list(gara.persone)
    gara.persone.clear()
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    g.domande()
    g.segna(uno["id"], gm.INTERA, "B", "buona")
    g.finisci(uno["id"], gm.INTERA)
    prima = g.voto()["voti"][gm.chiave_di(uno["id"], gm.INTERA)]
    gara.persone.extend(nomi)
    g._gira()
    assert g.voto()["voti"][gm.chiave_di(uno["id"], gm.INTERA)] == prima


def test_un_voto_illeggibile_non_si_sovrascrive(gara):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    posto = g.cartella / gm.VOTO
    posto.write_text("{rotto", encoding="utf-8")
    with pytest.raises(ErroreOfficina):
        g.domande()
    with pytest.raises(ErroreOfficina):
        g.segna(uno["id"], gm.INTERA, "A", "migliore")
    assert posto.read_text(encoding="utf-8") == "{rotto"


def test_se_il_voto_non_si_salva_i_ritocchi_vecchi_restano(gara, monkeypatch):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    g.domande()
    cartella = g.cartella_di(uno)
    (cartella / gm.SEGNO_DEI_VOLTI).unlink()

    def bloccato(self, dati):
        raise PermissionError(13, "tenuto aperto")

    monkeypatch.setattr(gm.GaraMotori, "_salva_il_voto", bloccato)
    with pytest.raises(PermissionError):
        g._via_i_ritocchi(uno)
    for base in gs.BASI:
        for volti in gs.VOLTI:
            assert gs.file_fatto(cartella, base, volti).is_file()
    assert (cartella / gs.DIFFERENZE).is_file()


def test_senza_le_misure_il_voto_passa_alla_versione_senza_ritocco(gara):
    g = gara.gara
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    g.domande()
    sette = gs.BASI[0]
    volto = gm.chiave_di(uno["id"], gm.VOLTO)
    unita = gm.UNITI.join(sorted(gs.nome_di(sette, v) for v in gs.VOLTI))
    di = {nome: lettera for lettera, nome in g.voto()["lettere"][volto].items()}
    g.segna(uno["id"], gm.VOLTO, di[unita], "migliore")
    cartella = g.cartella_di(uno)
    (cartella / gs.DIFFERENZE).unlink()
    (cartella / gm.SEGNO_DEI_VOLTI).unlink()
    g._ripassa_le_persone()
    ricordo = g.voto()["ricordi"][volto]
    assert ricordo[gs.nome_di(sette, gs.NIENTE)] == "migliore"
    for volti in (gs.FACEME, gs.CODEFORMER):
        voce = ricordo[gs.nome_di(sette, volti)]
        assert voce["livello"] == "migliore" and voce["niente"] and voce["impronta"]


def test_un_voto_da_ripassare_segue_le_versioni_che_arrivano(gara, monkeypatch):
    g = gara.gara
    monkeypatch.setattr(motori, "apri", lambda elenco, nome, **_k: Segna(nome))
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    cartella = g.cartella_di(uno)
    volto = gm.chiave_di(uno["id"], gm.VOLTO)
    da_parte = cartella.parent / "da_parte"
    da_parte.mkdir()
    tolte = []
    for base in gs.BASI:
        for volti in (gs.FACEME, gs.CODEFORMER):
            posto = gs.file_volto(cartella, base, volti)
            verso = da_parte / f"{len(tolte)}.png"
            posto.rename(verso)
            tolte.append((verso, posto))
    sette = gs.BASI[0]
    g.domande()
    di = {nome: lettera for lettera, nome in g.voto()["lettere"][volto].items()}
    assert len(di) == len(gs.BASI)
    g.segna(uno["id"], gm.VOLTO, di[gs.nome_di(sette, gs.NIENTE)], "buona")
    g.segna(uno["id"], gm.VOLTO, gm.ORIGINALE, "decente")
    for verso, posto in tolte:
        verso.rename(posto)
    g.domande()
    voto = g.voto()
    nuove = {nome: lettera for lettera, nome in voto["lettere"][volto].items()}
    assert len(nuove) == len(gs.BASI) * len(gs.VOLTI)
    assert gm.risposta_di(voto["voti"][volto]) == {
        "livelli": {nuove[gs.nome_di(sette, gs.NIENTE)]: "buona", gm.ORIGINALE: "decente"},
        "fatta": False}
    g.finisci(uno["id"], gm.VOLTO)
    for verso, posto in tolte[:2]:
        posto.rename(verso)
    g.domande()
    assert g.voto()["lettere"][volto] == voto["lettere"][volto]


def test_un_ritocco_votato_che_esce_identico_tiene_il_suo_voto(gara, monkeypatch):
    g = gara.gara
    monkeypatch.setattr(motori, "apri", lambda elenco, nome, **_k: Segna(nome))
    uno = g.aggiungi("ritratto.jpg", _jpeg(320, 240))
    g._gira()
    g.domande()
    sette = gs.BASI[0]
    volto = gm.chiave_di(uno["id"], gm.VOLTO)
    di = {nome: lettera for lettera, nome in g.voto()["lettere"][volto].items()}
    g.segna(uno["id"], gm.VOLTO, di[gs.nome_di(sette, gs.FACEME)], "migliore")
    g.segna(uno["id"], gm.VOLTO, di[gs.nome_di(sette, gs.CODEFORMER)], "decente")
    g.finisci(uno["id"], gm.VOLTO)
    (g.cartella_di(uno) / gm.SEGNO_DEI_VOLTI).unlink()
    g._gira()
    g.domande()
    voto = g.voto()
    nuove = {nome: lettera for lettera, nome in voto["lettere"][volto].items()}
    assert voto["ricordi"] == {}
    assert gm.risposta_di(voto["voti"][volto]) == {
        "livelli": {nuove[gs.nome_di(sette, gs.FACEME)]: "migliore",
                    nuove[gs.nome_di(sette, gs.CODEFORMER)]: "decente"},
        "fatta": False}


def test_un_ritocco_votato_che_cambia_perde_il_voto_e_quello_uguale_va_al_senza_ritocco():
    lettere = {"A": "7b+faceme", "B": "7b+codeformer", "C": "3b+niente"}
    valore = {"livelli": {"A": "migliore", "B": "buona", "C": "decente"}, "fatta": True}
    differenze = {"7b_faceme_cambiati_pct": 2.0, "7b_faceme_media_pct": 0.3,
                  "7b_codeformer_cambiati_pct": 0, "7b_codeformer_media_pct": 0}
    impronte = {"7b+faceme": "aa", "7b+codeformer": "bb"}
    ricordo = gm._ricordo_dei_volti(lettere, valore, {}, differenze,
                                    (gs.FACEME, gs.CODEFORMER), impronte)
    ora = {"7b+faceme": "zz", "7b+codeformer": "yy"}
    nuove = {"X": "7b+faceme", "Y": "7b+codeformer", "Z": "7b+niente", "W": "3b+niente"}
    livelli, attesa = gm._dal_ricordo(ricordo, nuove, ora.get)
    assert livelli == {"Z": "buona", "W": "decente"} and attesa == {}
    livelli, attesa = gm._dal_ricordo(ricordo, nuove, {}.get)
    assert livelli == {"W": "decente"} and set(attesa) == {"7b+faceme", "7b+codeformer"}
