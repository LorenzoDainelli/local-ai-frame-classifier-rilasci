from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "officina" / "web"
SCRIVE = re.compile(r"navigator\.clipboard\.write")


def test_negli_appunti_scrive_solo_appunti_js():
    fuori = [str(file.relative_to(WEB)) for file in sorted(WEB.rglob("*"))
             if file.suffix in {".js", ".html"} and file.name != "appunti.js"
             and SCRIVE.search(file.read_text(encoding="utf-8"))]
    assert fuori == []


def test_i_tasti_copia_usano_la_stessa_funzione():
    usano = {str(file.relative_to(WEB)) for file in WEB.rglob("*")
             if file.suffix in {".js", ".html"} and "copiaDalTasto(" in file.read_text(encoding="utf-8")}
    assert {"statici/js/tempi.js", "statici/js/fuori.js",
            "statici/js/travaso.js", "statici/js/sagoma.js", "templates/chiavi.html",
            "templates/perche-mancano.html", "templates/intelligenza.html",
            "templates/_stato_misura_coda.html", "templates/gara_motori.html"} <= usano
    miglioramento = (WEB / "statici/js/miglioramento.js").read_text(encoding="utf-8")
    assert "copiaNegliAppunti(" in miglioramento and "seleziona(" in miglioramento
