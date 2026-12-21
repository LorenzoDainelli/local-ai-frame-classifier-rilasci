from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "officina/web/statici/js/novita.js"

PROVA = """
const chiamate = [];
const ascoltatori = { velo: {}, documento: {} };
const rimossi = [];
const semplice = { querySelectorAll: () => [] };
const velo = {
  hidden: process.argv[3] === "chiuso", scrollTop: 0,
  querySelector: (s) => (s.includes("semplice") ? semplice : { focus() {} }),
  querySelectorAll: () => [],
  addEventListener: (tipo, f) => { ascoltatori.velo[tipo] = f; },
};
globalThis.Node = { TEXT_NODE: 3, ELEMENT_NODE: 1 };
globalThis.document = {
  getElementById: () => velo,
  body: { classList: { contains: () => true } },
  addEventListener: (tipo, f) => { ascoltatori.documento[tipo] = f; },
  querySelectorAll: () => [{ remove() { rimossi.push(1); } }],
};
globalThis.fetch = async (indirizzo, scelte) => { chiamate.push([indirizzo, scelte.method]); return { ok: true }; };
await import(process.argv[2] + "?" + process.argv[4]);
const dentro = { closest: () => null };
const sulTasto = (parte) => ({ closest: (s) => (s.includes(parte) ? {} : null) });
const gesto = process.argv[4];
const aperto = !velo.hidden;
if (gesto === "ho-capito") ascoltatori.velo.click({ target: sulTasto("data-ho-capito") });
if (gesto === "x") ascoltatori.velo.click({ target: sulTasto("data-chiudi") });
if (gesto === "fuori") ascoltatori.velo.click({ target: velo });
if (gesto === "esc") ascoltatori.documento.keydown({ key: "Escape" });
if (gesto === "dentro") ascoltatori.velo.click({ target: dentro });
if (gesto === "due-volte") {
  ascoltatori.velo.click({ target: velo });
  ascoltatori.documento.keydown({ key: "Escape" });
}
await new Promise((r) => setTimeout(r, 10));
console.log(JSON.stringify({ aperto, hidden: velo.hidden, chiamate, tolti: rimossi.length }));
"""


def _gira(tmp_path, gesto: str, stato: str = "aperto") -> dict:
    copia = tmp_path / f"novita-{gesto}.mjs"
    copia.write_text(SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
    prova = tmp_path / "prova.mjs"
    prova.write_text(PROVA, encoding="utf-8")
    uscita = subprocess.run(["node", str(prova), copia.as_uri(), stato, gesto],
                            capture_output=True, text=True, check=True, timeout=60).stdout
    return json.loads(uscita)


@pytest.mark.skipif(shutil.which("node") is None, reason="serve node")
@pytest.mark.parametrize("gesto", ["ho-capito", "x", "fuori", "esc"])
def test_ogni_modo_di_chiudere_il_riquadro_lo_segna_letto(tmp_path, gesto):
    visto = _gira(tmp_path, gesto)
    assert visto["aperto"] and visto["hidden"] is True
    assert visto["chiamate"] == [["/api/novita/lette", "POST"]]
    assert visto["tolti"] >= 1


@pytest.mark.skipif(shutil.which("node") is None, reason="serve node")
def test_un_clic_dentro_il_foglio_non_chiude_e_non_segna(tmp_path):
    visto = _gira(tmp_path, "dentro")
    assert visto["hidden"] is False and visto["chiamate"] == []


@pytest.mark.skipif(shutil.which("node") is None, reason="serve node")
def test_chiuso_in_due_modi_si_segna_una_volta_sola(tmp_path):
    visto = _gira(tmp_path, "due-volte")
    assert visto["chiamate"] == [["/api/novita/lette", "POST"]]


@pytest.mark.skipif(shutil.which("node") is None, reason="serve node")
def test_il_riquadro_nascosto_non_segna_niente_con_esc(tmp_path):
    visto = _gira(tmp_path, "esc", "chiuso")
    assert visto["chiamate"] == []
