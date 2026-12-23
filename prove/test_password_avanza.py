from __future__ import annotations

import os
import threading

import pytest

from officina import forziere
from officina.archivio import accesso, motore
from officina.errori import ErroreOfficina
from officina.programma.avvio import Programma
from officina.sicuro import avanzamento, sempre
from officina.web import lavori
from prove.ricevuti_finti import PAROLA
from prove.test_pagine_nel_browser import _guarda, cliente, navigatore  # noqa: F401

pytest.importorskip("sqlcipher3")

FOTO = os.environ.get("OFFICINA_FOTO_DELLA_PROVA")


def test_mentre_cifra_dice_cosa_fa_e_non_torna_mai_indietro(archivio, monkeypatch):
    with archivio.scrittura() as connessione:
        connessione.executemany("INSERT INTO nodi (nome, creato_il) VALUES (?, '2026')",
                                [(f"nodo {n}" * 20,) for n in range(9000)])
    accesso.chiudi(con_copia=True)
    visti = []
    vera = motore.confronta

    def guarda(uno, chiave_uno, due, chiave_due, letti=None):
        def conta(byte):
            letti(byte)
            visti.append(avanzamento.come_va())
        visti.append(avanzamento.come_va())
        return vera(uno, chiave_uno, due, chiave_due, conta if letti else None)

    monkeypatch.setattr(sempre.motore, "confronta", guarda)
    forziere.Forziere(archivio.dove).accendi(PAROLA)
    assert all(uno["in_corso"] for uno in visti)
    percento = [uno["percento"] for uno in visti]
    assert percento == sorted(percento) and percento[-1] > 50 and percento[-1] <= 99
    cose = {uno["cosa"] for uno in visti}
    assert "Rileggo e controllo il database" in cose
    assert any(cosa.startswith("Rileggo e controllo la copia di riserva 1 di") for cosa in cose)
    assert avanzamento.come_va()["in_corso"] is False


def test_se_si_rompe_l_avanzamento_si_spegne(archivio, monkeypatch):
    accesso.chiudi(con_copia=False)

    def rotta(*_, **__):
        raise motore.Diversi("finto")

    monkeypatch.setattr(sempre.motore, "confronta", rotta)
    cassa = forziere.Forziere(archivio.dove)
    with pytest.raises(ErroreOfficina):
        cassa.accendi(PAROLA)
    assert not cassa.acceso
    assert avanzamento.come_va()["in_corso"] is False


def test_un_lavoro_lungo_si_vede_finche_gira():
    lavoro = lavori.Lavoro("la prova sul video", avvisa=True)
    breve = lavori.Lavoro("una cosa breve")
    basta = threading.Event()
    assert "la prova sul video" not in Programma._lavori_lunghi()
    for uno in (lavoro, breve):
        uno._filo = threading.Thread(target=basta.wait, daemon=True)
        uno._filo.start()
    try:
        assert "la prova sul video" in Programma._lavori_lunghi()
        assert "una cosa breve" not in Programma._lavori_lunghi()
    finally:
        basta.set()
        lavoro._filo.join(5)
        breve._filo.join(5)
    assert "la prova sul video" not in Programma._lavori_lunghi()


FINTO_PONTE = """
window.pywebview = { api: new Proxy({
    stato_del_programma: async () => ({ errore: "finto" }),
    accendi_il_forziere: () => new Promise((finisci) => { window.finisciLaPassword = finisci; }),
    come_va_la_password: async () => ({ in_corso: true, cosa: "Cifro il database",
                                        percento: 37, secondi: 60, mancano: 720 }),
}, { get: (cose, nome) => cose[nome] || (async () => ({})) }) };
window.dispatchEvent(new Event("pywebviewready"));
"""


def test_la_pagina_mostra_a_che_punto_e_la_password(
        archivio_pieno, cliente, navigatore):  # noqa: F811
    visto = {}

    def prova(pagina):
        pagina.evaluate("() => { location.hash = 'c6'; }")
        pagina.evaluate(FINTO_PONTE)
        pagina.wait_for_timeout(300)
        pagina.evaluate("""() => {
            const m = document.getElementById("modulo-forziere");
            for (let d = m.closest("details"); d; d = d.parentElement.closest("details")) d.open = true;
            m.querySelector("[name=su_carta]").checked = true;
            m.requestSubmit();
        }""")
        riquadro = pagina.locator("[data-password-avanza]")
        pagina.wait_for_function(
            "() => document.querySelector('[data-password-avanza]').open")
        visto["testo"] = riquadro.inner_text()
        visto["spento"] = pagina.locator("#modulo-forziere button[type=submit]").is_disabled()
        pagina.keyboard.press("Escape")
        pagina.keyboard.press("a")
        pagina.wait_for_timeout(200)
        visto["resta"] = riquadro.is_visible() and pagina.url.endswith("/impostazioni#c6")
        if FOTO:
            pagina.screenshot(path=FOTO)
        pagina.evaluate("() => window.finisciLaPassword({ errore: 'Aspetta che finisca.' })")
        pagina.wait_for_function(
            "() => !document.querySelector('[data-password-avanza]').open")
        visto["errore"] = pagina.locator("[data-errore-del-ponte]").inner_text()
        visto["riacceso"] = pagina.locator(
            "#modulo-forziere button[type=submit]").is_enabled()

    errori = _guarda(navigatore, cliente, "/impostazioni", prova)
    assert [errore for errore in errori if "404" not in errore] == []
    assert "Non chiudere il programma" in visto["testo"]
    assert "Cifro il database" in visto["testo"] and "37% · circa 12 min" in visto["testo"]
    assert visto["resta"]
    assert visto["spento"] and visto["riacceso"]
    assert visto["errore"] == "Aspetta che finisca."


def test_una_pagina_aperta_mentre_cifra_spiega_e_riprova_da_sola(archivio_pieno, cliente, monkeypatch):  # noqa: F811
    visti = []
    vera = motore.confronta
    pagina_vera = {"accept": "text/html"}

    def guarda(*argomenti, **altro):
        visti.append(cliente.get("/persone?a=1", headers=pagina_vera))
        visti.append(cliente.get("/api/in-corso", headers={"accept": "application/json"}))
        assert accesso._aperto is None
        return vera(*argomenti, **altro)

    monkeypatch.setattr(sempre.motore, "confronta", guarda)
    nome = archivio_pieno.dove.nome
    accesso.chiudi(con_copia=False)
    forziere.Forziere(archivio_pieno.dove).accendi(PAROLA)
    pagina, dati = visti[:2]
    assert pagina.status_code == dati.status_code == 503
    assert "Non chiudere il programma" in pagina.text and "controllo il database" in pagina.text
    assert pagina.headers["refresh"] == "3;url=/persone?a=1"
    assert "cifrando" in dati.json()["messaggio"]
    chiusa = cliente.get("/persone", headers=pagina_vera)
    assert chiusa.status_code == 503 and "chiuso" in chiusa.text
    accesso.apri(nome, password=PAROLA)
    assert cliente.get("/persone", headers=pagina_vera).status_code == 200


def test_legge_in_anticipo_solo_quello_che_sta_nella_ram(tmp_path):
    from officina.archivio import in_anticipo

    giga = 1024 ** 3
    uno, due, manca = tmp_path / "uno", tmp_path / "due", tmp_path / "manca"
    uno.write_bytes(b"a" * 1000)
    due.write_bytes(b"b" * 1000)
    assert in_anticipo._quote((uno, manca, due), 1500) == [(uno, 1000), (due, 500)]
    assert in_anticipo._quote((uno, due), 0) == []
    assert in_anticipo.quanto_ci_sta(None) == in_anticipo.quanto_ci_sta(giga) == 0
    assert in_anticipo.quanto_ci_sta(20 * giga) == 18 * giga


def test_la_lettura_in_anticipo_si_ferma_e_non_tiene_il_file(tmp_path, monkeypatch):
    from officina.archivio import in_anticipo

    monkeypatch.setattr(in_anticipo.ram, "libera", lambda: 2 ** 40)
    file = tmp_path / "uno"
    file.write_bytes(b"a" * 1000)
    with pytest.raises(ValueError), in_anticipo.leggi(file, tmp_path / "manca"):
        raise ValueError
    assert not [f for f in threading.enumerate() if f.name == "legge in anticipo"]
    file.unlink()
