from __future__ import annotations

from officina.archivio import accesso


def _versione(archivio) -> int:
    with archivio.lettura() as connessione:
        return connessione.execute("PRAGMA data_version").fetchone()[0]


def _scritto(archivio, chiave: str):
    with archivio.lettura() as connessione:
        riga = connessione.execute("SELECT valore FROM stato WHERE chiave = ?", (chiave,)).fetchone()
    return riga[0] if riga else None


def test_ricordare_l_ultimo_scatto_non_scrive_subito(archivio, monkeypatch):
    monkeypatch.setattr(archivio, "_sospesi_salvati_il", accesso.time.monotonic())
    prima = _versione(archivio)
    totale = archivio.connessione.total_changes
    archivio.ricorda_presto("ultimo_scatto", 7)
    archivio.ricorda_presto("ultimo_filtro", {"ordine": "data_giu"})
    assert archivio.connessione.total_changes == totale
    assert _versione(archivio) == prima
    assert archivio.stato("ultimo_scatto") == 7
    assert archivio.stato("ultimo_filtro") == {"ordine": "data_giu"}
    assert _scritto(archivio, "ultimo_scatto") is None


def test_i_ricordi_si_scrivono_alla_chiusura(archivio, monkeypatch):
    monkeypatch.setattr(archivio, "_sospesi_salvati_il", accesso.time.monotonic())
    archivio.ricorda_presto("ultimo_scatto", 11)
    archivio.salva_i_ricordi()
    assert _scritto(archivio, "ultimo_scatto") == "11"
    archivio.ricorda_presto("ultimo_scatto", 12)
    dove = archivio.dove
    accesso.chiudi(con_copia=False)
    riaperto = accesso.apri("finto")
    assert riaperto.dove.radice == dove.radice
    assert riaperto.stato("ultimo_scatto") == 12


def test_passato_un_minuto_si_scrivono_in_sottofondo(archivio, monkeypatch):
    monkeypatch.setattr(archivio, "_sospesi_salvati_il",
                        accesso.time.monotonic() - accesso.RICORDI_OGNI_SECONDI - 1)
    archivio.ricorda_presto("ultimo_scatto", 21)
    archivio._salva_sospesi.join(10)
    assert _scritto(archivio, "ultimo_scatto") == "21"
    totale = archivio.connessione.total_changes
    archivio.ricorda_presto("ultimo_scatto", 22)
    assert archivio.connessione.total_changes == totale
    assert archivio.stato("ultimo_scatto") == 22


def test_salvare_a_mano_vince_sul_ricordo_in_sospeso(archivio, monkeypatch):
    monkeypatch.setattr(archivio, "_sospesi_salvati_il", accesso.time.monotonic())
    archivio.ricorda_presto("ultimo_scatto", 3)
    archivio.salva_stato("ultimo_scatto", 4)
    assert archivio.stato("ultimo_scatto") == 4
