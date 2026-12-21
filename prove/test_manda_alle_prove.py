from __future__ import annotations

import re
from pathlib import Path

CASA = Path(__file__).resolve().parent.parent


def test_istruzioni_e_appunti_non_vanno_nel_deposito_pubblico():
    testo = (CASA / "strumenti" / "manda_alle_prove.sh").read_text(encoding="utf-8")
    fuori = re.search(r"^FUORI=\((.*)\)$", testo, re.MULTILINE).group(1).split()
    for via in ("CLAUDE.md", "AIUTANTI.md", "appunti", "sviluppo", ".claude", "iphone"):
        assert via in fuori
