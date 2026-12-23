from __future__ import annotations

from officina.misura import rapporto as resoconto


def _righe(massimo, media):
    return {"righe": [
        {"inquadratura": "intera", "azzecca": 0.9},
        {"inquadratura": "caselle · massimo", "azzecca": massimo},
        {"inquadratura": "caselle · media", "azzecca": media},
    ]}


def test_vince_chi_sbaglia_meno():
    assert resoconto.modo_vincente(_righe(0.8, 0.7)) == "massimo"
    assert resoconto.modo_vincente(_righe(0.6, 0.75)) == "media"


def test_il_pareggio_non_cambia_niente():
    assert resoconto.modo_vincente(_righe(0.705, 0.70)) is None
    assert resoconto.modo_vincente({"righe": []}) is None
    assert resoconto.modo_vincente({}) is None
