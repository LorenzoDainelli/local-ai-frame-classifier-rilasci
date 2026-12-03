from __future__ import annotations

import hashlib
import json

import pytest

from officina.descrittori.scaricamento import ScaricamentoFallito
from officina.miglioria import pelle_fonti, scaricamento, seedvr2
from prove.test_miglioria_seedvr2 import finto

__all__ = ["finto"]

CONFIG_3B = "configs_3b/main.yaml"


def _sha(dati: bytes) -> str:
    return hashlib.sha256(dati).hexdigest()


@pytest.fixture
def finto3b(finto):
    finto["testi"][CONFIG_3B] = b"dit: 3b\n"
    finto["pesi"][seedvr2.DIT_3B] = b"dit-3b-finto"
    posto = scaricamento.TERZI / "seedvr2.json"
    atteso = json.loads(posto.read_text(encoding="utf-8"))
    atteso["facoltativi"] = {seedvr2.FACOLTATIVO_3B: {
        "file": {CONFIG_3B: _sha(finto["testi"][CONFIG_3B])},
        "pesi": [{"nome": seedvr2.DIT_3B, "repo": "esempio/pesi",
                  "sha256": _sha(finto["pesi"][seedvr2.DIT_3B]), "byte_circa": 12}]}}
    posto.write_text(json.dumps(atteso), encoding="utf-8")
    return finto


def _base(finto) -> None:
    scaricamento.scarica(finto["modelli"], prendi_testo=finto["prendi_testo"],
                         prendi_peso=finto["prendi_peso"])


def _tre(finto, **altro):
    return seedvr2.scarica_il_3b(finto["modelli"], prendi_testo=finto["prendi_testo"],
                                 prendi_peso=finto["prendi_peso"], **altro)


def test_il_manifesto_vero_ha_il_3b_a_parte():
    from strumenti.manifesto_seedvr2 import PESI

    atteso = scaricamento.manifesto()
    voluto = seedvr2.facoltativo_3b()
    assert voluto["file"] == {CONFIG_3B: ("d3d100f90891ad7d60eb4c72fdb125fb"
                                          "7b3a774bfc48f4d4a570cf71b3126961")}
    assert [p["nome"] for p in voluto["pesi"]] == [seedvr2.DIT_3B]
    peso = voluto["pesi"][0]
    assert peso["repo"] == "numz/SeedVR2_comfyUI"
    assert peso["sha256"] == ("2fd0e03a3dad24e07086750360727ca4"
                              "37de4ecd456f769856e960ae93e2b304")
    assert 6 * 10 ** 9 < seedvr2.byte_circa_3b() < 7 * 10 ** 9
    assert CONFIG_3B not in atteso["file"]
    assert atteso["pesi"] == PESI
    assert seedvr2.DIT_3B not in {p["nome"] for p in atteso["pesi"]}
    assert list(atteso)[-1] == "facoltativi"
    assert sum(n.startswith("src/models/dit_3b/") for n in atteso["file"]) == 16


def test_il_3b_si_riconosce_come_il_nodo():
    assert seedvr2.e_un_3b(seedvr2.DIT_3B)
    assert not seedvr2.e_un_3b(seedvr2.DIT)
    assert not seedvr2.e_un_3b(pelle_fonti.NITIDO)


def _byte_7b_per_blocco(d: int = 3072, testa: int = 128) -> int:
    attenzione = d * 3 * d + d * d + d + 2 * testa
    mlp = d * 4 * d + 4 * d + 4 * d * d + d
    return 2 * 2 * (attenzione + mlp + 6 * d)


def _byte_7b_fuori(d: int = 3072) -> int:
    return 2 * (132 * d + d + 5120 * d + d + 256 * d + d + d * d + d + d * 6 * d + 6 * d
                + d * 64 + 64)


def _byte_3b_per_blocco(numero: int, d: int = 2560, testa: int = 128) -> int:
    nascosta = 256 * ((int(2 * d * 4 / 3) + 255) // 256)
    attenzione = d * 3 * d + d * d + d + 2 * testa
    resto = 3 * d * nascosta + 6 * d
    return 2 * (2 * (attenzione + resto) if numero < 10 else attenzione + resto)


def _byte_3b_fuori(d: int = 2560) -> int:
    return 2 * (132 * d + d + 5120 * d + d + 256 * d + d + d * d + d + d * 6 * d + 6 * d
                + d * 64 + 64 + 3 * d)


def test_il_conto_dei_pesi_torna_col_file_vero_del_7b():
    totale = 36 * _byte_7b_per_blocco() + _byte_7b_fuori()
    assert 0 < pelle_fonti.NITIDO_BYTE - totale < 2 ** 20
    totale_3b = sum(_byte_3b_per_blocco(i) for i in range(32)) + _byte_3b_fuori()
    assert abs(seedvr2.byte_circa_3b() - totale_3b) < 0.01 * totale_3b


def test_nella_scheda_il_3b_non_tiene_piu_pesi_del_7b():
    nel_7b = _byte_7b_fuori() + (36 - seedvr2.BLOCCHI_NORMALI) * _byte_7b_per_blocco()

    def nel_3b(fuori: int) -> int:
        return _byte_3b_fuori() + sum(_byte_3b_per_blocco(i) for i in range(fuori, 32))

    assert nel_3b(seedvr2.BLOCCHI_NORMALI_3B) <= nel_7b
    assert nel_3b(seedvr2.BLOCCHI_NORMALI_3B - 1) > nel_7b
    assert seedvr2.BLOCCHI_STRETTI_3B == 32


def test_le_impostazioni_seguono_il_dit():
    assert seedvr2.impostazioni()["blocks_to_swap"] == seedvr2.BLOCCHI_NORMALI
    assert seedvr2.impostazioni(dit=pelle_fonti.NITIDO)["blocks_to_swap"] == \
        seedvr2.BLOCCHI_NORMALI
    assert seedvr2.impostazioni(dit=seedvr2.DIT_3B)["blocks_to_swap"] == \
        seedvr2.BLOCCHI_NORMALI_3B
    assert seedvr2.impostazioni(False, True, seedvr2.DIT_3B)["blocks_to_swap"] == \
        seedvr2.BLOCCHI_NORMALI_3B + 1
    stretto = seedvr2.impostazioni(True, False, seedvr2.DIT_3B)
    assert stretto["blocks_to_swap"] == seedvr2.BLOCCHI_STRETTI_3B
    assert stretto["swap_io_components"]


def test_il_3b_non_serve_al_7b(finto3b):
    _base(finto3b)
    assert scaricamento.e_in_casa(finto3b["modelli"])
    assert not seedvr2.e_in_casa_3b(finto3b["modelli"])
    assert seedvr2.SeedVR2(cartella_modelli=str(finto3b["modelli"])).versione == "7b-fp16"
    with pytest.raises(seedvr2.MancaSeedVR2):
        seedvr2.SeedVR2(cartella_modelli=str(finto3b["modelli"]), dit=seedvr2.DIT_3B)
    assert seedvr2.DIT_3B not in finto3b["chiesti"]


def test_il_3b_senza_il_7b_non_si_scarica(finto3b):
    with pytest.raises(seedvr2.MancaSeedVR2):
        _tre(finto3b)
    assert finto3b["chiesti"] == []


def test_il_3b_si_aggiunge_senza_rompere_il_7b(finto3b):
    _base(finto3b)
    casa = _tre(finto3b)
    assert seedvr2.e_in_casa_3b(finto3b["modelli"])
    assert scaricamento.e_in_casa(finto3b["modelli"])
    assert scaricamento.motivo_del_codice_diverso(casa, scaricamento.manifesto()) is None
    assert not scaricamento.ha_una_versione_vecchia(finto3b["modelli"])
    assert (casa / "codice" / CONFIG_3B).read_bytes() == b"dit: 3b\n"
    assert (casa / "pesi" / seedvr2.DIT_3B).read_bytes() == b"dit-3b-finto"
    assert not (casa / "pesi.3b").exists()
    motore = seedvr2.SeedVR2(cartella_modelli=str(finto3b["modelli"]), dit=seedvr2.DIT_3B)
    assert motore.versione == "3b-fp16"
    assert motore.firma()["dit"] == seedvr2.DIT_3B
    assert motore.firma()["versione"] != seedvr2.SeedVR2.versione
    rumoroso = seedvr2.SeedVR2(cartella_modelli=str(finto3b["modelli"]), dit=seedvr2.DIT_3B,
                               rumore_latente=0.1)
    assert rumoroso.versione == "3b-fp16-0.1"


def test_il_3b_gia_buono_non_si_riscarica(finto3b):
    _base(finto3b)
    _tre(finto3b)
    finto3b["chiesti"].clear()
    _tre(finto3b)
    assert finto3b["chiesti"] == []
    (scaricamento.dove(finto3b["modelli"]) / "pesi" / (seedvr2.DIT_3B + ".controllato")
     ).unlink()
    _tre(finto3b)
    assert finto3b["chiesti"] == []
    assert seedvr2.e_in_casa_3b(finto3b["modelli"])


def test_un_peso_3b_diverso_non_entra(finto3b):
    _base(finto3b)
    finto3b["pesi"][seedvr2.DIT_3B] = b"altro"
    with pytest.raises(ScaricamentoFallito):
        _tre(finto3b)
    casa = scaricamento.dove(finto3b["modelli"])
    assert not (casa / "pesi" / seedvr2.DIT_3B).exists()
    assert not (casa / "pesi.3b").exists()
    assert not seedvr2.e_in_casa_3b(finto3b["modelli"])
    assert scaricamento.e_in_casa(finto3b["modelli"])


def test_un_codice_3b_diverso_non_entra(finto3b):
    _base(finto3b)
    finto3b["testi"][CONFIG_3B] = b"cattivo\n"
    with pytest.raises(ScaricamentoFallito):
        _tre(finto3b)
    casa = scaricamento.dove(finto3b["modelli"])
    assert not (casa / "codice" / CONFIG_3B).exists()
    assert seedvr2.DIT_3B not in finto3b["chiesti"]


def test_un_3b_toccato_dopo_non_si_usa(finto3b):
    _base(finto3b)
    _tre(finto3b)
    casa = scaricamento.dove(finto3b["modelli"])
    motore = seedvr2.SeedVR2(cartella_modelli=str(finto3b["modelli"]), dit=seedvr2.DIT_3B)
    (casa / "codice" / CONFIG_3B).write_bytes(b"cambiato\n")
    assert not seedvr2.e_in_casa_3b(finto3b["modelli"])
    assert scaricamento.e_in_casa(finto3b["modelli"])
    with pytest.raises(seedvr2.MancaSeedVR2):
        motore._carica()


def test_un_peso_3b_di_altra_misura_non_e_in_casa(finto3b):
    _base(finto3b)
    _tre(finto3b)
    (scaricamento.dove(finto3b["modelli"]) / "pesi" / seedvr2.DIT_3B).write_bytes(b"x")
    assert not seedvr2.e_in_casa_3b(finto3b["modelli"])


def test_senza_il_3b_nel_manifesto_non_si_scarica(finto):
    _base(finto)
    assert not seedvr2.e_in_casa_3b(finto["modelli"])
    with pytest.raises(seedvr2.MancaSeedVR2):
        _tre(finto)


def test_la_chiave_non_finisce_nel_messaggio_del_3b(finto3b):
    _base(finto3b)

    def rotto(repo, nome, cartella, chiave):
        raise OSError(f"rifiutato con {chiave}")

    with pytest.raises(ScaricamentoFallito) as preso:
        seedvr2.scarica_il_3b(finto3b["modelli"], prendi_testo=finto3b["prendi_testo"],
                              prendi_peso=rotto, chiave="hf_segreto_finto")
    assert "hf_segreto_finto" not in str(preso.value)


def test_il_3b_a_meta_riparte_da_dove_era_e_dice_quanto_manca(finto3b):
    _base(finto3b)
    giri = {"n": 0}
    trovati = []
    vero = finto3b["prendi_peso"]

    def a_meta(repo, nome, cartella, chiave):
        giri["n"] += 1
        meta = cartella / ".cache" / "pezzo.incomplete"
        if giri["n"] == 1:
            meta.parent.mkdir(parents=True, exist_ok=True)
            meta.write_bytes(b"dit-3b")
            raise OSError("rete caduta")
        trovati.append(meta.read_bytes())
        meta.unlink()
        return vero(repo, nome, cartella, chiave)

    with pytest.raises(ScaricamentoFallito):
        seedvr2.scarica_il_3b(finto3b["modelli"], prendi_testo=finto3b["prendi_testo"],
                              prendi_peso=a_meta)
    passi = []
    seedvr2.scarica_il_3b(finto3b["modelli"], prendi_testo=finto3b["prendi_testo"],
                          prendi_peso=a_meta, a_che_punto=lambda f, t: passi.append((f, t)))
    assert trovati == [b"dit-3b"]
    assert passi and all(t == 12 for _f, t in passi)
    assert seedvr2.e_in_casa_3b(finto3b["modelli"])
    assert not (scaricamento.dove(finto3b["modelli"]) / "pesi.3b").exists()


def test_il_3b_sbagliato_non_resta_neanche_a_meta(finto3b):
    _base(finto3b)
    vero = finto3b["prendi_peso"]

    def sbagliato(repo, nome, cartella, chiave):
        posto = vero(repo, nome, cartella, chiave)
        posto.write_bytes(b"altro")
        return posto

    with pytest.raises(ScaricamentoFallito):
        seedvr2.scarica_il_3b(finto3b["modelli"], prendi_testo=finto3b["prendi_testo"],
                              prendi_peso=sbagliato)
    assert not (scaricamento.dove(finto3b["modelli"]) / "pesi.3b").exists()
    assert not seedvr2.e_in_casa_3b(finto3b["modelli"])
