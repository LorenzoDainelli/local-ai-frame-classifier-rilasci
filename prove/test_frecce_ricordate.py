from officina.modello import scatti
from officina.modello.scatti import Filtro


def test_le_frecce_ricordate_danno_gli_stessi_vicini_e_si_aggiornano(archivio_pieno):
    filtro = Filtro(ordine="casuale")
    with archivio_pieno.lettura() as connessione:
        numeri = scatti.soli_numeri(connessione, filtro)
        for indice, numero in enumerate(numeri):
            vicini = scatti.vicini(connessione, filtro, numero)
            assert vicini["posizione"] == indice + 1
            assert vicini["totale"] == len(numeri)
            assert vicini["prima"] == (numeri[indice - 1] if indice else None)
            assert vicini["dopo"] == (numeri[indice + 1] if indice + 1 < len(numeri) else None)
    tolto = numeri[0]
    with archivio_pieno.scrittura() as connessione:
        connessione.execute("UPDATE scatti SET evidenziato = 1 WHERE id = ?", (tolto,))
    filtro = Filtro(ordine="casuale", senza_evidenziati=True)
    with archivio_pieno.lettura() as connessione:
        rimasti = scatti.soli_numeri(connessione, filtro)
        assert tolto not in rimasti
        vicini = scatti.vicini(connessione, filtro, rimasti[0])
        assert vicini["totale"] == len(rimasti)
        fuori = scatti.vicini(connessione, filtro, tolto)
        assert fuori["posizione"] is None
        assert fuori["totale"] == len(rimasti)
    with archivio_pieno.scrittura() as connessione:
        connessione.execute("UPDATE scatti SET evidenziato = 0 WHERE id = ?", (tolto,))


def test_la_pagina_della_galleria_con_una_sola_unione(archivio_pieno):
    with archivio_pieno.lettura() as connessione:
        righe = scatti.pagina(connessione, Filtro(), 0, 500)
        for riga in righe:
            attesa = connessione.execute(
                "SELECT id, miniatura, colore FROM file_media "
                "WHERE scatto_id = ? AND ruolo = 'principale' LIMIT 1", (riga["id"],)).fetchone()
            if attesa is None:
                assert riga["file_id"] is None
            else:
                assert (riga["file_id"], riga["miniatura"], riga["colore"]) == tuple(attesa)


def test_le_pagine_lontane_sono_uguali_a_quelle_contate_da_capo(archivio_pieno):
    with archivio_pieno.lettura() as connessione:
        for ordine in ("data_giu", "data_su", "casuale"):
            filtro = Filtro(ordine=ordine)
            tutti_in_ordine = scatti.soli_numeri(connessione, filtro)
            for da in (0, 3, 7):
                pagina = [r["id"] for r in scatti.pagina(connessione, filtro, da, 5)]
                assert pagina == tutti_in_ordine[da:da + 5]
