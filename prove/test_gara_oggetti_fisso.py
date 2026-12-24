from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest

from officina.corpi import gara_oggetti as gara_mod
from officina.corpi import gara_oggetti_conti as conti
from officina.corpi import gara_oggetti_pubbliche as pub
from officina.corpi import gara_oggetti_rovine as rovine
from officina.errori import ErroreOfficina
from officina.modello import oggetti


def _jpeg(colore=(200, 180, 160), lato=(120, 90)) -> bytes:
    from PIL import Image

    flusso = io.BytesIO()
    Image.new("RGB", lato, colore).save(flusso, "JPEG")
    return flusso.getvalue()


CLASSI = ("LabelName,DisplayName\n/m/tel,Mobile phone\n/m/taz,Mug\n/m/bic,Bicycle\n"
          "/m/sol,Mugs and stuff\n")
RIQUADRABILI = "LabelName,DisplayName\n/m/tel,Mobile phone\n/m/bic,Bicycle\n"
FOTO_CSV = ("ImageID,Subset,OriginalURL,OriginalLandingURL,License,AuthorProfileURL,Author,"
            "Title,OriginalSize,OriginalMD5,Thumbnail300KURL,Rotation\n"
            + "".join(f"f{n},validation,u,https://pagina/{n},{pub.LICENZA_FOTO},a,Autore {n},"
                      f"t,1,m,th,{'90.0' if n == 9 else '0.0'}\n" for n in range(12)))
ETICHETTE = ("ImageID,Source,LabelName,Confidence\n"
             + "".join(f"f{n},verification,/m/tel,1\n" for n in (0, 1, 2, 9))
             + "f3,crowdsource-verification,/m/tel,1\n"
             + "f4,machine,/m/tel,1\n"
             + "".join(f"f{n},verification,/m/tel,0\n" for n in (5, 6, 7, 8))
             + "f10,verification,/m/taz,1\nf11,verification,/m/taz,0\n")
RIQUADRI = ("ImageID,Source,LabelName,Confidence,XMin,XMax,YMin,YMax,IsOccluded,IsTruncated,"
            "IsGroupOf,IsDepiction,IsInside\n"
            "f0,xclick,/m/tel,1,0.1,0.5,0.2,0.6,0,0,0,0,0\n"
            "f1,xclick,/m/tel,1,0.2,0.4,0.2,0.4,0,0,0,1,0\n"
            "f3,xclick,/m/tel,1,0.0,1.0,0.0,1.0,0,0,0,0,0\n"
            "f9,xclick,/m/tel,1,0.0,1.0,0.0,1.0,0,0,0,0,0\n"
            "f7,xclick,/m/tel,1,0.0,1.0,0.0,1.0,0,0,0,1,0\n")


@pytest.fixture
def rete(monkeypatch):
    contenuti = {"classi": CLASSI, "riquadrabili": RIQUADRABILI, "etichette": ETICHETTE,
                 "riquadri": RIQUADRI, "foto": FOTO_CSV}
    finti = {}
    per_url = {}
    for nome, testo in contenuti.items():
        dati = testo.encode()
        url = f"https://prova/{nome}.csv"
        finti[nome] = (url, hashlib.md5(dati, usedforsecurity=False).hexdigest(), len(dati))
        per_url[url] = dati
    monkeypatch.setattr(pub, "INDICI", finti)
    chiesti: list[str] = []

    def scarica(url, dove: Path, al_pezzo=None, fermata=None):
        chiesti.append(url)
        dove.parent.mkdir(parents=True, exist_ok=True)
        dati = per_url.get(url) or _jpeg()
        dove.write_bytes(dati)
        if al_pezzo:
            al_pezzo(len(dati))
        return dove

    return scarica, chiesti


@pytest.mark.parametrize("condizione", conti.CONDIZIONI)
def test_ogni_condizione_rovina_senza_rompere_la_foto(condizione):
    from PIL import Image

    foto = Image.new("RGB", (120, 90), (200, 180, 160))
    coperte = rovine.coperte_di([(0.1, 0.1, 0.5, 0.5)], 120, 90, 3)
    rovinata = rovine.rovina(foto, condizione, 7, coperte)
    assert rovinata.mode == "RGB"
    if condizione == "piccolo":
        assert max(rovinata.size) <= rovine.LATO_PICCOLO
    else:
        assert rovinata.size == foto.size
    if condizione != "originale":
        assert rovinata.tobytes() != foto.tobytes() or condizione in ("piccolo", "mosso",
                                                                         "sfocato")


def test_coperte_senza_riquadri_coprono_lo_stesso_e_sono_ripetibili():
    assert rovine.coperte_di(None, 100, 100, 5) == rovine.coperte_di(None, 100, 100, 5)
    assert len(rovine.coperte_di([], 100, 100, 5)) == 1
    x0, _, x1, _ = rovine.coperte_di([(0.2, 0.2, 0.4, 0.4)], 100, 100, 5)[0]
    assert x1 - x0 == 20


def test_la_classe_si_propone_qui_dalle_parole_anche_al_plurale(tmp_path, rete):
    scarica, _ = rete
    pubbliche = pub.Pubbliche(tmp_path, scarica)
    pubbliche.scarica_gli_indici(quali=("classi", "riquadrabili"))
    assert pubbliche.proponi(["mobile phones"]) == "/m/tel"
    assert pubbliche.proponi(["cup", "mug"]) == "/m/taz"
    assert pubbliche.proponi(["bicycles"]) == "/m/bic"
    assert pubbliche.proponi(["teapot"]) is None
    assert [c["etichetta"] for c in pubbliche.cerca("mug")] == ["/m/taz", "/m/sol"]


def test_si_usano_solo_etichette_umane_foto_dritte_e_veri_oggetti(tmp_path, rete):
    scarica, chiesti = rete
    pubbliche = pub.Pubbliche(tmp_path, scarica)
    assert pubbliche.scarica_gli_indici()
    assert len(chiesti) == len(pub.INDICI)
    assert pubbliche.scarica_gli_indici()
    assert len(chiesti) == len(pub.INDICI)
    scelte = pubbliche.scegli(["/m/tel", "/m/taz"])
    telefono = scelte["classi"]["/m/tel"]
    assert sorted(n for n, _ in telefono["si"]) == ["f0", "f3"]
    assert dict(telefono["si"])["f0"] == [[0.1, 0.2, 0.4, 0.4]]
    assert sorted(telefono["no"]) == ["f5", "f6", "f8"]
    tazza = scelte["classi"]["/m/taz"]
    assert tazza["si"] == [["f10", None]] and tazza["no"] == ["f11"]
    assert pubbliche.autori()["f0"] == ["Autore 0", "https://pagina/0"]


def test_un_elenco_diverso_da_quello_controllato_non_si_usa(tmp_path, rete, monkeypatch):
    scarica, _ = rete
    url, _, peso = pub.INDICI["classi"]
    monkeypatch.setitem(pub.INDICI, "classi", (url, "0" * 32, peso))
    pubbliche = pub.Pubbliche(tmp_path, scarica)
    with pytest.raises(ErroreOfficina):
        pubbliche.scarica_gli_indici(quali=("classi",))
    assert not pubbliche.file_di("classi").exists()


def test_una_foto_rotta_non_entra(tmp_path):
    def scarica(url, dove, al_pezzo=None, fermata=None):
        dove.parent.mkdir(parents=True, exist_ok=True)
        dove.write_bytes(b"non sono una foto")
        return dove

    pubbliche = pub.Pubbliche(tmp_path, scarica)
    assert not pubbliche.prendi_la_foto("x1")
    assert not pubbliche.foto_pronta("x1")


def test_lo_scaricamento_riprende_da_dove_era(tmp_path, monkeypatch):
    dove = tmp_path / "a.csv"
    (tmp_path / "a.csv.parte").write_bytes(b"inizio-")
    viste = {}

    class Risposta:
        status = 206

        def __init__(self):
            self._dati = io.BytesIO(b"fine")

        def read(self, quanto):
            return self._dati.read(quanto)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def apri(richiesta, timeout=0):
        viste.update(richiesta.headers)
        return Risposta()

    monkeypatch.setattr(pub.urllib.request, "urlopen", apri)
    pub.scarica("https://prova/a.csv", dove)
    assert dove.read_bytes() == b"inizio-fine"
    assert viste["Range"] == "bytes=7-"


class Cercatore:

    def __init__(self, memoria_finita_una_volta=False):
        self.chiamate = 0
        self.spento = 0
        self.memoria = memoria_finita_una_volta

    def cerca(self, immagine, parole, sicurezza_minima=None):
        self.chiamate += 1
        if self.memoria:
            self.memoria = False
            raise RuntimeError("CUDA out of memory")
        chiaro = immagine.convert("L").resize((1, 1)).getpixel((0, 0))
        sicurezza = 0.9 if chiaro > 150 else 0.3
        return {p: ([((0.1, 0.2, 0.4, 0.4), sicurezza)] if i == 0 else [((0, 0, 1, 1), 0.2)])
                for i, p in enumerate(parole)}

    def spegni(self):
        self.spento += 1


class Turno:

    def __init__(self):
        self.chi = None

    def prendi(self, lavoro, nome):
        self.chi = lavoro
        return True

    def lascia(self, lavoro):
        self.chi = None

    def rinuncia(self, nome):
        pass


def _scatto(connessione, genere="foto") -> int:
    connessione.execute("INSERT INTO scatti (genere, origine_data, creato_il) "
                        "VALUES (?,'assente','2026-01-01T00:00:00')", (genere,))
    return connessione.execute("SELECT max(id) FROM scatti").fetchone()[0]


def _gara(archivio, tmp_path, rete, cercatore=None, letti=None):
    from PIL import Image

    scarica, _ = rete

    def leggi(scatto_id):
        if letti is not None:
            letti.append(scatto_id)
        return [(0, Image.new("RGB", (64, 48), (220, 220, 220)))]

    return gara_mod.GaraOggetti(archivio, tmp_path / "gara", cercatore=cercatore or Cercatore(),
                                scarica_file=scarica, turno=Turno(), leggi_scatto=leggi)


def _oggetti(archivio) -> tuple[int, int]:
    with archivio.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Il mio telefono segreto", "mobile phone, cell")
        tazza = oggetti.aggiungi(connessione, "Tazza della nonna", "mug")
        si = _scatto(connessione)
        no = _scatto(connessione)
        video = _scatto(connessione, "video")
    return telefono, tazza, (si, no, video)


def test_la_gara_intera_salva_man_mano_e_riprende(archivio, tmp_path, rete):
    telefono, tazza, (si, no, video) = _oggetti(archivio)
    cercatore = Cercatore(memoria_finita_una_volta=True)
    letti: list[int] = []
    gara = _gara(archivio, tmp_path, rete, cercatore, letti)
    gara.scegli([telefono, tazza, 999])
    assert gara.scelte()["oggetti"] == [telefono, tazza]
    assert gara.metti_dalla_galleria(telefono, [si, video, 424242], True)["messe"] == 2
    gara.metti_dalla_galleria(telefono, [no], False)
    gara._corri(False)
    righe = gara.risposte()
    tel = [r for r in righe.values() if r["o"] == telefono]
    assert {r["f"] for r in tel} == {"pubbliche", "galleria", "video"}
    assert len([r for r in tel if r["f"] == "pubbliche"]) == 5 * len(conti.CONDIZIONI)
    assert all(r.get("x") is None for r in tel)
    assert cercatore.spento == 1
    video_righe = [r for r in tel if r["f"] == "video"]
    assert all(r["quadri"] == 1 and r["e"] for r in video_righe)
    posto = [r for r in tel if r["f"] == "pubbliche" and r["e"] and r["c"] == "originale"]
    assert any(r["l"] is not None for r in posto)
    assert all(r["l"] is None for r in tel if r["c"] == "di_lato")
    chiamate = cercatore.chiamate
    gara._corri(False)
    assert cercatore.chiamate == chiamate
    assert gara.velocita()["misurata"]
    tutto = gara.risultati()["tutto"]
    assert tutto["varianti"]["p"]["fonti"]["pubbliche"]["soglie"]["0.5"]["tutti"]["con"] > 0
    with archivio.scrittura() as connessione:
        oggetti.cambia(connessione, telefono, "Il mio telefono segreto", "smartphone")
    assert gara.stima(gara.piano()[0])["passi"] > 0


def test_i_dettagli_tecnici_sono_solo_numeri(archivio, tmp_path, rete):
    telefono, tazza, (si, _, _) = _oggetti(archivio)
    gara = _gara(archivio, tmp_path, rete)
    gara.scegli([telefono, tazza])
    gara.metti_dalla_galleria(tazza, [si], True)
    gara._corri(False)
    testo = gara.dettagli()
    for segreto in ("telefono", "Tazza", "nonna", "mobile", "phone", "mug", "Mug", "/m/",
                    "cell", "Autore"):
        assert segreto not in testo, segreto
    assert "fonti A" in testo and "fonti B" in testo


def test_la_gara_troppo_lunga_non_parte(archivio, tmp_path, rete, monkeypatch):
    telefono, _, (si, _, _) = _oggetti(archivio)
    gara = _gara(archivio, tmp_path, rete)
    gara.scegli([telefono])
    gara.metti_dalla_galleria(telefono, [si], True)
    monkeypatch.setattr(gara_mod, "ORE_AL_MASSIMO", 0.0001)
    with pytest.raises(ErroreOfficina) as preso:
        gara.parti()
    assert "più di" in preso.value.messaggio
    assert not gara.lavoro.sta_lavorando


def test_senza_oggetti_non_parte_niente(archivio, tmp_path, rete):
    gara = _gara(archivio, tmp_path, rete)
    with pytest.raises(ErroreOfficina):
        gara.parti()
    with pytest.raises(ErroreOfficina):
        gara.prepara()


def test_una_foto_che_non_si_legge_si_salta_e_si_conta(archivio, tmp_path, rete):
    telefono, _, (si, _, _) = _oggetti(archivio)
    gara = _gara(archivio, tmp_path, rete)

    def rotta(scatto_id):
        raise ErroreOfficina("no", codice="file_non_trovato")

    gara._leggi_scatto = rotta
    gara.scegli([telefono])
    gara.metti_classe(telefono, "")
    gara.metti_dalla_galleria(telefono, [si], True)
    gara._corri(False)
    righe = list(gara.risposte().values())
    assert len(righe) == len(conti.CONDIZIONI)
    assert {r["x"] for r in righe} == {"file_non_trovato"}
    assert gara.risultati()["tutto"]["saltate"] == {"file_non_trovato": len(conti.CONDIZIONI)}


def test_ferma_si_ferma_e_tiene_quello_fatto(archivio, tmp_path, rete):
    telefono, _, _ = _oggetti(archivio)
    gara = _gara(archivio, tmp_path, rete)
    gara.scegli([telefono])

    class Fermante(Cercatore):
        def cerca(self, immagine, parole, sicurezza_minima=None):
            if self.chiamate == 3:
                gara._fermati.set()
            return super().cerca(immagine, parole, sicurezza_minima)

    gara._cercatore = Fermante()
    gara._gira()
    fatte = len(gara.risposte())
    assert 0 < fatte < 5 * len(conti.CONDIZIONI)
    assert "riprende" in gara.lavoro.righe[-1]


def test_le_decise_contano_a_parte(archivio, tmp_path, rete):
    telefono, _, (si, no, _) = _oggetti(archivio)
    with archivio.scrittura() as connessione:
        oggetti.aggiungi_tuo(connessione, si, None, telefono, 0, (0.1, 0.1, 0.3, 0.3), None)
        trovato = oggetti.aggiungi_tuo(connessione, no, None, telefono, 0, (0, 0, 1, 1), None)
        oggetti.decidi(connessione, trovato, "no")
    gara = _gara(archivio, tmp_path, rete)
    gara.scegli([telefono])
    casi, numeri = gara.piano()
    decise = [c for c in casi if c["f"] == "decise"]
    assert {(c["foto"], c["e"]) for c in decise} == {(f"s:{si}", True), (f"s:{no}", False)}
    assert numeri[telefono]["decise"] == [1, 1]
    assert next(c for c in decise if c["e"])["riquadri"] == [[0.1, 0.1, 0.3, 0.3]]


def test_soglia_consigliata_e_conti():
    righe = []
    for c in conti.CONDIZIONI:
        righe.append({"f": "pubbliche", "o": 1, "c": c, "e": True, "p": 0.6, "t": 0.6})
        righe.append({"f": "pubbliche", "o": 1, "c": c, "e": False, "p": 0.35, "t": 0.35})
    assert conti.consigliata(righe, "p") == 0.6
    conto = conti.conta(righe, "p", 0.3)
    assert conto["difficili"]["falsi_pct"] == 100.0
    assert conto["facili"]["con"] == 1 and conto["molto difficili"]["con"] == 1
    assert conti.lettera(0) == "A" and conti.lettera(25) == "Z" and conti.lettera(26) == "AA"


def test_la_curva_dei_figli_dice_dove_smette_di_migliorare():
    addestra = list(range(400))

    def tara(scelti):
        return len(scelti) if len(scelti) >= 50 else "pochi"

    def proponi(taratura, vettore):
        return (1 if vettore < min(taratura, 120) else 2), 0.9

    prova = [(1, {c: v for c in conti.CONDIZIONI}) for v in range(0, 200, 2)]
    esito = conti.curva(addestra, prova, tara, proponi)
    punti = esito["punti"]
    assert set(punti) == {"50", "100", "300", "400"}
    assert punti["50"]["giusti_pct"] == 25.0
    assert punti["300"]["giusti_pct"] == 60.0
    assert punti["400"]["giri"] == 1 and punti["100"]["giri"] == conti.RIPETIZIONI
    assert esito["basta_da"] == 300


def test_le_strade_della_gara(archivio, tmp_path, monkeypatch, rete):
    from fastapi.testclient import TestClient

    from officina.web.server import app
    from officina.web.strade import gara_oggetti as strada

    telefono, _, (si, _, _) = _oggetti(archivio)
    monkeypatch.setattr(strada, "_gara", _gara(archivio, tmp_path, rete))
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    pagina = cliente.get("/gara-oggetti")
    assert pagina.status_code == 200 and 'id="go-avvia"' in pagina.text
    assert "CC BY 4.0" in pagina.text and "CC BY 2.0" in pagina.text
    stato = cliente.get("/api/gara-oggetti").json()
    assert [o["id"] for o in stato["oggetti"]] == [telefono, telefono + 1]
    assert cliente.post("/api/gara-oggetti/scegli", json={"oggetti": [True]}).status_code == 409
    assert cliente.post("/api/gara-oggetti/scegli", json={"oggetti": [telefono]}).json()[
        "oggetti"][0]["scelto"]
    assert cliente.post("/api/gara-oggetti/galleria",
                        json={"oggetto": telefono, "scatti": [si], "c_e": 1}).status_code == 409
    assert cliente.post("/api/gara-oggetti/galleria",
                        json={"oggetto": telefono, "scatti": [si], "c_e": True}).json()[
        "messe"] == 1
    assert cliente.get("/api/gara-oggetti/oggetti").json()["oggetti"][0]["id"] == telefono
    assert cliente.get("/api/gara-oggetti/classi?cerca=mug").json() == {"classi": []}
    dettagli = cliente.get("/api/gara-oggetti/dettagli")
    assert dettagli.headers["cache-control"] == "no-store"
    assert "telefono" not in dettagli.json()["testo"]
    assert cliente.get("/api/gara-oggetti/autori").json() == {"autori": []}
    assert json.loads(cliente.post("/api/gara-oggetti/ferma").text)["sta_lavorando"] is False


def test_la_gara_e_parcheggiata_e_il_banco_prove_non_ci_porta(archivio):
    from fastapi.testclient import TestClient

    from officina.web.server import app

    testo = TestClient(app, client=("127.0.0.1", 51000)).get(
        "/banco-prove", headers={"accept": "text/html"}).text
    assert "Banco prove" in testo and "gara-oggetti" not in testo


class Descrittore:

    class scheda:
        chiave = "finta"

    def __init__(self):
        self.chiuso = 0
        self.quante = 0

    def descrivi(self, immagini):
        import math

        fuori = []
        for immagine in immagini:
            self.quante += 1
            r, g, b = immagine.convert("RGB").resize((1, 1)).getpixel((0, 0))
            norma = math.sqrt(r * r + g * g + b * b) or 1.0
            fuori.append([r / norma, g / norma, b / norma])
        return fuori

    def chiudi(self):
        self.chiuso += 1


def test_i_figli_si_misurano_con_piu_esempi_e_sui_difficili(archivio, tmp_path, rete):
    from PIL import Image

    with archivio.scrittura() as connessione:
        padre = oggetti.aggiungi(connessione, "Telefono", "phone")
        rosso = oggetti.aggiungi(connessione, "Rosso", None, padre)
        blu = oggetti.aggiungi(connessione, "Blu", None, padre)
        colori = {}
        for numero in range(40):
            scatto = _scatto(connessione)
            figlio = rosso if numero % 2 else blu
            colori[scatto] = (220, 30, 30) if figlio == rosso else (30, 30, 220)
            oggetti.aggiungi_tuo(connessione, scatto, None, figlio, 0, (0.1, 0.1, 0.8, 0.8), None)
    descrittore = Descrittore()
    gara = gara_mod.GaraOggetti(
        archivio, tmp_path / "gara", cercatore=Cercatore(), descrittore=descrittore,
        scarica_file=rete[0], turno=Turno(), leggi_scatto=lambda s: [],
        leggi_quadri=lambda s, f, numeri: {n: Image.new("RGB", (80, 60), colori[s])
                                           for n in numeri})
    gara.scegli([padre])
    gara.metti_classe(padre, "")
    gara._i_figli()
    voce = gara.risultati()["figli"][str(padre)]
    assert voce["esempi"] == 40 and voce["figli"] == 2
    assert voce["prova"] + voce["addestra"] == 40 and voce["prova"] > 0
    assert set(voce["punti"]) == {str(voce["addestra"])}
    punto = voce["punti"][str(voce["addestra"])]
    assert punto["giusti_pct"] == 100.0
    assert set(punto["condizioni"]) == set(conti.CONDIZIONI)
    assert descrittore.chiuso == 1
    testo = gara.dettagli()
    assert "Rosso" not in testo and "figli dagli esempi" in testo


def test_lo_stato_dice_a_che_prova_e_con_quanti_passi_mentre_lavora(archivio, tmp_path, rete):
    telefono, tazza, (si, _, _) = _oggetti(archivio)
    gara = _gara(archivio, tmp_path, rete)
    gara.scegli([telefono, tazza])
    gara.metti_dalla_galleria(tazza, [si], True)
    viste = []
    vera = gara._misura

    def guarda(caso, condizione, immagini):
        viste.append(gara.lavoro.come_va())
        return vera(caso, condizione, immagini)

    gara._misura = guarda
    gara._corri(False)
    totale = viste[0]["prova_di"]
    assert totale >= 5 * len(conti.CONDIZIONI)
    assert [v["prova_n"] for v in viste] == list(range(1, len(viste) + 1))
    assert all(v["prova_di"] == totale and v["passi_totali"] == totale for v in viste)
    assert all(1 <= v["tutto"] <= 99 and "manca" in v for v in viste)
    assert "prova_n" not in gara.lavoro.numeri
