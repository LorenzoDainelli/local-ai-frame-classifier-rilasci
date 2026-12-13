from __future__ import annotations

import types

from officina.miglioria import catena, resoconto
from prove.test_miglioria_kandinsky_ripiego import _lavoro, finti

__all__ = ["finti"]


def test_la_foto_racconta_le_sue_fasi_in_ordine(tmp_path, finti):
    raccontate: list[str] = []
    catena.esegui(_lavoro(tmp_path), racconta=lambda m: raccontate.append(m["dentro"]["fase"]))
    assert raccontate == ["apro_la_foto", "apro_il_motore", "motore", "motore_finito",
                          "rifinisco", "salvo"]


def test_la_memoria_della_scheda_si_legge_se_c_e(monkeypatch):
    cuda = types.SimpleNamespace(is_available=lambda: True,
                                 mem_get_info=lambda: (3 << 30, 12 << 30),
                                 memory_reserved=lambda: 1 << 30)
    monkeypatch.setitem(__import__("sys").modules, "torch", types.SimpleNamespace(cuda=cuda))
    assert catena.scheda_ora() == {"scheda_libera_mb": 3072, "scheda_totale_mb": 12288,
                                   "scheda_nostra_mb": 1024}


def test_senza_scheda_niente_numeri(monkeypatch):
    monkeypatch.delitem(__import__("sys").modules, "torch", raising=False)
    assert catena.scheda_ora() == {}


def test_i_dettagli_dicono_la_fase_e_da_quanto():
    assert resoconto.fase_a_parole(None) == "Adesso: niente"
    riga = resoconto.fase_a_parole({"nome": "motore", "secondi": 12.5,
                                    "numeri": {"scheda_libera_mb": 4000}})
    assert riga == "Adesso: motore da 12.5 s · scheda_libera_mb 4000"


def test_il_miglioratore_segna_la_fase_che_arriva_dal_motore(tmp_path):
    from officina.miglioria import lavoro

    chi = lavoro.Miglioratore.__new__(lavoro.Miglioratore)
    chi.fase = {}
    chi._voce = {}
    chi._al_dentro({"fase": "motore", "scheda_libera_mb": 900, "scheda_totale_mb": 12288})
    sta = chi.come_sta()
    assert sta["nome"] == "motore" and sta["secondi"] >= 0
    assert sta["numeri"] == {"scheda_libera_mb": 900, "scheda_totale_mb": 12288}
    assert chi._voce == {"scheda_libera_mb": 900, "scheda_totale_mb": 12288}
