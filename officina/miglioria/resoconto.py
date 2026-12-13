from __future__ import annotations

from officina.archivio.database import tutti
from officina.miglioria import coda, diario
from officina.miglioria import gara_motori_resoconto as rs

RIUSCITE = (coda.DA_RIVEDERE, coda.IN_SCAMBIO, coda.APPROVATA, coda.RIFIUTATA, "dietro")
MEDIE = ("secondi", "secondi_motore", "carica_modello", "scheda_libera_mb", "fase_apri",
         "fase_volti",
         "fase_salva", "fase_picco_scheda_mb", "fase_salto_confini", "fase_salto_dentro",
         "fase_ferme_pct", "fase_dettaglio_aggiunto")


def _programma() -> tuple[object, object]:
    try:
        from officina.programma import aggiornamenti

        versione = (aggiornamenti.versione_attuale(), aggiornamenti.canale_attuale())
    except (OSError, ValueError, ImportError):
        versione = None
    try:
        from officina.programma import librerie

        nome = librerie.nome_della_scheda_scritta()
    except (OSError, ValueError, ImportError):
        nome = None
    return versione, nome


def _numero(valore) -> bool:
    return isinstance(valore, (int, float)) and not isinstance(valore, bool)


def medie(voci: list[dict], genere: str) -> str | None:
    tenute = [v for v in voci if v.get("cosa") == genere and v.get("esito") in RIUSCITE]
    if not tenute:
        return None
    pezzi = [f"file {len(tenute)}"]
    for chiave in MEDIE:
        valori = [v[chiave] for v in tenute if _numero(v.get(chiave))]
        if valori:
            pezzi.append(f"{chiave} {round(sum(valori) / len(valori), 1):g}")
    a_freddo = sum(1 for v in tenute if v.get("a_freddo"))
    pezzi.append(f"a freddo {a_freddo}")
    return " · ".join(pezzi)


def fase_a_parole(fase: dict | None) -> str:
    if not fase:
        return "Adesso: niente"
    pezzi = [f"Adesso: {rs.parola(fase.get('nome'))} da {rs.parola(fase.get('secondi'))} s"]
    numeri = fase.get("numeri") or {}
    for chiave in sorted(numeri):
        if _numero(numeri[chiave]):
            pezzi.append(f"{rs.parola(chiave)} {numeri[chiave]:g}")
    return " · ".join(pezzi)


def testo(archivio, stato: dict, scelti: dict, pronto: bool, fase: dict | None = None,
          turno: dict | None = None) -> str:
    versione, nome = _programma()
    righe = ["Miglioramento · dettagli tecnici",
             ("(niente nomi di foto, di persone o di cartelle: "
              "solo numeri e pezzi del programma)"),
             "Versione: " + (f"{rs.versione(versione[0])} · {rs.parola(versione[1])}"
                             if versione else "-"),
             f"Scheda: {rs.scheda(nome)}",
             f"Intensità della scheda: {rs.parola(archivio.impostazione('intensita_scheda'))}",
             (f"Motori: foto {rs.parola(scelti.get('foto'))} · "
              f"video {rs.parola(scelti.get('video'))}"),
             f"Modelli pronti: {rs.parola(pronto)}",
             (f"Al lavoro: {rs.parola(bool(stato.get('sta_lavorando')))}"
              f" · fatti {rs.parola(stato.get('fatti'))} di {rs.parola(stato.get('totale'))}"
              f" · guasto del lavoro {rs.parola(bool(stato.get('guasto')))}"),
             fase_a_parole(fase)]
    if turno is not None:
        righe.append(f"Scheda tenuta da: {rs.parola(turno.get('chi') or 'nessuno')}"
                     f" · qualcuno aspetta {rs.parola(bool(turno.get('in_attesa')))}")
    with archivio.lettura() as connessione:
        conti = coda.conteggi(connessione)
        guasti = tutti(connessione,
                       "SELECT stato, guasto, count(*) AS q FROM migliorie "
                       "WHERE guasto IS NOT NULL AND guasto != '' "
                       "GROUP BY stato, guasto ORDER BY q DESC")
    righe.append("Coda: " + " · ".join(f"{rs.parola(k)} {rs.parola(v)}"
                                       for k, v in conti.items()))
    righe.append("Guasti: " + (" · ".join(
        f"{rs.parola(g['stato'])}/{rs.parola(g['guasto'])} {g['q']}" for g in guasti)
        or "nessuno"))
    voci = diario.leggi(archivio.dove.radice)
    for genere, nome_genere in (("immagine", "foto"), ("video", "video")):
        riga = medie(voci, genere)
        if riga is not None:
            righe.append(f"Medie {nome_genere} riuscite: {riga}")
    righe.append(f"Diario (ultimi {len(voci)} file):" if voci else "Diario: vuoto")
    for voce in reversed(voci):
        righe.extend(rs.voce(voce))
    return "\n".join(righe)


__all__ = ["MEDIE", "RIUSCITE", "medie", "testo"]
