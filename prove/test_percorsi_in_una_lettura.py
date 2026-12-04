from officina.archivio.database import adesso, inserisci
from officina.modello import nodi


def _nodo(connessione, nome, genitore=None):
    return inserisci(connessione,
                     "INSERT INTO nodi (nome, genitore_id, creato_il) VALUES (?, ?, ?)",
                     nome, genitore, adesso())


def test_tutti_i_percorsi_uguali_a_uno_per_uno(archivio):
    with archivio.scrittura() as connessione:
        casa = _nodo(connessione, "Casa")
        cucina = _nodo(connessione, "Cucina", casa)
        forno = _nodo(connessione, "Forno", cucina)
        _nodo(connessione, "Mare")
        _nodo(connessione, "Teglia", forno)
    connessione = archivio.connessione
    tutti = nodi.tutti_i_percorsi(connessione)
    righe = connessione.execute("SELECT id FROM nodi").fetchall()
    assert len(tutti) == len(righe)
    for (nodo_id,) in righe:
        assert tutti[nodo_id] == nodi.percorso(connessione, nodo_id)
    assert tutti[forno] == nodi.SEPARATORE.join(["Casa", "Cucina", "Forno"])


def test_percorso_di_un_nodo_che_non_c_e(archivio):
    assert nodi.percorso(archivio.connessione, 999999) == ""
