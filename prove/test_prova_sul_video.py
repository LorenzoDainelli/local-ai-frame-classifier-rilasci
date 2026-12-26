from __future__ import annotations

import json
import re
import threading
from pathlib import Path

import numpy
import pytest
from PIL import Image

from officina.corpi import imparate
from officina.corpi import oggetti_imparati as imp
from officina.errori import ErroreOfficina
from officina.modello import oggetti, sagome
from officina.ritocco import correttore, segui, visti
from officina.ritocco import memoria_lunga as ml
from officina.web import lavori, prova_sul_video, seguire_sagome, tempi_della_prova
from officina.web import ritocco as ritocco_web
from prove.test_oggetti_imparati import (
    ALTA,
    LARGA,
    LATO,
    Carta,
    Descrittore,
    _dove,
    _maschera,
)
from prove.test_oggetti_imparati import _video as _i_video

QUANTI = 60
CON_SAGOMA = list(range(0, 48, 4))
NON_C_E = [48, 52]
BUI = {4, 20, 36}
LONTANO = _maschera(LARGA - LATO, ALTA - LATO, LARGA, ALTA)
FINESTRA_DI_PROVA = 6


def _giusta(f: int) -> bytes:
    if f in NON_C_E or f >= 48:
        return b""
    x, y = _dove(f)
    return _maschera(x, y, x + LATO, y + LATO)


def _immagine(f: int) -> Image.Image:
    caso = numpy.random.default_rng(f)
    piena = caso.integers(60, 200, size=(ALTA, LARGA, 3)).astype(numpy.float64)
    if f < 48:
        x, y = _dove(f)
        piena[y:y + LATO, x:x + LATO] = 255
    if f in BUI:
        piena *= 0.1
    return Image.fromarray(piena.astype(numpy.uint8))


def _leggi(riga):
    return _immagine(int(riga["fotogramma"]))


def _solo_sue(opzioni) -> dict:
    return {k: v for k, v in (opzioni or {}).items() if k not in (visti.VISTI, segui.DA_CAPO)}


def _modo(opzioni) -> str:
    opzioni = _solo_sue(opzioni)
    if segui.SOGLIE_IN_PIU in opzioni:
        return prova_sul_video.VECCHIA
    if not opzioni:
        return prova_sul_video.AVANTI
    if correttore.DENTRO in opzioni:
        return prova_sul_video.DENTRO
    if opzioni.get(correttore.PRUDENTE):
        return prova_sul_video.PRUDENTE
    if opzioni.get(segui.GUIDA_DAVANTI):
        return (prova_sul_video.LONTANE_FUTURO if opzioni.get(ml.LONTANE)
                else prova_sul_video.FUTURO)
    if opzioni.get(ml.LONTANE) and opzioni.get(ml.IMPARATI):
        return prova_sul_video.INSIEME
    if opzioni.get(ml.LONTANE):
        return prova_sul_video.LONTANE
    return prova_sul_video.IMPARA


def _difficile(f: int) -> bool:
    vista = imparate.luce_e_fermezza(_immagine(f))
    return vista["buia"] or vista["mossa"]


class AlClicFinto:

    occupato = False

    def in_mano(self):
        return []

    def __init__(self, bravi: dict):
        self.bravi = bravi
        self.chiamate: list[dict] = []
        self.lasciati: list = []
        self.lavoro = lavori.Lavoro("ritocco")
        self.bussano = False

    def prenota(self, sfondo, con_altro=False):
        pass

    def segui(self, cartella, chiave, percorso, scelte, tratti, al_passo=None, scheda=None,
              sfondo=None, opzioni=None):
        self.chiamate.append({"scelte": dict(scelte), "tratti": list(tratti),
                              "opzioni": opzioni, "sfondo": sfondo})
        bravo = self.bravi[_modo(opzioni)]
        soglie = segui.soglie_in_piu(opzioni) or (opzioni or {}).get(correttore.PRUDENTE)
        arrivati = []
        for tratto in tratti:
            for indice in range(tratto.inizio, tratto.fine + 1):
                maschera = _giusta(indice) if bravo(indice) else LONTANO
                voce = (indice, tratto.da, maschera, 0.9)
                if soglie:
                    voce = (*voce, tuple(_giusta(indice) for _ in soglie))
                arrivati.append(voce)
        al_passo({"fotogrammi": arrivati})
        return {"fatti": len(arrivati)}

    def ferma_lo_sfondo(self):
        pass

    def lascia_lo_sfondo(self, sfondo):
        self.lasciati.append(sfondo)


def mai(_):
    return False


def sempre(_):
    return True


def solo_facili(f):
    return not _difficile(f)


def _bravi(**altri) -> dict:
    return {**dict.fromkeys(prova_sul_video.MODI, mai), **altri}


SPEC = {"pesi": b"\x00" * 8, "soglia": 0.5, "larga": 0.1, "alta": 0.2}


@pytest.fixture
def pronto(archivio_pieno, monkeypatch):
    monkeypatch.setattr(prova_sul_video, "quanti_insieme", lambda tenute: 100_000)
    file = _i_video(archivio_pieno, 1)[0]
    with archivio_pieno.scrittura() as connessione:
        oggetto = oggetti.aggiungi(connessione, "Telefono", "phone")
        for f in CON_SAGOMA:
            sagome.salva(connessione, scatto_id=file["scatto_id"], file_id=file["id"],
                         nodo_id=-oggetto, maschera=_giusta(f), come=sagome.MANO,
                         fotogramma=f)
        for f in NON_C_E:
            sagome.segna_assente(connessione, scatto_id=file["scatto_id"], file_id=file["id"],
                                 nodo_id=-oggetto, fotogramma=f)
    preparato = {"quanti": QUANTI, "istanti": [f * 33 for f in range(QUANTI)], "inizio": 0}
    return {"archivio": archivio_pieno, "file_id": file["id"], "chiave": -oggetto,
            "video": (Path("cartella"), Path("video"), "chiave-video", preparato)}


def _prova(pronto, bravi, monkeypatch, imparato=SPEC, causa=False):
    monkeypatch.setattr(ml, "FINESTRA", FINESTRA_DI_PROVA)
    al_clic = AlClicFinto(bravi)
    prova = prova_sul_video.ProvaSulVideo(pronto["archivio"], turno=lavori.TurnoDellaScheda(),
                                          al_clic=al_clic, leggi=_leggi,
                                          descrittore=Descrittore(), carta=Carta)
    monkeypatch.setattr(prova, "_impara_senza", lambda *argomenti: imparato)
    if not causa:
        monkeypatch.setattr(prova, "_cerca_la_causa", lambda *argomenti: None)
    return prova, al_clic


def test_si_tiene_una_risposta_ogni_200_fotogrammi_e_si_nasconde_il_resto():
    assert prova_sul_video.ogni_quanti() == 4 * ml.FINESTRA == 200
    tenute, nascoste = prova_sul_video.nascondi([300, 0, 50, 100, 150, 200, 260, 500, 50])
    assert tenute == [0, 200, 500] and nascoste == [50, 100, 150, 260, 300]
    assert prova_sul_video.nascondi([12, 0, 4, 8], ogni=8) == ([0, 8], [4, 12])
    assert prova_sul_video.nascondi([]) == ([], [])


def test_la_distanza_conta_solo_le_tenute_con_la_sagoma():
    tenute = {0: b"m", 200: b"", 400: b"m"}
    assert prova_sul_video.distanza(150, tenute) == 150
    assert prova_sul_video.distanza(390, tenute) == 10
    assert prova_sul_video.distanza(5, {3: b""}) is None
    assert not prova_sul_video.lontana(ml.FINESTRA)
    assert prova_sul_video.lontana(ml.FINESTRA + 1)


def test_di_troppo_e_manca_si_misurano_sulla_tua_sagoma():
    giusta = numpy.zeros((4, 4), dtype=bool)
    giusta[:2, :2] = True
    trovata = numpy.zeros((4, 4), dtype=bool)
    trovata[:2, :3] = True
    trovata[0, 0] = False
    assert imp.di_troppo_e_manca(giusta, trovata) == (0.5, 0.25)
    assert imp.di_troppo_e_manca(numpy.zeros((4, 4), dtype=bool), trovata) == (0.0, 0.0)


def _conti(parola: dict, nuova: dict, meglio=2, peggio=0) -> dict:
    gruppo = {"parola": {"con": 4, "inventati": 0, **parola},
              "imparato": {"con": 4, "inventati": 0, **nuova},
              "meglio": meglio, "peggio": peggio}
    return dict.fromkeys(prova_sul_video.GRUPPI, gruppo)


def test_si_accende_solo_se_vince_anche_sulle_lontane_e_non_prende_di_piu():
    vince = _conti({"iou": 0.6, "troppo": 0.2}, {"iou": 0.8, "troppo": 0.1})
    assert prova_sul_video.decidi(vince) == (True, "batte")
    troppo = _conti({"iou": 0.6, "troppo": 0.1}, {"iou": 0.8, "troppo": 0.3})
    assert prova_sul_video.decidi(troppo) == (False, "non_batte_sul_totale")
    senza_lontane = {**vince, "lontane": {**vince["lontane"],
                                          "parola": {"con": 0, "inventati": 0}}}
    assert prova_sul_video.decidi(senza_lontane) == (False, "nessuna_lontana")
    perde_lontano = {**vince, "lontane": _conti({"iou": 0.6}, {"iou": 0.5})["lontane"]}
    assert prova_sul_video.decidi(perde_lontano) == (False, "non_batte_sulle_lontane")
    assert imp.batte(troppo["totale"]) is True


def test_i_verdetti_della_prova_vecchia_non_contano_piu(archivio):
    archivio.imposta("sagome_lontane", "1")
    archivio.imposta("sagome_lontane:7", "1")
    assert not prova_sul_video.acceso(archivio, prova_sul_video.LONTANE, 7)
    assert prova_sul_video.VERDETTI in prova_sul_video.ESITI


def test_ogni_nascosta_si_segue_da_una_tenuta_e_le_guide_sono_solo_tenute():
    maschera = b"m"
    tenute = {0: maschera, 8: maschera, 16: maschera, 24: b""}
    nascoste = [4, 12, 20, 28]
    tratti = prova_sul_video.tratti_per(tenute, nascoste, QUANTI)
    coperte = {n for n in nascoste for t in tratti
               if min(t.inizio, t.fine) <= n <= max(t.inizio, t.fine)}
    assert coperte == set(nascoste)
    for tratto in tratti:
        assert tratto.da in (0, 8, 16)
        assert set(tratto.guide) <= {0, 8, 16}
    assert prova_sul_video.tratti_per({24: b""}, [20], QUANTI) == []


def test_l_esito_confronta_la_tua_sagoma_con_quella_seguita():
    giusta = _giusta(4)
    assert prova_sul_video.esito(giusta, giusta) == {"c_e": True, "iou": 1.0, "trovato": True,
                                                     "troppo": 0.0, "manca": 0.0}
    altrove = prova_sul_video.esito(giusta, LONTANO)
    assert altrove["trovato"] is False and altrove["troppo"] > 0 and altrove["manca"] == 1.0
    assert prova_sul_video.esito(giusta, b"") == {"c_e": True, "iou": 0.0, "trovato": False,
                                                  "troppo": 0.0, "manca": 1.0}
    assert prova_sul_video.esito(b"", LONTANO) == {"c_e": False, "inventato": True}
    assert prova_sul_video.esito(b"", b"") == {"c_e": False, "inventato": False}


def test_confronta_vecchio_1_2_e_1_piu_2_e_accende_solo_chi_batte_su_tutti_e_due(
        pronto, monkeypatch):
    prova, al_clic = _prova(pronto, _bravi(lontane=sempre, impara=solo_facili, insieme=sempre),
                            monkeypatch)
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    assert [_modo(c["opzioni"]) for c in al_clic.chiamate] == list(prova_sul_video.MODI)
    assert _solo_sue(al_clic.chiamate[0]["opzioni"]) == {segui.SOGLIE_IN_PIU: prova_sul_video.SOGLIE}
    assert _solo_sue(al_clic.chiamate[1]["opzioni"]) == {ml.DESCRITTORE: "disegnato", ml.LONTANE: True}
    assert _solo_sue(al_clic.chiamate[2]["opzioni"]) == {ml.DESCRITTORE: "disegnato",
                                              ml.IMPARATI: {segui.OGGETTO: SPEC}}
    tenute_, nascoste_ = prova_sul_video.nascondi(CON_SAGOMA + NON_C_E)
    tenute, nascoste = set(tenute_), set(nascoste_)
    assert tenute == {0, 24, 48}
    for chiamata in al_clic.chiamate:
        assert set(chiamata["scelte"]) == tenute
        assert not set(chiamata["scelte"]) & nascoste
        assert all(set(t.guide) <= tenute and t.da in tenute for t in chiamata["tratti"])
    esito = prova_sul_video.esiti_salvati(pronto["archivio"])[
        f"{pronto['file_id']}:{pronto['chiave']}"]
    assert esito["tenute"] == len(tenute) and esito["nascoste"] == len(nascoste)
    assert 0 < esito["difficili"] < len(nascoste)
    assert set(esito["cause"]) == {"buia", "mossa", "piccola"}
    assert max(esito["cause"].values()) <= esito["difficili"] <= sum(esito["cause"].values())
    assert 0 < esito["lontane"] < len(nascoste) and esito["versione"] == "10"
    risultati = esito["risultati"]
    assert risultati["lontane"]["motivo"] == "batte"
    assert risultati["impara"]["motivo"] == "non_batte_sui_difficili"
    assert risultati["insieme"]["motivo"] == "batte"
    totale = risultati["impara"]["conti"]["totale"]
    assert totale["imparato"]["iou"] > totale["parola"]["iou"]
    lontane = risultati["lontane"]["conti"]["lontane"]
    assert lontane["parola"]["con"] > 0 and lontane["imparato"]["troppo"] == 0.0
    assert lontane["parola"]["troppo"] > 0
    assert esito["accesi"] == {"lontane": True, "impara": False}
    archivio = pronto["archivio"]
    assert prova_sul_video.acceso(archivio, prova_sul_video.LONTANE, pronto["file_id"])
    assert not prova_sul_video.acceso(archivio, prova_sul_video.IMPARA, pronto["file_id"])
    assert not prova_sul_video.acceso(archivio, prova_sul_video.LONTANE, pronto["file_id"] + 1)


def test_senza_modello_imparato_si_provano_solo_vecchio_e_memoria_lunga(pronto, monkeypatch):
    prova, al_clic = _prova(pronto, dict.fromkeys(prova_sul_video.MODI, mai), monkeypatch,
                            imparato=None)
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    assert [_modo(c["opzioni"]) for c in al_clic.chiamate] == [
        "vecchia", "lontane", "avanti", "futuro", "lontane_futuro", "prudente",
        "prudente_dentro"]
    esito = prova_sul_video.esiti_salvati(pronto["archivio"])[
        f"{pronto['file_id']}:{pronto['chiave']}"]
    assert esito["imparato"] is False and esito["accesi"] == {"lontane": False}
    assert not prova_sul_video.acceso(pronto["archivio"], prova_sul_video.LONTANE,
                                      pronto["file_id"])


def test_se_vincono_da_soli_ma_insieme_perde_resta_acceso_il_migliore():
    def risultato(iou, vinto):
        return {"vinto": vinto, "conti": {"totale": {"imparato": {"iou": iou}}}}

    scelte = prova_sul_video.scegli_chi_accendere({"lontane": risultato(0.7, True),
                                                   "impara": risultato(0.8, True),
                                                   "insieme": risultato(0.6, False)})
    assert scelte == {"lontane": False, "impara": True}
    tutti = prova_sul_video.scegli_chi_accendere({"lontane": risultato(0.7, True),
                                                  "impara": risultato(0.8, True),
                                                  "insieme": risultato(0.9, True)})
    assert tutti == {"lontane": True, "impara": True}
    nessuno = prova_sul_video.scegli_chi_accendere({"lontane": risultato(0.7, False)})
    assert nessuno == {"lontane": False, "impara": False}


def test_in_generale_si_accende_dopo_due_video_vinti_e_mai_persi(archivio):
    cosa = prova_sul_video.LONTANE
    assert prova_sul_video.minimo_video() == imp.MINIMO_VIDEO == 2
    prova_sul_video.ricorda(archivio, cosa, 1, True)
    assert prova_sul_video.acceso(archivio, cosa, 1)
    assert not prova_sul_video.acceso(archivio, cosa, 2)
    prova_sul_video.ricorda(archivio, cosa, 2, True)
    assert prova_sul_video.acceso(archivio, cosa, 3)
    prova_sul_video.ricorda(archivio, cosa, 3, False)
    assert not prova_sul_video.acceso(archivio, cosa, 4)
    assert not prova_sul_video.acceso(archivio, cosa, 3)
    assert prova_sul_video.acceso(archivio, cosa, 1)
    prova_sul_video.ricorda(archivio, cosa, 3, True)
    assert prova_sul_video.acceso(archivio, cosa, 4)
    assert not prova_sul_video.acceso(archivio, prova_sul_video.IMPARA, 4)


def test_i_dettagli_tecnici_hanno_solo_numeri(pronto, monkeypatch):
    prova, _ = _prova(pronto, _bravi(lontane=sempre, insieme=sempre, futuro=sempre),
                      monkeypatch)
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    testo = prova.dettagli()
    assert "Telefono" not in testo and "phone" not in testo
    assert "cartella" not in testo and "chiave-video" not in testo
    assert "prova 1: sagome 12" in testo
    for riga in ("totale vecchia:", "difficili lontane:", "lontane lontane:", "troppo 0.0",
                 f"una tenuta ogni {4 * FINESTRA_DI_PROVA}", "riallena ogni 8",
                 "video per accendere 2", "lontane: esito batte · acceso si",
                 "confronti (solo misura) · versione 10",
                 "  futuro: futuro contro vecchia · esito batte",
                 "  insieme_e_lontane: lontane_futuro contro lontane", "totale avanti:", "difficili lontane_futuro:",
                 "pause della prova", "nessuna da quando il programma è aperto", "in mano niente"):
        assert riga in testo, riga
    assert f"{pronto['file_id']}:{pronto['chiave']}" not in testo


def test_parte_col_turno_della_scheda_e_lo_lascia_alla_fine(pronto, monkeypatch):
    prova, al_clic = _prova(pronto, dict.fromkeys(prova_sul_video.MODI, sempre), monkeypatch)
    with pytest.raises(ErroreOfficina):
        prova.parti(pronto["file_id"], 999999, pronto["video"])
    assert prova.parti(pronto["file_id"], pronto["chiave"], pronto["video"])
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert al_clic.chiamate and all(c["sfondo"] is prova.lavoro for c in al_clic.chiamate)
    assert al_clic.lasciati == [prova.lavoro]
    assert prova.turno.chi is None
    assert "prova finita" in prova.lavoro.come_va()["righe"]


def test_il_modello_della_prova_non_vede_mai_le_risposte_nascoste(pronto, monkeypatch):
    prova = prova_sul_video.ProvaSulVideo(pronto["archivio"], leggi=_leggi)
    file_id = pronto["file_id"]
    righe = {imp.BUONA: [{"file_id": file_id, "fotogramma": f} for f in (0, 4, 8)]
             + [{"file_id": file_id + 1, "fotogramma": 4}],
             imp.ASSENTE: [{"file_id": file_id, "fotogramma": f} for f in (48, 52)],
             imp.NON_BUONA: [{"file_id": file_id, "fotogramma": 0},
                             {"file_id": file_id + 1, "fotogramma": 9}]}
    visti = {}
    monkeypatch.setattr(imp, "esempi_di", lambda connessione, oggetto_id: righe)
    monkeypatch.setattr(imp, "da_guardare", lambda esempi: visti.update(esempi) or [])
    monkeypatch.setattr(imp, "allena_su", lambda *argomenti: None)
    assert prova._oggetto_senza(Descrittore(), Carta, file_id, 1, {0, 8, 48}) is None
    assert [(r["file_id"], r["fotogramma"]) for r in visti[imp.BUONA]] == [
        (file_id, 0), (file_id, 8), (file_id + 1, 4)]
    assert [r["fotogramma"] for r in visti[imp.ASSENTE]] == [48]
    assert visti[imp.NON_BUONA] == [{"file_id": file_id + 1, "fotogramma": 9}]


def test_con_tutto_spento_il_seguito_manda_le_stesse_cose_di_prima(pronto, monkeypatch):
    archivio = pronto["archivio"]
    assert prova_sul_video.opzioni(archivio, pronto["file_id"], {1: pronto["chiave"]}) == {}
    assert seguire_sagome.opzioni_del_seguito(archivio, pronto["file_id"],
                                              {1: pronto["chiave"]}) == {}
    progetto = segui.Piano((segui.Tratto(0, 0, 20, (5,)),), frozenset(), (), 0, None)
    scelte = {0: {"maschera": b"a"}, 5: {"maschera": b"b"}, 9: {"maschera": b"c"},
              12: {"assente": True}}
    prima = seguire_sagome._da_mandare(scelte, progetto)
    assert prima == {12: b"", 0: b"a", 5: b"b"}
    assert seguire_sagome._da_mandare(scelte, progetto, True) == {12: b"", 0: b"a", 5: b"b",
                                                                  9: b"c"}
    chiesti = []
    al_clic = ritocco_web.AlClic()
    monkeypatch.setattr(al_clic, "_chiedi", lambda cartella, tipo, *argomenti, **altro:
                        chiesti.append((tipo, argomenti)) or {})
    monkeypatch.setattr(ritocco_web, "_i_salvati", lambda chiave: None)
    tratti = [segui.Tratto(0, 0, 20, (5,))]
    al_clic.segui(Path("c"), "k", Path("v"), prima, tratti)
    al_clic.segui(Path("c"), "k", Path("v"), prima, tratti, opzioni={})
    al_clic.segui_insieme(Path("c"), "k", Path("v"), {1: prima})
    al_clic.segui(Path("c"), "k", Path("v"), prima, tratti, opzioni={"lontane": True})
    assert chiesti[0] == chiesti[1]
    assert len(chiesti[0][1]) == 5 and len(chiesti[2][1]) == 5
    assert chiesti[3][1][:5] == chiesti[0][1] and chiesti[3][1][5] == {"lontane": True}


class SceglitoreDiPrima:

    def __init__(self):
        self.chiamate = []

    def segui(self, chiave, percorso, scelte, tratti, sulla_scheda, al_fotogramma,
              al_passo=None, fermati=None, salvati=None):
        self.chiamate.append(("prima", len(tratti)))
        return {"fatti": 0}


class SceglitoreDiOra(SceglitoreDiPrima):

    def segui(self, chiave, percorso, scelte, tratti, sulla_scheda, al_fotogramma,
              al_passo=None, fermati=None, salvati=None, opzioni=None):
        self.chiamate.append(("ora", opzioni))
        return {"fatti": 0}


def test_il_processo_a_parte_capisce_il_comando_con_e_senza_aiuto(monkeypatch, tmp_path):
    monkeypatch.setattr(ritocco_web, "_solo_sulla_scheda",
                        lambda sceglitore, fai, sulla_scheda: fai(sulla_scheda))
    video = tmp_path / "v.mp4"
    video.write_bytes(b"")
    pezzi = [(0, 0, 3, [])]
    prima = SceglitoreDiPrima()
    esito = ritocco_web.esegui(prima, ("segui", 1, "k", str(video), {0: b""}, pezzi, None,
                                       True), lambda n: None, lambda: False)
    assert esito[0] == "fatto" and prima.chiamate == [("prima", 1)]
    ora = SceglitoreDiOra()
    ritocco_web.esegui(ora, ("segui", 2, "k", str(video), {0: b""}, pezzi, None,
                             {"lontane": True}, True), lambda n: None, lambda: False)
    assert ora.chiamate == [("ora", {"lontane": True})]


def test_la_pagina_della_prova_sul_video(pronto, monkeypatch):
    from fastapi.testclient import TestClient

    from officina.archivio import accesso
    from officina.web.server import app

    monkeypatch.setattr(accesso, "aperto", lambda: pronto["archivio"])
    monkeypatch.setattr(prova_sul_video, "_prova", None)
    cliente = TestClient(app, client=("127.0.0.1", 51000))
    assert "/prova-sul-video" in cliente.get("/banco-prove").text
    pagina = cliente.get("/prova-sul-video").text
    assert "Prova sul video" in pagina and "prova_sul_video.js" in pagina
    assert f"una ogni {prova_sul_video.ogni_quanti()} fotogrammi" in pagina
    assert "difficili" in pagina and "lontane" in pagina and "Di troppo" in pagina
    stato = cliente.get("/api/prova-sul-video").json()
    assert stato["voci"] == [{"numero": 1, "file_id": pronto["file_id"],
                              "chiave": pronto["chiave"], "quante": len(CON_SAGOMA),
                              "oggetto": True, "nome": "Telefono", "esito": None}]
    assert stato["lontane"] is False and stato["impara"] is False
    assert cliente.post("/api/prova-sul-video/avvia", content=b"[]").status_code == 400
    assert cliente.post("/api/prova-sul-video/avvia",
                        json={"file_id": True, "chiave": 1}).status_code == 400
    rifiuto = cliente.post("/api/prova-sul-video/avvia",
                           json={"file_id": pronto["file_id"], "chiave": pronto["chiave"]})
    assert rifiuto.status_code == 409
    assert rifiuto.json()["messaggio"].startswith(prova_sul_video.VIDEO_NON_PRONTO)
    testo = cliente.get("/api/prova-sul-video/dettagli").json()["testo"]
    assert "prova 1: sagome 12 · da provare" in testo and "Telefono" not in testo
    json.dumps(stato)


def test_contano_le_tue_sagome_e_le_seguite_controllate_non_le_proposte(pronto):
    archivio = pronto["archivio"]
    with archivio.scrittura() as connessione:
        prima = prova_sul_video.da_provare(connessione)[0]["quante"]
        scatto_id = connessione.execute("SELECT scatto_id FROM file_media WHERE id = ?",
                                        (pronto["file_id"],)).fetchone()[0]
        origine = connessione.execute("SELECT id FROM sagome WHERE file_id = ? AND chiave = ?",
                                      (pronto["file_id"], pronto["chiave"])).fetchone()[0]
        comune = {"scatto_id": scatto_id, "file_id": pronto["file_id"],
                  "nodo_id": pronto["chiave"], "maschera": _giusta(1), "come": sagome.SEGUITA}
        controllata = sagome.salva(connessione, fotogramma=1, origine_id=origine, **comune)
        sagome.salva(connessione, fotogramma=2, origine_id=origine, **comune)
        sagome.salva(connessione, fotogramma=3, **comune)
        connessione.execute("UPDATE sagome SET controllata = 1 WHERE id = ?", (controllata,))
        assert prova_sul_video.da_provare(connessione)[0]["quante"] == prima + 1


def _rettangolo(x0, y0, x1, y1, larga=576, alta=576, altri=()) -> bytes:
    from officina.ritocco import maschere

    piena = numpy.zeros((alta, larga), dtype=bool)
    piena[y0:y1, x0:x1] = True
    for ax0, ay0, ax1, ay1 in altri:
        piena[ay0:ay1, ax0:ax1] = True
    return maschere.comprimi(piena, (0, 0), larga, alta)


def test_il_troppo_sopra_si_vede_sopra_e_vicino_al_bordo():
    giusta = _rettangolo(100, 100, 300, 300)
    dove = prova_sul_video.dove_sta_il_troppo(giusta, _rettangolo(100, 98, 300, 300))
    assert dove["giusti"] == 200 * 200 and dove["troppo"] == 2 * 200
    assert dove["sopra"] == dove["troppo"] and dove["bordo"] == dove["troppo"]
    assert dove["sotto"] == dove["sinistra"] == dove["destra"] == dove["staccati"] == 0


def test_il_troppo_tutto_intorno_si_divide_fra_i_quattro_lati():
    dove = prova_sul_video.dove_sta_il_troppo(_rettangolo(100, 100, 300, 300),
                                              _rettangolo(98, 98, 302, 302))
    lati = [dove[lato] for lato in ("sopra", "sotto", "sinistra", "destra")]
    assert sum(lati) == dove["troppo"] and min(lati) > 0.2 * dove["troppo"]


def test_un_pezzo_staccato_conta_come_staccato_e_lontano():
    quadretto = 576 // prova_sul_video.quadretti_di_sam()
    giusta = _rettangolo(100, 100, 300, 300)
    lontano = 300 + 5 * quadretto
    trovata = _rettangolo(100, 100, 300, 300, altri=[(lontano, 150, lontano + 10, 160)])
    dove = prova_sul_video.dove_sta_il_troppo(giusta, trovata)
    assert dove["troppo"] == 100 and dove["staccati"] == 100
    assert dove["lontano"] == 100 and dove["destra"] == 100


def test_la_distanza_si_misura_in_quadretti_di_sam():
    quadretto = 576 // prova_sul_video.quadretti_di_sam()
    giusta = _rettangolo(100, 100, 300, 300)
    trovata = _rettangolo(100, 100 - 2 * quadretto, 300, 300)
    dove = prova_sul_video.dove_sta_il_troppo(giusta, trovata)
    assert dove["bordo"] == quadretto * 200 and dove["medio"] == quadretto * 200
    assert dove["lontano"] == 0 and dove["sopra"] == dove["troppo"]


def test_sagome_di_misure_diverse_si_confrontano_sulla_stessa_tela():
    giusta = _rettangolo(100, 100, 300, 300)
    trovata = _rettangolo(50, 49, 150, 150, larga=288, alta=288)
    dove = prova_sul_video.dove_sta_il_troppo(giusta, trovata)
    assert dove["troppo"] == 2 * 200 and dove["sopra"] == dove["troppo"]


def test_senza_troppo_o_senza_sagome_non_si_inventa_niente():
    giusta = _rettangolo(100, 100, 300, 300)
    dove = prova_sul_video.dove_sta_il_troppo(giusta, _rettangolo(110, 110, 290, 290))
    assert dove["troppo"] == 0 and all(dove[p] == 0 for p in prova_sul_video.POSTI)
    assert prova_sul_video.dove_sta_il_troppo(giusta, b"") is None
    assert prova_sul_video.dove_sta_il_troppo(b"", giusta) is None


def test_la_prova_misura_le_soglie_e_dove_sta_il_troppo_solo_sulla_vecchia(pronto, monkeypatch):
    prova, al_clic = _prova(pronto, _bravi(lontane=sempre, impara=solo_facili, insieme=sempre),
                            monkeypatch)
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    assert all(segui.SOGLIE_IN_PIU not in (c["opzioni"] or {}) for c in al_clic.chiamate[1:])
    esito = prova_sul_video.esiti_salvati(pronto["archivio"])[
        f"{pronto['file_id']}:{pronto['chiave']}"]
    assert set(esito["soglie"]) == {f"{s:g}" for s in prova_sul_video.SOGLIE}
    for conti in esito["soglie"].values():
        assert conti["totale"]["iou"] == 1.0 and conti["totale"]["troppo"] == 0.0
        assert conti["totale"]["meglio"] > 0 and conti["totale"]["peggio"] == 0
    dove = esito["dove"]["totale"]
    assert dove["fotogrammi"] > 0 and dove["pieno"] > 0
    assert dove["staccati"] == 1.0 and dove["lontano"] == 1.0
    assert esito["risultati"]["lontane"]["motivo"] == "batte"
    voce = {"numero": 1, "file_id": pronto["file_id"], "chiave": pronto["chiave"], "quante": 14}
    testo = prova_sul_video.dettagli([voce], prova_sul_video.esiti_salvati(pronto["archivio"]),
                                     {})
    assert "soglia 4 (solo misura):" in testo and "dove sta il troppo" in testo
    assert "    totale: fotogrammi" in testo and "Telefono" not in testo
    assert re.search(r"difficili \d+ \(buie \d+ · mosse \d+ · piccole \d+\)", testo)


def test_il_seguito_normale_non_riceve_le_soglie():
    assert segui.soglie_in_piu(None) == ()
    assert segui.soglie_in_piu({ml.LONTANE: True}) == ()
    assert segui.soglie_in_piu({segui.SOGLIE_IN_PIU: (1, 2.5)}) == (1.0, 2.5)


def test_lo_stato_dice_a_che_prova_e_con_quanti_passi_mentre_lavora(pronto, monkeypatch):
    prova, al_clic = _prova(pronto, dict.fromkeys(prova_sul_video.MODI, sempre), monkeypatch)
    viste = []
    vero = al_clic.segui

    def guarda(*argomenti, **altro):
        viste.append(prova.come_va())
        return vero(*argomenti, **altro)

    al_clic.segui = guarda
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    quanti = len(prova_sul_video.MODI)
    assert [(v["prova_n"], v["prova_di"]) for v in viste] == [(n, quanti) for n in range(1, quanti + 1)]
    passi = [v["passi_fatti"] for v in viste]
    assert passi[0] == 0 and passi == sorted(set(passi))
    assert all(v["prova_cosa"] == "modo" for v in viste)
    assert all(v["passi_totali"] == tempi_della_prova.PASSI and 1 <= v["tutto"] <= 99 for v in viste)
    assert viste[0]["tutto"] < viste[-1]["tutto"]
    assert all("passi_secondi" in v and "manca" in v for v in viste)


class _InseguitoreFinto:

    def __init__(self, giri_di_attesa: int, finale: dict):
        self.preparati: list = []
        self.giri = giri_di_attesa
        self.finale = finale

    def prepara(self, file_id, cartella, chiave, percorso):
        self.preparati.append((file_id, chiave))

    def video(self, file_id):
        if self.giri > 0:
            self.giri -= 1
            return {"stato": "in_preparazione", "chiave": "chiave-video"}
        return dict(self.finale)


def _senza_video_pronto(monkeypatch, inseguitore):
    from officina.web import seguire
    from officina.web.strade import prova_sul_video as strada
    from officina.web.strade import ritocco as ritocco_strade
    from officina.web.strade import ritocco_video
    from officina.web.strade import sagome as sagome_strade

    def mai_pronto(file_id):
        raise ErroreOfficina("non pronto")

    monkeypatch.setattr(sagome_strade, "_video_pronto", mai_pronto)
    monkeypatch.setattr(ritocco_strade, "_cartella_di_sam3", lambda: Path("cartella"))
    monkeypatch.setattr(ritocco_video, "_il_video",
                        lambda file_id: (None, Path("video"), "chiave-video"))
    monkeypatch.setattr(seguire, "inseguitore", inseguitore)
    monkeypatch.setattr(strada, "ASPETTA_IL_VIDEO", 0.01)
    return strada


def test_se_il_video_non_e_pronto_la_prova_lo_prepara_da_sola(pronto, monkeypatch):
    prova, al_clic = _prova(pronto, dict.fromkeys(prova_sul_video.MODI, sempre), monkeypatch)
    monkeypatch.setattr(prova_sul_video, "_prova", prova)
    monkeypatch.setattr(prova_sul_video, "la_prova", lambda archivio: prova)
    from officina.archivio import accesso

    monkeypatch.setattr(accesso, "aperto", lambda: pronto["archivio"])
    preparato = {"stato": "pronto", "chiave": "chiave-video", **pronto["video"][3]}
    inseguitore = _InseguitoreFinto(3, preparato)
    strada = _senza_video_pronto(monkeypatch, inseguitore)
    strada._avvia({"file_id": pronto["file_id"], "chiave": pronto["chiave"]})
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert inseguitore.preparati == [(pronto["file_id"], "chiave-video")]
    assert inseguitore.giri == 0
    righe = prova.lavoro.come_va()["righe"]
    assert "preparo il video" in righe and "prova finita" in righe
    assert al_clic.chiamate and prova.turno.chi is None


def test_se_la_preparazione_si_rompe_la_prova_lo_dice(pronto, monkeypatch):
    prova, al_clic = _prova(pronto, dict.fromkeys(prova_sul_video.MODI, sempre), monkeypatch)
    monkeypatch.setattr(prova_sul_video, "la_prova", lambda archivio: prova)
    from officina.archivio import accesso

    monkeypatch.setattr(accesso, "aperto", lambda: pronto["archivio"])
    rotto = {"stato": "non_pronto", "chiave": "chiave-video", "guasto": "Il video è rotto."}
    strada = _senza_video_pronto(monkeypatch, _InseguitoreFinto(1, rotto))
    strada._avvia({"file_id": pronto["file_id"], "chiave": pronto["chiave"]})
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert prova.lavoro.guasto == f"{prova_sul_video.VIDEO_NON_PRONTO} Il video è rotto."
    assert not al_clic.chiamate and prova.turno.chi is None


def _tre_da_provare(pronto) -> list[int]:
    archivio = pronto["archivio"]
    chiavi = [pronto["chiave"]]
    with archivio.scrittura() as connessione:
        scatto = connessione.execute("SELECT scatto_id FROM sagome WHERE file_id = ?",
                                     (pronto["file_id"],)).fetchone()[0]
        for nome, parola in (("Tazza", "cup"), ("Libro", "book")):
            oggetto = oggetti.aggiungi(connessione, nome, parola)
            for f in CON_SAGOMA:
                sagome.salva(connessione, scatto_id=scatto, file_id=pronto["file_id"],
                             nodo_id=-oggetto, maschera=_giusta(f), come=sagome.MANO, fotogramma=f)
            chiavi.append(-oggetto)
    return chiavi


def _con_la_coda(pronto, monkeypatch, corri):
    prova, al_clic = _prova(pronto, dict.fromkeys(prova_sul_video.MODI, sempre), monkeypatch)
    monkeypatch.setattr(prova, "_corri", lambda f, c, video: corri(prova, c))
    return prova, al_clic, _tre_da_provare(pronto)


def test_la_coda_le_fa_tutte_in_ordine_e_una_alla_volta(pronto, monkeypatch):
    fatte = []

    def corri(prova, chiave):
        coda = prova.come_va()["coda"]
        fatte.append((chiave, coda["numero"], coda["totale"], len(coda["attesa"])))

    prova, _, chiavi = _con_la_coda(pronto, monkeypatch, corri)
    assert prova.metti_in_coda([(pronto["file_id"], c, pronto["video"]) for c in chiavi])
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert fatte == [(chiavi[0], 1, 3, 2), (chiavi[1], 2, 3, 1), (chiavi[2], 3, 3, 0)]
    assert prova.turno.chi is None and not prova.lavoro.guasto
    assert prova.come_va()["coda"]["adesso"] is None


@pytest.mark.parametrize("guasto", [ErroreOfficina("Il video è rotto.", codice="x"),
                                    RuntimeError("scheda"), KeyError("manca")])
def test_se_una_non_riesce_lo_dice_e_passa_alla_prossima(pronto, monkeypatch, guasto):
    fatte = []

    def corri(prova, chiave):
        fatte.append(chiave)
        if len(fatte) == 2:
            raise guasto

    prova, _, chiavi = _con_la_coda(pronto, monkeypatch, corri)
    prova.metti_in_coda([(pronto["file_id"], c, pronto["video"]) for c in chiavi])
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert fatte == chiavi and prova.turno.chi is None
    assert list(prova.come_va()["coda"]["guasti"]) == [f"{pronto['file_id']}:{chiavi[1]}"]
    assert prova.lavoro.guasto.startswith("Non riuscite: 1 su 3.")


def test_mentre_lavora_si_aggiunge_si_toglie_e_non_si_ripete(pronto, monkeypatch):
    partita, avanti, fatte = threading.Event(), threading.Event(), []

    def corri(prova, chiave):
        fatte.append(chiave)
        partita.set()
        assert avanti.wait(10.0)

    prova, _, (a, b, c) = _con_la_coda(pronto, monkeypatch, corri)
    file_id, video = pronto["file_id"], pronto["video"]
    prova.metti_in_coda([(file_id, a, video)])
    assert partita.wait(10.0)
    assert not prova.metti_in_coda([(file_id, a, video)])
    assert prova.metti_in_coda([(file_id, b, video), (file_id, c, video)])
    assert not prova.metti_in_coda([(file_id, c, video)])
    assert prova.togli_dalla_coda(file_id, b) and not prova.togli_dalla_coda(file_id, a)
    avanti.set()
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert fatte == [a, c]


def test_ferma_svuota_la_coda_e_poi_si_riparte(pronto, monkeypatch):
    partita, fatte = threading.Event(), []

    def corri(prova, chiave):
        fatte.append(chiave)
        partita.set()
        if len(fatte) == 1:
            assert prova._fermati.wait(10.0)
        prova._controlla()

    prova, _, chiavi = _con_la_coda(pronto, monkeypatch, corri)
    tutte = [(pronto["file_id"], c, pronto["video"]) for c in chiavi]
    prova.metti_in_coda(tutte)
    assert partita.wait(10.0)
    prova.ferma(10.0)
    assert fatte == chiavi[:1] and prova.come_va()["coda"]["attesa"] == []
    assert prova.metti_in_coda(tutte[1:])
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert fatte == chiavi and not prova.lavoro.guasto


def _riaperta(prova):
    return prova_sul_video.ProvaSulVideo(prova.archivio, turno=prova.turno,
                                         al_clic=prova.al_clic)


def test_la_fila_resta_dopo_la_chiusura_e_dopo_ferma(pronto, monkeypatch):
    partita, avanti, fatte = threading.Event(), threading.Event(), []

    def corri(prova, chiave):
        fatte.append(chiave)
        partita.set()
        while not prova._fermati.wait(0.01) and not avanti.is_set():
            continue
        prova._controlla()

    prova, _, chiavi = _con_la_coda(pronto, monkeypatch, corri)
    file_id = pronto["file_id"]
    tutte = [(file_id, c, pronto["video"]) for c in chiavi]
    nomi = [f"{file_id}:{c}" for c in chiavi]
    prova.metti_in_coda(tutte)
    assert partita.wait(10.0)
    assert _riaperta(prova).come_va()["coda"]["ferme"] == nomi
    prova.ferma(10.0)
    assert prova.come_va()["coda"]["ferme"] == nomi
    assert prova.togli_dalla_coda(file_id, chiavi[1])
    assert _riaperta(prova).come_va()["coda"]["ferme"] == [nomi[0], nomi[2]]
    avanti.set()
    prova.metti_in_coda([tutte[0]])
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert _riaperta(prova).come_va()["coda"]["ferme"] == [nomi[2]]
    prova.svuota()
    assert _riaperta(prova).come_va()["coda"]["ferme"] == []


def test_chiudendo_il_programma_la_fila_non_si_svuota_se_sam_si_spegne(pronto, monkeypatch):
    from officina.web.strade import generale

    partita, fatte = threading.Event(), []

    def corri(prova, chiave):
        fatte.append(chiave)
        partita.set()
        prova._fermati.wait(5.0)
        raise ErroreOfficina("SAM si è chiuso.", codice="ritocco_chiuso")

    prova, _, chiavi = _con_la_coda(pronto, monkeypatch, corri)
    monkeypatch.setattr(prova_sul_video, "_prova", prova)
    prova.metti_in_coda([(pronto["file_id"], c, pronto["video"]) for c in chiavi])
    assert partita.wait(10.0)
    assert prova_sul_video.sta_girando()
    generale.ferma_tutto(3.0)
    assert not prova.lavoro.sta_lavorando and fatte == chiavi[:1]
    assert _riaperta(prova).come_va()["coda"]["ferme"] == [
        f"{pronto['file_id']}:{c}" for c in chiavi]


def test_a_fila_finita_non_resta_niente_e_una_fila_rovinata_non_blocca(pronto, monkeypatch):
    prova, _, chiavi = _con_la_coda(pronto, monkeypatch, lambda prova, chiave: None)
    prova.metti_in_coda([(pronto["file_id"], c, pronto["video"]) for c in chiavi])
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert prova_sul_video.fila_salvata(pronto["archivio"]) == []
    for rovinata in ("non json", "[1]", '{"a": 1}', '[["x", 2]]'):
        pronto["archivio"].imposta(prova_sul_video.FILA, rovinata)
        assert _riaperta(prova).come_va()["coda"]["ferme"] == []


def test_la_pagina_mette_in_coda_e_toglie(pronto, monkeypatch):
    from officina.archivio import accesso
    from officina.web.strade import prova_sul_video as strada

    partita, avanti, video_chiesti = threading.Event(), threading.Event(), []

    def corri(prova, chiave):
        partita.set()
        assert avanti.wait(10.0)

    prova, _, chiavi = _con_la_coda(pronto, monkeypatch, corri)
    monkeypatch.setattr(prova_sul_video, "la_prova", lambda archivio: prova)
    monkeypatch.setattr(accesso, "aperto", lambda: pronto["archivio"])
    monkeypatch.setattr(strada, "_trova_il_video",
                        lambda file_id: video_chiesti.append(file_id) or pronto["video"])
    voci = [{"file_id": pronto["file_id"], "chiave": c} for c in chiavi]
    strada._avvia({"voci": voci})
    assert partita.wait(10.0)
    assert len(video_chiesti) == 1
    assert len(strada._stato()["coda"]["attesa"]) == 2
    assert len(strada._togli(voci[2])["coda"]["attesa"]) == 1
    avanti.set()
    assert prova.lavoro.aspetta_che_finisca(10.0)
    assert len(video_chiesti) == 2
    for sbagliate in ([], [1], "tutte", [{"file_id": 1}]):
        with pytest.raises((TypeError, ValueError)):
            strada._avvia({"voci": sbagliate})


def test_solo_in_avanti_si_segue_come_nelle_sagome():
    m = b"m"
    tenute = {4: m, 24: m, 40: b"", 48: m}
    nascoste = [0, 8, 20, 28, 36, 44, 56]
    tratti = prova_sul_video.tratti_in_avanti(tenute, nascoste, QUANTI)
    assert {(t.da, t.inizio, t.fine) for t in tratti} == {
        (4, 0, 3), (4, 5, 20), (24, 25, 36), (48, 44, 47), (48, 49, 56)}
    for nascosta in nascoste:
        assert sum(t.inizio <= nascosta <= t.fine for t in tratti) == 1
    for tratto in tratti:
        assert set(tratto.guide) <= {4, 24, 48}
    assert prova_sul_video.tratti_in_avanti({40: b""}, [44], QUANTI) == []
    due_lati = prova_sul_video.tratti_per({4: m, 24: m}, [8, 20], QUANTI)
    assert {(t.da, t.inizio, t.fine) for t in due_lati} == {(4, 5, 8), (24, 20, 23)}


def test_i_confronti_usano_gli_stessi_tratti_e_non_accendono_niente(pronto, monkeypatch):
    prova, al_clic = _prova(pronto, _bravi(futuro=solo_facili, lontane_futuro=sempre),
                            monkeypatch)
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    per_modo = {_modo(c["opzioni"]): c for c in al_clic.chiamate}
    assert _solo_sue(per_modo["futuro"]["opzioni"]) == {segui.GUIDA_DAVANTI: True}
    assert _solo_sue(per_modo["lontane_futuro"]["opzioni"]) == {
        ml.DESCRITTORE: "disegnato", ml.LONTANE: True, segui.GUIDA_DAVANTI: True}
    assert all(segui.MEMORIA_PULITA not in (c["opzioni"] or {}) for c in al_clic.chiamate)
    tratti = per_modo["vecchia"]["tratti"]
    assert _solo_sue(per_modo["prudente"]["opzioni"]) == {
        **_solo_sue(per_modo["lontane_futuro"]["opzioni"]),
        correttore.PRUDENTE: prova_sul_video.PRUDENZE}
    assert _solo_sue(per_modo["prudente_dentro"]["opzioni"]) == {
        **_solo_sue(per_modo["lontane_futuro"]["opzioni"]),
        correttore.DENTRO: prova_sul_video.PRUDENZA_DENTRO}
    for modo in ("lontane", "futuro", "lontane_futuro", "prudente", "prudente_dentro"):
        assert per_modo[modo]["tratti"] == tratti
    assert per_modo["avanti"]["tratti"] != tratti
    esito = prova_sul_video.esiti_salvati(pronto["archivio"])[
        f"{pronto['file_id']}:{pronto['chiave']}"]
    assert {cosa: d["motivo"] for cosa, d in esito["misure"].items()} == {
        "due_lati": "non_batte_sul_totale", "futuro": "non_batte_sui_difficili",
        "lontane_futuro": "batte", "insieme_e_lontane": "batte", "insieme_e_futuro": "batte",
        "prudente": "non_batte_sul_totale", "prudente_e_due": "non_batte_sul_totale",
        "prudente_dentro": "non_batte_sul_totale", "dentro_e_due": "non_batte_sul_totale",
        "dentro_e_fuori": "non_batte_sul_totale"}
    prudenze = esito["prudenze"]
    assert set(prudenze) == {"0", "2", "4"}
    assert prudenze["4"]["totale"]["iou"] == 1.0 and prudenze["4"]["totale"]["meglio"] > 0
    assert esito["dove_manca"]["totale"]["fotogrammi"] > 0
    assert esito["dove_manca"]["totale"]["pieno"] > 0
    testo = prova_sul_video.dettagli(
        [{"numero": 1, "file_id": pronto["file_id"], "chiave": pronto["chiave"], "quante": 1}],
        prova_sul_video.esiti_salvati(pronto["archivio"]), {})
    assert "prudenza 2, contro vecchia" in testo and "dove manca (prudente," in testo
    assert "dove manca (prudente_dentro," in testo
    assert set(esito["risultati"]) == {"lontane", "impara", "insieme"}
    assert esito["accesi"] == {"lontane": False, "impara": False}
    assert prova_sul_video.opzioni(pronto["archivio"], pronto["file_id"],
                                   {1: pronto["chiave"]}) == {}


def test_il_conto_dei_fotogrammi_non_conta_due_volte_e_non_torna_indietro():
    segnati = []
    conto = tempi_della_prova.Conto({"a": 1.0, "b": 3.0}, {"a": 10, "b": 10},
                                    lambda fatti, totale: segnati.append(fatti / totale))
    conto.comincia("a")
    voci = [(f, 0, b"", 0.9) for f in range(5)]
    conto.arrivati(voci)
    conto.arrivati(voci)
    assert segnati == [0.0, 0.125, 0.125]
    conto.comincia("b")
    assert segnati[-1] == 0.25
    conto.arrivati([(f, 0, b"", 0.9) for f in range(10)])
    assert segnati[-1] == 1.0


def test_i_tempi_si_ricordano_e_danno_la_previsione_della_coda(pronto, monkeypatch):
    archivio = pronto["archivio"]
    lunghi = dict.fromkeys(prova_sul_video.SEMPRE, 100)
    assert tempi_della_prova.previsti({}, 100, lunghi) is None
    tempi_della_prova.ricorda(archivio, "vecchia", 5.0, 10)
    assert tempi_della_prova.salvati(archivio) == {}
    for cosa in (tempi_della_prova.PREPARA, *prova_sul_video.SEMPRE):
        tempi_della_prova.ricorda(archivio, cosa, 200.0, 100)
    tempi = tempi_della_prova.salvati(archivio)
    assert tempi_della_prova.previsti(tempi, 100, lunghi) == 1600.0
    senza_uno = {k: t for k, t in tempi.items() if k != prova_sul_video.DENTRO}
    assert tempi_della_prova.previsti(senza_uno, 100, lunghi) == 1600.0
    prova, _ = _prova(pronto, _bravi(), monkeypatch)
    assert prova._manca_alla_coda(60) is None
    prova._coda.append((1, 2, None))
    assert prova._manca_alla_coda(60) is None
    prova._misure[(1, 2)] = (100, 100)
    assert prova._manca_alla_coda(60) == 1660
    assert prova._manca_alla_coda(None) is None
    archivio.imposta(tempi_della_prova.CHIAVE, "[1]")
    assert tempi_della_prova.salvati(archivio) == {}


def test_coi_tempi_ricordati_la_stima_c_e_dal_primo_modo(pronto, monkeypatch):
    for cosa in (tempi_della_prova.PREPARA, *prova_sul_video.SEMPRE):
        tempi_della_prova.ricorda(pronto["archivio"], cosa, 1000.0, 100)
    prova, al_clic = _prova(pronto, _bravi(), monkeypatch, imparato=None)
    viste = []
    vero = al_clic.segui
    al_clic.segui = lambda *a, **k: (viste.append(prova.come_va()["manca"]), vero(*a, **k))[1]
    prova._corri(pronto["file_id"], pronto["chiave"], pronto["video"])
    assert viste[0] is not None and viste[0] > 0


def test_la_fila_si_stima_con_la_velocita_di_adesso(pronto, monkeypatch):
    ora = [0.0]
    vecchi = {tempi_della_prova.PREPARA: 1.0, "a": 4.0, "b": 2.0}
    conto = tempi_della_prova.Conto(vecchi, {"a": 100, "b": 100}, lambda *_: None,
                                    orologio=lambda: ora[0])
    assert conto.tempi_di_adesso() == vecchi
    conto.comincia("a")
    ora[0] = 40.0
    conto.arrivati([(f, 0, b"", 0.9) for f in range(20)])
    assert conto.tempi_di_adesso() == vecchi
    ora[0] = 200.0
    conto.arrivati([(f, 0, b"", 0.9) for f in range(100)])
    assert conto.tempi_di_adesso() == {tempi_della_prova.PREPARA: 1.0, "a": 2.0, "b": 1.0}
    conto.comincia("b")
    ora[0] = 500.0
    conto.arrivati([(f, 0, b"", 0.9) for f in range(100)])
    assert conto.tempi_di_adesso() == {tempi_della_prova.PREPARA: 1.0, "a": 2.0, "b": 3.0}
    prova, _ = _prova(pronto, _bravi(), monkeypatch)
    for cosa in (tempi_della_prova.PREPARA, *prova_sul_video.SEMPRE):
        tempi_della_prova.ricorda(pronto["archivio"], cosa, 400.0, 100)
    prova._coda.append((1, 2, None))
    prova._misure[(1, 2)] = (100, 100)
    lenta = prova._manca_alla_coda(0)
    prova._conto = tempi_della_prova.Conto(
        tempi_della_prova.salvati(pronto["archivio"]), {prova_sul_video.VECCHIA: 100},
        lambda *_: None, orologio=lambda: ora[0])
    prova._conto.comincia(prova_sul_video.VECCHIA)
    ora[0] += 200.0
    prova._conto.arrivati([(f, 0, b"", 0.9) for f in range(100)])
    assert prova._manca_alla_coda(0) == 400 + (lenta - 400) / 2
