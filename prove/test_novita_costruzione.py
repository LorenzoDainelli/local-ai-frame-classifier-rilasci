from __future__ import annotations

import importlib.util
import json
from pathlib import Path

CASA = Path(__file__).resolve().parent.parent
PERCORSO = "officina/programma/novita.json"


def _carica(nome: str, percorso: Path):
    spec = importlib.util.spec_from_file_location(nome, percorso)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


prepara = _carica("prepara_per_le_novita", CASA / "installatore" / "prepara.py")
guardia = _carica("novita_guardia", CASA / "strumenti" / "novita_guardia.py")


def _voci(*numeri, versione_ultima="2.0.0-beta.1") -> str:
    voci = [{"numero": n, "versione": f"2.0.0-beta.{n}", "data": "1 gennaio", "titolo": "t",
             "semplice": [["spunta", "x"]], "tecnico": ["y"]} for n in numeri]
    voci[-1]["versione"] = versione_ultima
    return json.dumps(voci, indent=2, ensure_ascii=False) + "\n"


def _scrivi(cartella: Path, testo: str) -> Path:
    file = cartella / "novita.json"
    file.write_text(testo, encoding="utf-8")
    return file


def test_la_versione_in_costruzione_va_solo_nella_copia(tmp_path):
    originale = CASA / PERCORSO
    prima = originale.read_text(encoding="utf-8")
    copia = tmp_path / "app"
    prepara.copia_il_programma(copia, "2.0.0-beta.999", "beta", "abc")
    pacchetto = json.loads((copia / PERCORSO).read_text(encoding="utf-8"))
    assert all(voce["versione"] for voce in pacchetto)
    assert sum(voce["versione"] == "2.0.0-beta.999" for voce in pacchetto) == 1
    assert originale.read_text(encoding="utf-8") == prima


def test_le_voci_con_versione_non_si_toccano(tmp_path):
    file = tmp_path / "novita.json"
    voci = json.loads(_voci(1, 2, 3))
    voci[2]["versione"] = None
    file.write_text(json.dumps(voci, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    assert prepara.metti_la_versione_nelle_novita(file, "2.0.0-beta.7") == 1
    dopo = json.loads(file.read_text(encoding="utf-8"))
    assert [v["versione"] for v in dopo] == ["2.0.0-beta.1", "2.0.0-beta.2", "2.0.0-beta.7"]
    assert prepara.metti_la_versione_nelle_novita(file, "2.0.0-beta.8") == 0
    assert json.loads(file.read_text(encoding="utf-8")) == dopo


def test_la_novita_vera_e_scritta_come_la_riscrive_la_costruzione(tmp_path):
    testo = (CASA / PERCORSO).read_text(encoding="utf-8")
    copia = tmp_path / "novita.json"
    copia.write_text(testo, encoding="utf-8")
    prepara.metti_la_versione_nelle_novita(copia, "2.0.0-beta.5")
    ripristinato = json.loads(copia.read_text(encoding="utf-8"))
    for voce in ripristinato:
        if voce["versione"] == "2.0.0-beta.5":
            voce["versione"] = None
    assert json.dumps(ripristinato, indent=2, ensure_ascii=False) + "\n" == testo


def test_se_l_ultimo_rilascio_non_ha_il_segno_la_guardia_passa(tmp_path):
    a_posto, righe = guardia.controlla(_scrivi(tmp_path, _voci(1, 2)), "note senza segno")
    assert a_posto and "voce 2" in righe[0]


def test_con_la_voce_nuova_la_guardia_passa(tmp_path):
    a_posto, _ = guardia.controlla(_scrivi(tmp_path, _voci(1, 2, 3)), "testo\n<!-- novita 2 -->\n")
    assert a_posto


def test_senza_la_voce_nuova_la_guardia_ferma_con_un_messaggio_chiaro(tmp_path, capsys):
    file = _scrivi(tmp_path, _voci(1, 2))
    note = tmp_path / "note.txt"
    note.write_text("testo\n<!-- novita 2 -->\n", encoding="utf-8")
    a_posto, righe = guardia.controlla(file, note.read_text(encoding="utf-8"))
    assert not a_posto and guardia.MANCA in righe[0] and "voce 3" in righe[0]
    assert guardia.principale(["--file", str(file), "--note-dell-ultimo", str(note)]) == 1
    assert guardia.MANCA in capsys.readouterr().err


def test_conta_l_ultimo_segno_delle_note(tmp_path):
    note = "<!-- novita 1 -->\naltro\n<!-- novita 5 -->"
    assert guardia.numero_pubblicato(note) == 5
    assert guardia.controlla(_scrivi(tmp_path, _voci(1, 5)), note)[0] is False


def test_il_segno_scritto_si_rilegge(tmp_path, capsys):
    file = _scrivi(tmp_path, _voci(1, 7))
    assert guardia.principale(["--file", str(file), "--segno"]) == 0
    assert guardia.numero_pubblicato(capsys.readouterr().out) == 7


def test_un_file_rotto_si_dice_senza_traccia(tmp_path, capsys):
    file = _scrivi(tmp_path, "non è json")
    assert guardia.principale(["--file", str(file)]) == 1
    assert "non si legge" in capsys.readouterr().err


def test_il_repository_di_adesso_ha_novita_leggibili_e_ordinate():
    testo = (CASA / PERCORSO).read_text(encoding="utf-8")
    assert guardia.numero_piu_alto(testo) == max(v["numero"] for v in json.loads(testo))


def test_il_flusso_chiama_la_guardia_solo_quando_pubblica():
    flusso = (CASA / ".github" / "workflows" / "versione-2.yml").read_text(encoding="utf-8")
    passo = flusso.index("Controlla che ci sia la voce delle novità")
    resto = flusso[passo:passo + 1200]
    assert "github.event_name == 'push' || inputs.pubblica == 'si'" in resto
    assert "strumenti/novita_guardia.py --note-dell-ultimo" in resto
    assert "novita_guardia.py --segno >> note-pubbliche.md" in flusso
    assert passo < flusso.index("Prepara Python, librerie e programma")
