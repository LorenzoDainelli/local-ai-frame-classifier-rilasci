from __future__ import annotations

import re
from pathlib import Path

SAGOMA = Path(__file__).resolve().parents[1] / "officina" / "web" / "statici" / "js" / "sagoma.js"


def test_ogni_maschera_caricata_perde_il_fondo_nero():
    testo = SAGOMA.read_text(encoding="utf-8")
    righe = [r for r in testo.splitlines() if "await carica(" in r and "maschera" in r.lower()]
    assert righe
    for riga in righe:
        assert re.search(r"soloIlBianco\(\s*await carica\(", riga), riga


def test_la_sagoma_della_foto_riaperta_passa_da_solo_il_bianco():
    testo = SAGOMA.read_text(encoding="utf-8")
    assert "soloIlBianco(await carica(`/api/sagome/${sagoma.id}/maschera" in testo
