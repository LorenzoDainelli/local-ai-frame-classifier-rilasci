from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import traceback
from pathlib import Path

import av
import numpy

from officina.ritocco import descrizioni, dissolvenza, taglio

QUADRI = 30
RITMO = 48000
LARGA = 640
ALTA = 360
FINESTRA = 4096
SOGLIA_SUONO = 90.0
SCARTO_SUONO = 3.0

FONTI = {
    "hevc_a": ("hevc", 6.0, 0, 440.0),
    "hevc_b": ("hevc", 6.0, 97, 660.0),
    "hevc_c": ("hevc", 5.0, 181, 330.0),
    "hevc_lungo": ("hevc", 9.0, 43, 520.0),
    "h264_a": ("h264", 6.0, 13, 440.0),
    "h264_b": ("h264", 6.0, 129, 587.0),
}

CASI = [
    {"nome": "hevc_due_video", "pezzi": [("hevc_a", [(0.5, 4.5)]), ("hevc_b", [(0.3, 4.0)])],
     "scelte": [True]},
    {"nome": "hevc_tre_pezzi_misti",
     "pezzi": [("hevc_a", [(0.0, 3.2)]), ("hevc_b", [(1.0, 4.0)]), ("hevc_c", [(0.4, 4.6)])],
     "scelte": [False, True]},
    {"nome": "hevc_stesso_video", "pezzi": [("hevc_lungo", [(0.0, 3.0), (4.1, 8.0)])],
     "scelte": [True]},
    {"nome": "hevc_due_dissolvenze",
     "pezzi": [("hevc_a", [(0.0, 3.0)]), ("hevc_b", [(0.5, 3.5)]), ("hevc_c", [(0.0, 3.0)])],
     "scelte": [True, True]},
    {"nome": "h264_due_video", "pezzi": [("h264_a", [(0.2, 4.4)]), ("h264_b", [(0.6, 4.0)])],
     "scelte": [True]},
    {"nome": "hevc_solo_taglio", "taglio": ("hevc_lungo", [(1.0, 3.0), (5.0, 8.0)])},
]


def _apple(programma: Path, *argomenti: str) -> None:
    subprocess.run([str(programma), *argomenti], check=True, timeout=900)


def _fonte(programma: Path, cartella: Path, nome: str) -> Path:
    codec, secondi, tinta, nota = FONTI[nome]
    percorso = cartella / f"{nome}.mov"
    if not percorso.exists():
        _apple(programma, "scrivi", str(percorso), str(secondi), str(tinta), str(nota), codec)
    return percorso


def _letto(programma: Path, percorso: Path, cartella: Path, profondo: bool) -> dict:
    cartella.mkdir(parents=True, exist_ok=True)
    _apple(programma, "leggi", str(percorso), str(cartella), "1" if profondo else "0")
    risposta = json.loads((cartella / "risposta.json").read_text(encoding="utf-8"))
    risposta["cartella"] = str(cartella)
    return risposta


def _piani_ffmpeg(quadro) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
    profondo = quadro.format.name.endswith("10le")
    tipo = numpy.uint16 if profondo else numpy.uint8
    fuori = []
    for piano in quadro.planes:
        righe = numpy.frombuffer(piano, dtype=tipo).reshape(
            piano.height, piano.line_size // tipo().itemsize)
        fuori.append(righe[:, :piano.width])
    return fuori[0], fuori[1], fuori[2]


def _quadri_apple(cartella: Path, larga: int, alta: int, profondo: bool):
    tipo = numpy.uint16 if profondo else numpy.uint8
    luce = larga * alta
    colore = (larga // 2) * (alta // 2) * 2
    dati = numpy.fromfile(cartella / "quadri.bin", dtype=tipo)
    passo = luce + colore
    if dati.size % passo:
        raise ValueError("quadri di Apple tagliati")
    spinta = 6 if profondo else 0
    for inizio in range(0, dati.size, passo):
        y = (dati[inizio:inizio + luce] >> spinta).reshape(alta, larga)
        uv = (dati[inizio + luce:inizio + passo] >> spinta).reshape(alta // 2, larga)
        yield y, uv[:, 0::2], uv[:, 1::2]


def _confronta_immagini(percorso: Path, letto: dict, profondo: bool) -> dict:
    cartella = Path(letto["cartella"])
    apple = _quadri_apple(cartella, letto["larga"], letto["alta"], profondo)
    uguali = 0
    quanti = 0
    peggiore = 0
    tempi = []
    mancano = 0
    with av.open(str(percorso)) as dentro:
        traccia = dentro.streams.video[0]
        for quadro in dentro.decode(traccia):
            tempi.append(float(quadro.pts * traccia.time_base))
            suoi = next(apple, None)
            if suoi is None:
                mancano += 1
                continue
            miei = _piani_ffmpeg(quadro)
            differenza = max(int(numpy.max(numpy.abs(m.astype(numpy.int32) - s.astype(numpy.int32))))
                             for m, s in zip(miei, suoi, strict=True))
            quanti += 1
            uguali += differenza == 0
            peggiore = max(peggiore, differenza)
    avanzano = sum(1 for _ in apple)
    loro = letto["tempi"]
    spostati = 0.0
    if tempi and loro and len(tempi) == len(loro):
        spostati = max(abs((a - tempi[0]) - (b - loro[0])) for a, b in zip(tempi, loro, strict=True))
    return {"ffmpeg": len(tempi), "apple": len(loro), "confrontati": quanti,
            "uguali": uguali, "differenza_massima": peggiore, "mancano": mancano,
            "avanzano": avanzano, "tempi_spostati": spostati}


def _suono_ffmpeg(percorso: Path) -> numpy.ndarray | None:
    with av.open(str(percorso)) as dentro:
        if not dentro.streams.audio:
            return None
        traccia = dentro.streams.audio[0]
        pezzi = []
        cambia = av.AudioResampler(format="flt", layout="stereo", rate=RITMO)
        for quadro in dentro.decode(traccia):
            if not pezzi and quadro.time and quadro.time > 0:
                pezzi.append(numpy.zeros((int(round(quadro.time * RITMO)), 2), numpy.float32))
            for fatto in cambia.resample(quadro):
                pezzi.append(fatto.to_ndarray().reshape(-1, 2))
        for fatto in cambia.resample(None):
            pezzi.append(fatto.to_ndarray().reshape(-1, 2))
    return numpy.concatenate(pezzi) if pezzi else numpy.zeros((0, 2), numpy.float32)


def _ritardo(mio: numpy.ndarray, suo: numpy.ndarray) -> int:
    centro = min(len(mio), len(suo)) // 2
    pezzo = mio[centro - RITMO // 4:centro + RITMO // 4, 0].astype(numpy.float64)
    zona = suo[centro - RITMO // 4 - FINESTRA:centro + RITMO // 4 + FINESTRA, 0].astype(
        numpy.float64)
    lungo = 1 << int(math.ceil(math.log2(len(zona) + len(pezzo))))
    incrocio = numpy.fft.irfft(numpy.fft.rfft(zona, lungo) * numpy.conj(numpy.fft.rfft(pezzo, lungo)),
                               lungo)[:len(zona) - len(pezzo) + 1]
    candidati = numpy.flatnonzero(incrocio >= incrocio.max() * 0.9)
    errori = [(float(numpy.mean((zona[c:c + len(pezzo)] - pezzo) ** 2)), abs(c - FINESTRA), c)
              for c in candidati]
    return int(min(errori)[2]) - FINESTRA


def _confronta_suono(percorso: Path, letto: dict) -> dict | None:
    mio = _suono_ffmpeg(percorso)
    if mio is None:
        return None
    suo = numpy.fromfile(Path(letto["cartella"]) / "suono.bin", dtype=numpy.float32).reshape(-1, 2)
    ritardo = _ritardo(mio, suo)
    if ritardo >= 0:
        a, b = mio, suo[ritardo:]
    else:
        a, b = mio[-ritardo:], suo
    lungo = min(len(a), len(b))
    a = a[FINESTRA:lungo - FINESTRA].astype(numpy.float64)
    b = b[FINESTRA:lungo - FINESTRA].astype(numpy.float64)
    rumore = float(numpy.sum((a - b) ** 2))
    segnale = float(numpy.sum(a ** 2))
    snr = 200.0 if rumore == 0 else 10 * math.log10(segnale / rumore)
    return {"ritardo": ritardo, "snr": round(snr, 2), "ffmpeg": len(mio), "apple": len(suo),
            "primo_apple": letto["primo_suono"]}


def _esame(percorso: Path, letto: dict, profondo: bool) -> dict:
    return {"apple": {chiave: letto[chiave] for chiave in
                      ("descrizioni", "leggibile", "giocabile", "durata", "lettura", "giocatore",
                       "giocato_fino_a", "errore_giocatore", "registro_errori")},
            "singole_sbagliate": sum(1 for presa in letto["immagini_singole"] if "errore" in presa),
            "immagini": _confronta_immagini(percorso, letto, profondo),
            "suono": _confronta_suono(percorso, letto)}


def _giudica(uscita: dict, basi: list[dict], descrizioni_attese: int,
             voci: list[int]) -> list[str]:
    guai = []
    apple = uscita["apple"]
    if apple["descrizioni"] != descrizioni_attese:
        guai.append(f"Apple vede {apple['descrizioni']} descrizioni, attese {descrizioni_attese}")
    if sorted(set(voci)) != list(range(1, descrizioni_attese + 1)):
        guai.append(f"descrizioni usate dai campioni {sorted(set(voci))}")
    for chiave in ("leggibile", "giocabile"):
        if not apple[chiave]:
            guai.append(f"Apple dice non {chiave}")
    if apple["lettura"] != "finita":
        guai.append(f"lettura di Apple: {apple['lettura']}")
    immagini = uscita["immagini"]
    if immagini["ffmpeg"] != immagini["apple"] or immagini["mancano"] or immagini["avanzano"]:
        guai.append(f"quadri: ffmpeg {immagini['ffmpeg']}, Apple {immagini['apple']}")
    if immagini["tempi_spostati"] > 0.5 / QUADRI:
        guai.append(f"tempi spostati di {immagini['tempi_spostati']:.4f} s")
    base_uguale = all(b["immagini"]["uguali"] == b["immagini"]["confrontati"] for b in basi)
    base_peggiore = max(b["immagini"]["differenza_massima"] for b in basi)
    if base_uguale and immagini["uguali"] != immagini["confrontati"]:
        guai.append(f"quadri diversi fra Apple e ffmpeg: {immagini['confrontati'] - immagini['uguali']}"
                    f", differenza fino a {immagini['differenza_massima']}")
    if not base_uguale and immagini["differenza_massima"] > base_peggiore:
        guai.append(f"differenza {immagini['differenza_massima']} oltre quella degli originali "
                    f"{base_peggiore}")
    if all(b["apple"]["giocatore"] == "pronto" for b in basi) and apple["giocatore"] != "pronto":
        guai.append(f"il riproduttore: {apple['giocatore']}")
    if all(b["apple"]["giocato_fino_a"] >= b["apple"]["durata"] - 0.5 for b in basi) and \
            apple["giocato_fino_a"] < apple["durata"] - 0.5:
        guai.append(f"il riproduttore si ferma a {apple['giocato_fino_a']:.2f} di "
                    f"{apple['durata']:.2f} s")
    if all(not b["apple"]["registro_errori"] for b in basi) and apple["registro_errori"]:
        guai.append(f"errori del riproduttore: {apple['registro_errori']}")
    if all(b["singole_sbagliate"] == 0 for b in basi) and uscita["singole_sbagliate"]:
        guai.append(f"{uscita['singole_sbagliate']} immagini singole non estratte")
    suono = uscita["suono"]
    basi_suono = [b["suono"] for b in basi if b["suono"] is not None]
    if basi_suono and suono is None:
        guai.append("il suono è sparito")
    if suono is not None and basi_suono:
        ritardi = {b["ritardo"] for b in basi_suono}
        if len(ritardi) == 1 and suono["ritardo"] not in ritardi:
            guai.append(f"suono spostato di {suono['ritardo']} campioni, gli originali di "
                        f"{ritardi.pop()}")
        richiesto = min(min(b["snr"] for b in basi_suono) - SCARTO_SUONO, SOGLIA_SUONO)
        if suono["snr"] < richiesto:
            guai.append(f"suono Apple contro ffmpeg {suono['snr']} dB, richiesti {richiesto:.1f}")
    return guai


def _struttura(percorso: Path, quanti: int = 80) -> str:
    righe = []
    with av.open(str(percorso)) as dentro:
        traccia = dentro.streams.video[0]
        codec = traccia.codec_context.name
        lunghezza = dissolvenza.lunghezza_di(bytes(traccia.codec_context.extradata or b""), codec)
        for pacchetto in dentro.demux(traccia):
            if not pacchetto.size:
                continue
            tipi = [dissolvenza.tipo_nal(n, codec)
                    for n in dissolvenza.nal_lunghezze(bytes(pacchetto), lunghezza)]
            righe.append(f"{pacchetto.pts}/{pacchetto.dts}{'K' if pacchetto.is_keyframe else ''}"
                         f":{','.join(map(str, tipi))}")
        voci = descrizioni.descrizioni_dei_campioni(percorso, traccia.index)
    righe = [f"{riga}#{voce}" for riga, voce in zip(righe, voci, strict=False)]
    return f"{percorso.name} {codec}: " + " ".join(righe[:quanti])


def _scatole(percorso: Path) -> str:
    moov = descrizioni.leggi_moov(percorso)[0]
    righe = []
    for traccia in descrizioni._tracce(moov):
        if traccia.gestore != b"vide":
            continue
        for figlio in traccia.stbl.figli or []:
            corpo = figlio.corpo or b""
            mostra = corpo[:96].hex() if figlio.tipo in (b"sdtp", b"sgpd", b"sbgp", b"stps",
                                                           b"stss", b"cslg") else ""
            righe.append(f"{figlio.tipo.decode('latin-1')}[{len(corpo)}]{mostra}")
        trak = traccia.trak
        righe.append("trak:" + ",".join(f.tipo.decode("latin-1") for f in trak.figli or []))
        edts = trak.figlio(b"edts")
        if edts is not None:
            righe.append("edts:" + (edts.corpo or b"").hex())
    return f"{percorso.name} scatole: " + " ".join(righe)


def _caso(caso: dict, programma: Path, cartella: Path, basi: dict) -> dict:
    nome = caso["nome"]
    lavoro = cartella / nome
    lavoro.mkdir(parents=True, exist_ok=True)
    uscita = lavoro / "uscita.mov"
    if "taglio" in caso:
        sorgente, pezzi = caso["taglio"]
        percorsi = [_fonte(programma, cartella, sorgente)]
        taglio.taglia(percorsi[0], pezzi, uscita)
        attese = 1
        giunte = []
        fonti = [sorgente]
    else:
        fonti = [n for n, _ in caso["pezzi"]]
        percorsi = [_fonte(programma, cartella, n) for n in fonti]
        esito = dissolvenza.scrivi([(p, pezzi) for p, (_, pezzi) in zip(percorsi, caso["pezzi"],
                                                                         strict=True)],
                                   None, uscita, caso["scelte"])
        attese = 2 if any(caso["scelte"]) else 1
        giunte = esito.giunte
    profondo = FONTI[fonti[0]][0] == "hevc"
    for fonte, percorso in zip(fonti, percorsi, strict=True):
        if fonte not in basi:
            basi[fonte] = _esame(percorso, _letto(programma, percorso, cartella / "basi" / fonte,
                                                  profondo), profondo)
    letto = _letto(programma, uscita, lavoro / "apple", profondo)
    esame = _esame(uscita, letto, profondo)
    with av.open(str(uscita)) as dentro:
        indice = dentro.streams.video[0].index
    voci = descrizioni.descrizioni_dei_campioni(uscita, indice)
    guai = _giudica(esame, [basi[f] for f in fonti], attese, voci)
    if guai:
        print(f"{nome} apple: {letto.get('lettura')} ultimi {letto.get('tempi', [])[-3:]} "
              f"singole {[p['chiesto'] for p in letto.get('immagini_singole', []) if 'errore' in p]}",
              flush=True)
        print(_struttura(uscita, 400), flush=True)
        print(_scatole(uscita), flush=True)
        for percorso in dict.fromkeys(percorsi):
            print(_scatole(percorso), flush=True)
    return {"nome": nome, "giunte": giunte, "esame": esame,
            "basi": {f: basi[f] for f in dict.fromkeys(fonti)}, "guai": guai}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cartella", type=Path, required=True)
    parser.add_argument("--programma", type=Path, required=True)
    parser.add_argument("--uscita", type=Path, required=True)
    parser.add_argument("--pezzo", type=int, default=1)
    parser.add_argument("--quanti", type=int, default=1)
    parser.add_argument("--elenco", action="store_true")
    argomenti = parser.parse_args()
    if argomenti.elenco:
        print(len(CASI))
        return 0
    argomenti.cartella.mkdir(parents=True, exist_ok=True)
    miei = [c for i, c in enumerate(CASI) if i % argomenti.quanti == argomenti.pezzo - 1]
    basi: dict = {}
    risultati = []
    for caso in miei:
        try:
            risultato = _caso(caso, argomenti.programma, argomenti.cartella, basi)
        except Exception as guaio:
            risultato = {"nome": caso["nome"], "guai": [f"{type(guaio).__name__}: {guaio}"],
                         "traccia": traceback.format_exc()}
        risultati.append(risultato)
        print(f"{caso['nome']}: {'bene' if not risultato['guai'] else risultato['guai']}",
              flush=True)
        if "traccia" in risultato:
            print(risultato["traccia"], flush=True)
            for nome in dict.fromkeys(n for n, _ in caso.get("pezzi", [])):
                print(_struttura(argomenti.cartella / f"{nome}.mov"), flush=True)
    argomenti.uscita.write_text(json.dumps(risultati, indent=1, default=str), encoding="utf-8")
    return 1 if any(r["guai"] for r in risultati) else 0


if __name__ == "__main__":
    sys.exit(main())
