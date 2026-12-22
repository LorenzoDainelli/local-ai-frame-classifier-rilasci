from __future__ import annotations

import re
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
FLUSSO = RADICE / ".github" / "workflows" / "versione-2.yml"


PILLOW = "GHSA-rr9w-vmjp-9cg9"
TRANSFORMERS = "GHSA-p9cj-vqc4-6qf6"
IL_SERVIZIO = re.compile(
    r"transformers[\s\"',\]\[]+serve\b|transformers[-.]cli\b|transformers\.commands")


def test_si_ammettono_solo_la_falla_di_imagemath_e_quella_del_servizio_di_transformers():
    righe = re.findall(r"pip_audit -r (\S+)(.*)", FLUSSO.read_text(encoding="utf-8"))
    ammesse = {file: re.findall(r"--ignore-vuln[ =](\S+)", resto) for file, resto in righe}
    assert ammesse == {"installatore/librerie-del-programma.txt": [PILLOW],
                       "installatore/librerie-di-recupera.txt": [],
                       "requirements-modelli.txt": [PILLOW, TRANSFORMERS]}


def test_il_programma_non_accende_il_servizio_di_transformers():
    for usato in ("transformers serve", '"transformers", "serve"', "transformers-cli",
                  "from transformers.cli import x"):
        assert IL_SERVIZIO.search(usato), usato
    colpevoli = [str(file.relative_to(RADICE))
                 for cartella in ("officina", "installatore", "strumenti")
                 for file in (RADICE / cartella).rglob("*.py")
                 if IL_SERVIZIO.search(file.read_text(encoding="utf-8"))]
    assert colpevoli == []


def test_il_programma_non_usa_imagemath():
    nome = "Image" + "Math"
    colpevoli = [str(file.relative_to(RADICE))
                 for cartella in ("officina", "installatore", "strumenti")
                 for file in (RADICE / cartella).rglob("*.py")
                 if nome in file.read_text(encoding="utf-8")]
    assert colpevoli == []
