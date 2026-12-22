from __future__ import annotations

import re
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
FLUSSO = RADICE / ".github" / "workflows" / "versione-2.yml"


def test_si_ammette_solo_la_falla_di_imagemath():
    ammesse = re.findall(r"--ignore-vuln[ =](\S+)", FLUSSO.read_text(encoding="utf-8"))
    assert ammesse == ["GHSA-rr9w-vmjp-9cg9"]


def test_il_programma_non_usa_imagemath():
    nome = "Image" + "Math"
    colpevoli = [str(file.relative_to(RADICE))
                 for cartella in ("officina", "installatore", "strumenti")
                 for file in (RADICE / cartella).rglob("*.py")
                 if nome in file.read_text(encoding="utf-8")]
    assert colpevoli == []
