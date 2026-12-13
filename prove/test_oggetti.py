from __future__ import annotations

import pytest

from officina.modello import oggetti


def _scatto(connessione, con_impronta: bool = True) -> int:
    connessione.execute("INSERT INTO scatti (genere, origine_data, creato_il) "
                        "VALUES ('foto','assente','2026-01-01T00:00:00')")
    scatto_id = connessione.execute("SELECT max(id) FROM scatti").fetchone()[0]
    if con_impronta:
        connessione.execute(
            "INSERT INTO impronte (scatto_id, descrittore, versione, inquadratura, "
            "metodo, dimensione, valori, calcolata_il) "
            "VALUES (?, 'disegnato', '2', 'intera', 'intera', 2, X'0000', "
            "'2026-01-01T00:00:00Z')", (scatto_id,))
    return scatto_id


def test_la_radice_vuole_la_parola_i_figli_no(archivio):
    with archivio.scrittura() as connessione:
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.aggiungi(connessione, "Telefono", "")
        telefono = oggetti.aggiungi(connessione, "Telefono", " Cell  PHONE ")
        figlio = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        assert oggetti.uno_solo(connessione, telefono)["parola"] == "cell phone"
        assert oggetti.uno_solo(connessione, figlio)["parola"] is None
        assert oggetti.cercato_da(connessione, figlio) == telefono


def test_l_albero_esce_in_ordine_coi_livelli(archivio):
    with archivio.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        oggetti.aggiungi(connessione, "Rosso", None, sette)
        oggetti.aggiungi(connessione, "Bici", "bicycle")
        assert [(r["nome"], r["livello"]) for r in oggetti.elenco(connessione)] == [
            ("Bici", 0), ("Telefono", 0), ("iPhone 13", 1), ("iPhone 7", 1), ("Rosso", 2)]


def test_stesso_nome_solo_sotto_genitori_diversi(archivio):
    with archivio.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        bici = oggetti.aggiungi(connessione, "Bici", "bicycle")
        oggetti.aggiungi(connessione, "Rosso", None, telefono)
        oggetti.aggiungi(connessione, "Rosso", None, bici)
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.aggiungi(connessione, "rosso", None, telefono)
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.aggiungi(connessione, "Cellulare", "Phone")


def test_i_cercati_hanno_un_tetto_i_figli_senza_parola_no(archivio):
    with archivio.scrittura() as connessione:
        for numero in range(oggetti.CERCATI_AL_MASSIMO):
            lettere = "".join(chr(97 + int(c)) for c in f"{numero:02d}")
            oggetti.aggiungi(connessione, f"O{numero}", f"thing {lettere}")
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.aggiungi(connessione, "Troppi", "too many")
        oggetti.aggiungi(connessione, "Figlio", None, 1)


def test_l_albero_ha_una_profondita_massima(archivio):
    with archivio.scrittura() as connessione:
        padre = oggetti.aggiungi(connessione, "Radice", "root")
        for livello in range(oggetti.PROFONDITA_MASSIMA):
            padre = oggetti.aggiungi(connessione, f"L{livello}", None, padre)
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.aggiungi(connessione, "Troppo giù", None, padre)


def test_si_cercano_solo_gli_scatti_pronti_e_non_ancora_guardati(archivio):
    with archivio.scrittura() as connessione:
        pronto = _scatto(connessione)
        _scatto(connessione, con_impronta=False)
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        assert oggetti.quanti_mancano(connessione) == 1
        assert oggetti.da_fare(connessione, 5) == [(pronto, [telefono])]
        oggetti.salva(connessione, pronto, None, telefono, [], "sam3", "1")
        assert oggetti.quanti_mancano(connessione) == 0


def test_cercare_di_nuovo_non_perde_le_tue_decisioni(archivio):
    with archivio.scrittura() as connessione:
        scatto = _scatto(connessione)
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        oggetti.salva(connessione, scatto, None, telefono, [
            (0, (0.1, 0.1, 0.2, 0.2), 0.9, b"m"),
            (0, (0.6, 0.6, 0.2, 0.2), 0.8, None),
            (0, (0.4, 0.0, 0.1, 0.1), 0.6, None),
            (0, (0.0, 0.8, 0.1, 0.1), 0.05, None)], "sam3", "1")
        primi = {round(r["riquadro"][0], 1): r["id"]
                 for r in oggetti.di_scatto(connessione, scatto)}
        assert sorted(primi) == [0.1, 0.4, 0.6]
        oggetti.scegli_figlio(connessione, primi[0.1], sette)
        oggetti.decidi(connessione, primi[0.6], "no")
        oggetti.salva(connessione, scatto, None, telefono, [
            (0, (0.11, 0.1, 0.2, 0.2), 0.95, None),
            (0, (0.61, 0.6, 0.2, 0.2), 0.85, None),
            (0, (0.8, 0.8, 0.1, 0.1), 0.7, None)], "sam3", "1")
        dopo = {round(r["riquadro"][0], 1): r for r in oggetti.di_scatto(connessione, scatto)}
        assert sorted(dopo) == [0.1, 0.6, 0.8]
        assert dopo[0.1]["figlio_id"] == sette and dopo[0.1]["figlio_come"] == "tuo"
        assert dopo[0.1]["stato"] == "si"
        assert dopo[0.6]["stato"] == "no"


def test_un_no_toglie_lo_scatto_dal_filtro_e_il_figlio_conta_per_il_padre(archivio):
    with archivio.scrittura() as connessione:
        uno_s, due_s = _scatto(connessione), _scatto(connessione)
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        tredici = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        oggetti.salva(connessione, uno_s, None, telefono,
                      [(0, (0.1, 0.1, 0.2, 0.2), 0.9, None)], "sam3", "1")
        oggetti.salva(connessione, due_s, None, telefono,
                      [(0, (0.1, 0.1, 0.2, 0.2), 0.4, None)], "sam3", "1")
        primo = oggetti.di_scatto(connessione, uno_s)[0]["id"]
        secondo = oggetti.di_scatto(connessione, due_s)[0]["id"]
        oggetti.scegli_figlio(connessione, primo, sette)
        assert oggetti.scatti_con(connessione, telefono) == [uno_s, due_s]
        assert oggetti.scatti_con(connessione, telefono, 0.5) == [uno_s]
        assert oggetti.scatti_con(connessione, sette) == [uno_s]
        assert oggetti.scatti_con(connessione, tredici) == []
        oggetti.decidi(connessione, secondo, "no")
        assert oggetti.scatti_con(connessione, telefono) == [uno_s]
        oggetti.decidi(connessione, primo, "no")
        assert oggetti.scatti_con(connessione, sette) == []


def test_il_figlio_proposto_non_scavalca_il_tuo(archivio):
    with archivio.scrittura() as connessione:
        scatto = _scatto(connessione)
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        tredici = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        bici = oggetti.aggiungi(connessione, "Bici", "bicycle")
        oggetti.salva(connessione, scatto, None, telefono,
                      [(0, (0.1, 0.1, 0.2, 0.2), 0.9, None)], "sam3", "1")
        voce = oggetti.di_scatto(connessione, scatto)[0]["id"]
        assert oggetti.proponi_figlio(connessione, voce, tredici, 0.7)
        assert oggetti.trovato(connessione, voce)["figlio_come"] == "proposto"
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.scegli_figlio(connessione, voce, bici)
        oggetti.scegli_figlio(connessione, voce, sette)
        assert not oggetti.proponi_figlio(connessione, voce, tredici, 0.99)
        assert oggetti.trovato(connessione, voce)["figlio_id"] == sette
        assert [e["figlio_id"] for e in oggetti.esempi_di_figli(connessione, telefono)] == [sette]


def test_un_oggetto_disegnato_da_te_va_sotto_chi_si_cerca(archivio):
    with archivio.scrittura() as connessione:
        scatto = _scatto(connessione)
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        voce = oggetti.trovato(connessione, oggetti.aggiungi_tuo(
            connessione, scatto, None, sette, 0, (0.2, 0.2, 0.1, 0.1), b"m"))
        assert (voce["oggetto_id"], voce["figlio_id"], voce["come"], voce["stato"]) == (
            telefono, sette, "tuo", "si")
        oggetti.salva(connessione, scatto, None, telefono,
                      [(0, (0.21, 0.2, 0.1, 0.1), 0.9, None)], "sam3", "1")
        assert len(oggetti.di_scatto(connessione, scatto)) == 1


def test_cambiare_la_parola_fa_ricercare_ma_tiene_le_decisioni(archivio):
    with archivio.scrittura() as connessione:
        scatto = _scatto(connessione)
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        oggetti.salva(connessione, scatto, None, telefono, [
            (0, (0.1, 0.1, 0.2, 0.2), 0.9, None), (0, (0.5, 0.5, 0.2, 0.2), 0.9, None)],
            "sam3", "1")
        primo = oggetti.di_scatto(connessione, scatto)[0]["id"]
        oggetti.decidi(connessione, primo, "si")
        assert not oggetti.cambia(connessione, telefono, "Cellulare", "phone")
        assert oggetti.cambia(connessione, telefono, "Cellulare", "cell phone")
        assert [r["id"] for r in oggetti.di_scatto(connessione, scatto)] == [primo]
        assert oggetti.quanti_mancano(connessione) == 1


def test_togliere_il_padre_toglie_i_figli_e_quello_che_si_era_trovato(archivio):
    with archivio.scrittura() as connessione:
        scatto = _scatto(connessione)
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        oggetti.salva(connessione, scatto, None, telefono,
                      [(0, (0.1, 0.1, 0.2, 0.2), 0.9, None)], "sam3", "1")
        assert oggetti.togli(connessione, telefono)
        assert oggetti.elenco(connessione) == []
        assert oggetti.di_scatto(connessione, scatto) == []


class _Cercatore:

    def __init__(self, guasto_su: str | None = None):
        self.viste = 0
        self.chieste: list[list[str]] = []
        self.spento = 0
        self.guasto_su = guasto_su

    def cerca_con_sagome(self, immagine, parole, sicurezza_minima=None):
        self.viste += 1
        self.chieste.append(list(parole))
        if self.guasto_su in parole:
            raise RuntimeError("rotto")
        return {parola: [((0.1, 0.1, 0.2, 0.2), 0.9, b"sagoma")] if parola == "phone" else []
                for parola in parole}

    def spegni(self):
        self.spento += 1


def _pronti(archivio, quanti: int = 3) -> list[int]:
    with archivio.scrittura() as connessione:
        scatti = [riga[0] for riga in connessione.execute(
            "SELECT id FROM scatti WHERE genere = 'foto' ORDER BY id LIMIT ?", (quanti,))]
        for scatto_id in scatti:
            connessione.execute(
                "INSERT INTO impronte (scatto_id, descrittore, versione, inquadratura, "
                "metodo, dimensione, valori, calcolata_il) "
                "VALUES (?, 'disegnato', '2', 'intera', 'intera', 2, X'0000', "
                "'2026-01-01T00:00:00Z')", (scatto_id,))
        return [riga[0] for riga in connessione.execute(
            "SELECT DISTINCT scatto_id FROM impronte WHERE inquadratura = 'intera' "
            "ORDER BY scatto_id")]


def test_la_passata_guarda_ogni_scatto_una_volta_e_salva_le_sagome(archivio_pieno):
    from officina.corpi import oggetti as lavoro

    pronti = _pronti(archivio_pieno)
    assert pronti
    with archivio_pieno.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        oggetti.aggiungi(connessione, "Bici", "bicycle")
        oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
    cercatore = _Cercatore()
    passata = lavoro.Passata(archivio_pieno, cercatore=cercatore)
    assert passata.quanti_mancano() == len(pronti)
    fatto = passata.esegui()
    assert fatto.fatti + fatto.saltati == len(pronti) and fatto.fatti > 0
    assert cercatore.spento == 1
    assert all(parole == ["phone", "bicycle"] for parole in cercatore.chieste)
    with archivio_pieno.lettura() as connessione:
        assert oggetti.quanti_mancano(connessione) == 0
        con = oggetti.scatti_con(connessione, telefono)
        assert len(con) == fatto.fatti
        assert connessione.execute(
            "SELECT count(*) FROM oggetti_trovati WHERE maschera = X'7361676f6d61'"
        ).fetchone()[0] == fatto.trovati

    with archivio_pieno.scrittura() as connessione:
        oggetti.aggiungi(connessione, "Chitarra", "guitar")
    dopo = _Cercatore()
    lavoro.Passata(archivio_pieno, cercatore=dopo).esegui()
    assert dopo.chieste and all(parole == ["guitar"] for parole in dopo.chieste)


def test_la_passata_si_ferma_e_non_rovina_niente_se_una_foto_non_si_legge(archivio_pieno):
    from officina.corpi import oggetti as lavoro

    pronti = _pronti(archivio_pieno)
    with archivio_pieno.scrittura() as connessione:
        oggetti.aggiungi(connessione, "Telefono", "phone")
    cercatore = _Cercatore()
    passata = lavoro.Passata(archivio_pieno, cercatore=cercatore,
                             fermato=lambda: cercatore.viste >= 1)
    passata.esegui()
    assert cercatore.viste == 1 and passata.quanti_mancano() == len(pronti) - 1

    rotto = _Cercatore(guasto_su="phone")
    fatto = lavoro.Passata(archivio_pieno, cercatore=rotto).esegui()
    assert fatto.fatti == 0 and fatto.saltati == len(pronti) - 1
    with archivio_pieno.lettura() as connessione:
        assert oggetti.quanti_mancano(connessione) == 0
        assert connessione.execute(
            "SELECT count(*) FROM oggetti_guardati WHERE quanti = -1").fetchone()[0] == len(
            pronti) - 1


def test_il_filtro_della_galleria_segue_l_albero_e_le_tue_decisioni(archivio):
    from officina.modello import scatti
    from officina.web import vista

    with archivio.scrittura() as connessione:
        sicuro, incerto, deciso, senza = (_scatto(connessione) for _ in range(4))
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        alto = oggetti.SICUREZZA_MOSTRATA + 0.1
        basso = oggetti.SICUREZZA_MOSTRATA - 0.1
        for scatto, sicurezza in ((sicuro, alto), (incerto, basso), (deciso, basso)):
            oggetti.salva(connessione, scatto, None, telefono,
                          [(0, (0.1, 0.1, 0.2, 0.2), sicurezza, None)], "sam3", "1")
        voce = oggetti.di_scatto(connessione, deciso)[0]["id"]
        oggetti.scegli_figlio(connessione, voce, sette)

        def trovati(*quali: int) -> set[int]:
            return set(scatti.soli_numeri(connessione, scatti.Filtro(oggetti=list(quali))))

        assert trovati(telefono) == {sicuro, deciso}
        assert trovati(sette) == {deciso}
        oggetti.decidi(connessione, voce, "no")
        assert trovati(telefono) == {sicuro}
        assert senza not in trovati(telefono)

        filtro = vista.filtro_da_parametri({"oggetto": f"{telefono}"})
        assert filtro.oggetti == [telefono]
        assert vista.parametri_da_filtro(filtro)["oggetto"] == f"{telefono}"
        pillole = vista.pillole_attive(connessione, filtro)
        assert any("telefono" in str(p).lower() for p in pillole)


def test_un_oggetto_puo_avere_piu_parole_e_nessuna_due_volte(archivio):
    with archivio.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", " Phone,smartphone , phone,cellphone")
        assert oggetti.uno_solo(connessione, telefono)["parola"] == "phone, smartphone, cellphone"
        assert oggetti.parole_di(oggetti.cercati(connessione)[telefono]) == [
            "phone", "smartphone", "cellphone"]
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.aggiungi(connessione, "Cellulare", "mobile phone, cellphone")
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.aggiungi(connessione, "Troppe", "a, b, c, d, e, f, g")


def test_lo_stesso_oggetto_visto_da_due_parole_conta_una_volta():
    from officina.corpi import oggetti as lavoro

    visti = [((10, 10, 50, 50), 0.6, b"a"), ((12, 11, 50, 49), 0.9, b"b"),
             ((200, 200, 30, 30), 0.4, b"c")]
    assert [v[2] for v in lavoro.unisci(visti)] == [b"b", b"c"]


def test_nel_video_conta_solo_se_c_e_in_un_quinto_dei_fotogrammi_o_lo_dici_tu(archivio):
    from officina.modello.scatti import Filtro, soli_numeri

    with archivio.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        connessione.execute("INSERT INTO scatti (genere, origine_data, creato_il) "
                            "VALUES ('video','assente','2026-01-01T00:00:00')")
        video = connessione.execute("SELECT max(id) FROM scatti").fetchone()[0]
        for numero in range(10):
            connessione.execute(
                "INSERT INTO impronte (scatto_id, descrittore, versione, inquadratura, "
                "metodo, dimensione, valori, calcolata_il, fotogramma, istante_ms) "
                "VALUES (?, 'disegnato', '2', 'intera', 'intera', 2, X'0000', "
                "'2026-01-01T00:00:00Z', ?, ?)", (video, numero, numero * 100))
        oggetti.salva(connessione, video, None, telefono,
                      [(0, (0.1, 0.1, 0.2, 0.2), 0.9, None)], "sam3", "1")
        assert oggetti.scatti_con(connessione, telefono) == []
        assert video not in soli_numeri(connessione, Filtro(oggetti=[telefono]))
        oggetti.salva(connessione, video, None, telefono,
                      [(0, (0.1, 0.1, 0.2, 0.2), 0.9, None),
                       (5, (0.1, 0.1, 0.2, 0.2), 0.9, None)], "sam3", "1")
        assert oggetti.scatti_con(connessione, telefono) == [video]
        assert video in soli_numeri(connessione, Filtro(oggetti=[telefono]))
        foto = _scatto(connessione)
        oggetti.c_e(connessione, foto, telefono)
        assert set(oggetti.scatti_con(connessione, telefono)) == {video, foto}


def test_spostare_un_oggetto_controlla_l_albero(archivio):
    with archivio.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        rosso = oggetti.aggiungi(connessione, "Rosso", None, sette)
        bici = oggetti.aggiungi(connessione, "Bici", "bicycle")
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.sposta(connessione, telefono, rosso)
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.sposta(connessione, sette, None)
        assert not oggetti.sposta(connessione, sette, telefono)
        oggetti.aggiungi(connessione, "Rosso", None, bici)
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.sposta(connessione, rosso, bici)
        assert oggetti.sposta(connessione, telefono, bici)
        assert oggetti.uno_solo(connessione, telefono)["genitore_id"] == bici
        assert oggetti.sposta(connessione, telefono, None)
        assert oggetti.uno_solo(connessione, telefono)["genitore_id"] is None


def test_spostare_non_supera_la_profondita(archivio):
    with archivio.scrittura() as connessione:
        catena = [oggetti.aggiungi(connessione, "Livello 0", "thing")]
        for livello in range(1, oggetti.PROFONDITA_MASSIMA + 1):
            catena.append(oggetti.aggiungi(connessione, f"Livello {livello}", None, catena[-1]))
        altro = oggetti.aggiungi(connessione, "Altro", "other")
        figlio = oggetti.aggiungi(connessione, "Figlio", None, altro)
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.sposta(connessione, altro, catena[-2])
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.sposta(connessione, figlio, catena[-1])
        assert oggetti.sposta(connessione, figlio, catena[-2])


def test_spostare_azzera_le_proposte_ma_non_perde_i_tuoi_esempi(archivio):
    with archivio.scrittura() as connessione:
        scatto = _scatto(connessione)
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone")
        sette = oggetti.aggiungi(connessione, "iPhone 7", None, telefono)
        tredici = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        bici = oggetti.aggiungi(connessione, "Bici", "bicycle")
        oggetti.salva(connessione, scatto, None, telefono,
                      [(0, (0.1, 0.1, 0.2, 0.2), 0.9, None),
                       (0, (0.6, 0.6, 0.2, 0.2), 0.9, None)], "sam3", "1")
        prima, seconda = (v["id"] for v in oggetti.di_scatto(connessione, scatto))
        oggetti.proponi_figlio(connessione, prima, tredici, 0.8)
        oggetti.scegli_figlio(connessione, seconda, sette)
        assert oggetti.sposta(connessione, tredici, bici)
        voce = oggetti.trovato(connessione, prima)
        assert (voce["figlio_id"], voce["figlio_come"]) == (None, None)
        with pytest.raises(oggetti.OggettoSbagliato):
            oggetti.sposta(connessione, sette, bici)
        assert oggetti.uno_solo(connessione, sette)["genitore_id"] == telefono
        assert oggetti.trovato(connessione, seconda)["figlio_id"] == sette


def test_la_parola_del_genitore_nel_figlio_dice_di_lasciarla_vuota(archivio_pieno):
    from officina.modello import oggetti
    with archivio_pieno.scrittura() as connessione:
        telefono = oggetti.aggiungi(connessione, "Telefono", "phone", None)
        with pytest.raises(oggetti.OggettoSbagliato, match="lascia vuota"):
            oggetti.aggiungi(connessione, "iPhone 13", "phone", telefono)
        figlio = oggetti.aggiungi(connessione, "iPhone 13", None, telefono)
        assert figlio
        with pytest.raises(oggetti.OggettoSbagliato, match="c'è già in «Telefono»"):
            oggetti.aggiungi(connessione, "Cellulare", "phone", None)
