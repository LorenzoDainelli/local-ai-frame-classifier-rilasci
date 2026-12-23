from __future__ import annotations

import json
import subprocess
import sys
import threading

from officina.programma import conto_librerie as conto_
from officina.programma import librerie


class Orologio:

    def __init__(self):
        self.ora = 0.0

    def __call__(self):
        return self.ora


def _voce(nome, versione, indirizzo):
    return {"metadata": {"name": nome, "version": versione}, "download_info": {"url": indirizzo}}


def test_una_barra_sola_che_non_torna_mai_indietro_e_il_tempo_dalla_velocita():
    orologio = Orologio()
    conto = conto_.Conto(orologio)
    conto.pianifica({"modelli": {"a+1.whl": 1000, "b.whl": 200}, "soli": {"c.whl": 800}})
    stato = librerie.Avanzamento(conto=conto)
    visti = []

    def leggi(*righe):
        for riga in righe:
            librerie.leggi_una_riga(riga, stato)
            visti.append(conto.come_va()["fatti"])

    conto.comincia("modelli")
    leggi("Downloading a%2B1.whl.metadata (5 kB)")
    assert stato.file == ""
    leggi("Downloading a%2B1.whl (1.0 kB)", "Progress 100 of 1000")
    assert stato.come_dati()["manca"] is None
    orologio.ora = 5.0
    leggi("Progress 600 of 1000")
    dati = stato.come_dati()
    assert (dati["fatti"], dati["totale"], dati["percento"]) == (600, 2000, 30)
    assert dati["manca"] == 14
    leggi("Downloading b.whl (200 bytes)")
    assert stato.come_dati()["fatti"] == 1000
    leggi("Installing collected packages: a, b")
    assert stato.come_dati()["totale"] == 0 and stato.come_dati()["fase"] == "installo"
    conto.finisci()
    conto.comincia("soli")
    leggi("Downloading c.whl (800 bytes)", "Progress 400 of 800")
    assert stato.come_dati()["fatti"] == 1600
    conto.finisci()
    assert conto.come_va()["fatti"] == 2000
    assert visti == sorted(visti)


def test_se_la_rete_si_ferma_il_tempo_si_allunga():
    orologio = Orologio()
    conto = conto_.Conto(orologio)
    conto.pianifica({"x": {"a.whl": 1000}})
    conto.comincia("x")
    conto.arrivato("a.whl", 0)
    orologio.ora = 5.0
    conto.arrivato("a.whl", 500)
    prima = conto.come_va()["manca"]
    orologio.ora = 50.0
    assert prima == 5 and conto.come_va()["manca"] == 50


def test_senza_il_conto_si_dice_solo_quanto_e_arrivato():
    conto = conto_.Conto()
    conto.comincia("x")
    conto.arrivato("a.whl", 700)
    assert conto.come_va() == {"fatti": 700, "totale": 0, "manca": None, "percento": 0}


def _apri(codice):
    def apri(comando):
        return subprocess.Popen([sys.executable, "-c", codice, *comando],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return apri


SCRIVE = ("import json,sys; open(sys.argv[-1],'w').write(json.dumps({'install':[{'x':1}]}));"
          "print('Collecting a')")
GROSSO = "import time; print('Progress 1 of 2600000000', flush=True); time.sleep(30)"


def test_il_conto_a_vuoto_legge_il_rapporto_e_non_scarica_mai_un_file_grande(tmp_path):
    ferma = threading.Event()
    dove = tmp_path / "r.json"
    assert conto_.a_vuoto(["pip"], dove, _apri(SCRIVE), ferma) == [{"x": 1}]
    assert conto_.a_vuoto(["pip"], dove, _apri(GROSSO), ferma) is None
    assert conto_.a_vuoto(["pip"], dove, _apri("raise SystemExit(1)"), ferma) is None
    assert conto_.a_vuoto(["pip"], dove, _apri("import time; time.sleep(30)"), ferma,
                          entro=0.3) is None


def test_i_pesi_hanno_il_nome_che_dice_pip_e_se_uno_manca_non_si_inventa():
    voci = [_voce("Torch", "2.0+cu128", "https://i/w/torch-2.0%2Bcu128-x.whl#sha256=1")]
    assert conto_.pesi(voci, lambda _: 7) == {"torch-2.0+cu128-x.whl": 7}
    assert conto_.versioni(voci) == {"torch": "2.0+cu128"}

    def giu(_):
        raise OSError("rete")

    assert conto_.pesi(voci, giu) is None


def test_il_conto_usa_gli_stessi_comandi_e_le_versioni_appena_decise(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path / "casa"))
    visti = []

    def a_vuoto(comando, rapporto, apri, fermati):
        vincoli = ""
        if "--constraint" in comando:
            with open(comando[comando.index("--constraint") + 1], encoding="utf-8") as file:
                vincoli = file.read()
        visti.append((comando, vincoli))
        numero = len(visti)
        return [_voce(f"pezzo{numero}", str(numero), f"https://i/p{numero}.whl")]

    monkeypatch.setattr(conto_, "a_vuoto", a_vuoto)
    monkeypatch.setattr(conto_, "chiedi_il_peso", lambda _: 10)
    monkeypatch.setattr(conto_.pesi, "__defaults__", (lambda _: 10,))
    lavoratore = librerie.Installatore()
    piano = lavoratore._piano_dei_pesi(["modelli", "miglioria"], None, tmp_path)
    assert set(piano) >= {"modelli", "modelli_soli", "miglioria", "miglioria_timm"}
    della_miglioria = next(v for c, v in visti if any(p.startswith("diffusers==") for p in c))
    assert "pezzo1==1" in della_miglioria and "pezzo2==2" in della_miglioria
    assert json.dumps(piano["modelli"]) == '{"p1.whl": 10}'
