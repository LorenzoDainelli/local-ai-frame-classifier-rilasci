from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from officina.programma import aggiornamenti, aggiornarsi, carta, firma
from officina.schermo import collega

RADICE = Path(__file__).resolve().parent.parent
AVVISI = RADICE / "officina" / "web" / "statici" / "js" / "avvisi_windows.js"
MOVIMENTI = RADICE / "officina" / "web" / "statici" / "js" / "movimenti.js"


class _Orologio:

    def __init__(self):
        self.adesso = 1000.0

    def __call__(self):
        return self.adesso


def test_si_bussa_a_ogni_computer_sempre_piu_di_rado_e_si_ricomincia_appena_ritrovato():
    orologio = _Orologio()
    diradatore = collega.Diradatore(orologio=orologio)
    permessi = []
    for _secondo in range(400):
        if diradatore.si_puo():
            permessi.append(orologio.adesso - 1000.0)
        orologio.adesso += 1.0
    assert permessi == [0, 8, 24, 56, 116, 176, 236, 296, 356]
    assert diradatore.fatte == len(permessi)
    diradatore.ritrovato()
    assert diradatore.si_puo() is True
    orologio.adesso += collega.BUSSATE_PRIMA - 1
    assert diradatore.si_puo() is False


def test_in_tre_minuti_e_mezzo_di_fisso_spento_si_bussa_sei_volte_invece_di_centocinque():
    orologio = _Orologio()
    diradatore = collega.Diradatore(orologio=orologio)
    secondi = collega.SCELTA_DOPO
    prima = int(secondi // collega.ATTESA_TRA_I_TENTATIVI)
    dopo = 0
    while orologio.adesso - 1000.0 < secondi:
        dopo += diradatore.si_puo()
        orologio.adesso += collega.ATTESA_TRA_I_TENTATIVI
    assert prima == 105
    assert dopo == 6


@pytest.fixture
def rete_finta(monkeypatch):
    stato = {"udp": {}, "bussate": 0, "com_e": []}

    def com_e(indirizzo, porta, impronta=None):
        stato["com_e"].append((indirizzo, porta))
        raise collega.NoDalFisso(collega.NON_RAGGIUNGO)

    def bussa_a_tutti(mio):
        stato["bussate"] += 1
        return {}

    monkeypatch.setattr(collega, "_chiedi_in_giro", lambda secondi: dict(stato["udp"]))
    monkeypatch.setattr(collega, "_bussa_a_tutti", bussa_a_tutti)
    monkeypatch.setattr(collega, "com_e", com_e)
    monkeypatch.setattr(collega.rete_di_casa, "indirizzi_di_casa", list)
    monkeypatch.setattr(collega.carta, "aggiorna", lambda **_: {})
    orologio = _Orologio()
    monkeypatch.setattr(collega, "bussate", collega.Diradatore(orologio=orologio))
    stato["orologio"] = orologio
    return stato


def _fisso() -> collega.Fisso:
    return collega.Fisso("Il fisso", "192.168.1.10", 47613, "a" * 64, "pem")


def test_quando_il_fisso_non_risponde_la_domanda_veloce_si_fa_sempre_ma_si_bussa_di_rado(rete_finta):
    for _volta in range(4):
        with pytest.raises(collega.NoDalFisso):
            collega.ritrova(_fisso())
        rete_finta["orologio"].adesso += collega.ATTESA_TRA_I_TENTATIVI
    assert len(rete_finta["com_e"]) == 4
    assert rete_finta["bussate"] == 1
    with pytest.raises(collega.NoDalFisso):
        collega.ritrova(_fisso())
    assert rete_finta["bussate"] == 2


def test_un_fisso_che_ha_cambiato_indirizzo_si_ritrova_subito_anche_quando_non_si_bussa(rete_finta):
    with pytest.raises(collega.NoDalFisso):
        collega.ritrova(_fisso())
    rete_finta["udp"] = {"a" * 64: {"nome": "Il fisso", "indirizzo": "192.168.1.77",
                                    "porta": 47613, "impronta": "a" * 64}}
    rete_finta["orologio"].adesso += 1.0
    ritrovato = collega.ritrova(_fisso())
    assert ritrovato.indirizzo == "192.168.1.77"
    assert rete_finta["bussate"] == 1
    assert collega.bussate.si_puo() is True


def test_cercare_il_fisso_dalla_finestra_bussa_sempre(rete_finta):
    collega.cerca()
    collega.cerca()
    assert rete_finta["bussate"] == 2


@pytest.fixture
def casa(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICINA_CASA_PROGRAMMA", str(tmp_path / "casa"))
    monkeypatch.setattr(firma, "e_firmato", lambda *argomenti: True)
    monkeypatch.setattr(aggiornamenti, "_gia_controllati", {})
    return tmp_path / "casa"


def _scaricato(contenuto: bytes) -> Path:
    cartella = carta.cartella_scaricati()
    cartella.mkdir(parents=True, exist_ok=True)
    nome = "local-ai-frame-classifier-2.0.0-beta.9.exe"
    file = cartella / nome
    file.write_bytes(contenuto)
    rilascio = aggiornamenti.Rilascio(
        versione="2.0.0-beta.9", indirizzo="https://github.com/x/i.exe", nome_file=nome,
        peso=len(contenuto), sha256=hashlib.sha256(contenuto).hexdigest(), note="",
        pubblicato="", firma="firmato")
    carta.aggiorna(aggiornamento_scaricato={**rilascio.come_dati(), "file": str(file)})
    return file


def _conta_le_letture(monkeypatch) -> list:
    letture = []
    vera = aggiornamenti._impronta_del_file

    def contata(file):
        letture.append(file)
        return vera(file)

    monkeypatch.setattr(aggiornamenti, "_impronta_del_file", contata)
    return letture


def test_il_controllo_ogni_cinque_minuti_non_rilegge_l_installatore(casa, monkeypatch):
    file = _scaricato(b"installatore" * 1000)
    letture = _conta_le_letture(monkeypatch)
    for _volta in range(12):
        assert aggiornamenti.ancora_pronto(attuale="2.0.0-beta.1")[1] == file
    assert len(letture) == 1


def test_un_installatore_cambiato_si_rilegge_e_si_scarta(casa, monkeypatch):
    file = _scaricato(b"installatore" * 1000)
    letture = _conta_le_letture(monkeypatch)
    assert aggiornamenti.ancora_pronto(attuale="2.0.0-beta.1") is not None
    file.write_bytes(b"rovinato" * 1000)
    assert aggiornamenti.ancora_pronto(attuale="2.0.0-beta.1") is None
    assert len(letture) == 2
    assert not file.exists()


def test_prima_di_installare_l_impronta_si_rifa_sempre_per_intero(casa, monkeypatch):
    _scaricato(b"installatore" * 1000)
    letture = _conta_le_letture(monkeypatch)
    assert aggiornamenti.ancora_pronto(attuale="2.0.0-beta.1") is not None
    assert aggiornamenti.pronto_da_installare(attuale="2.0.0-beta.1") is not None
    assert aggiornamenti.pronto_da_installare(attuale="2.0.0-beta.1") is not None
    assert len(letture) == 3


def test_uno_scaricato_appena_controllato_non_si_rilegge(casa, monkeypatch):
    contenuto = b"installatore" * 1000
    rilascio = aggiornamenti.Rilascio(
        versione="2.0.0-beta.9", indirizzo="https://github.com/x/i.exe",
        nome_file="local-ai-frame-classifier-2.0.0-beta.9.exe", peso=len(contenuto),
        sha256=hashlib.sha256(contenuto).hexdigest(), note="", pubblicato="", firma="firmato")

    class Risposta:
        status = 200

        def __init__(self):
            self.headers = {"Content-Length": str(len(contenuto))}
            self.resto = contenuto

        def read(self, quanto):
            pezzo, self.resto = self.resto[:quanto], self.resto[quanto:]
            return pezzo

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    aggiornamenti.scarica(rilascio, apri=lambda *a, **k: Risposta())
    letture = _conta_le_letture(monkeypatch)
    assert aggiornamenti.ancora_pronto(attuale="2.0.0-beta.1") is not None
    assert letture == []


def test_l_esito_del_controllo_si_scrive_solo_quando_cambia(monkeypatch):
    scritto: dict = {}
    scritture = []
    monkeypatch.setattr(carta, "leggi", lambda: dict(scritto))

    def aggiorna(**cose):
        scritture.append(cose)
        scritto.update(cose)

    monkeypatch.setattr(carta, "aggiorna", aggiorna)
    for _volta in range(5):
        assert aggiornamenti.cerca(chiedi=lambda indirizzo: None) is None
    assert len(scritture) == 1
    assert aggiornamenti.cerca(chiedi=lambda indirizzo: b"[]", canale="beta",
                               attuale="2.0.0-beta.1") is None
    assert len(scritture) == 2


def test_il_consumo_si_dice_in_numeri_da_copiare():
    prima = (100.0, 10.0, 0, 0, 3)
    dopo = (160.0, 22.0, 6 * 2 ** 20, 3 * 2 ** 20, 3)
    testo = collega.consumo_a_parole(prima, dopo, 16)
    assert testo == ("processore 1.2% di tutto (20.0% di un nucleo) · letti 6.0 MB al minuto"
                     " · scritti 3.0 MB al minuto")
    assert collega.consumo_a_parole(None, dopo, 16) is None
    assert collega.consumo_a_parole(dopo, dopo, 16) is None


def test_i_dettagli_del_portatile_dicono_consumo_e_controlli_al_minuto(monkeypatch):
    misure = iter([(0.0, 0.0, 0, 0, 2), (120.0, 12.0, 2 ** 20, 2 ** 20, 2),
                   (180.0, 18.0, 2 ** 20, 2 ** 20, 2)])
    monkeypatch.setattr(collega, "misura_del_consumo", lambda: next(misure))
    ponte = collega.Ponte(_fisso(), "sessione")
    ponte._nato -= 120
    for _volta in range(24):
        ponte._segna_l_attesa("GET /api/in-corso", 0.01)
    testo = ponte.tempi()
    assert "Consumo del portatile" in testo
    assert "dall'inizio: processore" in testo
    assert "richieste al fisso al minuto: 12.0 dall'inizio" in testo
    assert "GET /api/in-corso: 12.0 al minuto" in testo
    assert f"controlli degli aggiornamenti al minuto: {60 / aggiornarsi.OGNI_QUANTO_CONTROLLO:.1f}" in testo
    secondo = ponte.tempi()
    assert "dall'ultima copia (60 s)" in secondo


def test_senza_misura_i_dettagli_lo_dicono(monkeypatch):
    monkeypatch.setattr(collega, "misura_del_consumo", lambda: None)
    testo = collega.Ponte(_fisso(), "sessione").tempi()
    assert "consumo: non misurabile qui" in testo


PROVA_AVVISI = """
const scritture = [];
const giri = [];
const memoria = {};
globalThis.localStorage = {
    getItem: (chiave) => (chiave in memoria ? memoria[chiave] : null),
    setItem: (chiave, valore) => { scritture.push(valore); memoria[chiave] = valore; },
};
globalThis.document = { hasFocus: () => true, prerendering: false, addEventListener: () => {} };
let ultimo = 7;
globalThis.fetch = async (indirizzo) => ({
    ok: true,
    json: async () => indirizzo.startsWith("/api/avvisi")
        ? { giro: "g1", ultimo, avvisi: [] }
        : { lavori: [] },
});
globalThis.window = globalThis;
window.addEventListener = () => {};
window.pywebview = { api: { avvisa: async () => true, avanzamento: async () => true } };
globalThis.setInterval = (funzione) => { giri.push(funzione); return 1; };
const fs = await import("node:fs");
(0, eval)(fs.readFileSync(process.argv[process.argv.length - 1], "utf8"));
const aspetta = () => new Promise((fatto) => setTimeout(fatto, 5));
await aspetta();
for (let volta = 0; volta < 10; volta++) { await giri[0](); }
const senza = scritture.length;
ultimo = 8;
await giri[0]();
await giri[0]();
console.log(JSON.stringify({ senza, dopo: scritture.length }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="serve node")
def test_gli_avvisi_scrivono_nella_memoria_della_finestra_solo_quando_cambia():
    fatto = subprocess.run(["node", "--input-type=module", "-", str(AVVISI)], input=PROVA_AVVISI,
                           capture_output=True, text=True, timeout=60, env={**os.environ},
                           check=False)
    assert fatto.returncode == 0, fatto.stderr
    conti = json.loads(fatto.stdout.strip().splitlines()[-1])
    assert conti == {"senza": 1, "dopo": 2}


PROVA_FOTINA = """
let ora = 0;
const fotogrammi = [];
const sveglie = [];
const ascolti = {};
const fintoNodo = () => ({ setAttribute() {}, dataset: { o: "70" } });
const svg = {
    ascolti: {},
    closest() { return null; },
    addEventListener(nome, f) { this.ascolti[nome] = f; },
    querySelector() { return fintoNodo(); },
    querySelectorAll() { return [fintoNodo(), fintoNodo()]; },
};
globalThis.window = globalThis;
window.addEventListener = (nome, f) => { ascolti["w:" + nome] = f; };
globalThis.document = {
    documentElement: {}, body: { classList: { contains: () => false } }, readyState: "complete", hidden: false,
    hasFocus: () => true,
    addEventListener: (nome, f) => { ascolti["d:" + nome] = f; },
    querySelector: () => null,
    getElementById: () => null,
    querySelectorAll: (sel) => (sel === ".iconcina" ? [svg] : []),
};
globalThis.CSS = { supports: () => true };
globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
globalThis.performance = { now: () => ora };
globalThis.requestAnimationFrame = (f) => { fotogrammi.push(f); return fotogrammi.length; };
globalThis.setTimeout = (f, ms) => { sveglie.push({ f, quando: ora + ms }); return sveglie.length; };
globalThis.clearTimeout = () => {};
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.sessionStorage = globalThis.localStorage;
const percorso = process.argv[process.argv.length - 1];
await import(percorso);
let disegni = 0;
function avanza(fino) {
    while (ora < fino) {
        if (fotogrammi.length) {
            ora += 1000 / 120;
            const f = fotogrammi.shift();
            disegni++;
            f(ora);
            continue;
        }
        const prossima = sveglie.filter((s) => s.f).sort((a, b) => a.quando - b.quando)[0];
        if (!prossima || prossima.quando > fino) { ora = fino; break; }
        ora = Math.max(ora, prossima.quando);
        const f = prossima.f;
        prossima.f = null;
        f();
    }
}
avanza(45000);
const primi = disegni;
avanza(60000);
const inUnMinuto = disegni;
const dopoIlCopione = inUnMinuto - primi;
disegni = 0;
document.hidden = true;
avanza(120000);
const nascosta = disegni;
document.hidden = false;
(ascolti["d:visibilitychange"] || (() => {}))();
disegni = 0;
svg.ascolti.pointerenter();
avanza(121000);
const sopra = disegni;
console.log(JSON.stringify({ inUnMinuto, dopoIlCopione, nascosta, sopra }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="serve node")
def test_la_fotina_della_barra_si_ridisegna_solo_quando_si_muove():
    fatto = subprocess.run(["node", "--input-type=module", "-", MOVIMENTI.as_uri()], input=PROVA_FOTINA,
                           capture_output=True, text=True, timeout=60, env={**os.environ},
                           check=False)
    assert fatto.returncode == 0, fatto.stderr
    conti = json.loads(fatto.stdout.strip().splitlines()[-1])
    assert conti["inUnMinuto"] <= 60 * 120 // 2
    assert conti["dopoIlCopione"] > 0
    assert conti["nascosta"] <= 1
    assert conti["sopra"] >= 60
