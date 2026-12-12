from __future__ import annotations

from officina.modello import nodi
from officina.programma import peso_archivio


def test_il_peso_dell_archivio_dice_tabelle_e_copie_senza_nomi(archivio):
    with archivio.scrittura() as connessione:
        nodi.crea(connessione, "nome_privato_del_nodo")
    archivio.copia_adesso("prova")
    archivio.copia_adesso("prova")
    testo = peso_archivio.resoconto(archivio)
    assert "Database: GB" in testo
    assert "libere" in testo
    assert "nodi · 1 · " in testo
    assert "Copie di riserva: 2 · in tutto GB" in testo
    assert "prova 2" in testo
    assert "nome_privato_del_nodo" not in testo
