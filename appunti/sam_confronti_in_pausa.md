# Confronti di SAM: lavoro in pausa

Fatto (salvato, spento finché la Prova sul video non lo usa):
- officina/ritocco/memoria_pulita.py: limiti dalle sagome dell'utente (quantile 99% per distanza 1..32) e Filtro che decide se una sagoma di SAM entra in memoria.
- officina/ritocco/segui.py: opzioni GUIDA_DAVANTI e MEMORIA_PULITA, tolte da quelle della memoria lunga; guida_davanti passa la sagoma oltre il tratto come le lontane; il filtro toglie dalla memoria i quadri scartati.

Da fare:
- Prova sul video versione 4: modi AVANTI (come le Sagome, _verso), FUTURO, PULITA, TUTTE (regioni + davanti + pulita); limiti della memoria pulita dalle sagome degli ALTRI video (non dalle risposte nascoste).
- Verificare sul codice di SAM 3.1 del fisso che togliere un quadro da non_cond_frame_outputs sia sicuro.
- Prove per memoria_pulita, guida_davanti, _togli_dalla_memoria.
- Scoperta: la Prova sul video divide già a metà fra due sagome (dai due lati); le Sagome vanno solo avanti.
