from __future__ import annotations

import hashlib
import json
import math
import statistics
import zlib
from dataclasses import dataclass, field

from officina import registro
from officina.archivio.database import adesso, tutti, uno
from officina.corpi import imparate
from officina.descrittori import griglia, vettori
from officina.modello import oggetti as elenco
from officina.modello import sagome as sagome_mod
from officina.ritocco import maschere

VERSIONE = "1"
MINIMO_VIDEO = 2
MINIMO_SAGOME = imparate.MINIMO_SAGOME
BUONE_PER_VIDEO = 60
ASSENTI_PER_VIDEO = 30
NON_BUONE_PER_VIDEO = 20
FOTO_AL_MASSIMO = 60
STESSO_OGGETTO = 0.5
SICUREZZA_VISTA = elenco.SICUREZZA_MOSTRATA
LATO_DEL_CONFRONTO = 256
DIFFICOLTA = ("buia", "mossa", "piccola")
BUONA = "buona"
ASSENTE = "assente"
NON_BUONA = "non_buona"


def cercabili(connessione) -> list[dict]:
    return [dict(riga) for riga in tutti(
        connessione, "SELECT id, parola FROM oggetti WHERE parola IS NOT NULL ORDER BY id")]


def esempi_di(connessione, oggetto_id: int) -> dict:
    ramo = elenco.discendenti(connessione, oggetto_id)
    vuoto = {BUONA: [], ASSENTE: [], NON_BUONA: []}
    if not ramo:
        return vuoto
    buone = tutti(
        connessione,
        "SELECT id, scatto_id, file_id, fotogramma, istante_ms, maschera FROM sagome "
        "WHERE oggetto_id IN (SELECT value FROM json_each(?)) AND buona = 1 "
        "AND (come IN (SELECT value FROM json_each(?)) OR (come = ? AND controllata = 1)) "
        "ORDER BY id",
        json.dumps(ramo), json.dumps(list(sagome_mod.FATTE_DALL_UTENTE)), sagome_mod.SEGUITA)
    non_buone = tutti(
        connessione,
        "SELECT id, scatto_id, file_id, fotogramma, istante_ms, maschera FROM sagome "
        "WHERE oggetto_id = ? AND buona = 0 AND controllata = 1 AND fotogramma >= 0 "
        "ORDER BY id", oggetto_id)
    assenti = tutti(
        connessione,
        "SELECT id, scatto_id, file_id, fotogramma, NULL AS istante_ms FROM sagome_assenti "
        "WHERE oggetto_id = ? ORDER BY id", oggetto_id)
    return {BUONA: [dict(r) for r in buone], ASSENTE: [dict(r) for r in assenti],
            NON_BUONA: [dict(r) for r in non_buone]}


def gruppo_di(riga: dict) -> int | None:
    return int(riga["file_id"]) if int(riga["fotogramma"]) >= 0 else None


def video_con_sagome(esempi: dict) -> set[int]:
    return {gruppo_di(r) for r in esempi[BUONA] if gruppo_di(r) is not None}


def si_puo_misurare(esempi: dict) -> bool:
    return (len(video_con_sagome(esempi)) >= MINIMO_VIDEO
            and len(esempi[BUONA]) >= MINIMO_SAGOME)


def firma_di(esempi: dict, descrittore: str, versione: str) -> str:
    impasto = hashlib.sha256(
        f"{VERSIONE}|{descrittore}|{versione}|{imparate.CASELLE}".encode())
    for tipo in (BUONA, NON_BUONA):
        impasto.update(f"|{tipo}:".encode())
        for riga in esempi[tipo]:
            impasto.update(f"{riga['id']}:{zlib.crc32(riga['maschera'])};".encode())
    impasto.update(b"|assenti:")
    for riga in esempi[ASSENTE]:
        impasto.update(f"{riga['file_id']}:{riga['fotogramma']};".encode())
    return impasto.hexdigest()[:32]


def sparsi(righe: list[dict], quanti: int) -> list[dict]:
    ordinate = sorted(righe, key=lambda r: (int(r["fotogramma"]), int(r["id"])))
    if len(ordinate) <= quanti:
        return ordinate
    passo = len(ordinate) / quanti
    return [ordinate[int(i * passo)] for i in range(quanti)]


def da_guardare(esempi: dict) -> list[tuple[str, dict]]:
    fuori: list[tuple[str, dict]] = []
    for tipo, quanti in ((BUONA, BUONE_PER_VIDEO), (ASSENTE, ASSENTI_PER_VIDEO),
                         (NON_BUONA, NON_BUONE_PER_VIDEO)):
        per_video: dict[int, list[dict]] = {}
        foto = []
        for riga in esempi[tipo]:
            gruppo = gruppo_di(riga)
            if gruppo is None:
                foto.append(riga)
            else:
                per_video.setdefault(gruppo, []).append(riga)
        for gruppo in sorted(per_video):
            fuori.extend((tipo, r) for r in sparsi(per_video[gruppo], quanti))
        fuori.extend((tipo, r) for r in sorted(foto, key=lambda r: r["id"])[:FOTO_AL_MASSIMO])
    return fuori


@dataclass
class Quadro:
    tipo: str
    riga: dict
    gruppo: int | None
    impronte: object
    caselle: list
    come: dict
    esempio: object = None
    foto: object = None
    riquadro: tuple | None = None
    parola: list = field(default_factory=list)


def riquadro_vicino(buone: list[dict], riga: dict) -> tuple | None:
    stesse = [b for b in buone if b["file_id"] == riga["file_id"] and b["fotogramma"] >= 0]
    if not stesse:
        return None
    vicina = min(stesse, key=lambda b: (abs(int(b["fotogramma"]) - int(riga["fotogramma"])),
                                        b["id"]))
    return imparate.riquadro_di(vicina["maschera"])


def _tocca(casella: griglia.Casella, regione) -> bool:
    x, y, w, h = casella.riquadro
    rx, ry, rw, rh = regione
    return x < rx + rw and rx < x + w and y < ry + rh and ry < y + h


def risposte_non_buona(dati: bytes, caselle: list, vicino) -> list | None:
    coperte = imparate.coperture(dati, caselle)
    if not coperte:
        return None
    lontano = None
    if vicino is not None:
        x, y, w, h = vicino
        mx, my = w * imparate.INTORNO, h * imparate.INTORNO
        lontano = (x - mx, y - my, w + 2 * mx, h + 2 * my)
    risposte: list = []
    for casella, (copre_sagoma, copre_casella) in zip(caselle, coperte, strict=True):
        dentro = (copre_sagoma >= imparate.COPRE_LA_SAGOMA
                  or copre_casella >= imparate.COPRE_LA_CASELLA)
        if dentro and (lontano is None or not _tocca(casella, lontano)):
            risposte.append(0)
        else:
            risposte.append(None)
    return risposte if 0 in risposte else None


def quadro_da(tipo: str, riga: dict, immagine, impronte, buone: list[dict]) -> Quadro | None:
    larga, alta = immagine.size
    caselle = griglia.caselle(larga, alta, imparate.CASELLE)
    if len(caselle) != len(impronte):
        return None
    gruppo = gruppo_di(riga)
    if tipo == BUONA:
        risposte = imparate.risposte_della_sagoma(riga["maschera"], caselle)
        if risposte is None:
            return None
        come = imparate.com_e_fatta(immagine, riga)
        esempio = imparate.Esempio(riga["id"], riga["scatto_id"], impronte, risposte, come)
        return Quadro(tipo, riga, gruppo, impronte, caselle, come, esempio=esempio,
                      riquadro=imparate.riquadro_di(riga["maschera"]))
    vista = imparate.luce_e_fermezza(immagine)
    come = {"buia": vista["buia"], "mossa": vista["mossa"], "piccola": False}
    if tipo == ASSENTE:
        foto = imparate.Foto(riga["scatto_id"], impronte, False, vista)
        return Quadro(tipo, riga, gruppo, impronte, caselle, come, foto=foto)
    risposte = risposte_non_buona(riga["maschera"], caselle, riquadro_vicino(buone, riga))
    if risposte is None:
        return None
    esempio = imparate.Esempio(riga["id"], riga["scatto_id"], impronte, risposte, come)
    return Quadro(tipo, riga, gruppo, impronte, caselle, come, esempio=esempio)


@dataclass
class Imparato:
    oggetto_id: int
    modello: object
    soglia: float
    larga: float
    alta: float
    firma: str = ""


def misura_tipica(quadri: list[Quadro]) -> tuple[float, float] | None:
    riquadri = [q.riquadro for q in quadri if q.tipo == BUONA and q.riquadro]
    if not riquadri:
        return None
    return (float(statistics.median(r[2] for r in riquadri)),
            float(statistics.median(r[3] for r in riquadri)))


def allena_su(quadri: list[Quadro], oggetto_id: int = 0,
              soglia: float = imparate.SOGLIA_SENZA_PROVA) -> Imparato | None:
    if sum(1 for q in quadri if q.tipo == BUONA) < MINIMO_SAGOME:
        return None
    misura = misura_tipica(quadri)
    if misura is None:
        return None
    modello = imparate.addestra_tutto([q.esempio for q in quadri if q.esempio is not None],
                                      [q.foto for q in quadri if q.foto is not None])
    if modello is None:
        return None
    return Imparato(oggetto_id, modello, soglia, misura[0], misura[1])


def punteggi_dei_no(modello, quadri: list[Quadro]) -> list[float]:
    fuori: list[float] = []
    for quadro in quadri:
        punteggi = modello.punteggi(quadro.impronte)
        if quadro.tipo == ASSENTE:
            fuori.append(float(punteggi.max()))
        elif quadro.tipo == BUONA:
            fuori.extend(float(punteggi[i]) for i, r in enumerate(quadro.esempio.risposte)
                         if r == 0)
    return fuori


def gruppi_dei_video(quadri: list[Quadro]) -> list[int]:
    return sorted({q.gruppo for q in quadri if q.tipo == BUONA and q.gruppo is not None})


def soglia_alla_cieca(quadri: list[Quadro]) -> float:
    no: list[float] = []
    for gruppo in gruppi_dei_video(quadri):
        allenato = allena_su([q for q in quadri if q.gruppo != gruppo])
        if allenato is not None:
            no.extend(punteggi_dei_no(allenato.modello,
                                      [q for q in quadri if q.gruppo == gruppo]))
    return imparate.soglia_da(no)


def in_cornice(cx: float, cy: float, larga: float, alta: float) -> tuple:
    larga, alta = min(1.0, max(0.0, larga)), min(1.0, max(0.0, alta))
    x = min(max(0.0, cx - larga / 2), 1.0 - larga)
    y = min(max(0.0, cy - alta / 2), 1.0 - alta)
    return (round(x, 5), round(y, 5), round(larga, 5), round(alta, 5))


def riquadro_proposto(imparato: Imparato, impronte, caselle) -> tuple | None:
    pesi = getattr(imparato.modello, "pesi", None)
    if pesi is not None and (getattr(impronte, "ndim", 0) != 2
                             or impronte.shape[1] != len(pesi)):
        return None
    trovata = imparate.zona(imparato.modello.punteggi(impronte), caselle, imparato.soglia)
    if trovata is None:
        return None
    (cx, cy), _regione, _sicurezza = trovata
    return in_cornice(cx, cy, imparato.larga, imparato.alta)


def riquadri_per_sam(imparati: dict[int, Imparato], parole: dict[int, str], impronte,
                     caselle) -> dict[str, tuple]:
    fuori: dict[str, tuple] = {}
    for oggetto_id, imparato in imparati.items():
        if oggetto_id not in parole:
            continue
        riquadro = riquadro_proposto(imparato, impronte, caselle)
        if riquadro is None:
            continue
        for parola in elenco.parole_di(parole[oggetto_id]):
            fuori[parola] = riquadro
    return fuori


def proposte_alla_cieca(quadri: list[Quadro]) -> tuple[dict[int, tuple], dict]:
    proposte: dict[int, tuple] = {}
    gruppi = gruppi_dei_video(quadri)
    conti = {"video": len(gruppi), "video_saltati": 0, "provati": [], "no": []}
    for gruppo in gruppi:
        allenamento = [q for q in quadri if q.gruppo != gruppo]
        allenato = allena_su(allenamento)
        if allenato is None:
            conti["video_saltati"] += 1
            continue
        allenato.soglia = soglia_alla_cieca(allenamento)
        conti["provati"].append(gruppo)
        prova = [q for q in quadri if q.gruppo == gruppo]
        conti["no"].extend(punteggi_dei_no(allenato.modello, prova))
        for posto, quadro in enumerate(quadri):
            if quadro.gruppo != gruppo or quadro.tipo not in (BUONA, ASSENTE):
                continue
            riquadro = riquadro_proposto(allenato, quadro.impronte, quadro.caselle)
            if riquadro is not None:
                proposte[posto] = riquadro
    return proposte, conti


def unisci_le_parole(esito: dict, parole: list[str]) -> list:
    from officina.corpi.oggetti import unisci

    return unisci([voce for parola in parole for voce in esito.get(parola, [])])


def _nel_confronto(lato: int):
    numpy = vettori.numpy_o_spiega()
    centri = (numpy.arange(lato) + 0.5) / lato
    return numpy, centri


def griglia_della_sagoma(dati: bytes, lato: int = LATO_DEL_CONFRONTO):
    numpy, centri = _nel_confronto(lato)
    fuori = numpy.zeros((lato, lato), dtype=bool)
    pezzo = maschere.apri(dati)
    if pezzo is None or not pezzo.maschera.any():
        return fuori
    alta, larga = pezzo.maschera.shape
    colonne = numpy.floor(centri * pezzo.larghezza).astype(int) - pezzo.x
    righe = numpy.floor(centri * pezzo.altezza).astype(int) - pezzo.y
    dentro_c = (colonne >= 0) & (colonne < larga)
    dentro_r = (righe >= 0) & (righe < alta)
    if not dentro_c.any() or not dentro_r.any():
        return fuori
    fuori[numpy.ix_(dentro_r, dentro_c)] = pezzo.maschera[
        numpy.ix_(righe[dentro_r], colonne[dentro_c])]
    return fuori


def griglia_del_trovato(riquadro, dati: bytes | None, lato: int = LATO_DEL_CONFRONTO):
    from officina.corpi import maschere as maschere_trovate

    numpy, centri = _nel_confronto(lato)
    fuori = numpy.zeros((lato, lato), dtype=bool)
    x, y, w, h = (float(v) for v in riquadro)
    if w <= 0 or h <= 0:
        return fuori
    dentro_c = (centri >= x) & (centri < x + w)
    dentro_r = (centri >= y) & (centri < y + h)
    if not dentro_c.any() or not dentro_r.any():
        return fuori
    pezzo = maschere_trovate.apri(dati) if dati else numpy.zeros((0, 0), dtype=bool)
    if not pezzo.size:
        fuori[numpy.ix_(dentro_r, dentro_c)] = True
        return fuori
    alta, larga = pezzo.shape
    colonne = numpy.clip(((centri[dentro_c] - x) / w * larga).astype(int), 0, larga - 1)
    righe = numpy.clip(((centri[dentro_r] - y) / h * alta).astype(int), 0, alta - 1)
    fuori[numpy.ix_(dentro_r, dentro_c)] = pezzo[numpy.ix_(righe, colonne)]
    return fuori


def sovrapposizione(giusta, trovata) -> float:
    unione = int((giusta | trovata).sum())
    return float((giusta & trovata).sum()) / unione if unione else 0.0


def di_troppo_e_manca(giusta, trovata) -> tuple[float, float]:
    quanta = int(giusta.sum())
    if not quanta:
        return 0.0, 0.0
    return (float((trovata & ~giusta).sum()) / quanta,
            float((giusta & ~trovata).sum()) / quanta)


def esito_del_quadro(quadro: Quadro, trovati: list) -> dict:
    visti = [t for t in trovati if t[1] >= SICUREZZA_VISTA]
    if quadro.tipo == ASSENTE:
        return {"c_e": False, "inventato": bool(visti)}
    giusta = griglia_della_sagoma(quadro.riga["maschera"])
    migliore = max((sovrapposizione(giusta, griglia_del_trovato(t[0], t[2])) for t in visti),
                   default=0.0)
    return {"c_e": True, "iou": migliore, "trovato": migliore >= STESSO_OGGETTO}


def difficile(quadro: Quadro) -> bool:
    return any(quadro.come.get(chiave) for chiave in DIFFICOLTA)


GRUPPI = (("totale", lambda quadro: True), ("difficili", difficile))
MISURE = ("troppo", "manca")


def _vuoto() -> dict:
    return {"con": 0, "iou": 0.0, "trovati": 0, "persi": 0, "senza": 0, "inventati": 0,
            "troppo": 0.0, "manca": 0.0, "misurati": 0}


def _somma(gruppo: dict, esito: dict) -> None:
    if esito["c_e"]:
        gruppo["con"] += 1
        gruppo["iou"] += esito["iou"]
        gruppo["trovati" if esito["trovato"] else "persi"] += 1
        if all(chiave in esito for chiave in MISURE):
            gruppo["misurati"] += 1
            for chiave in MISURE:
                gruppo[chiave] += esito[chiave]
    else:
        gruppo["senza"] += 1
        gruppo["inventati"] += int(esito["inventato"])


def _chiudi(gruppo: dict) -> dict:
    fuori = dict(gruppo)
    misurati = fuori.pop("misurati")
    fuori["iou"] = round(gruppo["iou"] / gruppo["con"], 4) if gruppo["con"] else None
    for chiave in MISURE:
        fuori[chiave] = round(gruppo[chiave] / misurati, 4) if misurati else None
    return fuori


def conta(quadri: list[Quadro], esiti_parola: dict[int, dict],
          esiti_imparato: dict[int, dict], gruppi=GRUPPI) -> dict:
    fuori = {}
    for nome, scelti in gruppi:
        parola, imparato = _vuoto(), _vuoto()
        meglio = peggio = 0
        for posto, esito in esiti_parola.items():
            quadro = quadri[posto]
            if not scelti(quadro):
                continue
            altro = esiti_imparato.get(posto, esito)
            _somma(parola, esito)
            _somma(imparato, altro)
            if esito["c_e"]:
                differenza = altro["iou"] - esito["iou"]
            else:
                differenza = int(esito["inventato"]) - int(altro["inventato"])
            meglio += int(differenza > 0)
            peggio += int(differenza < 0)
        fuori[nome] = {"parola": _chiudi(parola), "imparato": _chiudi(imparato),
                       "meglio": meglio, "peggio": peggio}
    return fuori


def batte(gruppo: dict, anche_troppo: bool = False) -> bool:
    parola, imparato = gruppo["parola"], gruppo["imparato"]
    if not parola["con"]:
        return False
    if anche_troppo and (imparato.get("troppo") or 0.0) > (parola.get("troppo") or 0.0):
        return False
    return (imparato["iou"] > parola["iou"] and gruppo["meglio"] > gruppo["peggio"]
            and imparato["inventati"] <= parola["inventati"])


def decidi(conti: dict) -> tuple[bool, str]:
    if not conti["totale"]["parola"]["con"]:
        return False, "niente_da_provare"
    if not conti["difficili"]["parola"]["con"]:
        return False, "nessun_difficile"
    if not batte(conti["totale"]):
        return False, "non_batte_sul_totale"
    if not batte(conti["difficili"]):
        return False, "non_batte_sui_difficili"
    return True, "batte"


def in_byte(imparato: Imparato) -> bytes:
    return imparate.in_byte(imparato.modello)


def salva(connessione, oggetto_id: int, descrittore: str, versione: str, imparato: Imparato,
          esempi: int, firma: str, misura: dict | None, acceso: bool) -> None:
    if uno(connessione, "SELECT 1 FROM oggetti WHERE id = ?", oggetto_id) is None:
        return
    ora = adesso()
    connessione.execute(
        "INSERT OR REPLACE INTO oggetti_imparati (oggetto_id, descrittore, versione, pesi, "
        "soglia, larga, alta, esempi, firma, misura, acceso, allenato_il, misurato_il) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (oggetto_id, descrittore, versione, in_byte(imparato), float(imparato.soglia),
         float(imparato.larga), float(imparato.alta), int(esempi), firma,
         json.dumps(misura) if misura is not None else None, int(bool(acceso)), ora,
         ora if misura is not None else None))


def esistono(connessione) -> bool:
    return uno(connessione, "SELECT 1 FROM oggetti_imparati LIMIT 1") is not None


def dimentica(connessione, oggetto_id: int) -> None:
    connessione.execute("DELETE FROM oggetti_imparati WHERE oggetto_id = ?", (oggetto_id,))


def spegni(connessione, oggetto_id: int) -> None:
    connessione.execute("UPDATE oggetti_imparati SET acceso = 0 WHERE oggetto_id = ?",
                        (oggetto_id,))


def leggi_i_pesi(dati, dimensione: int | None = None):
    numpy = vettori.numpy_o_spiega()
    if not isinstance(dati, (bytes, bytearray, memoryview)):
        return None
    dati = bytes(dati)
    if len(dati) < 16 or len(dati) % 8:
        return None
    modello = imparate.da_byte(dati)
    if not numpy.isfinite(modello.pesi).all() or not math.isfinite(modello.scarto):
        return None
    if dimensione and len(modello.pesi) != int(dimensione):
        return None
    return modello


def misure_giuste(soglia, larga, alta) -> bool:
    try:
        valori = [float(soglia), float(larga), float(alta)]
    except (TypeError, ValueError):
        return False
    return all(math.isfinite(v) for v in valori) and 0.0 < valori[0] < 1.0 and all(
        0.0 < v <= 1.0 for v in valori[1:])


def accesi(connessione, descrittore: str | None, versione: str | None,
           dimensione: int | None = None) -> dict[int, Imparato]:
    if not descrittore or not versione:
        return {}
    fuori: dict[int, Imparato] = {}
    for riga in tutti(connessione,
                      "SELECT oggetto_id, pesi, soglia, larga, alta, firma FROM oggetti_imparati "
                      "WHERE acceso = 1 AND descrittore = ? AND versione = ? ORDER BY oggetto_id",
                      descrittore, versione):
        esempi = esempi_di(connessione, riga["oggetto_id"])
        if firma_di(esempi, descrittore, versione) != riga["firma"]:
            spegni(connessione, riga["oggetto_id"])
            continue
        modello = leggi_i_pesi(riga["pesi"], dimensione)
        if modello is None or not misure_giuste(riga["soglia"], riga["larga"], riga["alta"]):
            spegni(connessione, riga["oggetto_id"])
            registro.avviso("oggetti.imparato_rovinato", oggetto=riga["oggetto_id"])
            continue
        fuori[riga["oggetto_id"]] = Imparato(
            riga["oggetto_id"], modello, float(riga["soglia"]),
            float(riga["larga"]), float(riga["alta"]), riga["firma"])
    return fuori


def da_rimisurare(connessione, descrittore: str, versione: str) -> list[int]:
    fuori = []
    for riga in tutti(connessione,
                      "SELECT i.oggetto_id, i.firma, i.descrittore, i.versione "
                      "FROM oggetti_imparati i JOIN oggetti o ON o.id = i.oggetto_id "
                      "WHERE o.parola IS NOT NULL AND i.misurato_il IS NOT NULL "
                      "ORDER BY i.oggetto_id"):
        esempi = esempi_di(connessione, riga["oggetto_id"])
        if (riga["descrittore"], riga["versione"]) != (descrittore, versione) or (
                firma_di(esempi, descrittore, versione) != riga["firma"]):
            fuori.append(riga["oggetto_id"])
    return fuori


def misure(connessione) -> dict[int, dict]:
    return {riga["oggetto_id"]: {
        "acceso": bool(riga["acceso"]), "firma": riga["firma"],
        "descrittore": riga["descrittore"], "versione": riga["versione"],
        "misurato_il": riga["misurato_il"], "esempi": riga["esempi"],
        "misura": json.loads(riga["misura"]) if riga["misura"] else None}
        for riga in tutti(connessione,
                          "SELECT oggetto_id, acceso, firma, descrittore, versione, esempi, "
                          "misura, misurato_il FROM oggetti_imparati")}
