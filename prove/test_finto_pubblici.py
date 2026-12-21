from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

from officina.finto import pubblici
from strumenti.archivio_di_prova import commons, dimensioni, finzioni, selezione, video

PERCORSO = Path(__file__).resolve().parents[1] / "officina" / "finto" / "pubblici.json"
ESADECIMALE_16 = re.compile(r"^[0-9a-f]{16}$")
ESADECIMALE_64 = re.compile(r"^[0-9a-f]{64}$")
ESADECIMALE_40 = re.compile(r"^[0-9a-f]{40}$")
LICENZE_VIDEO = re.compile(r"^(CC0|pubblico dominio|CC BY [0-9.]+|CC BY-SA [0-9.]+)$")
DATA = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
GRUPPI_FOTO = {"persone": 240, "animali": 90, "citta": 90, "natura": 90, "cibo_oggetti": 90}

CAMPI_FOTO = ("id", "url", "sha256", "byte", "larghezza", "altezza", "rotazione", "autore",
              "url_autore", "pagina", "licenza", "url_licenza", "titolo", "gruppo",
              "etichette", "riquadri", "sagome", "difficolta", "data", "fuso_minuti",
              "luogo", "lato_lungo_finale", "proporzione")
CAMPI_VIDEO = ("titolo_file", "url", "pagina", "sha1", "byte", "durata_s", "larghezza",
               "altezza", "fps", "autore", "licenza", "data", "luogo", "gruppo")


@pytest.fixture(scope="module")
def elenco() -> dict:
    return pubblici.leggi(PERCORSO)


def test_ci_sono_le_quantita_chieste(elenco):
    assert len(elenco["foto"]) == 600
    assert len(elenco["video"]) == 60
    assert len(elenco["live"]) == 40
    assert len(elenco["doppioni"]) == 20
    assert len(elenco["rotti"]) == 5


def test_le_foto_hanno_tutti_i_campi_e_nessun_id_ripetuto(elenco):
    identificatori = [f["id"] for f in elenco["foto"]]
    assert len(set(identificatori)) == len(identificatori)
    for foto in elenco["foto"]:
        for campo in CAMPI_FOTO:
            assert campo in foto, (foto["id"], campo)
        assert ESADECIMALE_16.match(foto["id"])
        assert ESADECIMALE_64.match(foto["sha256"])
        assert foto["byte"] > 0 and foto["larghezza"] > 0 and foto["altezza"] > 0
        assert foto["url"].startswith("https://open-images-dataset.s3.amazonaws.com/validation/")
        assert foto["autore"] and foto["pagina"].startswith("http")


def test_le_foto_sono_tutte_con_licenza_cc_by_2_0(elenco):
    assert {f["licenza"] for f in elenco["foto"]} == {"CC BY 2.0"}
    assert {f["url_licenza"] for f in elenco["foto"]} == {
        "https://creativecommons.org/licenses/by/2.0/"}
    assert elenco["fonti"]["foto"]["licenza_annotazioni"] == "CC BY 4.0"


def test_le_foto_non_hanno_sha256_uguali(elenco):
    impronte = [f["sha256"] for f in elenco["foto"]]
    assert len(set(impronte)) == len(impronte)


def test_le_quote_dei_gruppi_sono_quelle_chieste(elenco):
    assert dict(Counter(f["gruppo"] for f in elenco["foto"])) == GRUPPI_FOTO


def test_le_persone_hanno_etichette_di_persone_e_gli_altri_no(elenco):
    nomi_persona = set(selezione.ETICHETTE_PERSONA)
    for foto in elenco["foto"]:
        nomi = {e["nome"] for e in foto["etichette"]}
        assert bool(nomi & nomi_persona) == (foto["gruppo"] == "persone"), foto["id"]


def test_le_etichette_hanno_nome_e_codice(elenco):
    for foto in elenco["foto"]:
        assert foto["etichette"]
        for etichetta in foto["etichette"]:
            assert etichetta["id"].startswith("/") and etichetta["nome"]


def test_i_riquadri_sono_dentro_la_foto(elenco):
    for foto in elenco["foto"]:
        for r in foto["riquadri"]:
            assert 0 <= r["x0"] < r["x1"] <= 1 and 0 <= r["y0"] < r["y1"] <= 1
            for campo in ("coperto", "tagliato", "gruppo"):
                assert isinstance(r[campo], bool)


def test_le_sagome_sono_almeno_meta_e_puntano_a_un_riquadro(elenco):
    con_sagome = [f for f in elenco["foto"] if f["sagome"]]
    assert len(con_sagome) >= 300
    for foto in con_sagome:
        for sagoma in foto["sagome"]:
            assert sagoma["file"].startswith(foto["id"])
            assert sagoma["archivio"].endswith(f"validation-masks-{sagoma['file'][0]}.zip")
            assert sagoma["id_riquadro"] and sagoma["byte"] > 0
            assert 0 <= sagoma["x0"] < sagoma["x1"] <= 1


def test_i_casi_difficili_sono_almeno_un_terzo_e_tornano_con_le_soglie(elenco):
    soglie = elenco["soglie"]
    difficili = 0
    for foto in elenco["foto"]:
        misure = foto["difficolta"]["misure"]
        assert foto["difficolta"]["cause"] == selezione.cause_di(misure, soglie), foto["id"]
        difficili += bool(foto["difficolta"]["cause"])
    assert difficili >= 200
    assert difficili <= int(600 * selezione.LIMITE_DIFFICILI_MASSIMO)


def test_ogni_causa_di_difficolta_e_presente(elenco):
    cause = Counter(c for f in elenco["foto"] for c in f["difficolta"]["cause"])
    for nome in ("buio", "sfocato", "piccoli", "coperti_o_tagliati", "gruppi"):
        assert cause[nome] >= 40, nome


def test_ci_sono_foto_verticali_e_orizzontali_di_ogni_proporzione(elenco):
    proporzioni = Counter(f["proporzione"] for f in elenco["foto"])
    for nome in selezione.CLASSI_PROPORZIONE:
        assert proporzioni[nome] >= 15, nome
    for foto in elenco["foto"]:
        mostrate = selezione.misure_mostrate(foto["larghezza"], foto["altezza"], foto["rotazione"])
        assert selezione.classe_proporzione(*mostrate) == foto["proporzione"]


def test_ci_sono_titoli_lunghi_accentati_e_foto_con_una_sola_etichetta(elenco):
    foto = elenco["foto"]
    assert sum(not f["titolo"].isascii() for f in foto) >= 30
    assert sum(len(f["titolo"]) >= elenco["soglie"]["titolo_lungo_caratteri"] for f in foto) >= 25
    assert sum(len(f["etichette"]) <= 2 for f in foto) >= 25
    assert sum(len(f["etichette"]) >= elenco["soglie"]["etichette_molte_minime"]
               for f in foto) >= 40


def test_le_misure_finali_sono_varie(elenco):
    lati = Counter(f["lato_lungo_finale"] for f in elenco["foto"])
    assert sum(n for lato, n in lati.items() if lato < 1024) >= 40
    assert sum(n for lato, n in lati.items() if lato > 1024) >= 30


def test_le_date_e_i_luoghi_inventati_sono_sparsi_e_plausibili(elenco):
    voci = elenco["foto"] + elenco["video"]
    senza_data = sum(1 for v in voci if v["data"] is None)
    con_luogo = sum(1 for v in voci if v["luogo"] is not None)
    assert 0.02 <= senza_data / len(voci) <= 0.09
    assert 0.5 <= con_luogo / len(voci) <= 0.7
    anni = Counter(int(v["data"][:4]) for v in voci if v["data"])
    assert min(anni) == 2015 and max(anni) == 2026
    assert all(anni[a] >= 20 for a in range(2015, 2027))
    for voce in voci:
        if voce["data"]:
            assert DATA.match(voce["data"]) and isinstance(voce["fuso_minuti"], int)
            assert voce["data"] <= "2026-12-20T00:00:00"
        if voce["luogo"]:
            assert -90 <= voce["luogo"]["latitudine"] <= 90
            assert -180 <= voce["luogo"]["longitudine"] <= 180


def test_le_foto_buie_sono_scattate_di_sera_o_di_notte(elenco):
    for foto in elenco["foto"]:
        if foto["data"] and "buio" in foto["difficolta"]["cause"]:
            ora = int(foto["data"][11:13])
            assert ora >= 19 or ora <= 5


def test_i_video_hanno_licenze_ammesse_e_i_campi(elenco):
    url = [v["url"] for v in elenco["video"]]
    assert len(set(url)) == len(url)
    for voce in elenco["video"]:
        for campo in CAMPI_VIDEO:
            assert campo in voce, (voce["titolo_file"], campo)
        assert LICENZE_VIDEO.match(voce["licenza"]), voce["licenza"]
        assert ESADECIMALE_40.match(voce["sha1"])
        assert voce["url"].startswith("https://upload.wikimedia.org/")
        assert voce["pagina"].startswith("https://commons.wikimedia.org/")
        assert voce["autore"] and "<" not in voce["autore"]


def test_i_video_stanno_nei_limiti_di_durata_peso_e_totale(elenco):
    totale = 0
    for voce in elenco["video"]:
        assert video.DURATA_MINIMA_S <= voce["durata_s"] <= video.DURATA_MASSIMA_S
        assert 0 < voce["byte"] <= 300_000_000
        assert voce["fps"] and voce["larghezza"] >= 320
        totale += voce["byte"]
    assert totale <= 6_000_000_000


def test_i_video_sono_vari(elenco):
    voci = elenco["video"]
    assert min(v["durata_s"] for v in voci) <= 10 and max(v["durata_s"] for v in voci) >= 120
    risoluzioni = Counter(v["risoluzione"] for v in voci)
    assert risoluzioni["480p"] >= 3 and risoluzioni["4K"] >= 2
    assert sum(v["altezza"] > v["larghezza"] for v in voci) >= 4
    assert {video.fps_nominale(v["fps"]) for v in voci} >= {24, 25, 30}
    assert len({v["gruppo"] for v in voci}) == 5
    assert sum(not v["titolo_file"].isascii() for v in voci) >= 1


def test_i_live_photo_vengono_da_video_della_lista_e_stanno_dentro_al_video(elenco):
    per_url = {v["url"]: v for v in elenco["video"]}
    visti = set()
    for pezzo in elenco["live"]:
        origine = per_url[pezzo["video"]]
        assert pezzo["video"] not in visti
        visti.add(pezzo["video"])
        assert pezzo["durata_s"] == 3.0
        assert 0 <= pezzo["inizio_s"] <= pezzo["istante_s"] <= pezzo["inizio_s"] + 3.0
        assert pezzo["inizio_s"] + pezzo["durata_s"] <= origine["durata_s"]


def test_i_doppioni_e_i_rotti_sono_foto_della_lista_e_non_si_sovrappongono(elenco):
    identificatori = {f["id"] for f in elenco["foto"]}
    doppi = [d["id"] for d in elenco["doppioni"]]
    rotti = [r["id"] for r in elenco["rotti"]]
    assert set(doppi) <= identificatori and set(rotti) <= identificatori
    assert len(set(doppi)) == 20 and len(set(rotti)) == 5 and not set(doppi) & set(rotti)
    modi = Counter(d["modo"] for d in elenco["doppioni"])
    assert set(modi) == {"identico", "ricompresso", "rimpicciolito"}
    for d in elenco["doppioni"]:
        if d["modo"] == "ricompresso":
            assert 1 <= d["qualita"] <= 100
        if d["modo"] == "rimpicciolito":
            assert d["lato_lungo"] < 1024
    assert {r["modo"] for r in elenco["rotti"]} == {"troncato", "intestazione_rovinata"}


def test_lo_stesso_seme_da_la_stessa_scelta():
    candidati = []
    for numero in range(300):
        cause = ["buio"] if numero % 5 == 0 else []
        candidato = {"id": f"{numero:016x}", "gruppo": "a" if numero % 3 else "b",
                     "cause": cause, "byte": 1000,
                     "segni": ["difficile", "causa:buio"] if cause else ["x"]}
        candidati.append(candidato)
    quote = {"a": 20, "b": 10}
    obiettivi = {"difficile": 10, "x": 5}
    uno = selezione.scegli(candidati, quote, obiettivi, 7)
    due = selezione.scegli(list(reversed(candidati)), quote, obiettivi, 7)
    assert [c["id"] for c in uno] == [c["id"] for c in due]
    assert Counter(c["gruppo"] for c in uno) == quote
    assert sum(1 for c in uno if c["cause"]) >= 10
    altro = selezione.scegli(candidati, quote, obiettivi, 8)
    assert [c["id"] for c in altro] != [c["id"] for c in uno]


def test_il_tetto_dei_difficili_si_rispetta():
    candidati = [{"id": f"{n:016x}", "gruppo": "a", "cause": ["buio"],
                  "segni": ["difficile"]} for n in range(50)]
    candidati += [{"id": f"{n + 100:016x}", "gruppo": "a", "cause": [],
                   "segni": ["x"]} for n in range(50)]
    scelti = selezione.scegli(candidati, {"a": 20}, {"difficile": 20}, 1,
                              selezione.tetto_dei_difficili)
    assert len(scelti) == 20
    assert sum(1 for c in scelti if c["cause"]) == int(20 * selezione.LIMITE_DIFFICILI_MASSIMO)


def test_le_classi_di_proporzione_seguono_i_formati_della_fotografia():
    assert selezione.classe_proporzione(1000, 2000) == "molto_verticale"
    assert selezione.classe_proporzione(2, 3) == "verticale"
    assert selezione.classe_proporzione(3, 4) == "verticale"
    assert selezione.classe_proporzione(1, 1) == "quadrata"
    assert selezione.classe_proporzione(4, 3) == "orizzontale"
    assert selezione.classe_proporzione(16, 9) == "orizzontale"
    assert selezione.classe_proporzione(1900, 1000) == "molto_larga"
    assert selezione.classe_proporzione(2, 1) == "panoramica"
    assert selezione.misure_mostrate(1024, 768, 270) == (768, 1024)
    assert selezione.misure_mostrate(1024, 768, None) == (1024, 768)


def test_le_licenze_ammesse_dei_video():
    ammesse = {
        "CC0": "CC0", "CC0 1.0": "CC0", "Public domain": "pubblico dominio",
        "PD": "pubblico dominio", "CC BY 4.0": "CC BY 4.0",
        "CC BY-SA 3.0": "CC BY-SA 3.0", "CC BY-SA 2.5": "CC BY-SA 2.5",
        "CC BY 2.0": "CC BY 2.0",
    }
    for scritta, attesa in ammesse.items():
        assert commons.licenza_ammessa(scritta) == attesa, scritta
    for scritta in ("CC BY-NC 4.0", "CC BY-ND 4.0", "GFDL", "Attribution", "", "Copyrighted free use"):
        assert commons.licenza_ammessa(scritta) is None, scritta


def test_le_classi_dei_video():
    assert video.classe_durata(5) == "fino_a_10s" and video.classe_durata(180) == "fino_a_180s"
    assert video.classe_risoluzione(854, 480) == "480p"
    assert video.classe_risoluzione(1080, 1920) == "1080p"
    assert video.classe_risoluzione(3840, 2160) == "4K"
    assert video.fps_nominale(29.97) == 30 and video.fps_nominale(23.976) == 24
    assert video.fps_nominale(59.94) == 60 and video.fps_nominale(15) is None


def test_la_misura_del_jpeg_si_legge_dall_inizio_del_file(tmp_path):
    from PIL import Image
    percorso = tmp_path / "a.jpg"
    Image.new("RGB", (300, 120), (10, 20, 30)).save(percorso, "JPEG")
    dati = percorso.read_bytes()
    assert dimensioni.misure_da_jpeg(dati[:600]) == (300, 120)
    assert dimensioni.misure_da_jpeg(b"non un jpeg") is None


def test_le_date_inventate_sono_le_stesse_a_ogni_giro():
    eventi = finzioni.costruisci_eventi(5)
    uno = finzioni.data_e_luogo(5, "abc", False, eventi)
    due = finzioni.data_e_luogo(5, "abc", False, finzioni.costruisci_eventi(5))
    assert uno == due
    assert finzioni.lato_lungo_finale(5, "abc") == finzioni.lato_lungo_finale(5, "abc")
    notte = [finzioni.data_e_luogo(5, f"id{n}", True, eventi) for n in range(200)]
    for voce in notte:
        if voce["data"]:
            ora = int(voce["data"][11:13])
            assert ora >= 19 or ora <= 5


def test_la_forma_compatta_torna_identica_e_resta_sotto_i_due_mega():
    scritto = PERCORSO.read_text(encoding="utf-8")
    assert len(scritto.encode("utf-8")) < 2 * 1024 * 1024
    pieno = pubblici.leggi(PERCORSO)
    assert pubblici.testo(pieno) == scritto
    assert pubblici.espandi(pubblici.compatta(pieno)) == pieno
    riquadro = next(r for f in pieno["foto"] for r in f["riquadri"])
    assert list(riquadro)[:2] == ["id_etichetta", "etichetta"]
    assert all(campo in riquadro for campo in pubblici.FALSI_SOTTINTESI)
