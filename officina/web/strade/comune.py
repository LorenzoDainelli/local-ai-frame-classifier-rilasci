from __future__ import annotations

import threading

from officina.apprendimento import proposte, rendiconto
from officina.importazione.motore import InSottofondo
from officina.web import lavori


lavoro: InSottofondo | None = None
piano_pronto: dict | None = None

coda_impronte = None
lavoro_impronte_passata = lavori.Lavoro("le impronte", scheda=True, avvisa=True)
descrittore_chiesto = ""

lavoro_modelli = lavori.Lavoro("i modelli", avvisa=True)
lavoro_volti = lavori.Lavoro("i volti", scheda=True, avvisa=True)
lavoro_corpi = lavori.Lavoro("i corpi", scheda=True, avvisa=True)
lavoro_chi_e = lavori.Lavoro("chi è senza volto", scheda=True, avvisa=True)
chi_e_basta = threading.Event()
ultima_risposta_dei_corpi = {"quando": 0.0}
lavoro_parole = lavori.Lavoro("le scritte nelle foto", scheda=True, avvisa=True)
passata_parole = None
lavoro_riferimento = lavori.Lavoro("le facce insegnate", avvisa=True)
facce_chieste: dict = {}
facce_basta = threading.Event()
lavoro_raccolta = lavori.Lavoro("le foto raccolte in un posto solo", avvisa=True)
piano_raccolta: dict | None = None
lavoro_copia_video = lavori.Lavoro("la copia del video", avvisa=True)
lavoro_raddrizza = lavori.Lavoro("i video girati da raddrizzare", avvisa=True)
raddrizza_basta = threading.Event()
lavoro_date = lavori.Lavoro("le date da rileggere", avvisa=True)
date_basta = threading.Event()
lavoro_macchine = lavori.Lavoro("le macchine da rileggere", avvisa=True)
macchine_basta = threading.Event()
lavoro_fps = lavori.Lavoro("gli FPS dei video da leggere", avvisa=True)
fps_basta = threading.Event()
passata_volti = None
passata_corpi = None
passi_corpi = None

gia_ripreso = False

def _per_le_proposte():
    from officina.archivio import accesso

    return accesso.aperto().lettura()


def _proposte_a_parte(quella) -> bool:
    from officina.web import proposte_a_parte

    return proposte_a_parte.riaddestra(quella)


def bottega_nuova() -> proposte.Bottega:
    return proposte.Bottega(sottofondo=_per_le_proposte, a_parte=_proposte_a_parte)


bottega = bottega_nuova()

pagella_pronta = rendiconto.Sempre()


def prepara_i_conti() -> None:
    from officina.archivio import accesso
    from officina.modello import etichette

    with accesso.aperto().lettura() as connessione:
        pagella_pronta.per(connessione,
                           senza_etichetta=etichette.quanti_senza_etichetta(connessione))
        bottega.assicura(connessione)


lavoro_doppioni = lavori.Lavoro("i doppioni", avvisa=True)
passata_doppioni = None
doppioni_come = "guarda"
programma_di_qui = None
lavoro_ia = lavori.Lavoro("l'intelligenza artificiale", scheda=True, avvisa=True)
fila_ia: dict = {"scelti": [], "adesso": "", "fermata": False, "dove_guasto": ""}
scaricatore_mg = None
lavoro_copie_piccole = lavori.Lavoro("le copie piccole dei video")
lavoro_qualita = lavori.Lavoro("il controllo degli scatti", avvisa=True)
ferma_la_qualita = threading.Event()

lavoro_ia.figli = (lavoro_impronte_passata, lavoro_volti, lavoro_corpi, lavoro_parole)
