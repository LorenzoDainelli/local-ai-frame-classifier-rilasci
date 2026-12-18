from __future__ import annotations

import json

from officina.archivio.database import adesso, tutti, uno
from officina.errori import ErroreOfficina
from officina.modello import parti

NOME_MASSIMO = parti.NOME_MASSIMO
PAROLA_MASSIMA = parti.PAROLA_MASSIMA
PAROLE_AL_MASSIMO = 6
SEPARATORE = ", "
CERCATI_AL_MASSIMO = parti.QUANTE_AL_MASSIMO
TUTTI_AL_MASSIMO = 500
PROFONDITA_MASSIMA = 6
SICUREZZA_SALVATA = 0.1
SICUREZZA_MOSTRATA = 0.5
STESSO_OGGETTO = 0.5
STATI = ("proposto", "si", "no")


class OggettoSbagliato(ErroreOfficina):
    codice = "oggetto_sbagliato"
    senza_nomi = True


def _pulita(testo) -> str:
    return " ".join(str(testo or "").split())


def parole_di(parola: str | None) -> list[str]:
    fuori: list[str] = []
    for pezzo in str(parola or "").split(","):
        pezzo = _pulita(pezzo).lower()
        if pezzo and pezzo not in fuori:
            fuori.append(pezzo)
    return fuori


def controlla(nome: str, parola: str | None, con_genitore: bool) -> tuple[str, str | None]:
    nome = _pulita(nome)
    parole = parole_di(parola)
    parola = SEPARATORE.join(parole) or None
    if not nome:
        raise OggettoSbagliato("Scrivi il nome dell'oggetto, in italiano.")
    if len(nome) > NOME_MASSIMO:
        raise OggettoSbagliato(f"Il nome è troppo lungo: al massimo {NOME_MASSIMO} lettere.")
    if parola is None:
        if not con_genitore:
            raise OggettoSbagliato(
                "Scrivi la parola inglese da cercare, per esempio «phone». "
                "Solo i figli possono stare senza: li impara dai tuoi esempi.")
        return nome, None
    if len(parole) > PAROLE_AL_MASSIMO:
        raise OggettoSbagliato(
            f"Al massimo {PAROLE_AL_MASSIMO} parole inglesi per oggetto, separate da virgola.")
    for una in parole:
        if len(una) > PAROLA_MASSIMA:
            raise OggettoSbagliato(
                f"La parola inglese «{una}» è troppo lunga: al massimo {PAROLA_MASSIMA} lettere.")
        if not parti.PAROLA_BUONA.fullmatch(una):
            raise OggettoSbagliato(
                "Le parole inglesi possono avere solo lettere senza accenti, spazi e "
                "trattini, separate da virgola.")
    return nome, parola


def uno_solo(connessione, oggetto_id: int) -> dict | None:
    riga = uno(connessione,
               "SELECT id, nome, parola, genitore_id FROM oggetti WHERE id = ?", oggetto_id)
    return dict(riga) if riga else None


def elenco(connessione) -> list[dict]:
    righe = [dict(riga) for riga in tutti(
        connessione,
        "WITH RECURSIVE albero(id, livello, via) AS ("
        "SELECT id, 0, lower(nome) || char(30) || printf('%012d', id) FROM oggetti "
        "WHERE genitore_id IS NULL "
        "UNION ALL "
        "SELECT o.id, a.livello + 1, a.via || char(31) || lower(o.nome) || char(30) "
        "|| printf('%012d', o.id) FROM oggetti o JOIN albero a ON o.genitore_id = a.id "
        f"WHERE a.livello < {PROFONDITA_MASSIMA}) "
        "SELECT o.id, o.nome, o.parola, o.genitore_id, a.livello, "
        "(SELECT count(*) FROM oggetti_trovati t WHERE t.oggetto_id = o.id "
        f"AND t.stato != 'no' AND (t.stato = 'si' OR t.sicurezza >= {SICUREZZA_MOSTRATA})) "
        "AS trovati, "
        "(SELECT count(*) FROM oggetti_trovati t WHERE t.oggetto_id = o.id "
        f"AND t.stato = 'proposto' AND t.sicurezza >= {SICUREZZA_MOSTRATA}) AS da_ripassare, "
        "(SELECT count(*) FROM oggetti_trovati t WHERE t.figlio_id = o.id "
        "AND t.figlio_come = 'tuo') AS esempi, "
        "(SELECT count(*) FROM oggetti_guardati g WHERE g.oggetto_id = o.id) AS guardati "
        "FROM albero a JOIN oggetti o ON o.id = a.id ORDER BY a.via")]
    nodi = {}
    for riga in tutti(connessione,
                      "SELECT c.oggetto_id, c.nodo_id, n.nome FROM oggetti_nodi c "
                      "JOIN nodi n ON n.id = c.nodo_id AND n.stato = 'attivo' "
                      "ORDER BY n.nome COLLATE NOCASE"):
        nodi.setdefault(riga["oggetto_id"], []).append(
            {"nodo_id": riga["nodo_id"], "nome": riga["nome"]})
    for riga in righe:
        riga["nodi"] = nodi.get(riga["id"], [])
    return righe


def solo_nomi(connessione) -> list[dict]:
    return [dict(riga) for riga in tutti(
        connessione, "SELECT id, nome, genitore_id FROM oggetti ORDER BY id")]


def discendenti(connessione, oggetto_id: int) -> list[int]:
    return [riga["id"] for riga in tutti(
        connessione,
        "WITH RECURSIVE ramo(id, livello) AS (SELECT id, 0 FROM oggetti WHERE id = ? "
        "UNION ALL SELECT o.id, r.livello + 1 FROM oggetti o JOIN ramo r "
        f"ON o.genitore_id = r.id WHERE r.livello < {PROFONDITA_MASSIMA}) "
        "SELECT id FROM ramo ORDER BY livello, id", oggetto_id)]


def antenati(connessione, oggetto_id: int) -> list[int]:
    fuori = []
    attuale = uno_solo(connessione, oggetto_id)
    while attuale is not None and attuale["genitore_id"] is not None:
        if len(fuori) > PROFONDITA_MASSIMA:
            break
        fuori.append(attuale["genitore_id"])
        attuale = uno_solo(connessione, attuale["genitore_id"])
    return fuori


def cercato_da(connessione, oggetto_id: int) -> int | None:
    for candidato in [oggetto_id, *antenati(connessione, oggetto_id)]:
        riga = uno_solo(connessione, candidato)
        if riga and riga["parola"]:
            return candidato
    return None


def _livello(connessione, genitore_id: int | None) -> int:
    if genitore_id is None:
        return 0
    return len(antenati(connessione, genitore_id)) + 1


def _gia_c_e(connessione, nome: str, parola: str | None, genitore_id: int | None,
             tranne: int | None) -> None:
    for riga in tutti(connessione, "SELECT id, nome, parola, genitore_id FROM oggetti"):
        if riga["id"] == tranne:
            continue
        comuni = set(parole_di(parola)) & set(parole_di(riga["parola"]))
        if comuni and riga["id"] in _sopra(connessione, genitore_id):
            raise OggettoSbagliato(
                f"La parola inglese «{min(comuni)}» è già di «{riga['nome']}», che sta sopra: "
                "lascia vuota la parola. Quando trova un «"
                f"{riga['nome']}», quale figlio sia lo impara dai tuoi esempi.")
        if comuni:
            raise OggettoSbagliato(
                f"La parola inglese «{min(comuni)}» c'è già in «{riga['nome']}».")
        if (riga["genitore_id"] == genitore_id
                and riga["nome"].casefold() == nome.casefold()):
            raise OggettoSbagliato("Questo nome c'è già in questo punto dell'albero.")


def _sopra(connessione, oggetto_id: int | None) -> set[int]:
    sopra: set[int] = set()
    while oggetto_id is not None and oggetto_id not in sopra:
        sopra.add(oggetto_id)
        riga = uno(connessione, "SELECT genitore_id FROM oggetti WHERE id = ?", oggetto_id)
        oggetto_id = riga["genitore_id"] if riga else None
    return sopra


def _conta(connessione, sql: str) -> int:
    return int(uno(connessione, sql)["q"])


def aggiungi(connessione, nome: str, parola: str | None,
             genitore_id: int | None = None) -> int:
    if genitore_id is not None and uno_solo(connessione, genitore_id) is None:
        raise OggettoSbagliato("L'oggetto padre non c'è più.")
    if _livello(connessione, genitore_id) > PROFONDITA_MASSIMA:
        raise OggettoSbagliato(
            f"L'albero è troppo profondo: al massimo {PROFONDITA_MASSIMA + 1} livelli.")
    nome, parola = controlla(nome, parola, genitore_id is not None)
    if _conta(connessione, "SELECT count(*) AS q FROM oggetti") >= TUTTI_AL_MASSIMO:
        raise OggettoSbagliato(
            f"L'elenco è pieno: al massimo {TUTTI_AL_MASSIMO} oggetti. Togline uno.")
    if parola is not None and _conta(
            connessione,
            "SELECT count(*) AS q FROM oggetti WHERE parola IS NOT NULL") >= CERCATI_AL_MASSIMO:
        raise OggettoSbagliato(
            f"Al massimo {CERCATI_AL_MASSIMO} oggetti con la parola inglese: "
            "ognuno allunga la ricerca in tutte le foto. "
            "Mettilo come figlio senza parola, o togline uno.")
    _gia_c_e(connessione, nome, parola, genitore_id, None)
    ora = adesso()
    return int(connessione.execute(
        "INSERT INTO oggetti (nome, parola, genitore_id, creato_il, cambiato_il) "
        "VALUES (?,?,?,?,?)", (nome, parola, genitore_id, ora, ora)).lastrowid)


def cambia(connessione, oggetto_id: int, nome: str, parola: str | None) -> bool:
    prima = uno_solo(connessione, oggetto_id)
    if prima is None:
        raise OggettoSbagliato("Questo oggetto non c'è più nell'elenco.")
    nome, parola = controlla(nome, parola, prima["genitore_id"] is not None)
    if parola is not None and prima["parola"] is None and _conta(
            connessione,
            "SELECT count(*) AS q FROM oggetti WHERE parola IS NOT NULL") >= CERCATI_AL_MASSIMO:
        raise OggettoSbagliato(
            f"Al massimo {CERCATI_AL_MASSIMO} oggetti con la parola inglese.")
    _gia_c_e(connessione, nome, parola, prima["genitore_id"], oggetto_id)
    connessione.execute(
        "UPDATE oggetti SET nome = ?, parola = ?, cambiato_il = ? WHERE id = ?",
        (nome, parola, adesso(), oggetto_id))
    if parola == prima["parola"]:
        return False
    dimentica(connessione, oggetto_id)
    return True


def dimentica(connessione, oggetto_id: int) -> None:
    connessione.execute(
        "DELETE FROM oggetti_trovati WHERE oggetto_id = ? AND come = 'parola' "
        "AND stato = 'proposto' AND figlio_come IS NOT 'tuo'", (oggetto_id,))
    connessione.execute("DELETE FROM oggetti_guardati WHERE oggetto_id = ?", (oggetto_id,))


def _altezza(connessione, oggetto_id: int) -> int:
    riga = uno(connessione,
               "WITH RECURSIVE ramo(id, livello) AS (SELECT id, 0 FROM oggetti WHERE id = ? "
               "UNION ALL SELECT o.id, r.livello + 1 FROM oggetti o JOIN ramo r "
               f"ON o.genitore_id = r.id WHERE r.livello < {PROFONDITA_MASSIMA + 1}) "
               "SELECT max(livello) AS q FROM ramo", oggetto_id)
    return int(riga["q"] or 0)


def sposta(connessione, oggetto_id: int, genitore_id: int | None) -> bool:
    prima = uno_solo(connessione, oggetto_id)
    if prima is None:
        raise OggettoSbagliato("Questo oggetto non c'è più nell'elenco.")
    if genitore_id == prima["genitore_id"]:
        return False
    ramo = discendenti(connessione, oggetto_id)
    if genitore_id is not None:
        if uno_solo(connessione, genitore_id) is None:
            raise OggettoSbagliato("L'oggetto padre non c'è più.")
        if genitore_id in ramo:
            raise OggettoSbagliato("Un oggetto non può stare dentro un suo figlio.")
    elif prima["parola"] is None:
        raise OggettoSbagliato(
            "In cima all'albero un oggetto deve avere la parola inglese da cercare: "
            "scrivila prima di spostarlo.")
    if _livello(connessione, genitore_id) + _altezza(connessione, oggetto_id) > PROFONDITA_MASSIMA:
        raise OggettoSbagliato(
            f"L'albero diventerebbe troppo profondo: al massimo {PROFONDITA_MASSIMA + 1} livelli.")
    _gia_c_e(connessione, prima["nome"], None, genitore_id, oggetto_id)
    validi = set(ramo)
    if genitore_id is not None:
        validi.update([genitore_id, *antenati(connessione, genitore_id)])
    fuori_posto = [riga for riga in tutti(
        connessione,
        "SELECT id, oggetto_id, figlio_come FROM oggetti_trovati WHERE figlio_id IN ("
        + ",".join("?" * len(ramo)) + ")", *ramo) if riga["oggetto_id"] not in validi]
    tuoi = sum(1 for riga in fuori_posto if riga["figlio_come"] == "tuo")
    if tuoi:
        raise OggettoSbagliato(
            f"Hai indicato tu «{prima['nome']}» (o un suo figlio) in {tuoi} "
            f"{'oggetto trovato' if tuoi == 1 else 'oggetti trovati'} sotto il padre di adesso: "
            "spostandolo lì gli esempi non varrebbero più. Toglili prima, o lascialo dov'è.")
    ora = adesso()
    for riga in fuori_posto:
        connessione.execute(
            "UPDATE oggetti_trovati SET figlio_id = NULL, figlio_sicurezza = NULL, "
            "figlio_come = NULL, cambiato_il = ? WHERE id = ?", (ora, riga["id"]))
    connessione.execute("UPDATE oggetti SET genitore_id = ?, cambiato_il = ? WHERE id = ?",
                        (genitore_id, ora, oggetto_id))
    return True


def togli(connessione, oggetto_id: int) -> bool:
    return connessione.execute(
        "DELETE FROM oggetti WHERE id = ?", (oggetto_id,)).rowcount > 0


def collega_nodo(connessione, oggetto_id: int, nodo_id: int) -> None:
    if uno_solo(connessione, oggetto_id) is None:
        raise OggettoSbagliato("Questo oggetto non c'è più nell'elenco.")
    if not uno(connessione, "SELECT 1 FROM nodi WHERE id = ? AND stato = 'attivo'", nodo_id):
        raise OggettoSbagliato("Questo nodo non c'è più.")
    connessione.execute(
        "INSERT OR IGNORE INTO oggetti_nodi (oggetto_id, nodo_id) VALUES (?,?)",
        (oggetto_id, nodo_id))


def scollega_nodo(connessione, oggetto_id: int, nodo_id: int) -> None:
    connessione.execute(
        "DELETE FROM oggetti_nodi WHERE oggetto_id = ? AND nodo_id = ?", (oggetto_id, nodo_id))


def cercati(connessione) -> dict[int, str]:
    return {riga["id"]: riga["parola"] for riga in tutti(
        connessione, "SELECT id, parola FROM oggetti WHERE parola IS NOT NULL ORDER BY id")}


_MANCANO = (
    "FROM scatti s JOIN oggetti o ON o.parola IS NOT NULL "
    "LEFT JOIN oggetti_guardati g ON g.scatto_id = s.id AND g.oggetto_id = o.id "
    "WHERE g.scatto_id IS NULL AND EXISTS (SELECT 1 FROM impronte i "
    "WHERE i.scatto_id = s.id AND i.inquadratura = 'intera')")


def quanti_mancano(connessione) -> int:
    return int(uno(connessione, f"SELECT count(DISTINCT s.id) AS q {_MANCANO}")["q"])


def da_fare(connessione, quanti: int, tranne=()) -> list[tuple[int, list[int]]]:
    saltati = {int(v) for v in tranne}
    fuori: dict[int, list[int]] = {}
    for riga in tutti(connessione,
                      f"SELECT s.id AS scatto_id, o.id AS oggetto_id {_MANCANO} "
                      "ORDER BY s.id DESC, o.id"):
        if riga["scatto_id"] in saltati:
            continue
        if riga["scatto_id"] not in fuori and len(fuori) >= quanti:
            break
        fuori.setdefault(riga["scatto_id"], []).append(riga["oggetto_id"])
    return list(fuori.items())


def sovrapposti(uno_r, altro_r) -> float:
    sinistra = max(uno_r[0], altro_r[0])
    sopra = max(uno_r[1], altro_r[1])
    destra = min(uno_r[0] + uno_r[2], altro_r[0] + altro_r[2])
    sotto = min(uno_r[1] + uno_r[3], altro_r[1] + altro_r[3])
    comune = max(0.0, destra - sinistra) * max(0.0, sotto - sopra)
    unione = uno_r[2] * uno_r[3] + altro_r[2] * altro_r[3] - comune
    return comune / unione if unione > 0 else 0.0


def _decisi(connessione, scatto_id: int, oggetto_id: int) -> list[dict]:
    return [{**dict(riga), "riquadro": json.loads(riga["riquadro"])} for riga in tutti(
        connessione,
        "SELECT id, fotogramma, riquadro FROM oggetti_trovati WHERE scatto_id = ? "
        "AND oggetto_id = ? AND (come = 'tuo' OR stato != 'proposto' "
        "OR figlio_come = 'tuo')", scatto_id, oggetto_id)]


def salva(connessione, scatto_id: int, file_id: int | None, oggetto_id: int, trovati,
          modello: str, versione: str) -> int:
    connessione.execute(
        "DELETE FROM oggetti_trovati WHERE scatto_id = ? AND oggetto_id = ? "
        "AND come = 'parola' AND stato = 'proposto' AND figlio_come IS NOT 'tuo'",
        (scatto_id, oggetto_id))
    decisi = _decisi(connessione, scatto_id, oggetto_id)
    ora = adesso()
    quanti = 0
    for fotogramma, riquadro, sicurezza, maschera in trovati:
        if sicurezza < SICUREZZA_SALVATA:
            continue
        riquadro = [round(float(v), 5) for v in riquadro]
        if any(d["fotogramma"] == fotogramma
               and sovrapposti(d["riquadro"], riquadro) >= STESSO_OGGETTO for d in decisi):
            continue
        connessione.execute(
            "INSERT INTO oggetti_trovati (oggetto_id, scatto_id, file_id, fotogramma, "
            "riquadro, sicurezza, maschera, come, trovato_il, cambiato_il) "
            "VALUES (?,?,?,?,?,?,?,'parola',?,?)",
            (oggetto_id, scatto_id, file_id, int(fotogramma), json.dumps(riquadro),
             float(sicurezza), maschera, ora, ora))
        quanti += 1
    connessione.execute(
        "INSERT OR REPLACE INTO oggetti_guardati (scatto_id, oggetto_id, modello, versione, "
        "quanti, guardato_il) VALUES (?,?,?,?,?,?)",
        (scatto_id, oggetto_id, modello, versione, quanti, ora))
    return quanti


def segna_non_letto(connessione, scatto_id: int, oggetto_id: int, modello: str,
                    versione: str) -> None:
    connessione.execute(
        "INSERT OR REPLACE INTO oggetti_guardati (scatto_id, oggetto_id, modello, versione, "
        "quanti, guardato_il) VALUES (?,?,?,?,-1,?)",
        (scatto_id, oggetto_id, modello, versione, adesso()))


def trovato(connessione, trovato_id: int) -> dict | None:
    riga = uno(connessione, "SELECT * FROM oggetti_trovati WHERE id = ?", trovato_id)
    if riga is None:
        return None
    return {**dict(riga), "riquadro": json.loads(riga["riquadro"])}


def decidi(connessione, trovato_id: int, stato: str) -> None:
    if stato not in STATI:
        raise OggettoSbagliato("Scelta sconosciuta.")
    if trovato(connessione, trovato_id) is None:
        raise OggettoSbagliato("Questo oggetto trovato non c'è più.")
    if stato == "no":
        connessione.execute(
            "UPDATE oggetti_trovati SET stato = 'no', figlio_id = NULL, "
            "figlio_sicurezza = NULL, figlio_come = NULL, cambiato_il = ? WHERE id = ?",
            (adesso(), trovato_id))
        return
    connessione.execute(
        "UPDATE oggetti_trovati SET stato = ?, cambiato_il = ? WHERE id = ?",
        (stato, adesso(), trovato_id))


def scegli_figlio(connessione, trovato_id: int, figlio_id: int | None) -> None:
    voce = trovato(connessione, trovato_id)
    if voce is None:
        raise OggettoSbagliato("Questo oggetto trovato non c'è più.")
    if figlio_id is None:
        connessione.execute(
            "UPDATE oggetti_trovati SET figlio_id = NULL, figlio_sicurezza = NULL, "
            "figlio_come = NULL, cambiato_il = ? WHERE id = ?", (adesso(), trovato_id))
        return
    if figlio_id == voce["oggetto_id"] or figlio_id not in discendenti(
            connessione, voce["oggetto_id"]):
        raise OggettoSbagliato("Si può scegliere solo un figlio di questo oggetto.")
    connessione.execute(
        "UPDATE oggetti_trovati SET figlio_id = ?, figlio_sicurezza = NULL, "
        "figlio_come = 'tuo', stato = 'si', cambiato_il = ? WHERE id = ?",
        (figlio_id, adesso(), trovato_id))


def rifiuta_figlio(connessione, trovato_id: int) -> None:
    voce = trovato(connessione, trovato_id)
    if voce is None:
        raise OggettoSbagliato("Questo oggetto trovato non c'è più.")
    connessione.execute(
        "UPDATE oggetti_trovati SET figlio_rifiutato = coalesce(figlio_id, figlio_rifiutato), "
        "figlio_id = NULL, figlio_sicurezza = NULL, figlio_come = NULL, cambiato_il = ? "
        "WHERE id = ?", (adesso(), trovato_id))


def proponi_figlio(connessione, trovato_id: int, figlio_id: int | None,
                   sicurezza: float | None) -> bool:
    return connessione.execute(
        "UPDATE oggetti_trovati SET figlio_id = ?, figlio_sicurezza = ?, "
        "figlio_come = CASE WHEN ? IS NULL THEN NULL ELSE 'proposto' END, cambiato_il = ? "
        "WHERE id = ? AND figlio_come IS NOT 'tuo' AND stato != 'no'",
        (figlio_id, sicurezza, figlio_id, adesso(), trovato_id)).rowcount > 0


def aggiungi_tuo(connessione, scatto_id: int, file_id: int | None, oggetto_id: int,
                 fotogramma: int, riquadro, maschera: bytes | None) -> int:
    cercato = cercato_da(connessione, oggetto_id)
    if cercato is None:
        raise OggettoSbagliato("Questo oggetto non c'è più nell'elenco.")
    ora = adesso()
    figlio = oggetto_id if oggetto_id != cercato else None
    return int(connessione.execute(
        "INSERT INTO oggetti_trovati (oggetto_id, scatto_id, file_id, fotogramma, riquadro, "
        "sicurezza, maschera, come, stato, figlio_id, figlio_come, trovato_il, cambiato_il) "
        "VALUES (?,?,?,?,?,1.0,?,'tuo','si',?,?,?,?)",
        (cercato, scatto_id, file_id, int(fotogramma),
         json.dumps([round(float(v), 5) for v in riquadro]), maschera, figlio,
         "tuo" if figlio else None, ora, ora)).lastrowid)


def di_scatto(connessione, scatto_id: int, sicurezza_minima: float = 0.0) -> list[dict]:
    righe = tutti(
        connessione,
        "SELECT t.id, t.oggetto_id, o.nome, t.fotogramma, t.riquadro, t.sicurezza, "
        "t.come, t.stato, t.figlio_id, f.nome AS figlio_nome, t.figlio_sicurezza, "
        "t.figlio_come, t.maschera IS NOT NULL AS con_sagoma FROM oggetti_trovati t "
        "JOIN oggetti o ON o.id = t.oggetto_id "
        "LEFT JOIN oggetti f ON f.id = t.figlio_id "
        "WHERE t.scatto_id = ? AND (t.stato = 'si' OR t.sicurezza >= ?) "
        "ORDER BY o.nome COLLATE NOCASE, t.fotogramma, t.sicurezza DESC",
        scatto_id, sicurezza_minima)
    return [{**dict(riga), "riquadro": json.loads(riga["riquadro"]),
             "con_sagoma": bool(riga["con_sagoma"])} for riga in righe]


def nello_scatto(connessione, scatto_id: int) -> list[dict]:
    return [voce for voce in di_scatto(connessione, scatto_id, SICUREZZA_MOSTRATA)
            if voce["stato"] != "no"]


def c_e(connessione, scatto_id: int, oggetto_id: int) -> int:
    cercato = cercato_da(connessione, oggetto_id)
    if cercato is None:
        raise OggettoSbagliato("Questo oggetto non c'è più nell'elenco.")
    qui = [voce for voce in nello_scatto(connessione, scatto_id) if voce["oggetto_id"] == cercato]
    if oggetto_id == cercato:
        gia = [voce for voce in qui if voce["stato"] == "si"]
        if gia:
            return gia[0]["id"]
        if qui:
            scelto = max(qui, key=lambda voce: voce["sicurezza"])
            decidi(connessione, scelto["id"], "si")
            return scelto["id"]
    else:
        gia = [voce for voce in qui if voce["figlio_id"] == oggetto_id and voce["figlio_come"] == "tuo"]
        if gia:
            return gia[0]["id"]
        liberi = [voce for voce in qui if voce["figlio_come"] != "tuo"]
        if liberi:
            scelto = max(liberi, key=lambda voce: voce["sicurezza"])
            scegli_figlio(connessione, scelto["id"], oggetto_id)
            return scelto["id"]
    return aggiungi_tuo(connessione, scatto_id, None, oggetto_id, 0, (0.0, 0.0, 1.0, 1.0), None)


def non_c_e(connessione, scatto_id: int, oggetto_id: int) -> None:
    for voce in nello_scatto(connessione, scatto_id):
        if voce["figlio_id"] == oggetto_id:
            if voce["figlio_come"] == "tuo" or voce["stato"] == "si":
                scegli_figlio(connessione, voce["id"], None)
            else:
                proponi_figlio(connessione, voce["id"], None, None)
        elif voce["oggetto_id"] == oggetto_id and voce["figlio_id"] is None:
            decidi(connessione, voce["id"], "no")


RIPASSATI_PER_VOLTA = 60


def da_ripassare(connessione, oggetto_id: int, quanti: int = RIPASSATI_PER_VOLTA) -> list[dict]:
    righe = tutti(
        connessione,
        "SELECT t.id, t.scatto_id, t.file_id, t.fotogramma, t.riquadro, t.sicurezza, "
        "t.figlio_id, f.nome AS figlio_nome, t.figlio_come, s.genere, "
        "(SELECT min(i.istante_ms) FROM impronte i WHERE i.scatto_id = t.scatto_id "
        "AND i.fotogramma = t.fotogramma) AS istante_ms "
        "FROM oggetti_trovati t JOIN scatti s ON s.id = t.scatto_id "
        "LEFT JOIN oggetti f ON f.id = t.figlio_id "
        "WHERE t.oggetto_id = ? AND t.stato = 'proposto' AND t.sicurezza >= ? "
        "AND t.file_id IS NOT NULL "
        "ORDER BY t.sicurezza DESC, t.id LIMIT ?",
        oggetto_id, SICUREZZA_MOSTRATA, int(quanti))
    return [{**dict(riga), "riquadro": json.loads(riga["riquadro"])} for riga in righe]


QUOTA_NEL_VIDEO = 0.2
ABBASTANZA = (
    "max(t.stato = 'si') OR count(DISTINCT t.fotogramma) >= ? * max(1, "
    "(SELECT count(DISTINCT i.fotogramma) FROM impronte i WHERE i.scatto_id = t.scatto_id "
    "AND i.inquadratura = 'intera'))")


def scatti_con(connessione, oggetto_id: int, sicurezza_minima: float = 0.0) -> list[int]:
    ramo = discendenti(connessione, oggetto_id)
    if not ramo:
        return []
    segni = ",".join("?" * len(ramo))
    return [riga["scatto_id"] for riga in tutti(
        connessione,
        "SELECT t.scatto_id, max(t.sicurezza) AS s FROM oggetti_trovati t "
        f"WHERE t.stato != 'no' AND (t.oggetto_id IN ({segni}) OR t.figlio_id IN ({segni})) "
        "AND (t.stato = 'si' OR t.sicurezza >= ?) "
        f"GROUP BY t.scatto_id HAVING {ABBASTANZA} ORDER BY s DESC, t.scatto_id DESC",
        *ramo, *ramo, sicurezza_minima, QUOTA_NEL_VIDEO)]


def esempi_di_figli(connessione, oggetto_id: int) -> list[dict]:
    figli = [f for f in discendenti(connessione, oggetto_id) if f != oggetto_id]
    if not figli:
        return []
    segni = ",".join("?" * len(figli))
    return [{**dict(riga), "riquadro": json.loads(riga["riquadro"])} for riga in tutti(
        connessione,
        "SELECT id, scatto_id, file_id, fotogramma, riquadro, maschera, figlio_id "
        f"FROM oggetti_trovati WHERE figlio_come = 'tuo' AND figlio_id IN ({segni}) "
        "ORDER BY id", *figli)]
