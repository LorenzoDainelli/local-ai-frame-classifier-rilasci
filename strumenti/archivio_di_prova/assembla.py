from __future__ import annotations

import random
import zipfile
from pathlib import Path

from strumenti.archivio_di_prova import commons, dati_oi, finzioni, foto, rete, video

DOPPIONI_PER_GRUPPO = {"persone": 8, "animali": 3, "citta": 3, "natura": 3, "cibo_oggetti": 3}
MODI_DOPPIONI = ["identico"] * 8 + ["ricompresso"] * 6 + ["rimpicciolito"] * 6
QUALITA_RICOMPRESSA = (55, 70, 85)
LATI_RIMPICCIOLITI = (512, 640, 800)
RISCHI_ROTTI = (("troncato", 0.25), ("troncato", 0.5), ("troncato", 0.8),
                ("intestazione_rovinata", 16), ("intestazione_rovinata", 64))

FONTI = {
    "foto": {
        "nome": "Open Images V7, sottoinsieme validation",
        "licenza_foto": "CC BY 2.0",
        "licenza_annotazioni": "CC BY 4.0",
        "pagina": "https://storage.googleapis.com/openimages/web/index.html",
        "url_foto": dati_oi.URL_FOTO,
        "url_sagome": dati_oi.URL_SAGOME,
    },
    "video": {
        "nome": "Wikimedia Commons",
        "api": commons.API,
        "licenze_ammesse": ["CC0", "CC BY", "CC BY-SA", "pubblico dominio"],
    },
}


def _numero_licenza(url: str) -> str:
    parti = url.rstrip("/").split("/")
    return f"CC {parti[-2].upper()} {parti[-1]}"


def verifica_sagome(sagome: list[dict], cartella: Path) -> dict[str, int]:
    presenti: dict[str, int] = {}
    iniziali = sorted({s["file"][0] for s in sagome})
    for iniziale in iniziali:
        percorso = cartella / "sagome" / f"validation-masks-{iniziale}.zip"
        if not percorso.exists():
            rete.scarica(dati_oi.URL_SAGOME.format(c=iniziale), percorso)
        with zipfile.ZipFile(percorso) as archivio:
            for voce in archivio.infolist():
                presenti[voce.filename] = voce.file_size
    return presenti


def voce_foto(scelto: dict, dati: dict, eventi: list[dict], seme: int,
              presenti: dict[str, int]) -> dict:
    identificatore = scelto["id"]
    fonte = dati["immagini"][identificatore]
    pixel = dati["note"][identificatore]
    sagome = [{**s, "byte": presenti[s["file"]]}
              for s in dati["sagome"].get(identificatore, []) if s["file"] in presenti]
    return {
        "id": identificatore,
        "url": dati_oi.URL_FOTO.format(id=identificatore),
        "sha256": pixel["sha256"],
        "byte": pixel["byte"],
        "larghezza": pixel["larghezza"],
        "altezza": pixel["altezza"],
        "rotazione": fonte["rotazione"],
        "proporzione": scelto["proporzione"],
        "autore": fonte["autore"],
        "url_autore": fonte["url_autore"],
        "pagina": fonte["pagina"],
        "licenza": _numero_licenza(fonte["licenza"]),
        "url_licenza": fonte["licenza"],
        "titolo": fonte["titolo"],
        "gruppo": scelto["gruppo"],
        "etichette": [{"id": i, "nome": n} for i, n in dati["etichette"][identificatore]],
        "riquadri": dati["riquadri"].get(identificatore, []),
        "sagome": sagome,
        "difficolta": {"cause": scelto["cause"], "misure": scelto["misurato"]},
        **foto.lato_e_finzioni(seme, identificatore, "buio" in scelto["cause"], eventi),
    }


def scegli_doppioni_e_rotti(voci: list[dict], seme: int) -> tuple[list[dict], list[dict]]:
    caso = random.Random(f"guasti:{seme}")
    per_gruppo: dict[str, list[dict]] = {}
    for voce in voci:
        if voce["lato_lungo_finale"] == 1024:
            per_gruppo.setdefault(voce["gruppo"], []).append(voce)
    doppioni: list[dict] = []
    for gruppo, quanti in DOPPIONI_PER_GRUPPO.items():
        doppioni += caso.sample(sorted(per_gruppo[gruppo], key=lambda v: v["id"]), quanti)
    modi = MODI_DOPPIONI[:]
    caso.shuffle(modi)
    elenco_doppioni = []
    for voce, modo in zip(sorted(doppioni, key=lambda v: v["id"]), modi):
        riga = {"id": voce["id"], "modo": modo}
        if modo == "ricompresso":
            riga["qualita"] = caso.choice(QUALITA_RICOMPRESSA)
        if modo == "rimpicciolito":
            riga["lato_lungo"] = caso.choice(LATI_RIMPICCIOLITI)
        elenco_doppioni.append(riga)

    usati = {d["id"] for d in elenco_doppioni}
    altri = sorted((v for v in voci if v["id"] not in usati and v["byte"] > 40_000),
                   key=lambda v: v["id"])
    scelte = caso.sample(altri, len(RISCHI_ROTTI))
    rotti = []
    for voce, (modo, valore) in zip(scelte, RISCHI_ROTTI):
        riga = {"id": voce["id"], "modo": modo}
        riga["tieni_frazione" if modo == "troncato" else "byte_rovinati"] = valore
        rotti.append(riga)
    return elenco_doppioni, rotti


def voce_video(scelto: dict, eventi: list[dict], seme: int) -> dict:
    chiavi = ("titolo_file", "url", "pagina", "sha1", "byte", "durata_s", "larghezza",
              "altezza", "fps", "fps_nominale", "codec", "mime", "autore", "licenza",
              "licenza_scritta", "url_licenza", "categorie", "descrizione", "gruppo")
    voce = {k: scelto[k] for k in chiavi}
    voce["proporzione"] = video.classe_orientamento(scelto["larghezza"], scelto["altezza"])
    voce["risoluzione"] = video.classe_risoluzione(scelto["larghezza"], scelto["altezza"])
    voce["segni"] = scelto["segni"]
    voce.update(finzioni.data_e_luogo(seme, scelto["url"], scelto["gruppo"] == "notte", eventi))
    return voce


def assembla(elenchi: Path, cartella: Path, seme: int, solo_salvate: bool = False) -> dict:
    dati = foto.prepara(elenchi, cartella, seme)
    eventi = finzioni.costruisci_eventi(seme)
    scelti = sorted(dati["scelti"], key=lambda c: c["id"])
    tutte_le_sagome = [s for c in scelti for s in dati["sagome"].get(c["id"], [])]
    presenti = verifica_sagome(tutte_le_sagome, cartella)
    voci_foto = [voce_foto(c, dati, eventi, seme, presenti) for c in scelti]
    doppioni, rotti = scegli_doppioni_e_rotti(voci_foto, seme)

    voci_commons = commons.tutte_le_voci(cartella, solo_salvate=solo_salvate)
    candidati = video.candidati_da(voci_commons)
    scelti_video = sorted(video.scegli_video(candidati, seme), key=lambda v: v["id"])
    voci_video = [voce_video(v, eventi, seme) for v in scelti_video]
    live = video.scegli_live(scelti_video, seme)
    for pezzo in live:
        pezzo.update(finzioni.data_e_luogo(seme, "live:" + pezzo["video"], False, eventi))

    return {
        "versione": 1,
        "seme": seme,
        "fonti": FONTI,
        "soglie": dati["soglie"],
        "obiettivi_foto": foto.OBIETTIVI,
        "obiettivi_video": video.OBIETTIVI,
        "riassunto_foto": foto.riassunto(dati["candidati"], dati["scelti"]),
        "foto": voci_foto,
        "video": voci_video,
        "live": live,
        "doppioni": doppioni,
        "rotti": rotti,
        "candidati_video": len(candidati),
    }


def scrivi(risultato: dict, uscita: Path) -> None:
    uscita.parent.mkdir(parents=True, exist_ok=True)
    from officina.finto import pubblici

    uscita.write_text(pubblici.testo(risultato), encoding="utf-8")
