from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable

from officina.descrittori import torcia
from officina.descrittori.scaricamento import ScaricamentoFallito
from officina.miglioria import da_hf, scaricamento

REPO = "xiaomi-research/PROVE-Bench"
REVISIONE = "d87b93bd84c5144b6bacd9a6431e16980e064eaf"
RAMI = (("videos", "con.mp4"), ("gts", "senza.mp4"), ("masks", "buco.mp4"))
VIDEO = {
    "M_0061": (("buio", "ombra"), (
        "3184a2f4450746107591f5db9aa2c6762a2c8ab3114ad64e4e8b31e778af5f24",
        "a84053e678624d80396239ec9d239eb9f09b887366bc1a97ff73389f5a43b58a",
        "f790b79c6f0e6702ff4f38816c3d91fea966cad561a05cc017a85e567beec2bd",
    )),
    "M_0012": (("sfondo fitto",), (
        "62abe87b4c7a25f3f5ee70ce7ba23db5d38795a6ce6591322e6801b7791f3759",
        "1ee2b40ef730d00f9e515d4b8120a98f29125489b1d2a5b1612b45e318d32cc4",
        "0d2aee81e13e3025d4dc869483ba8faf0e83a4b4242956c12fc4964849cabdb8",
    )),
    "M_0003": (("mosso", "tagliato dal bordo"), (
        "328a2b9c7f0ce94901f099eeeca3b69d2b575cd78982fd148b8ea7d8a407f06d",
        "110a16524756851ca08c4e5aa91670bc4b89d7626f655b67c5513015c4202879",
        "10553a04c5ff6e64035b91ef9c40a7f9349c6343a74ee56db846f8d709cc65bf",
    )),
    "M_0048": (("buio", "ombra"), (
        "9fcc722749fbb048c2c431d2f8edc53c2efb8b5232483d82c6e2b0995d6558db",
        "12f0b9b1000b8407d7ca0c5512827a6e920bc9b0b6718ea6d0103b0113222cf8",
        "01a015bae814f708bf36ccc1c3c3dc84e402152b8ac1fbe3c22452d3c076b397",
    )),
    "M_0001": ((), (
        "05c11416f739a1fa6b05faf0b4f494e801fce984b8496220b70287625567ea0e",
        "e470bcb9a6da9f018c1ba7cea731d8a5ddef49692f5daa76d8b7c3b95928438f",
        "c1cdb6e31ebf4e6db5f20bd717b2657d236d5848086579139286ec5f65148d3b",
    )),
    "M_0047": (("buio", "sfondo fitto", "ombra", "tagliato dal bordo"), (
        "abb7540a3aa6ec6261d4c97fb1649a173d17581f57564351f89fe4b445ed0bf8",
        "bfb30f1e05860e49eb0841e31cde05e3925a04ca0d83c9aa17600b4e49a4bd81",
        "40181911308be2e9670c06fecde29a2515154607578ea2e5480dea1031c69251",
    )),
    "M_0054": (("sfondo fitto", "ombra", "tagliato dal bordo"), (
        "5f87677ae7c6d998db6779c356d6c4ffe3ecef6d7906772ad6be314fa445004a",
        "46316d0167e8a5ace8633d6d6535c85b535469022ef80207db16cdfea8463c91",
        "ee2e4a1f2bf26ce43aaa265bd69cd37435d86bbb0fce0bd6dd796c3842efc166",
    )),
    "M_0018": (("ombra", "tagliato dal bordo"), (
        "592175a91db6110e6b15928dd2cf63094fb2082127a654efc47667804afc63ae",
        "e3b807e89534379e8eccb83ca6dfb0869c04c6c77f759f9f41f2aea38f2e4d96",
        "8835a17c78912d530154ca0aca1f1f2deb77aba82e9c63acf203eeb99c275915",
    )),
    "M_0057": (("buio", "piccolo"), (
        "7c9fd7ef96b1f639870f4f353a4d33cc0bbd8c4fbf6a676592b60ecfea3fbbef",
        "aa4280ac8b204e1b73468e140dc214c2cc35efe132e4b63cbe8412c822ae63e5",
        "b19a2fbca32b87c4f2696e46a3725b25029af7a4ad0b666b0548c6db8d7fb30c",
    )),
    "M_0053": ((), (
        "9a268f417d89c4a84c871e4495b3b96f3701b889ad195ad3433b5c28e23573d4",
        "57068668a93525435c57efa322eb6cc786847e836233f2a0aab8e6d45bda26ab",
        "ace3d086bd9c8750f1dc84213d090ac084aecabf40e4f41e42a40da04f520ec9",
    )),
    "M_0029": (("buio", "ombra", "tagliato dal bordo"), (
        "ad93d7115c73099cabe57abf11de3acad9a4506b75f4aa98fd931a659e4a7609",
        "d7474ad16844baee85bcdb04ebc1a295b1cb495be89e217e0276bcad72b70006",
        "f3788fd624cff91d9eabe34e0d18fd4589a9d4ac566d6bdf92d348d15180aa93",
    )),
    "M_0076": (("buio", "ombra"), (
        "d6c8249e78381a5d940fc41bf48bdb4c16380da26d1a99c1dd416cbd9ca43e2f",
        "42a98dabaea68de564817fe66a69939cf94fbd15dd4cbbd991792f0be4fc70ca",
        "95a55c578bf1316894c90a459efddcfb297e5324c90b248df77bf2782b373028",
    )),
    "M_0041": (("sottile", "tagliato dal bordo"), (
        "4ea53b26d96b81f6f2252d6135c39a85686c4ab27dd8f88ae9a1a33c4d36461a",
        "95b27c28d29238f15d6e00724f9ac0387b6bc44b1c4315c58f89a20d42098f5c",
        "cd462f01fa546edd29b451f2592ed10bb1e2c6ad0b2fb3a93cface0315bb9319",
    )),
    "M_0027": (("buio", "ombra"), (
        "02a8ea2bcee4abccd8d6a59a48e338ae92ffcc7b54f04c2afac3d06c47b9187d",
        "7abcd28ca62ef783f9a5c5cf629d96c834add45be56ae8b890c4e34467dcf93d",
        "4af824164ca3b82fdd6fdcc5c0445d1d199e77d41689d867a17fa4562a4cdbcc",
    )),
    "M_0002": ((), (
        "18dce4115edef74088c44fb21d7dfa84de15b5b3d5e3f138d18c5a9f4627427b",
        "66e85a9e56423b110df7190c350755f9da5d6aed51ee329da123aa19177769fe",
        "034f5f5c3a85fa30e8affaca2cb4cd6d12809893a2ffe402f7b4d9011d0bc6db",
    )),
    "M_0077": (("buio", "ombra"), (
        "a4fec4d5e55d917a2824253d504490b6724e29569fcf9bbd1db15a204eac25f1",
        "254d7776d6fd26ba608740f8a78230edc5a40b189758a422da1f56370209f0f5",
        "7d4f99503b669723a658b4e775c8cfcb0b2b30e8ffb85dbc24c5c68dcf232d59",
    )),
    "M_0046": (("buio",), (
        "5d956c3feabd67f371336bca80f2f8fd5963c2dad00a6f23a4970a63a809276d",
        "ff4fa89532b38a92e85e1edfbca36ef049e97c1c11efcc7352c853518988673e",
        "1ea1f0774eaa569d1d6e46d18fb2237de3645c27a90ee866e2bc3efa5c92fd6c",
    )),
    "M_0030": (("buio", "ombra"), (
        "02162be5233ba4ceeeea210a829a941f5cc905f804977ad2713cb25df81a7046",
        "f149ad449e8935bd87b3867eb53bd35a02200351ad1ef5ce497ba5d226217002",
        "552a7699c2071db661468d03ea8f034312df3d8da5fb818a4ba425e6611baa5e",
    )),
    "M_0013": (("buio", "ombra", "tagliato dal bordo"), (
        "059c42be6de7ece98a0b923532b4c7ac98c30d659af759631cdc6627636ff90a",
        "6c0934d2b407acfdb2fd6dcff257618c7aef720f6667fe56a4b6d67ea0a8286c",
        "e7a5e7405d232ac545c75be1d76c85d7e49abca682835458e526e3a4f8526bc0",
    )),
    "M_0007": ((), (
        "19f82e78dd8d9a6bb9fd8e79fedcd56f1d15eb9e56a97151fce746de109a873f",
        "af851f13739c6ba6281e064f47d2e0c347245f9189335059775f8f39d452628c",
        "a7ebc99851f96a0e23e19b2fb500690e513153bec68bffbcbdcff6467f918d99",
    )),
    "M_0080": (("buio", "ombra"), (
        "63e50a01186d8e47e852fb01d30c152d1077ac879721c6be2ac46f73c2ddca12",
        "56f4180ed4622905560db92bcb70b1c3dd00383d92bf0c3dfd6c48a5c9e92ebd",
        "b146d9936a615a8ff722551f7a9b5eafc8b6792aca879389c0086b23457b70eb",
    )),
    "M_0038": (("buio", "ombra"), (
        "035824bbec731ab6657ee812d0716b0452bf3cd4ecb59a09f0efed4bc3d57f6f",
        "d08e2a8a1188ed8a5e7779d2c1d608a89a45a75616de2b45d2eea8e590624332",
        "34050bddb9c525be98f1a574938b4196258fc0c5677e589bd1293cf7bb14f6ab",
    )),
    "M_0019": (("tagliato dal bordo",), (
        "0a76538c7fa5c2b3f0af1b1be50cb6e4a14307b7b6bceb759ab8f3c03a9453fc",
        "21c20acff5fdebffbace3701ba3c332c8170e09d369f795a1d27e299c72969cd",
        "0351fcb0110a0627201c626c3cd01baf08f62406f5cb35b3cf059bb98c9624bf",
    )),
    "M_0004": (("buio", "ombra"), (
        "1d879f9699ca75f2dc8d42d8413ecc02b9f0693a1b5d5dcb8e2a5ce66bd435f8",
        "a70feff076c63ba90f3721bf8c4d42badd010c480b357b1a4a883cb37765dad9",
        "da4a992d72c0af9e2801a30f67d0b70783dcacc51115b87fba90097128a40d29",
    )),
    "M_0035": ((), (
        "6c6f0c3a45433aa52b23932d986542236909a67a19a6a2b5f4a1899c1a9736fe",
        "937c2c2f81255437ad642addebc4bb28e56e2ee6b83f9c4ae6cdd77736856610",
        "498843888d863596f7113e06990aa66c26830533ebc0a3e83a27f15d4a7059a0",
    )),
    "M_0058": ((), (
        "bce7ac8255370483ccb0a014120d75839a2d1142b5ba503e10fb1b38e3bd596c",
        "cb7cead52247e5866f3903171c21ca1eaa4789cbf5c457e153d8ad2135a426df",
        "469af39990f965f439839098e06580b911a274b3b1219a4a19300dff1d8b6581",
    )),
    "M_0010": (("piccolo",), (
        "0b6fe4de6ed96de1d36478052a7443b5f22d4c02be664914bad01092a640a22c",
        "f283fb4f072ccaebdb7dabde0a5302fcaf8b4f89936a4ba6bd439802baa756b4",
        "ca8b44b6d80613279f5922514a2c1b69063cde763f035384cff1e80b942d98ee",
    )),
    "M_0011": (("piccolo",), (
        "b694fa4183944f94c4e5ff8e096b7daf8002401b9eca5280a34e211fb8b530df",
        "09b93282700dbe9ca695738c86333286a7490fa672621694a92474f2aa802904",
        "8bb338ab9de3c44de6173c353a08b41d7f69b5775bf2eb81b6c8a4acb14af1bc",
    )),
    "M_0017": ((), (
        "fdebdbe2efc44434c44b091e68a98f1401acee7e09715f80345be789a5fbdda4",
        "681a4458eb12dec7cab3fcceef3a6b5f14a37b30a99b520125f9eadd0480e8be",
        "1f088146615ee5504a30a394443630c6190e2f68d01335ababc2875f933d34e5",
    )),
    "M_0014": (("piccolo",), (
        "6278c0ea099e25faa8cf69d7579bbed6eef0b7bd75f575c527f2cca719a8e9b0",
        "9cd661b63419c8f4613cc68b93ce55bf00879bf7b6dd16b18a219b665692ae2c",
        "c9a7ea53e17d5102094e286af1fd22a0b7ce6e98182cbddc9a5c26332ddd4b82",
    )),
}


def casi(nome: str) -> tuple[str, ...]:
    return VIDEO[nome][0] if nome in VIDEO else ()


def difficile(nome: str) -> bool:
    return bool(casi(nome))


def in_ordine(clip: list[Path]) -> list[Path]:
    posto = {nome: numero for numero, nome in enumerate(VIDEO)}
    return sorted(clip, key=lambda una: (posto.get(una.name, len(posto)), una.name))


def _una(nome: str, dove: Path, grezzi: Path, prendi) -> None:
    dove.mkdir(parents=True, exist_ok=True)
    for (ramo, file), voluta in zip(RAMI, VIDEO[nome][1], strict=True):
        posto = dove / file
        if scaricamento.gia_arrivato(posto, voluta):
            continue
        posto.unlink(missing_ok=True)
        preso = prendi(REPO, f"PROVE-M/{ramo}/{nome}.mp4", REVISIONE, grezzi, None, "dataset")
        if scaricamento.impronta(preso) != voluta:
            Path(preso).unlink(missing_ok=True)
            raise ScaricamentoFallito(
                "Un video di prova è arrivato diverso da quello controllato: non lo uso. Riprova.")
        shutil.move(str(preso), str(posto))


def scarica(cartella: Path, al_passo: Callable[[int, int], None] | None = None,
            prendi=da_hf.prendi) -> None:
    grezzi = Path(cartella) / "grezzi"
    prima = torcia.con_la_rete_accesa()
    try:
        for numero, nome in enumerate(VIDEO):
            if al_passo is not None:
                al_passo(numero, len(VIDEO))
            _una(nome, Path(cartella) / "prove" / nome, grezzi, prendi)
    except (OSError, da_hf.RispostaRifiutata) as errore:
        raise ScaricamentoFallito(
            "Non sono riuscito a scaricare i video di prova. Controlla la connessione e "
            "riprova: quelli già arrivati restano.") from errore
    finally:
        torcia.rimetti_la_rete_com_era(prima)
    shutil.rmtree(grezzi, ignore_errors=True)
