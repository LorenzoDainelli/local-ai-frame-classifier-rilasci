# Privacy

[← Indietro](../../README.it.md) · [English](../en/privacy.md)

**In breve:** le tue foto, i video, le etichette, le categorie e i nomi delle
persone restano sui tuoi dispositivi. Non vengono mai mandati all'autore, a
GitHub, a chi ha fatto i modelli né a nessun altro.

## Cosa resta sul tuo computer

- le foto e i video. Importandoli e guardandoli il programma li legge e basta.
  Se approvi una foto o un video migliorato, la versione nuova prende il posto
  dell'originale, che va nella cartella `Originali` lì accanto;
- l'archivio: miniature, impronte, etichette, l'albero delle categorie, le
  facce, i corpi e i nomi, le scritte lette nelle foto e le loro descrizioni;
- i modelli, una volta scaricati;
- la chiave di Hugging Face, se la dai. Sta nel *Gestore credenziali* di
  Windows, non in un file.

Non ci sono account, statistiche d'uso, segnalazioni automatiche degli errori
né pubblicità.

## Quando il programma si collega a internet

| Quando | Dove | Cosa manda | Perché |
|---|---|---|---|
| al primo avvio e quando prepara una libreria | `pypi.org`, `files.pythonhosted.org`, `download.pytorch.org` | una normale richiesta di scaricamento | scarica i motori |
| quando scarichi un modello | `huggingface.co`; per due modelli del corpo anche `drive.google.com` e `download.openmmlab.com` | una richiesta di scaricamento, e la chiave a Hugging Face se il modello la chiede | scarica i modelli |
| quando prepari il miglioramento | `raw.githubusercontent.com` | una richiesta di scaricamento | scarica il codice del modello |
| all'avvio e poi ogni cinque minuti | `api.github.com` | la richiesta dell'elenco delle versioni | controlla se c'è una versione nuova |
| quando aggiorni | `github.com` | una richiesta di scaricamento | scarica la versione nuova |

Nelle versioni beta c'è anche il **Banco prove**: se avvii una gara fra
modelli, scarica foto e video pubblici da siti pubblici. I tuoi non entrano.

Come per qualsiasi scaricamento, questi servizi vedono il tuo indirizzo IP e
che qualcuno ha scaricato i loro file. Nessuna di queste richieste contiene
qualcosa delle tue foto.

Quando motori e modelli sono al loro posto, puoi lavorare col cavo di rete
staccato.

## Il forziere

Il forziere è facoltativo. Se lo accendi, il database e le miniature sono
cifrati sul disco con la tua password, **anche mentre il programma è aperto**.
Le foto originali restano fuori dal forziere, dove erano. Quelle arrivate dal
portatile stanno nell'archivio e sono cifrate.

Restano in chiaro per il tempo che servono: i file arrivati dal portatile
mentre un lavoro li modifica, quelli che carichi dal browser e quelli che
prepari per la stampa. Se un lavoro si interrompe, si richiudono alla
riapertura.

Se non tocchi il programma per un po' si blocca (dopo 10 minuti), e dopo
un'ora che è bloccato richiude il forziere, se non ci sono lavori in corso. I due tempi si
cambiano nelle Impostazioni. Si riapre con la password, o con Windows Hello se
lo hai collegato. Se il programma si chiude di colpo (per esempio va via la
luce), l'archivio resta cifrato.

Senza forziere l'archivio è una cartella normale. Con il forziere acceso, se
sul disco dell'archivio BitLocker (la cifratura di Windows) è spento, il
programma ti avvisa.

**Se perdi la password, nessuno può recuperare l'archivio.** Nemmeno
l'autore: non esiste un «password dimenticata», perché una via per rientrare
sarebbe anche la via di chi non deve entrare. Scrivi la password su un foglio e
tienilo in un posto sicuro. Le foto originali nelle tue cartelle sono
fuori dal forziere e non si perdono. Quelle arrivate dal portatile invece sono
dentro: tienine una copia.

## I due computer e il telefono

- **Altro computer**: il lavoro passa da una cartella che copi tu, per esempio
  su una chiavetta. In rete non passa niente.
- **Portatile come schermo del fisso**: foto e pagine viaggiano solo nella rete
  di casa, con un collegamento cifrato che abbini con un codice di sei cifre.
- **iPhone**: il pacchetto per l'app LocBox è cifrato file per file e si copia col
  cavo. Fuori dalla parte cifrata non ci sono il nome del telefono, quanti
  scatti ci sono o le date. L'app LocBox non usa internet. Chiede solo la
  posizione, per un diario di quando e dove lo apri: resta cifrato sul
  telefono e torna solo al tuo computer, col cavo. Puoi rifiutare il permesso.

## L'accesso dalla rete di casa

La finestra parla con un piccolo server che gira dentro il programma e che
risponde **solo al tuo computer**: nessun altro dispositivo della rete di casa
può aprire l'archivio dal browser. L'unico altro computer che lo vede è il
portatile collegato col programma, con il collegamento cifrato che approvi
dal fisso.
