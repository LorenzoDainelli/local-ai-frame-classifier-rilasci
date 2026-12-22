from __future__ import annotations

import copy
import email.message
import hashlib
import io
import re
import threading
import urllib.error
import zipfile
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from officina.errori import ErroreOfficina
from officina.finto import (
    prova_autori,
    prova_impronte,
    prova_lavoro,
    prova_librerie,
    prova_regole,
    prova_scarico,
    pubblici,
)

RADICE = Path(__file__).resolve().parents[1]
FOTO = prova_scarico.SITO_DELLE_FOTO
VIDEO = prova_scarico.SITO_DEI_VIDEO


class Risposta(io.BytesIO):
    def __init__(self, dentro: bytes, status: int = 200):
        super().__init__(dentro)
        self.status = status


class Sito:
    def __init__(self, file: dict[str, bytes]):
        self.file = file
        self.chieste: list = []
        self.prima: list = []

    def __call__(self, richiesta, timeout=None):
        self.chieste.append(richiesta)
        if self.prima:
            cosa = self.prima.pop(0)
            if isinstance(cosa, Exception):
                raise cosa
            if cosa is not None:
                return cosa
        dentro = self.file[richiesta.full_url]
        da = richiesta.get_header("Range")
        if da:
            return Risposta(dentro[int(re.search(r"\d+", da).group()):], 206)
        return Risposta(dentro)


def no(codice: int, **intestazioni) -> urllib.error.HTTPError:
    testa = email.message.Message()
    for nome, valore in intestazioni.items():
        testa[nome.replace("_", "-")] = valore
    return urllib.error.HTTPError("https://x", codice, "no", testa, io.BytesIO())


def voce(dentro: bytes, nome: str = "a", sito: str = FOTO) -> prova_scarico.Voce:
    return prova_scarico.Voce(f"foto/{nome}.jpg", f"https://{sito}/{nome}.jpg",
                              hashlib.sha256(dentro).hexdigest(), "sha256", len(dentro), nome)


def scarico(cartella, voci, sito, **altro):
    attese = []
    lavoro = prova_scarico.Scarico(cartella, voci, altro.pop("basta", threading.Event()),
                                   apri=sito, aspetta=attese.append, **altro)
    return lavoro, attese


def test_scarica_controlla_e_non_dice_chi_sei(tmp_path):
    dentro = b"foto" * 9000
    una = voce(dentro)
    sito = Sito({una.url: dentro})
    lavoro, _ = scarico(tmp_path, [una], sito)
    assert lavoro.tutto() == []
    assert lavoro.dove(una).read_bytes() == dentro
    assert dict(sito.chieste[0].header_items()) == {"User-agent": prova_scarico.AGENTE}
    assert not re.search(r"@|https?:|github|utente", prova_scarico.AGENTE)
    altro, _ = scarico(tmp_path, [una], Sito({}))
    assert altro.tutto() == [] and altro.resta() == 0


def test_riprende_da_dove_era(tmp_path):
    dentro = bytes(range(256)) * 400
    una = voce(dentro)
    sito = Sito({una.url: dentro})
    lavoro, _ = scarico(tmp_path, [una], sito)
    parte = lavoro.dove(una).with_name("a.jpg.parte")
    parte.parent.mkdir(parents=True)
    parte.write_bytes(dentro[:5000])
    lavoro.tutto()
    assert sito.chieste[0].get_header("Range") == "bytes=5000-"
    assert lavoro.dove(una).read_bytes() == dentro and not parte.exists()


def test_un_file_diverso_non_entra(tmp_path):
    una = voce(b"giusto" * 100)
    lavoro, _ = scarico(tmp_path, [una], Sito({una.url: b"sbagli" * 100}))
    assert lavoro.tutto() == ["foto/a.jpg"]
    assert not lavoro.dove(una).exists()


def test_se_il_sito_dice_piano_aspetta_quanto_chiede_e_poi_di_piu(tmp_path):
    dentro = b"video" * 50
    una = voce(dentro, sito=VIDEO)
    sito = Sito({una.url: dentro})
    sito.prima = [no(429, Retry_After="600"), no(429), no(503), None]
    detto = []
    lavoro, attese = scarico(tmp_path, [una], sito, di=detto.append)
    assert lavoro.tutto() == []
    lunghe = [a for a in attese if a > 2]
    assert lunghe == [600.0, 30.0, 60.0]
    assert "10 minuti" in detto[0] and detto[-1] == ""


def test_troppe_richieste_si_ferma_con_una_frase(tmp_path):
    una = voce(b"x" * 10, sito=VIDEO)
    sito = Sito({})
    sito.prima = [no(429) for _ in range(prova_scarico.TENTATIVI)]
    lavoro, _ = scarico(tmp_path, [una], sito)
    with pytest.raises(ErroreOfficina) as preso:
        lavoro.tutto()
    assert preso.value.codice == "prova_troppe_richieste"


def test_si_puo_andare_avanti_senza_i_video_che_mancano(tmp_path):
    prima, dopo = voce(b"x" * 10, "x", VIDEO), voce(b"y" * 10, "y", VIDEO)
    sito = Sito({})
    sito.prima = [no(429, Retry_After="600")]
    salta = threading.Event()
    detto = []

    def di(testo):
        detto.append(testo)
        salta.set()

    lavoro = prova_scarico.Scarico(tmp_path, [prima, dopo], threading.Event(), apri=sito,
                                   di=di, salta=salta)
    assert lavoro.tutto() == ["foto/x.jpg", "foto/y.jpg"]
    assert len(sito.chieste) == 1 and detto[-1] == ""


def test_senza_internet_si_ferma_e_tiene_il_resto(tmp_path):
    dentro = b"foto" * 100
    una, altra = voce(dentro, "a"), voce(dentro, "b")
    sito = Sito({una.url: dentro})
    lavoro, _ = scarico(tmp_path, [una, altra], sito)
    sito.prima = [None, *[urllib.error.URLError("giu")] * prova_scarico.CADUTE_DI_FILA]
    with pytest.raises(prova_scarico.SenzaRete):
        lavoro.tutto()
    assert lavoro.dove(una).exists() and lavoro.resta() == len(dentro)


def test_solo_i_siti_dell_elenco(tmp_path):
    fuori = voce(b"x", sito="esempio.invalid")
    lavoro, _ = scarico(tmp_path, [fuori], Sito({}))
    with pytest.raises(ErroreOfficina):
        lavoro.tutto()
    assert {v.sito for v in prova_scarico.tutte()} == {FOTO, VIDEO}


def test_il_lettore_dei_video_e_quello_delle_richieste():
    richieste = (RADICE / "requirements-modelli.txt").read_text(encoding="utf-8")
    assert f"av=={prova_librerie.VERSIONE} " in richieste
    for posto, _, impronta, byte in prova_librerie.LETTORI.values():
        assert len(posto.replace("/", "")) == 64 and len(impronta) == 64 and byte > 1e7
    assert ("win32", "amd64") in prova_librerie.LETTORI


def test_il_lettore_dei_video_si_prepara_nella_cartella_di_prova(tmp_path, monkeypatch):
    percorso = []
    monkeypatch.setattr(prova_librerie.sys, "path", percorso)
    monkeypatch.setattr(prova_librerie, "c_e", lambda: any(
        (Path(posto) / "av" / "__init__.py").is_file() for posto in percorso))
    finta = voce(b"x")
    monkeypatch.setattr(prova_librerie, "voce", lambda: finta)
    with pytest.raises(ErroreOfficina) as preso:
        prova_librerie.prepara(tmp_path, tmp_path / "scaricati")
    assert preso.value.codice == "prova_lettore_non_arrivato"
    pacco = tmp_path / "scaricati" / finta.nome
    pacco.parent.mkdir(parents=True)
    with zipfile.ZipFile(pacco, "w") as chiuso:
        chiuso.writestr("av/__init__.py", "")
    prova_librerie.prepara(tmp_path, tmp_path / "scaricati")
    assert percorso == [str(tmp_path / "librerie" / f"av-{prova_librerie.VERSIONE}")]


def _immagine(larga: int, alta: int, seme: int) -> bytes:
    caso = np.random.default_rng(seme)
    piccola = Image.fromarray(caso.integers(0, 256, (12, 16, 3), dtype=np.uint8))
    fuori = io.BytesIO()
    piccola.resize((larga, alta), Image.Resampling.BICUBIC).save(fuori, "JPEG", quality=85)
    return fuori.getvalue()


def _video(dove: Path) -> bytes:
    av = pytest.importorskip("av")
    with av.open(str(dove), "w", format="webm") as fuori:
        pista = fuori.add_stream("libvpx", rate=Fraction(25))
        pista.width, pista.height, pista.pix_fmt = 320, 240, "yuv420p"
        for quale in range(100):
            quadro = np.zeros((240, 320, 3), dtype=np.uint8)
            quadro[:, (quale * 3) % 300:(quale * 3) % 300 + 20] = 200
            for pacco in pista.encode(av.VideoFrame.from_ndarray(quadro, format="rgb24")):
                fuori.mux(pacco)
        for pacco in pista.encode():
            fuori.mux(pacco)
    return dove.read_bytes()


@pytest.fixture(scope="module")
def pubblico(tmp_path_factory):
    elenco = copy.deepcopy(prova_lavoro.campione(pubblici.leggi(), 30, 1))
    file = {}
    for quale, foto in enumerate(elenco["foto"]):
        dentro = _immagine(foto["larghezza"], foto["altezza"], quale)
        foto.update(sha256=hashlib.sha256(dentro).hexdigest(), byte=len(dentro))
        file[foto["url"]] = dentro
    dentro = _video(tmp_path_factory.mktemp("video") / "v.webm")
    for video in elenco["video"]:
        video.update(sha1=hashlib.sha1(dentro).hexdigest(), byte=len(dentro), durata_s=4.0,
                     larghezza=320, altezza=240, fps=25.0, fps_nominale=25)
        file[video["url"]] = dentro
    elenco["live"] = [{**(elenco["live"] or pubblici.leggi()["live"])[0],
                       "video": elenco["video"][0]["url"], "istante_s": 2.0, "inizio_s": 0.5,
                       "durata_s": 3.0}]
    return elenco, file


def _con(sito):
    def crea(*argomenti, **nomi):
        return prova_scarico.Scarico(*argomenti, apri=sito, aspetta=lambda _s: None, **nomi)

    return crea


TABELLE = ("scatti", "volti", "persone", "corpi", "oggetti_trovati", "sagome", "nodi",
           "etichette", "posti", "impronte", "migliorie", "oggetti", "parti_del_corpo")


def _conti(archivio) -> dict:
    with archivio.lettura() as connessione:
        return {t: connessione.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in TABELLE}


def _prova(tmp_path) -> Path:
    prova = tmp_path / "prova"
    prova.mkdir()
    return prova


def test_dall_elenco_all_archivio_pieno(tmp_path, archivio, pubblico):
    elenco, file = pubblico
    prova = _prova(tmp_path)
    lavoro = prova_lavoro.Preparazione(prova, archivio, elenco, scarico=_con(Sito(file)))
    assert not lavoro.pronto and lavoro.stato()["percento"] == 0
    lavoro.esegui()
    assert lavoro.pronto and lavoro.stato()["percento"] == 100
    conti = _conti(archivio)
    assert conti["scatti"] >= len(elenco["foto"]) - 2
    for tabella in ("corpi", "oggetti_trovati", "nodi", "etichette", "posti", "impronte"):
        assert conti[tabella] > 0, tabella
    with archivio.lettura() as connessione:
        generi = dict(connessione.execute("SELECT genere, COUNT(*) FROM scatti GROUP BY genere"))
    assert len(generi) == 3
    assert lavoro.persi == [] and not lavoro.da_finire
    assert "CC BY" in (prova / "autori.txt").read_text(encoding="utf-8")
    assert prova_lavoro.Preparazione(prova, archivio, elenco).pronto


def test_i_video_arrivati_dopo_si_aggiungono_senza_rifare_il_resto(tmp_path, archivio, pubblico):
    elenco, file = pubblico
    prova = _prova(tmp_path)
    senza = {url: dentro for url, dentro in file.items() if VIDEO not in url}

    class SenzaVideo(Sito):
        def __call__(self, richiesta, timeout=None):
            if richiesta.full_url not in self.file:
                raise no(404)
            return super().__call__(richiesta, timeout)

    lavoro = prova_lavoro.Preparazione(prova, archivio, elenco,
                                       scarico=_con(SenzaVideo(senza)))
    lavoro.esegui()
    prima = _conti(archivio)
    assert lavoro.pronto and lavoro.da_finire and len(lavoro.persi) == 1
    ripresa = prova_lavoro.Preparazione(prova, archivio, elenco, scarico=_con(Sito(file)))
    assert ripresa.pronto and ripresa.da_finire
    ripresa.parti()
    ripresa._filo.join(120)
    assert ripresa.errore == "" and not ripresa.da_finire
    dopo = _conti(archivio)
    assert dopo["scatti"] == prima["scatti"] + 2
    assert dopo["impronte"] > prima["impronte"]
    for tabella in ("persone", "volti", "sagome", "migliorie", "oggetti", "parti_del_corpo"):
        assert dopo[tabella] == prima[tabella], tabella


def test_fermata_e_ripresa_arriva_in_fondo(tmp_path, archivio, pubblico):
    elenco, file = pubblico
    prova = _prova(tmp_path)
    lavoro = prova_lavoro.Preparazione(prova, archivio, elenco, scarico=_con(Sito(file)))
    vero = lavoro._avanti

    def ferma_nella_conversione(quale, parte):
        vero(quale, parte)
        if quale == 1 and parte > 0.3:
            lavoro.ferma()

    lavoro._avanti = ferma_nella_conversione
    lavoro.parti()
    lavoro._filo.join(120)
    assert not lavoro.pronto and lavoro.errore == ""
    fatti = {f: f.stat().st_mtime_ns for f in (prova / "scatti").rglob("*.HEIC")}
    ripresa = prova_lavoro.Preparazione(prova, archivio, elenco, scarico=_con(Sito({})))
    ripresa.parti()
    ripresa._filo.join(120)
    assert ripresa.pronto, ripresa.errore
    assert all(f.stat().st_mtime_ns == quando for f, quando in fatti.items())


def test_un_guasto_si_dice_e_non_resta_a_meta_in_silenzio(tmp_path, archivio, pubblico):
    lavoro = prova_lavoro.Preparazione(_prova(tmp_path), archivio, pubblico[0])

    def rotto(_quale):
        raise KeyError("qualcosa")

    lavoro._fase_scarico = rotto
    with pytest.raises(KeyError):
        lavoro._dentro()
    assert lavoro.errore == prova_lavoro.GUASTO and not lavoro.pronto


def test_se_il_disco_e_pieno_lo_dice_prima(tmp_path, archivio, pubblico, monkeypatch):
    lavoro = prova_lavoro.Preparazione(_prova(tmp_path), archivio, pubblico[0])
    monkeypatch.setattr(prova_lavoro.shutil, "disk_usage",
                        lambda _dove: type("Uso", (), {"free": 1000}))
    with pytest.raises(ErroreOfficina) as preso:
        lavoro.parti()
    assert preso.value.codice == "prova_spazio" and not lavoro.in_corso


def test_le_impronte_si_ripetono_e_le_cose_simili_stanno_vicine():
    def vicinanza(a, b):
        uno, altro = (prova_impronte.delle_parole(f, 256) for f in (a, b))
        return float(np.dot(uno, altro) / (np.linalg.norm(uno) * np.linalg.norm(altro)))

    assert prova_impronte.volto("a", "1") == prova_impronte.volto("a", "1")
    assert vicinanza("un cane", "cane") > vicinanza("un cane", "una torta") + 0.2


def test_ogni_autore_e_ogni_licenza_restano_scritti(tmp_path):
    elenco = pubblici.leggi()
    testo = " ".join(prova_autori.scrivi(tmp_path, elenco).read_text(encoding="utf-8").split())
    for gruppo in ("foto", "video"):
        for scatto in elenco[gruppo]:
            assert " ".join(scatto["autore"].split()) in testo and (scatto["url_licenza"] or "") in testo
            assert scatto["pagina"] in testo


@pytest.mark.parametrize("strada", [
    "/intelligenza/avvia", "/miglioramento/avvia", "/persone/trova", "/modelli/tutti/scarica",
    "/api/sagome/3/scegli", "/api/ritocco/3/scegli", "/forziere/accendi", "/schermo/abbina",
    "/telefono/aggiungi", "/copia-esterna/adesso", "/raccolta/avvia"])
def test_i_tasti_chiusi_spiegano_il_perche(strada):
    assert "archivio di prova" in prova_regole.perche_no("POST", strada).lower()
    assert prova_regole.perche_no("GET", "/persone") == ""


def test_l_icona_a_parte_dell_installatore():
    testo = (RADICE / "installatore" / "local-ai-frame-classifier.iss").read_text(encoding="utf-8")
    [riga] = [r for r in testo.splitlines() if "Officina prova" in r]
    assert riga.startswith('Name: "{autoprograms}\\Officina prova"')
    assert 'Parameters: "-m officina.programma.officina_prova"' in riga
    assert 'AppUserModelID: "{#IdApp}.Prova"' in riga
    assert "Officina prova" not in testo.split("[UninstallDelete]")[1]


def test_il_programma_normale_non_conosce_la_prova():
    nostri = {"officina/programma/officina_prova.py", "officina/programma/recinto.py"}
    parole = re.compile(r"officina_prova|recinto|finto(\.| import .*)prova_")
    for file in (RADICE / "officina").rglob("*.py"):
        nome = file.relative_to(RADICE).as_posix()
        if nome in nostri or nome.startswith("officina/finto/prova_"):
            continue
        for riga in file.read_text(encoding="utf-8").splitlines():
            if "import" in riga:
                assert not parole.search(riga), nome
