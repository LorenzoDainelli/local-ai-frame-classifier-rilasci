# Local AI Frame Classifier

**Le tue foto e i tuoi video, ordinati dall'intelligenza artificiale, tutto
sul tuo computer.**

**[⬇ Scarica per Windows](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/releases/download/v2.0.0-beta.323/local-ai-frame-classifier-2.0.0-beta.323.exe)** · versione 2.0.0-beta.323 · 91 MB ·
[tutte le versioni](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/releases) · **[English](README.md)**

> **Beta.** Il programma funziona e si aggiorna da solo, ma è ancora in
> collaudo.

---

## Perché

Quasi tutti i programmi che riconoscono cosa c'è nelle foto prima le mandano
sui server di qualcun altro. Questo no. I modelli di intelligenza artificiale
girano sul tuo PC, l'archivio resta sul tuo disco, e niente di quello che
etichetti esce mai dal tuo computer.

## Cosa fa

- **Importa foto e video** (HEIC, JPEG, PNG, TIFF, MOV, MP4 e altri) e
  importandoli **non tocca mai gli originali**. Riconosce i doppioni, unisce le Live Photo al loro video e
  legge la data vera di ogni scatto, fuso orario compreso.
- **Impara le tue categorie.** L'albero delle categorie lo costruisci tu; il
  programma studia gli scatti che hai confermato e propone le etichette per
  gli altri, dicendo sempre *perché*: «assomiglia a questi cinque che hai già
  etichettato».
- **Si etichetta in fretta**, con la tastiera, uno scatto dopo l'altro, senza
  che la pagina si ricarichi mai.
- **Trova le persone**: raggruppa i volti simili, e quando il volto non si
  vede guarda il corpo e i vestiti. I nomi li dai tu, un gruppo alla volta.
- **Cerca a parole**, con modelli che girano anche loro sul computer. Legge
  anche le scritte dentro le foto, il nome del file e i luoghi.
- **Ti dice a che punto sei**: quanto è etichettato, quanto spesso ci prende
  sulle *tue* foto e cosa conviene etichettare adesso.
- **Forziere cifrato**, se lo vuoi: l'archivio (etichette, miniature e il resto
  del lavoro) è cifrato sul disco con la tua password, anche mentre lo usi.
  Se lo lasci fermo si blocca, e dopo
  un'ora di blocco richiude il forziere.
- **Dispositivi › Altro computer**: porti il lavoro da un PC all'altro con una
  chiavetta. In rete non passa niente.
- **Migliora foto e video** fino al 4K (si sceglie 4K, 2K o FHD), sul
  computer. L'originale resta com'è finché non approvi tu, guardando prima e
  dopo affiancati. Chiede modelli da scaricare a parte ed è pensato per una
  scheda video NVIDIA.
- **Ritocca e taglia**: pixela volti e zone, toglie quello che non vuoi,
  taglia i video e ne unisce più di uno.
- **Il portatile fa da schermo al fisso**: lo abbini con un codice di sei cifre
  e guardi l'archivio da un'altra stanza, con il collegamento cifrato nella rete
  di casa.
- **Si fa a modo tuo**: tema chiaro o scuro, accento arancio o bianco, i tasti
  da cambiare uno per uno, e in Aspetto scegli com'è fatta ogni pagina e come
  si muove.
- **Usa la scheda video NVIDIA** se c'è, e funziona anche senza.
- **Si aggiorna da solo.**

C'è anche il **Visore per iPhone**: un'app che mostra l'archivio anche senza
connessione. Il computer prepara un pacchetto cifrato e lo copia col cavo;
l'app si installa con [AltStore](https://altstore.io) e un ID Apple gratuito,
e la firma va rinnovata ogni sette giorni. Non etichetta e non fa girare
nessun modello.

## Si installa in tre passi

1. **[Scarica l'installatore](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/releases/download/v2.0.0-beta.323/local-ai-frame-classifier-2.0.0-beta.323.exe)** (91 MB).
2. Doppio clic. Windows può dire *«PC protetto»*, perché il file non è ancora
   firmato: premi **Ulteriori informazioni → Esegui comunque**.
3. Apri **Local AI Frame Classifier** dal menu Start. Al primo avvio prepara i
   motori per il tuo computer (circa 0,5 GB da scaricare, 2,7 GB con una
   scheda NVIDIA) e poi ti accompagna nella scelta della cartella delle foto.

Niente password dell'amministratore, niente Python, niente prompt dei
comandi. [La guida completa →](docs/it/installazione.md)

## Cosa serve

| | |
|---|---|
| Sistema | Windows 10 (1809 o più recente) o Windows 11, a 64 bit |
| Scheda video | facoltativa; le NVIDIA si usano da sole |
| Spazio su disco | circa 2 GB, 6 GB con una NVIDIA, più i modelli che scegli |
| Internet | al primo avvio e per scaricare i modelli; dopo funziona anche senza |

## La tua privacy

Foto, video, etichette, categorie e nomi **non escono mai dal tuo computer**
verso internet. Il programma si collega a internet solo per le cose qui sotto,
e nessuna contiene i tuoi dati:

| Quando | Dove | Perché |
|---|---|---|
| al primo avvio e quando prepara una libreria | `pypi.org`, `files.pythonhosted.org`, `download.pytorch.org` | scarica i motori |
| quando scarichi un modello | `huggingface.co`, per due modelli del corpo anche `drive.google.com` e `download.openmmlab.com` | scarica i modelli |
| quando prepari il miglioramento | `raw.githubusercontent.com` | scarica il codice del modello |
| all'avvio e poi ogni cinque minuti | `api.github.com` | controlla se c'è una versione nuova |
| quando aggiorni | `github.com` | scarica la versione nuova |

Nelle versioni beta c'è anche il **Banco prove**: se avvii una gara, scarica
foto e video pubblici. I tuoi non entrano mai.

[La privacy nel dettaglio →](docs/it/privacy.md)

## Le guide

- [Installazione](docs/it/installazione.md)
- [Primi passi](docs/it/primi-passi.md)
- [Aggiornamenti](docs/it/aggiornamenti.md)
- [Privacy](docs/it/privacy.md)
- [Disinstallazione](docs/it/disinstallazione.md)
- [Domande frequenti](docs/it/domande.md)

## Aiuto e suggerimenti

Hai trovato un errore o hai un'idea?
[Apri una segnalazione](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/issues/new/choose). **Non allegare mai le tue
foto**, e non scrivere i nomi delle persone o delle categorie del tuo
archivio: bastano la descrizione di cosa è successo e il numero di versione.

Per segnalare in privato un problema di sicurezza, vedi
[SECURITY.md](SECURITY.md).

## Licenza

Copyright © 2026 Lorenzo Dainelli. Tutti i diritti riservati. Il programma si
scarica e si usa sui tuoi computer: vedi [LICENSE.md](LICENSE.md). Il
codice si può leggere nel ramo `prove`, che serve solo a costruire le
versioni: leggerlo non dà il permesso di copiarlo o usarlo altrove.
