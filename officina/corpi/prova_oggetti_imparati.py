from __future__ import annotations

import threading
from collections.abc import Callable

from officina import registro
from officina.corpi import imparate
from officina.corpi import oggetti_imparati as imp
from officina.descrittori import torcia
from officina.errori import ErroreOfficina
from officina.modello import oggetti as elenco

COSA = "la prova degli oggetti imparati"
SENZA_SAM3 = "Per la prova serve SAM 3, che arriva con i modelli del corpo."
SENZA_DESCRITTORE = ("Per la prova serve un modello che descrive le foto: "
                     "fai prima girare l'Intelligenza sulle foto.")
NIENTE_DA_PROVARE = ("Nessun oggetto ha sagome in almeno 2 video diversi: "
                     "servono le sagome di almeno 2 video diversi.")


class Fermata(Exception):
    pass


def _leggi_dall_archivio(archivio, riga: dict):
    from officina.apprendimento import pezzi as pezzi_mod
    from officina.corpi import parti

    with archivio.lettura() as connessione:
        immagine = pezzi_mod._immagine_di(connessione, riga)
    return parti._di_lavoro(immagine)


class Misuratore:

    def __init__(self, archivio, cercatore, descrittore, carta,
                 fermata: Callable[[], bool] = lambda: False,
                 leggi: Callable[[dict], object] | None = None,
                 al_passo: Callable[[str, int, int], None] | None = None):
        self.archivio = archivio
        self.cercatore = cercatore
        self.descrittore = descrittore
        self.carta = carta
        self._fermata = fermata
        self._leggi = leggi or (lambda riga: _leggi_dall_archivio(archivio, riga))
        self._al_passo = al_passo
        self.saltati = 0

    def _controlla(self) -> None:
        if self._fermata():
            raise Fermata()

    def _passo(self, cosa: str, fatti: int, quanti: int) -> None:
        if self._al_passo:
            self._al_passo(cosa, fatti, quanti)

    def _immagine(self, riga: dict):
        try:
            return self._leggi(riga)
        except (ErroreOfficina, OSError, ValueError) as errore:
            registro.avviso("oggetti_imparati.fotogramma_saltato",
                            motivo=registro.Parola(type(errore).__name__))
            self.saltati += 1
            return None

    def _cerca(self, immagine, parole: list[str], riquadro=None) -> list | None:
        try:
            if riquadro is None:
                esito = self.cercatore.cerca_con_sagome(immagine, parole)
            else:
                esito = self.cercatore.cerca_con_sagome(
                    immagine, parole, riquadri={parola: riquadro for parola in parole})
        except RuntimeError as guasto:
            if not torcia.memoria_finita(guasto):
                raise
            torcia.libera()
            self.saltati += 1
            return None
        return imp.unisci_le_parole(esito, parole)

    def _impronte(self, immagine):
        try:
            return imparate.impronte_delle_caselle(self.descrittore, self.carta, immagine)
        except RuntimeError as guasto:
            if not torcia.memoria_finita(guasto):
                raise
            torcia.libera()
            self.saltati += 1
            return None

    def quadri_di(self, esempi: dict, parole: list[str]) -> list[imp.Quadro]:
        scelti = imp.da_guardare(esempi)
        quadri: list[imp.Quadro] = []
        for posto, (tipo, riga) in enumerate(scelti):
            self._controlla()
            self._passo("guardo", posto, len(scelti))
            immagine = self._immagine(riga)
            if immagine is None:
                continue
            impronte = self._impronte(immagine)
            if impronte is None:
                continue
            quadro = imp.quadro_da(tipo, riga, immagine, impronte, esempi[imp.BUONA])
            if quadro is None:
                continue
            if quadro.gruppo is not None and quadro.tipo in (imp.BUONA, imp.ASSENTE):
                trovati = self._cerca(immagine, parole)
                if trovati is None:
                    continue
                quadro.parola = trovati
            quadri.append(quadro)
        return quadri

    def misura_oggetto(self, oggetto_id: int) -> dict:
        with self.archivio.lettura() as connessione:
            voce = elenco.uno_solo(connessione, oggetto_id)
            esempi = imp.esempi_di(connessione, oggetto_id)
        if voce is None or not voce["parola"]:
            return {"motivo": "senza_parola"}
        if not imp.si_puo_misurare(esempi):
            return {"motivo": "pochi_video", "video": len(imp.video_con_sagome(esempi))}
        firma = imp.firma_di(esempi, self.carta.nome, self.carta.versione)
        parole = elenco.parole_di(voce["parola"])
        quadri = self.quadri_di(esempi, parole)
        self._controlla()
        proposte, conti = imp.proposte_alla_cieca(quadri)
        provati = set(conti["provati"])
        esiti_parola = {posto: imp.esito_del_quadro(q, q.parola)
                        for posto, q in enumerate(quadri)
                        if q.gruppo in provati and q.tipo in (imp.BUONA, imp.ASSENTE)}
        esiti_imparato: dict[int, dict] = {}
        for numero, (posto, riquadro) in enumerate(sorted(proposte.items())):
            self._controlla()
            self._passo("provo", numero, len(proposte))
            immagine = self._immagine(quadri[posto].riga)
            trovati = None if immagine is None else self._cerca(immagine, parole, riquadro)
            if trovati is None:
                esiti_parola.pop(posto, None)
                continue
            esiti_imparato[posto] = imp.esito_del_quadro(quadri[posto], trovati)
        conteggi = imp.conta(quadri, esiti_parola, esiti_imparato)
        acceso, motivo = imp.decidi(conteggi)
        allenato = imp.allena_su(quadri, oggetto_id, imparate.soglia_da(conti["no"]))
        misura = {"motivo": motivo, "conti": conteggi, "video": conti["video"],
                  "video_saltati": conti["video_saltati"], "proposti": len(proposte),
                  "quadri": {tipo: sum(1 for q in quadri if q.tipo == tipo)
                             for tipo in (imp.BUONA, imp.ASSENTE, imp.NON_BUONA)},
                  "saltati": self.saltati}
        with self.archivio.scrittura() as connessione:
            if allenato is None:
                imp.dimentica(connessione, oggetto_id)
                return {**misura, "motivo": "pochi_esempi", "acceso": False}
            misura["soglia"] = allenato.soglia
            misura["misura_tipica"] = [round(allenato.larga, 4), round(allenato.alta, 4)]
            imp.salva(connessione, oggetto_id, self.carta.nome, self.carta.versione, allenato,
                      len(esempi[imp.BUONA]), firma, misura, acceso)
        registro.evento("oggetti_imparati.misurato", acceso=acceso,
                        video=conti["video"], quadri=len(quadri))
        return {**misura, "acceso": acceso}


def apri_il_descrittore(archivio):
    from officina.apprendimento import proposte
    from officina.descrittori import apri as apri_descrittore
    from officina.descrittori import scheda

    with archivio.lettura() as connessione:
        nome, _ = proposte.scegli_descrittore(connessione)
    if not nome:
        return None, None
    return apri_descrittore(nome, archivio.dove.modelli), scheda(nome)


def stato_degli_oggetti(connessione) -> list[dict]:
    misurate = imp.misure(connessione)
    fuori = []
    for numero, riga in enumerate(tutti_i_cercati(connessione), start=1):
        esempi = imp.esempi_di(connessione, riga["id"])
        tenuta = misurate.get(riga["id"])
        fuori.append({
            "id": riga["id"], "nome": riga["nome"], "numero": numero,
            "video": len(imp.video_con_sagome(esempi)),
            "sagome": len(esempi[imp.BUONA]), "assenti": len(esempi[imp.ASSENTE]),
            "non_buone": len(esempi[imp.NON_BUONA]),
            "si_puo": imp.si_puo_misurare(esempi),
            "acceso": bool(tenuta and tenuta["acceso"]),
            "cambiate": bool(tenuta and tenuta["misurato_il"]
                             and tenuta["firma"] != imp.firma_di(
                                 esempi, tenuta["descrittore"], tenuta["versione"])),
            "misura": tenuta["misura"] if tenuta else None,
            "misurato_il": tenuta["misurato_il"] if tenuta else None})
    return fuori


def tutti_i_cercati(connessione) -> list[dict]:
    from officina.archivio.database import tutti

    return [dict(r) for r in tutti(
        connessione, "SELECT id, nome FROM oggetti WHERE parola IS NOT NULL ORDER BY id")]


GRUPPI = ("totale", "difficili")
CHIAVI = ("con", "iou", "trovati", "persi", "senza", "inventati")


def dettagli(oggetti: list[dict], stato: dict) -> str:
    lavora = "si" if stato.get("sta_lavorando") else "no"
    guasto = "si" if stato.get("guasto") else "no"
    regole = (f"regole: video almeno {imp.MINIMO_VIDEO} · sagome almeno {imp.MINIMO_SAGOME} · "
              f"buone per video {imp.BUONE_PER_VIDEO} · "
              f"non c'è per video {imp.ASSENTI_PER_VIDEO} · "
              f"non buone per video {imp.NON_BUONE_PER_VIDEO} · "
              f"iou trovato {imp.STESSO_OGGETTO} · sicurezza vista {imp.SICUREZZA_VISTA}")
    righe = [f"prova oggetti imparati · versione {imp.VERSIONE}",
             f"sta lavorando: {lavora} · guasto: {guasto}", regole]
    for voce in oggetti:
        testa = (f"oggetto {voce['numero']}: video {voce['video']} · sagome {voce['sagome']} · "
                 f"non c'è {voce['assenti']} · non buone {voce['non_buone']} · "
                 f"acceso {'si' if voce['acceso'] else 'no'} · "
                 f"cambiate {'si' if voce['cambiate'] else 'no'}")
        righe.append(testa)
        misura = voce.get("misura")
        if not misura:
            continue
        righe.append(f"  esito {misura.get('motivo')} · proposti {misura.get('proposti', 0)} · "
                     f"saltati {misura.get('saltati', 0)} · soglia {misura.get('soglia')} · "
                     f"video saltati {misura.get('video_saltati', 0)} · "
                     f"misura tipica {misura.get('misura_tipica')}")
        quadri = misura.get("quadri") or {}
        righe.append(f"  quadri buone {quadri.get(imp.BUONA, 0)} · non c'è "
                     f"{quadri.get(imp.ASSENTE, 0)} · non buone {quadri.get(imp.NON_BUONA, 0)}")
        for gruppo in GRUPPI:
            dati = (misura.get("conti") or {}).get(gruppo)
            if not dati:
                continue
            for come in ("parola", "imparato"):
                numeri = " · ".join(f"{k} {dati[come].get(k)}" for k in CHIAVI)
                righe.append(f"  {gruppo} {come}: {numeri}")
            righe.append(f"  {gruppo} meglio {dati['meglio']} · peggio {dati['peggio']}")
    return "\n".join(righe)


class ProvaOggettiImparati:

    def __init__(self, archivio, cercatore=None, descrittore=None, carta=None, turno=None,
                 leggi: Callable[[dict], object] | None = None):
        from officina.web.lavori import Lavoro

        self.archivio = archivio
        self._cercatore = cercatore
        self._descrittore = descrittore
        self._carta = carta
        self._turno = turno
        self._leggi = leggi
        self.lavoro = Lavoro(COSA, avvisa=True)
        self._fermati = threading.Event()

    @property
    def turno(self):
        if self._turno is None:
            from officina.web import lavori

            return lavori.turno
        return self._turno

    def oggetti(self) -> list[dict]:
        with self.archivio.lettura() as connessione:
            return stato_degli_oggetti(connessione)

    def come_va(self) -> dict:
        stato = self.lavoro.come_va()
        stato["oggetti"] = self.oggetti()
        stato["minimo_video"] = imp.MINIMO_VIDEO
        return stato

    def dettagli(self) -> str:
        return dettagli(self.oggetti(), self.lavoro.come_va())

    def ferma(self, aspetta: float = 0.0) -> None:
        self._fermati.set()
        self.turno.rinuncia(COSA)
        if aspetta:
            self.lavoro.aspetta_che_finisca(aspetta)

    def parti(self) -> bool:
        if self.lavoro.sta_lavorando:
            return False
        if not [v for v in self.oggetti() if v["si_puo"]]:
            raise ErroreOfficina(NIENTE_DA_PROVARE, codice="oggetti_imparati_niente")
        if self._cercatore is None:
            from officina.corpi import oggetti as cercatore_oggetti

            if cercatore_oggetti.cosa_manca(self.archivio.dove.modelli):
                raise ErroreOfficina(SENZA_SAM3, codice="oggetti_imparati_senza_sam3")
        self._fermati.clear()
        return self.lavoro.parti(self._gira, nome=COSA)

    def _gira(self) -> None:
        try:
            self._corri()
        except Fermata:
            self.lavoro.di("prova fermata: quello già misurato resta")
        finally:
            self.lavoro.senza_numeri()
            for voce in ("dove", "prova_n", "prova_di"):
                self.lavoro.numeri.pop(voce, None)
            self.turno.lascia(self.lavoro)

    def _corri(self) -> None:
        descrittore, carta = self._descrittore, self._carta
        mio_descrittore = descrittore is None
        if mio_descrittore:
            descrittore, carta = apri_il_descrittore(self.archivio)
            if descrittore is None:
                raise ErroreOfficina(SENZA_DESCRITTORE, codice="oggetti_imparati_senza_descrittore")
        da_fare = [v for v in self.oggetti() if v["si_puo"]]
        if self._fermati.is_set() or not self.turno.prendi(self.lavoro, COSA):
            raise Fermata()
        cercatore = self._cercatore
        mio_cercatore = cercatore is None
        if mio_cercatore:
            from officina.corpi import oggetti as cercatore_oggetti

            cercatore = cercatore_oggetti.apri_il_cercatore(self.archivio.dove.modelli)
        try:
            descrittore.apri()
            self.lavoro.fasi(prova=1)
            self.lavoro.fase("prova")
            for posto, voce in enumerate(da_fare, start=1):
                self.lavoro.numeri["dove"] = f"oggetto {posto} di {len(da_fare)}"
                self.lavoro.numeri.update(prova_n=posto, prova_di=len(da_fare))
                self.lavoro.a_che_punto_a_pezzi(posto - 1, len(da_fare))

                def al_passo(cosa: str, fatti: int, quanti: int, posto=posto) -> None:
                    self.lavoro.numeri["dove"] = (
                        f"oggetto {posto} di {len(da_fare)} · {cosa} {fatti + 1} di {quanti}")

                Misuratore(self.archivio, cercatore, descrittore, carta,
                           fermata=self._fermati.is_set, leggi=self._leggi,
                           al_passo=al_passo).misura_oggetto(voce["id"])
            self.lavoro.di("prova finita")
        finally:
            if mio_cercatore:
                cercatore.spegni()
            if mio_descrittore:
                descrittore.chiudi()
