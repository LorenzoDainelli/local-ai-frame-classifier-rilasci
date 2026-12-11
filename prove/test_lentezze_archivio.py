from __future__ import annotations

from officina.modello import impronte, posti


def _scatti(connessione, quanti):
    return [r[0] for r in connessione.execute(
        "SELECT id FROM scatti ORDER BY id LIMIT ?", (quanti,)).fetchall()]


def _conta_le_letture(monkeypatch):
    letture = []
    vera = impronte.passata

    def contata(*argomenti, **altro):
        letture.append(list(altro.get("solo_scatti") or []))
        return vera(*argomenti, **altro)

    monkeypatch.setattr(impronte, "passata", contata)
    return letture


def test_le_impronte_con_luogo_si_leggono_una_volta_e_si_rileggono_se_cambiano(
        archivio_pieno, monkeypatch):
    connessione = archivio_pieno.connessione
    scatti = _scatti(connessione, 4)
    assert len(scatti) == 4
    for numero, scatto in enumerate(scatti[:3]):
        impronte.scrivi(connessione, scatto, None, "prova", "1", "intera", "intera", None,
                        [float(numero), 1.0, 0.5])
    connessione.commit()
    attese = impronte.passata(connessione, "prova", "1", "intera", solo_scatti=scatti)
    letture = _conta_le_letture(monkeypatch)

    assert posti.impronte_con_luogo(connessione, "prova", "1", scatti) == attese
    assert posti.impronte_con_luogo(connessione, "prova", "1", scatti[::-1]) == attese
    assert letture == [scatti]

    impronte.scrivi(connessione, scatti[3], None, "prova", "1", "intera", "intera", None,
                    [9.0, 9.0, 9.0])
    connessione.commit()
    dopo = posti.impronte_con_luogo(connessione, "prova", "1", scatti)
    assert dopo[0] == scatti and len(letture) == 2

    impronte.scrivi(connessione, scatti[0], None, "prova", "1", "intera", "intera", None,
                    [7.0, 7.0, 7.0])
    connessione.commit()
    cambiata = posti.impronte_con_luogo(connessione, "prova", "1", scatti)
    assert cambiata == impronte.passata(connessione, "prova", "1", "intera", solo_scatti=scatti)
    assert cambiata[1][0] != dopo[1][0]

    connessione.execute("DELETE FROM impronte WHERE scatto_id = ?", (scatti[1],))
    connessione.commit()
    assert posti.impronte_con_luogo(connessione, "prova", "1", scatti)[0] == [
        scatti[0], scatti[2], scatti[3]]


def test_un_luogo_in_piu_legge_solo_la_sua_impronta(archivio_pieno, monkeypatch):
    connessione = archivio_pieno.connessione
    scatti = _scatti(connessione, 3)
    for scatto in scatti:
        impronte.scrivi(connessione, scatto, None, "prova", "2", "intera", "intera", None,
                        [1.0, 2.0, 3.0])
    connessione.commit()
    letture = _conta_le_letture(monkeypatch)
    posti.impronte_con_luogo(connessione, "prova", "2", scatti[:2])
    posti.impronte_con_luogo(connessione, "prova", "2", scatti)
    assert letture == [scatti[:2], scatti[2:]]


def test_le_prove_di_perche_mancano_usano_meta_dei_processori():
    from officina.impronte import perche

    assert perche.prove_insieme(60, 12) == 6
    assert perche.prove_insieme(60, 32) == perche.PROVE_INSIEME_AL_MASSIMO
    assert perche.prove_insieme(3, 12) == 3
    assert perche.prove_insieme(60, 1) == 1
    assert perche.prove_insieme(0, 12) == 1


def test_i_conti_delle_impronte_si_rifanno_solo_se_cambiano(archivio_pieno, monkeypatch):
    connessione = archivio_pieno.connessione
    scatti = _scatti(connessione, 2)
    impronte.scrivi(connessione, scatti[0], None, "conto", "1", "intera", "intera", None,
                    [1.0, 2.0])
    connessione.commit()
    prima = impronte.avanzamento(connessione)
    letti = []
    vera = impronte._conti_per_descrittore
    monkeypatch.setattr(impronte, "_conti_per_descrittore",
                        lambda c: letti.append(1) or vera(c))
    assert impronte.avanzamento(connessione) == prima and letti == []
    impronte.scrivi(connessione, scatti[1], None, "conto", "1", "intera", "intera", None,
                    [3.0, 4.0])
    connessione.commit()
    dopo = {r["descrittore"]: r for r in impronte.avanzamento(connessione)}
    assert letti == [1] and dopo["conto"]["scatti"] == 2


def test_persone_e_posti_si_leggono_una_volta_finche_non_cambiano(archivio_pieno, monkeypatch):
    from officina.archivio import database
    from officina.modello import persone, posti

    connessione = archivio_pieno.connessione
    letture = []
    vera = database.tutti

    def contata(c, domanda, *altro):
        letture.append(domanda)
        return vera(c, domanda, *altro)

    monkeypatch.setattr(persone, "tutti", contata)
    monkeypatch.setattr(posti, "tutti", contata)
    prima = persone.elenco(connessione), posti.attivi(connessione)
    prima[0].append({"finta": 1})
    assert (persone.elenco(connessione), posti.attivi(connessione)) == (prima[0][:-1], prima[1])
    assert len(letture) == 2
    persone.crea(connessione, "Prova finta") if hasattr(persone, "crea") else None
    posti.crea(connessione, "Posto finto")
    connessione.commit()
    assert any(p["nome"] == "Posto finto" for p in posti.attivi(connessione))
    persone.elenco(connessione)
    assert len(letture) == 4


def test_la_pagina_stato_conta_una_volta_finche_il_database_non_cambia(archivio, monkeypatch):
    from officina.web.strade import stato

    contati = []
    vera = stato._conta
    monkeypatch.setattr(stato, "_conta", lambda c: contati.append(1) or vera(c))
    monkeypatch.setattr(stato, "_CONTI", stato.memoria.Ricordo("prova.stato"))
    primo = stato._dati_della_salute()
    primo["in_breve"]["foto"] = 999
    secondo = stato._dati_della_salute()
    assert len(contati) == 1 and secondo["in_breve"]["foto"] == 0
    assert [n for n, _ in secondo["numeri"]][12] == "Miniature"
    with archivio.scrittura() as connessione:
        connessione.execute("INSERT INTO non_importati (percorso, motivo, dettaglio, tentato_il) "
                            "VALUES ('x.jpg', 'prova', '', '2026-01-01')")
    terzo = stato._dati_della_salute()
    assert len(contati) == 2 and dict(terzo["numeri"])["Non importati"] == 1


def test_la_fila_preparata_trova_gli_stessi_vicini_del_giro_lungo():
    import random

    from officina.modello import scatti

    caso = random.Random(7)
    for _ in range(200):
        vicini = [{"nome": caso.choice(["a.jpg", "sotto/b.jpg", "c.png"]),
                   "scatto_id": caso.randrange(30),
                   "data_locale": caso.choice([None, None, "2020-01-01T10:00:00"])}
                  for _ in range(caso.randrange(1, 40))]
        fila_vera = [v for v in vicini if "/" not in v["nome"]] or vicini
        fila, dove, datata_prima, datata_dopo = scatti._fila_preparata(vicini)
        assert fila == fila_vera
        for scatto_id in range(31):
            posizione = next((i for i, v in enumerate(fila_vera)
                              if v["scatto_id"] == scatto_id), None)
            assert dove.get(scatto_id) == posizione
            if posizione is None:
                continue
            prima = next((i for i in range(posizione - 1, -1, -1)
                          if fila_vera[i]["data_locale"]), -1)
            dopo = next((i for i in range(posizione + 1, len(fila_vera))
                         if fila_vera[i]["data_locale"]), -1)
            assert (datata_prima[posizione], datata_dopo[posizione]) == (prima, dopo)


def test_le_impronte_preparano_il_gruppo_dopo_anche_fra_due_blocchi(monkeypatch):
    import threading

    from officina.impronte import motore

    passata = object.__new__(motore.Passata)
    passata._fermati = threading.Event()
    passata._intensita_fissata, passata.intensita = True, 100
    passata._misure = []
    passata.avanzamento = motore.Avanzamento("prova", 1)
    fatti = []
    preparati = []
    lucchetto = threading.Lock()
    partito_il_tre = threading.Event()

    def da_fare(_quanti):
        yield [1, 2]
        yield [3, 4]
        yield motore._MURO
        yield [5, 6]
        yield motore._MURO

    def prepara(gruppo):
        with lucchetto:
            preparati.append((gruppo[0], len(fatti)))
        if gruppo[0] == 3:
            partito_il_tre.set()
        return gruppo

    def fai(_descrittore, gruppo):
        if gruppo[0] == 2:
            partito_il_tre.wait(5)
        with lucchetto:
            fatti.append(gruppo[0])
        return len(gruppo)

    passata._da_fare = da_fare
    passata._a_gruppi = lambda righe: [[r] for r in righe]
    passata._prepara_gruppo = prepara
    passata._fai_un_gruppo = fai

    class Freno:
        def cambia(self, _i): pass
        def riposa(self, _d): pass

    passata._gira(None, Freno(), None, None)
    assert fatti == [1, 2, 3, 4, 5, 6]
    quando = dict(preparati)
    assert quando[3] <= 1
    assert quando[5] == 4


def test_le_scritte_non_hanno_l_indice_che_la_ricerca_non_usa(archivio):
    from officina.parole import magazzino

    connessione = archivio.connessione
    indici = {r["name"] for r in connessione.execute(
        "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'scritte'")}
    assert "scritte_da_cercare" not in indici and "scritte_per_scatto" in indici
    assert magazzino.cerca(connessione, "parola qualsiasi") == []


def test_il_termometro_della_scheda_si_apre_una_volta_sola(monkeypatch):
    import sys
    import types

    from officina.descrittori import torcia

    aperture = []
    finto = types.ModuleType("pynvml")
    finto.NVML_TEMPERATURE_GPU = 0
    finto.nvmlInit = lambda: aperture.append(1)
    finto.nvmlShutdown = lambda: aperture.append(-1)
    finto.nvmlDeviceGetHandleByIndex = lambda i: "scheda"
    gradi = iter([60, 61, RuntimeError("staccata"), 62])

    def leggi(maniglia, _quale):
        valore = next(gradi)
        if isinstance(valore, Exception):
            raise valore
        return valore

    finto.nvmlDeviceGetTemperature = leggi
    monkeypatch.setitem(sys.modules, "pynvml", finto)
    monkeypatch.setattr(torcia, "_termometro", {"maniglia": None, "nvml": None, "provato": None})
    assert [torcia.temperatura(), torcia.temperatura()] == [60, 61]
    assert aperture == [1]
    assert torcia.temperatura() is None
    monkeypatch.setattr(torcia, "RIPROVA_IL_TERMOMETRO", 0.0)
    assert torcia.temperatura() == 62 and aperture == [1, 1]


def test_la_ricerca_tiene_due_modelli_e_vede_le_impronte_riscritte(archivio_pieno, monkeypatch):
    from officina import ricerca
    from officina.modello import impronte

    connessione = archivio_pieno.connessione
    scatti = [r["id"] for r in connessione.execute("SELECT id FROM scatti ORDER BY id LIMIT 3")]
    for modello in ("primo", "secondo"):
        for scatto in scatti:
            impronte.scrivi(connessione, scatto, None, modello, "1", "intera", "intera", None,
                            [1.0, 0.0, 0.0])
    connessione.commit()
    letture = []
    vera = impronte.passata
    monkeypatch.setattr(ricerca.magazzino, "passata",
                        lambda c, *a: letture.append(a[0]) or vera(c, *a))
    monkeypatch.setattr(ricerca, "_impronte", ricerca.OrderedDict())
    ricerca._le_impronte(connessione, "primo", "1")
    ricerca._le_impronte(connessione, "secondo", "1")
    ricerca._le_impronte(connessione, "primo", "1")
    ricerca._le_impronte(connessione, "secondo", "1")
    assert letture == ["primo", "secondo"]
    impronte.scrivi(connessione, scatti[0], None, "primo", "1", "intera", "intera", None,
                    [0.0, 1.0, 0.0])
    connessione.commit()
    _elenco, matrice = ricerca._le_impronte(connessione, "primo", "1")
    assert letture == ["primo", "secondo", "primo"]
    assert matrice[0][1] > matrice[0][0]
    monkeypatch.setattr(ricerca.posti, "peso_delle_impronte_tenute", lambda: 1)
    impronte.scrivi(connessione, scatti[1], None, "secondo", "1", "intera", "intera", None,
                    [0.0, 0.0, 1.0])
    connessione.commit()
    ricerca._le_impronte(connessione, "secondo", "1")
    assert [k[1] for k in ricerca._impronte] == ["secondo"]


def test_il_riepilogo_dei_luoghi_si_ricorda_finche_non_cambia_niente(archivio_pieno):
    from officina.modello import posti

    archivio = archivio_pieno
    with archivio.scrittura() as scrittura:
        casa = posti.crea(scrittura, "luogo 1")
        dentro = posti.crea(scrittura, "luogo 2", genitore_id=casa)
        primo = scrittura.execute("SELECT min(id) FROM scatti").fetchone()[0]
        posti.metti(scrittura, primo, dentro)

    with archivio.lettura() as lettura:
        prima = posti.riepilogo(lettura)
        prima[0]["nome"] = "cambiato fuori"
        domande = []
        lettura.set_trace_callback(domande.append)
        di_nuovo = posti.riepilogo(lettura)
        lettura.set_trace_callback(None)
    assert not any("posti_negli_scatti" in domanda for domanda in domande)
    assert [voce["nome"] for voce in di_nuovo] == ["luogo 1", "luogo 2"]
    assert [voce["scatti"] for voce in di_nuovo] == [1, 1]

    with archivio.scrittura() as scrittura:
        secondo = scrittura.execute(
            "SELECT min(id) FROM scatti WHERE id > ?", (primo,)).fetchone()[0]
        posti.metti(scrittura, secondo, casa)
    with archivio.lettura() as lettura:
        dopo = posti.riepilogo(lettura)
    assert [voce["scatti"] for voce in dopo] == [2, 1]
