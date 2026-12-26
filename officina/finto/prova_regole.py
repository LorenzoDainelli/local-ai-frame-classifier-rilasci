from __future__ import annotations

import re

MOTORI = ("Nell'archivio di prova l'intelligenza artificiale non gira e non si scarica: i "
          "risultati sono già scritti. Per provarla davvero usa il programma normale sul fisso.")
CHIAVI = ("L'archivio di prova non ha forziere, password né chiavi: dentro ci sono solo foto e "
          "video pubblici, e il tuo archivio vero resta fuori.")
FISSO = ("L'archivio di prova sta da solo su questo computer: non si collega al fisso e non apre "
         "porte verso altri dispositivi. Il collegamento si usa dal programma normale.")
TELEFONO = ("L'archivio di prova non copia niente sull'iPhone e non lo legge. Per mandare le foto "
            "al telefono usa il programma normale.")
COPIE = ("L'archivio di prova non fa copie su altri dischi: se si rovina, lo butti e lo prepari "
         "di nuovo.")
RACCOLTA = ("Nell'archivio di prova non raccolgo gli originali in un'altra cartella: tutto resta "
            "nella cartella di prova.")
GIRO = "Il giro guidato si fa nel programma normale: qui l'archivio di prova è già pieno."
FUORI = ("Nell'archivio di prova si aggiungono solo le cartelle che stanno dentro la cartella di "
         "prova. Per provare l'importazione scegli «da-aggiungere»: «{dove}».")

CHIUSE = tuple((re.compile(modello), frase) for modello, frase in (
    (r"/persone/trova|/persone/\d+/insegna|/api/persone/\d+/aiuti(/guarda)?|/api/riaddestra", MOTORI),
    (r"/api/luoghi/luogo/\d+/aiuti|/misura/impronte|/modelli/.+", MOTORI),
    (r"/parole/leggi|/intelligenza/avvia|/intelligenza/(parti|oggetti)/prova", MOTORI),
    (r"/miglioramento/(modelli|avvia|ram)|/api/miglioramento/qualita/controlla", MOTORI),
    (r"/api/ritocco/coda/avvia|/ritocco/avvia|/api/gara-video/avvia|/api/stampa/avvia"
     r"|/api/modelli-togli/avvia", MOTORI),
    (r"/api/ritocco/\d+/(guarda|scegli|pronto)", MOTORI),
    (r"/api/ritocco-video/\d+/(scegli|pronto)|/api/ritocco-video/seguito/\d+/segui", MOTORI),
    (r"/api/sagome/\d+/(guarda|scegli)|/api/sagome/video/\d+/(prepara|scegli|pronto)", MOTORI),
    (r"/api/sagome/video/\d+/-?\d+/(segui|aggiungi)|/api/sagome/insieme/\d+/segui", MOTORI),
    (r"/api/(confronto-pezzi|gara-oggetti|prova-oggetti-imparati)/(avvia|prepara)", MOTORI),
    (r"/api/prova-sul-video/(avvia|prepara)", MOTORI),
    (r"/forziere/.+|/blocco/.+|/chiavi(/.+)?", CHIAVI),
    (r"/schermo/.+|/api/programma/.+", FISSO),
    (r"/telefono/.+|/api/telefono/cavo/.+|/sincronia/.+|/api/cartelle/nuova", TELEFONO),
    (r"/copia-esterna/.+", COPIE),
    (r"/raccolta/.+", RACCOLTA),
    (r"/giro/.+", GIRO),
))
CHIUSE_ANCHE_IN_LETTURA = re.compile(
    r"/api/telefono/cavo/.+|/schermo/porta|/blocco|/chiavi|/api/(ritocco|ritocco-video|"
    r"sagome/video)/\d+/pronto")


def perche_no(metodo: str, percorso: str) -> str:
    if metodo in ("GET", "HEAD") and not CHIUSE_ANCHE_IN_LETTURA.fullmatch(percorso):
        return ""
    for modello, frase in CHIUSE:
        if modello.fullmatch(percorso):
            return frase
    if percorso == "/blocco":
        return CHIAVI
    return ""
