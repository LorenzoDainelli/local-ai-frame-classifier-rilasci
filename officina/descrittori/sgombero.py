from __future__ import annotations

import shutil
from pathlib import Path

from officina import registro

NOME = "pecore"
CHIAVE_IMPRONTE = "pecore_impronte_tolte"
CHIAVE_CARTA = "modelli_tolti"
CHIAVE_DA_COMPATTARE = "impronte_da_compattare"
CHIAVE_VELOCITA = "compattazione_velocita"
PEZZO_DA_TOGLIERE = 20000
RIQUADRI = "riquadri"
RIQUADRI_ALLA_VOLTA = 1000
GB = 1024 ** 3
ANCORA = {"siglip2": " {vecchio} resta per i vestiti.",
          "disegnato": " Se un giorno {nuovo} mancasse, {vecchio} torna da solo."}


def peso(cartella: Path) -> int:
    totale = 0
    for file in Path(cartella).rglob("*"):
        try:
            if file.is_file() and not file.is_symlink():
                totale += file.stat().st_size
        except OSError:
            continue
    return totale


def _togli_la_cartella(dove: Path) -> int:
    if dove.is_symlink():
        registro.avviso("modelli.tolto_collegamento", nome=registro.Parola(NOME))
        return 0
    if not dove.is_dir():
        return 0
    quanto = peso(dove)
    shutil.rmtree(dove, ignore_errors=True)
    rimasto = peso(dove) if dove.exists() else 0
    if rimasto:
        registro.avviso("modelli.tolto_a_meta", nome=registro.Parola(NOME), rimasti=rimasto)
    return max(0, quanto - rimasto)


def _impronte_tolte(archivio) -> int:
    if archivio is None:
        return 0
    quante = archivio.stato(CHIAVE_IMPRONTE, 0)
    if not isinstance(quante, int) or isinstance(quante, bool) or quante <= 0:
        return 0
    archivio.salva_stato(CHIAVE_IMPRONTE, 0)
    return quante


def sgombra(cartella_modelli, archivio=None) -> dict:
    from officina.programma import carta

    liberati = _togli_la_cartella(Path(cartella_modelli) / NOME)
    impronte = _impronte_tolte(archivio)
    scritto = dict(carta.leggi().get(CHIAVE_CARTA) or {})
    voce = dict(scritto.get(NOME) or {})
    if liberati or impronte:
        voce["byte"] = int(voce.get("byte") or 0) + liberati
        voce["impronte"] = int(voce.get("impronte") or 0) + impronte
        scritto[NOME] = voce
        carta.aggiorna(**{CHIAVE_CARTA: scritto})
        registro.evento("modelli.tolto", nome=registro.Parola(NOME), byte=liberati,
                        impronte=impronte)
    return voce


def togli_le_superate(archivio, cartella_modelli) -> dict:
    from officina import descrittori
    from officina.modello import impronte as magazzino
    from officina.programma import carta

    tolte = {}
    for vecchio, nuovo in descrittori.SUPERATI.items():
        if descrittori.superato_da(vecchio, Path(cartella_modelli)) != nuovo:
            continue
        versione = descrittori.scheda(nuovo).versione
        with archivio.scrittura() as connessione:
            fatte = connessione.execute(
                "SELECT count(*) FROM impronte WHERE descrittore = ? AND versione = ?",
                (nuovo, versione)).fetchone()[0]
            if not fatte or magazzino.quanti_da_fare(connessione, nuovo, versione):
                continue
            byte = connessione.execute(
                "SELECT coalesce(sum(dimensione), 0) * 4 FROM impronte "
                "WHERE descrittore = ?", (vecchio,)).fetchone()[0]
        quante = _togli_a_pezzi(archivio, vecchio)
        if not quante:
            continue
        tolte[vecchio] = {"impronte": quante, "byte": int(byte), "da": nuovo}
        registro.evento("impronte.superate_tolte", nome=registro.Parola(vecchio),
                        impronte=quante, byte=int(byte))
    if tolte:
        scritto = dict(carta.leggi().get(CHIAVE_CARTA) or {})
        for vecchio, voce in tolte.items():
            prima = dict(scritto.get(vecchio) or {})
            scritto[vecchio] = {
                "impronte": int(prima.get("impronte") or 0) + voce["impronte"],
                "byte_impronte": int(prima.get("byte_impronte") or 0) + voce["byte"],
                "da": voce["da"]}
        da_compattare = list(carta.leggi().get(CHIAVE_DA_COMPATTARE) or [])
        da_compattare += [nome for nome in tolte if nome not in da_compattare]
        carta.aggiorna(**{CHIAVE_CARTA: scritto, CHIAVE_DA_COMPATTARE: da_compattare})
    return tolte


def _scatti_coi_riquadri_di_troppo(connessione, nome: str, altro: str) -> list[int]:
    from officina import descrittori
    from officina.apprendimento import proposte
    from officina.modello import impronte as magazzino

    versione = descrittori.scheda(altro).versione
    if proposte.scegli_descrittore(connessione) != (altro, versione):
        return []
    if magazzino.quanti_da_fare(connessione, altro, versione):
        return []
    return [riga[0] for riga in connessione.execute(
        """
        SELECT s.id FROM scatti s
        WHERE EXISTS (SELECT 1 FROM impronte WHERE scatto_id = s.id AND descrittore = ?
                      AND inquadratura >= 'griglia_' AND inquadratura < 'griglia`')
          AND EXISTS (SELECT 1 FROM impronte WHERE scatto_id = s.id AND descrittore = ?
                      AND versione = ? AND inquadratura = 'intera')
          AND EXISTS (SELECT 1 FROM impronte WHERE scatto_id = s.id AND descrittore = ?
                      AND versione = ? AND inquadratura >= 'griglia_' AND inquadratura < 'griglia`')
        """,
        (nome, nome, descrittori.scheda(nome).versione, altro, versione)).fetchall()]


def togli_i_riquadri(archivio, cartella_modelli, fermata=lambda: False) -> int:
    from officina import descrittori
    from officina.programma import carta

    quante = byte = 0
    for nome, altro in descrittori.RIQUADRI_DI.items():
        if descrittori.usa_i_riquadri(nome, Path(cartella_modelli)):
            continue
        with archivio.lettura() as connessione:
            scatti = _scatti_coi_riquadri_di_troppo(connessione, nome, altro)
        for scatto_id in scatti:
            tolte = RIQUADRI_ALLA_VOLTA
            while tolte == RIQUADRI_ALLA_VOLTA and not fermata():
                with archivio.scrittura() as connessione:
                    righe = connessione.execute(
                        "SELECT id, dimensione FROM impronte WHERE scatto_id = ? "
                        "AND descrittore = ? AND inquadratura >= 'griglia_' "
                        "AND inquadratura < 'griglia`' LIMIT ?",
                        (scatto_id, nome, RIQUADRI_ALLA_VOLTA)).fetchall()
                    connessione.executemany("DELETE FROM impronte WHERE id = ?",
                                            [(riga[0],) for riga in righe])
                tolte = len(righe)
                quante += tolte
                byte += 4 * sum(riga[1] for riga in righe)
    if not quante:
        return 0
    letta = carta.leggi()
    scritto = dict(letta.get(CHIAVE_CARTA) or {})
    prima = dict(scritto.get(RIQUADRI) or {})
    scritto[RIQUADRI] = {**prima, "impronte": int(prima.get("impronte") or 0) + quante,
                         "byte_impronte": int(prima.get("byte_impronte") or 0) + byte}
    da_compattare = list(letta.get(CHIAVE_DA_COMPATTARE) or [])
    if RIQUADRI not in da_compattare:
        da_compattare.append(RIQUADRI)
    carta.aggiorna(**{CHIAVE_CARTA: scritto, CHIAVE_DA_COMPATTARE: da_compattare})
    registro.evento("impronte.riquadri_tolti", impronte=quante, byte=byte)
    return quante


def riquadri_a_parole(voce: dict | None) -> str:
    voce = voce or {}
    impronte = int(voce.get("impronte") or 0)
    if not impronte:
        return ""
    detto = (f"Ho tolto {impronte:,}".replace(",", ".")
             + " impronte dei riquadri di C-RADIOv4-H, che la ricerca non usava")
    liberati = int(voce.get("byte_liberati") or 0)
    if liberati:
        return detto + f": sul disco hai {_gb(liberati)} liberi in più."
    return (detto + f": occupavano {_gb(int(voce.get('byte_impronte') or 0))}. "
            "Per liberare lo spazio sul disco compatta il database dal Banco prove.")


def _peso_del_database(file: Path) -> int:
    totale = 0
    for dove in (file, file.with_name(file.name + "-wal")):
        try:
            totale += dove.stat().st_size
        except OSError:
            continue
    return totale


def _togli_a_pezzi(archivio, vecchio: str) -> int:
    quante = 0
    while True:
        with archivio.scrittura() as connessione:
            tolte = connessione.execute(
                "DELETE FROM impronte WHERE id IN (SELECT id FROM impronte "
                "WHERE descrittore = ? LIMIT ?)", (vecchio, PEZZO_DA_TOGLIERE)).rowcount
        quante += tolte
        if tolte < PEZZO_DA_TOGLIERE:
            return quante


def _spazio_libero(cartella: Path, disco) -> int:
    try:
        return int(disco(cartella).free)
    except OSError:
        return 0


def _vuoti(archivio) -> int:
    with archivio.lettura() as connessione:
        pagina = connessione.execute("PRAGMA page_size").fetchone()[0]
        libere = connessione.execute("PRAGMA freelist_count").fetchone()[0]
    return int(pagina) * int(libere)


def _stesso_disco(una: Path, altra: Path) -> bool:
    try:
        return una.stat().st_dev == altra.stat().st_dev
    except OSError:
        return True


def stima(archivio, disco=shutil.disk_usage) -> dict:
    from officina.programma import carta

    file = Path(archivio.dove.database)
    cartella_copie = Path(archivio.dove.copie)
    cartella_copie.mkdir(parents=True, exist_ok=True)
    prima = _peso_del_database(file)
    vuoti = min(_vuoti(archivio), prima)
    dopo = prima - vuoti
    serve_qui = 2 * dopo + GB
    serve_copie = prima + GB
    if _stesso_disco(file.parent, cartella_copie):
        serve_qui += serve_copie
        serve_copie = 0
    libero_qui = _spazio_libero(file.parent, disco)
    libero_copie = _spazio_libero(cartella_copie, disco) if serve_copie else 0
    al_gb = (carta.leggi().get(CHIAVE_VELOCITA) or {}).get("secondi_al_gb")
    secondi = round(float(al_gb) * prima / GB) if al_gb else None
    manca = ""
    if vuoti < GB / 10:
        manca = "Dentro il database c'è meno di 0,1 GB vuoto: non serve compattare."
    elif libero_qui < serve_qui or (serve_copie and libero_copie < serve_copie):
        manca = (f"Sul disco servono almeno {_gb(serve_qui + serve_copie)} liberi "
                 "(la copia di riserva prima e lo spazio di lavoro): liberane un po' e riprova.")
    return {"prima": prima, "vuoti": vuoti, "dopo": dopo, "secondi": secondi,
            "serve": serve_qui + serve_copie, "libero": libero_qui, "manca": manca}


def compatta_adesso(archivio, disco=shutil.disk_usage) -> dict:
    import time

    from officina.programma import carta

    conti = stima(archivio, disco)
    if conti["manca"]:
        return {**conti, "fatto": False}
    copia = archivio.copia_adesso("prima_compattazione")
    partita = time.monotonic()
    archivio.compatta()
    durata = time.monotonic() - partita
    file = Path(archivio.dove.database)
    liberati = max(0, conti["prima"] - _peso_del_database(file))
    letta = carta.leggi()
    scritto = dict(letta.get(CHIAVE_CARTA) or {})
    for nome in [n for n in (letta.get(CHIAVE_DA_COMPATTARE) or []) if isinstance(n, str)][:1]:
        voce = dict(scritto.get(nome) or {})
        voce["byte_liberati"] = int(voce.get("byte_liberati") or 0) + liberati
        scritto[nome] = voce
    velocita = {"secondi_al_gb": durata / max(conti["prima"] / GB, 0.001)}
    carta.aggiorna(**{CHIAVE_CARTA: scritto, CHIAVE_DA_COMPATTARE: [],
                      CHIAVE_VELOCITA: velocita})
    registro.evento("database.compattato", byte=liberati, secondi=round(durata))
    return {**conti, "fatto": True, "liberati": liberati, "secondi_veri": round(durata),
            "copia": copia.nome}


def compattazione_a_parole(esito: dict) -> str:
    if esito.get("fatto"):
        return (f"Fatto in {_durata(esito['secondi_veri'])}: il database è passato da "
                f"{_gb(esito['prima'])} a {_gb(esito['prima'] - esito['liberati'])}. "
                f"Prima ho fatto la copia di riserva {esito['copia']}.")
    if esito.get("manca"):
        return esito["manca"]
    tempo = (f"circa {_durata(esito['secondi'])}" if esito.get("secondi")
             else "non lo so ancora: la prima volta lo misuro")
    return (f"Il database pesa {_gb(esito['prima'])}, di cui {_gb(esito['vuoti'])} vuoti. "
            f"Dopo peserà circa {_gb(esito['dopo'])}. Tempo: {tempo}, più la copia di "
            "riserva che faccio prima. Nel frattempo il programma resta fermo: non usarlo "
            "finché non ho finito.")


def _durata(secondi) -> str:
    secondi = int(secondi or 0)
    if secondi < 90:
        return f"{max(1, secondi)} secondi"
    return f"{round(secondi / 60)} minuti"


def _gb(byte: int) -> str:
    if byte >= GB / 10:
        return f"{byte / GB:.1f}".replace(".", ",") + " GB"
    return f"{max(1, round(byte / 2 ** 20))} MB"


def superate_a_parole(nome: str, voce: dict | None) -> str:
    from officina import descrittori

    if nome == RIQUADRI:
        return riquadri_a_parole(voce)
    voce = voce or {}
    impronte = int(voce.get("impronte") or 0)
    if not impronte:
        return ""
    vecchio = descrittori.SCHEDE[nome].titolo if nome in descrittori.SCHEDE else nome
    nuovo = voce.get("da") or ""
    if nuovo in descrittori.SCHEDE:
        nuovo = descrittori.SCHEDE[nuovo].titolo
    detto = (f"Le impronte nuove di {nuovo} sono finite, quindi ho cancellato da solo "
             + f"{impronte:,}".replace(",", ".")
             + (" impronta vecchia" if impronte == 1 else " impronte vecchie")
             + f" di {vecchio}")
    liberati = int(voce.get("byte_liberati") or 0)
    byte = int(voce.get("byte_impronte") or 0)
    if liberati:
        detto += f": sul disco hai {_gb(liberati)} liberi in più"
    elif byte:
        detto += f": occupavano {_gb(byte)}"
    return detto + "." + ANCORA.get(nome, "").format(vecchio=vecchio, nuovo=nuovo)


def a_parole(voce: dict | None) -> str:
    voce = voce or {}
    byte = int(voce.get("byte") or 0)
    impronte = int(voce.get("impronte") or 0)
    if not byte and not impronte:
        return ""
    pezzi = []
    if impronte:
        pezzi.append(f"{impronte:,}".replace(",", ".")
                     + (" impronta" if impronte == 1 else " impronte"))
    if byte:
        pezzi.append("la sua cartella dei modelli")
    detto = "Ho cancellato da solo " + " e ".join(pezzi) + " di PE-Core"
    if byte:
        gb = f"{byte / GB:.1f}".replace(".", ",")
        detto += f": sul disco hai {gb} GB liberi in più" if byte >= GB / 10 else (
            f": sul disco hai {max(1, round(byte / 2 ** 20))} MB liberi in più")
    return detto


def da_dire() -> str:
    from officina.programma import carta

    return a_parole((carta.leggi().get(CHIAVE_CARTA) or {}).get(NOME))


def da_dire_superate(nome: str) -> str:
    from officina.programma import carta

    return superate_a_parole(nome, (carta.leggi().get(CHIAVE_CARTA) or {}).get(nome))


__all__ = ["CHIAVE_CARTA", "CHIAVE_DA_COMPATTARE", "CHIAVE_IMPRONTE", "CHIAVE_VELOCITA", "NOME",
           "RIQUADRI", "a_parole", "compatta_adesso", "compattazione_a_parole", "da_dire",
           "da_dire_superate", "peso", "sgombra", "stima", "superate_a_parole",
           "togli_i_riquadri", "togli_le_superate"]
