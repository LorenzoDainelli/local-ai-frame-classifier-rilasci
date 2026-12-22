from __future__ import annotations

import re
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
FLUSSO = RADICE / ".github" / "workflows" / "versione-2.yml"


PILLOW = "GHSA-rr9w-vmjp-9cg9"
IL_SERVIZIO = re.compile(
    r"transformers[\s\"',\]\[]+serve\b|transformers[-.]cli\b|transformers\.commands")


def test_si_ammette_solo_la_falla_di_imagemath():
    righe = re.findall(r"pip_audit -r (\S+)(.*)", FLUSSO.read_text(encoding="utf-8"))
    ammesse = {file: re.findall(r"--ignore-vuln[ =](\S+)", resto) for file, resto in righe}
    assert ammesse == {"installatore/librerie-del-programma.txt": [PILLOW],
                       "installatore/librerie-di-recupera.txt": [],
                       "requirements-modelli.txt": [PILLOW],
                       '"$RUNNER_TEMP/miglioria.txt"': []}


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


def test_le_librerie_in_comune_hanno_lo_stesso_numero_nei_modelli_e_nel_miglioramento():
    from officina.programma import librerie

    modelli, miglioria = ({librerie._nome(r): r.replace(" ", "") for r in elenco} for elenco in (
        librerie.richieste_dei_modelli(), librerie.richieste_della_miglioria()))
    comuni = (set(modelli) & set(miglioria)) - set(librerie.A_PARTE)
    assert {"tqdm", "pyyaml", "colorama", "einops"} <= {nome.lower() for nome in comuni}
    assert {n: modelli[n] for n in comuni} == {n: miglioria[n] for n in comuni}
