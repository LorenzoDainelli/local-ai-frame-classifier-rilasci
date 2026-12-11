from __future__ import annotations

import random
from pathlib import Path

import pytest

from officina.importazione import impronta
from officina.miglioria import attesa, coda, lavoro, sfida
from officina.miglioria import motori as motori_mg
from prove.test_miglioria import SCELTI, _metti, _riga, cartella, importato

pytest.importorskip("av")

__all__ = ["cartella", "importato"]


SECONDI = {motori_mg.SEEDVR2: 41.5, motori_mg.LUCIDFLUX: 96.0}


def _gira_in_sfida(archivio, lancia=None) -> lavoro.Miglioratore:
    miglioratore = lavoro.Miglioratore(archivio, lancia=lancia, motori_scelti=SCELTI)
    if lancia is None:
        fatti = []

        def finto(lavoro_da_fare, al_passo, ricorda):
            fatti.append(lavoro_da_fare["motori"]["foto"])
            Path(lavoro_da_fare["uscita"]).write_bytes(
                f"versione di {lavoro_da_fare['motori']['foto']}".encode())
            return {"fatto": {"larghezza": 1663, "altezza": 1247,
                              "motori": [{"nome": lavoro_da_fare["motori"]["foto"],
                                          "versione": "x"}]}}

        miglioratore._lancia = finto
        miglioratore.fatti = fatti
    assert miglioratore.parti()
    assert miglioratore.lavoro.aspetta_che_finisca(60)
    assert not miglioratore.lavoro.guasto, miglioratore.lavoro.guasto
    _metti_in_sfida(archivio)
    return miglioratore


def _metti_in_sfida(archivio) -> None:
    righe = [riga for riga in _riga(archivio, coda.DA_RIVEDERE)
             if riga["in_revisione"] is not None
             and riga["percorso_originale"].lower().endswith((".jpg", ".jpeg", ".png"))]
    with archivio.scrittura() as connessione:
        for riga in righe:
            fatta = Path(riga["in_revisione"])
            versioni = {}
            for motore in sfida.SFIDANTI:
                file = fatta.with_name(f"{fatta.stem}.{motore}{fatta.suffix}")
                file.write_bytes(f"versione di {motore}".encode())
                versioni[motore] = (file, impronta.del_file(file),
                                    [{"nome": motore, "versione": "x"}], SECONDI[motore])
            fatta.unlink()
            coda.segna(connessione, riga["id"], coda.DA_RIVEDERE, in_revisione=None,
                       impronta_migliorata=None, motori=None, fedelta=None)
            sfida.registra(connessione, riga["id"], versioni)


def _la_sfida(archivio):
    with archivio.lettura() as connessione:
        [riga] = sfida.da_votare(connessione)
    return riga


def test_i_due_sorteggi_sono_separati_e_non_dicono_chi_e_chi():
    visti = set()
    caso = random.Random(7)
    for _ in range(60):
        a_e = caso.choice(sfida.SFIDANTI)
        a_sinistra = caso.choice((0, 1))
        visti.add((a_e, a_sinistra))
    assert len(visti) == 4
    riga = {"a_e": "lucidflux", "a_sinistra": 0,
            "percorso_seedvr2": "s", "percorso_lucidflux": "l"}
    assert sfida.chi_e(riga, "A") == "lucidflux" and sfida.chi_e(riga, "B") == "seedvr2"
    assert sfida.lettera_del_lato(riga, "sinistra") == "B"
    assert sfida.lettera_del_lato(riga, "destra") == "A"


def test_votare_non_cambia_niente_sul_disco_se_non_la_versione_lasciata(
        importato, cartella):
    originale = cartella / "2016" / "piccola.jpg"
    prima = impronta.del_file(originale)
    _metti(importato, "piccola.jpg")
    _gira_in_sfida(importato)
    riga = _la_sfida(importato)
    scelto = sfida.chi_e(riga, "A")

    with importato.scrittura() as connessione:
        via = sfida.vota(connessione, riga["miglioria_id"], "A")
    sfida.butta(via)

    [migliorata] = _riga(importato, coda.DA_RIVEDERE)
    assert migliorata["in_revisione"] == riga[f"percorso_{scelto}"]
    assert migliorata["impronta_migliorata"] == riga[f"impronta_{scelto}"]
    assert scelto in migliorata["motori"]
    assert not Path(riga[f"percorso_{sfida.l_altro(scelto)}"]).exists()
    assert impronta.del_file(originale) == prima
    with importato.lettura() as connessione:
        assert sfida.aspettano(connessione) == set()
        assert sfida.conti(connessione)[scelto] == 1


def test_nessuna_delle_due_butta_tutto_e_la_foto_puo_tornare_in_coda(importato, cartella):
    _metti(importato, "piccola.jpg")
    _gira_in_sfida(importato)
    riga = _la_sfida(importato)
    with importato.scrittura() as connessione:
        sfida.butta(sfida.vota(connessione, riga["miglioria_id"], "nessuna"))
    assert [r["stato"] for r in _riga(importato)] == [coda.RIFIUTATA]
    assert not list((cartella / attesa.NOME).glob("*"))
    assert _metti(importato, "piccola.jpg").messi == 1


def test_pari_aspetta_la_fine_e_prende_la_versione_del_principale(importato, cartella):
    _metti(importato, "piccola.jpg")
    _gira_in_sfida(importato)
    riga = _la_sfida(importato)
    with importato.scrittura() as connessione:
        assert sfida.vota(connessione, riga["miglioria_id"], "pari") == []
        assert sfida.aspettano(connessione) == {riga["miglioria_id"]}
        assert sfida.si_puo_chiudere(connessione, in_coda_foto=0)
        assert not sfida.si_puo_chiudere(connessione, in_coda_foto=3)
        sfida.butta(sfida.chiudi(connessione, "lucidflux"))
    [migliorata] = _riga(importato, coda.DA_RIVEDERE)
    assert migliorata["in_revisione"] == riga["percorso_lucidflux"]
    assert not Path(riga["percorso_seedvr2"]).exists()
    assert importato.impostazione("miglioria_foto") == "lucidflux"
    with importato.lettura() as connessione:
        esito = sfida.chiusa(connessione)
        assert esito["principale"] == "lucidflux" and esito["conti"]["pari"] == 1
        assert not sfida.si_fa(connessione, True)


def test_un_voto_strano_o_ripetuto_si_rifiuta(importato):
    _metti(importato, "piccola.jpg")
    _gira_in_sfida(importato)
    riga = _la_sfida(importato)
    with importato.scrittura() as connessione:
        with pytest.raises(sfida.VotoRifiutato):
            sfida.vota(connessione, riga["miglioria_id"], "C")
        sfida.vota(connessione, riga["miglioria_id"], "B")
        with pytest.raises(sfida.VotoRifiutato):
            sfida.vota(connessione, riga["miglioria_id"], "A")


SPIEGATO = "Per LucidFlux servono circa 21 GB di RAM libera e ce ne sono 12."


def _il_salto(archivio):
    with archivio.lettura() as connessione:
        return sfida.ultimo_salto(connessione)


def test_senza_spiegazione_il_perche_viene_dal_codice():
    assert lavoro.perche_saltata(None) == ""
    assert lavoro.perche_saltata({"guasto": "memoria_scheda_finita"}) == lavoro.a_parole(
        "memoria_scheda_finita").rstrip(".")
    assert lavoro.perche_saltata({"guasto": "memoria_finita",
                                  "spiegazione": SPIEGATO}) == SPIEGATO.rstrip(".")


def _versione_finta(lavoro_da_fare, al_passo, ricorda):
    motore = lavoro_da_fare["motori"]["foto"]
    nome = motori_mg.LUCIDFLUX if motore == motori_mg.LUCIDFLUX else motori_mg.SEEDVR2
    Path(lavoro_da_fare["uscita"]).write_bytes(f"versione di {nome}".encode())
    return {"fatto": {"larghezza": 1663, "altezza": 1247,
                      "motori": [{"nome": nome, "versione": "x"}]}}


def _gira(archivio, lancia, pronti: bool) -> lavoro.Miglioratore:
    miglioratore = lavoro.Miglioratore(archivio, lancia=lancia, motori_scelti=SCELTI)
    assert miglioratore.parti()
    assert miglioratore.lavoro.aspetta_che_finisca(60)
    assert not miglioratore.lavoro.guasto, miglioratore.lavoro.guasto
    return miglioratore


def _fatta_solo_da_seedvr2(archivio):
    _metti(archivio, "piccola.jpg")
    _gira(archivio, _versione_finta, pronti=False)
    [riga] = _riga(archivio, coda.DA_RIVEDERE)
    assert riga["in_revisione"] and riga["fedelta"]
    return riga


def _contato(lancia):
    chiamati = []

    def conta(lavoro_da_fare, al_passo, ricorda):
        chiamati.append(lavoro_da_fare["motori"]["foto"])
        return lancia(lavoro_da_fare, al_passo, ricorda)

    conta.chiamati = chiamati
    return conta


def test_in_pausa_le_foto_nuove_le_fa_solo_seedvr2(importato):
    with importato.scrittura() as connessione:
        for _ in range(sfida.PAUSA_DOPO):
            sfida.segna_il_salto(connessione, {"guasto": "memoria_scheda_finita"})
    _metti(importato, "piccola.jpg")
    lancia = _contato(_versione_finta)
    _gira(importato, lancia, pronti=True)
    assert lancia.chiamati == ["finto"]
    [dopo] = _riga(importato, coda.DA_RIVEDERE)
    assert dopo["in_revisione"] and dopo["fedelta"]


def test_quali_foto_si_riprendono(importato, monkeypatch):
    prima = _fatta_solo_da_seedvr2(importato)

    def ripresi():
        with importato.lettura() as connessione:
            return [r["id"] for r in sfida.da_riprendere(connessione)]

    assert ripresi() == [prima["id"]]
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE migliorie SET motori = ? WHERE id = ?",
                            ('[{"nome": "lucidflux", "versione": "x"}]', prima["id"]))
    assert ripresi() == []
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE migliorie SET motori = ? WHERE id = ?",
                            ('[{"nome": "seedvr2"}, {"nome": "codeformer"}]', prima["id"]))
    assert ripresi() == [prima["id"]]
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE migliorie SET motori = 'non è json' WHERE id = ?",
                            (prima["id"],))
    assert ripresi() == []
    with importato.scrittura() as connessione:
        connessione.execute("UPDATE migliorie SET motori = ? WHERE id = ?",
                            ('[{"nome": "seedvr2"}]', prima["id"]))
    monkeypatch.setattr(sfida, "QUANTE", 0)
    assert ripresi() == []
    monkeypatch.setattr(sfida, "QUANTE", 100)
    with importato.scrittura() as connessione:
        from officina.archivio.database import scrivi_impostazione

        scrivi_impostazione(connessione, sfida.CHIUSA, {"principale": "seedvr2"})
    assert ripresi() == []


def test_i_video_non_si_riprendono(importato):
    _metti(importato, "breve.MOV")
    _gira(importato, _versione_finta, pronti=False)
    [video] = _riga(importato, coda.DA_RIVEDERE)
    assert video["in_revisione"]
    with importato.lettura() as connessione:
        assert sfida.da_riprendere(connessione) == []
