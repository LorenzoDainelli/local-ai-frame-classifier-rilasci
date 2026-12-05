from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

COMUNE = Path(__file__).resolve().parents[1] / "officina/web/statici/js/comune.js"

PROVA = """
const tempi = [];
globalThis.setTimeout = (f, ms) => { tempi.push([f, ms]); return tempi.length; };
globalThis.clearTimeout = (n) => { tempi[n - 1][0] = null; };
const figli = [];
globalThis.document = {
  getElementById: (id) => figli.find((f) => f.id === id) || null,
  createElement: () => ({ style: {}, setAttribute() {},
    remove() { figli.splice(figli.indexOf(this), 1); } }),
  body: { append: (f) => figli.push(f) },
};
let libera;
globalThis.fetch = () => new Promise((r) => { libera = r; });
const { chiedi } = await import(process.argv[2]);
const lenta = chiedi("/x", { method: "POST" });
const [scatta, ms] = tempi[0];
scatta();
const durante = figli.length;
libera({ ok: true, json: async () => ({}) });
await lenta;
const veloce = chiedi("/y");
libera({ ok: true, json: async () => ({}) });
await veloce;
console.log(JSON.stringify({ ms, durante, dopo: figli.length, tempi: tempi.length }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="serve node")
def test_un_salvataggio_lento_lo_dice_dopo_un_secondo(tmp_path):
    copia = tmp_path / "comune.mjs"
    copia.write_text(COMUNE.read_text(encoding="utf-8"), encoding="utf-8")
    prova = tmp_path / "prova.mjs"
    prova.write_text(PROVA, encoding="utf-8")
    uscita = subprocess.run(["node", str(prova), copia.as_uri()], capture_output=True,
                            text=True, check=True, timeout=60).stdout
    assert uscita.strip() == '{"ms":1000,"durante":1,"dopo":0,"tempi":1}'
