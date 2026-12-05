from __future__ import annotations

import json

from officina import cronometro


class Orologio:
    def __init__(self):
        self.adesso = 0.0

    def __call__(self):
        return self.adesso


def test_ogni_passo_conta_solo_il_suo_tempo(tmp_path):
    ora = Orologio()
    cron = cronometro.Cronometro(tmp_path / "tempi.json", orologio=ora)
    cron.comincia()
    with cron.passo("fuori"):
        ora.adesso += 1.0
        with cron.passo("dentro"):
            ora.adesso += 3.0
        ora.adesso += 0.5
    assert cron.secondi == {"fuori": 1.5, "dentro": 3.0}


def test_scorri_misura_l_attesa_di_ogni_pezzo(tmp_path):
    ora = Orologio()
    cron = cronometro.Cronometro(None, orologio=ora)

    def lenti():
        for numero in range(3):
            ora.adesso += 2.0
            yield numero

    visti = []
    for pezzo in cron.scorri(lenti(), "aprire"):
        with cron.passo("lavoro"):
            ora.adesso += 1.0
        visti.append(pezzo)
    assert visti == [0, 1, 2]
    assert cron.secondi == {"aprire": 6.0, "lavoro": 3.0}


def test_si_salva_e_si_legge_in_parole(tmp_path):
    ora = Orologio()
    posto = tmp_path / "tempi.json"
    cron = cronometro.Cronometro(posto, ogni=10.0, orologio=ora)
    cron.comincia()
    with cron.passo("trovare"):
        ora.adesso += 6.0
    with cron.passo("aprire"):
        ora.adesso += 3.0
    with cron.passo("minuscolo"):
        ora.adesso += 0.001
    ora.adesso += 1.0
    cron.scatto_fatto()
    assert json.loads(posto.read_text())["scatti"] == 1
    cron.fatti(4)
    assert json.loads(posto.read_text())["scatti"] == 1
    cron.salva()
    scritto = json.loads(posto.read_text())
    assert scritto["scatti"] == 4 and scritto["totale"] == 10.001
    frase = cronometro.da_mostrare(posto, {"trovare": "trovare i volti",
                                           "aprire": "aprire le foto",
                                           "minuscolo": "niente"})
    assert frase == ("Dove va il tempo, sugli ultimi 4 scatti (2,50 secondi l'uno): "
                     "trovare i volti 60% · aprire le foto 30% · Altro 10%.")


def test_senza_misure_non_si_dice_niente(tmp_path):
    posto = tmp_path / "tempi.json"
    assert cronometro.da_mostrare(posto, {}) is None
    posto.write_text("rotto", encoding="utf-8")
    assert cronometro.da_mostrare(posto, {}) is None
    posto.write_text(json.dumps({"scatti": 0, "totale": 1, "secondi": {}}), encoding="utf-8")
    assert cronometro.da_mostrare(posto, {}) is None
    cronometro.Cronometro(None).salva()


def test_la_passata_dei_corpi_scrive_dove_va_il_tempo(archivio_pieno):
    from officina.corpi import motore
    from officina.corpi.motore import Passata
    from prove.test_corpi import RilevatoreFinto

    Passata(archivio_pieno, rilevatore=RilevatoreFinto(), intensita=100).esegui()
    frase = motore.tempi_da_mostrare(archivio_pieno.dove.modelli)
    assert frase is not None and frase.startswith("Dove va il tempo, sugli ultimi ")
