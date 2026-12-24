# Domande frequenti

[← Indietro](../../README.it.md) · [English](../en/faq.md)

### Modifica, sposta o cancella le mie foto?

Importandole e guardandole il programma le legge soltanto. Miniature,
etichette e tutto quello che produce finiscono nella sua cartella
dell'archivio. Un originale cambia posto solo se lo decidi tu: quando approvi
una foto o un video migliorato, la versione nuova prende il suo posto e
l'originale va nella cartella `Originali` lì accanto. Puoi anche riorganizzare
le cartelle dopo: ogni file è riconosciuto da quello che contiene, non da
dove sta.

### Che file legge?

Foto in HEIC/HEIF, JPEG, PNG, TIFF, WebP, AVIF, BMP e GIF; video in MOV, MP4,
M4V, AVI, MKV, 3GP e WebM. Le Live Photo vengono unite al loro video da sole.

### Perché Windows dice «PC protetto»?

Perché l'installatore non è ancora firmato digitalmente. Premi **Ulteriori
informazioni → Esegui comunque**. Puoi controllare che il file sia quello originale con la
sua impronta `.sha256` (vedi
[Installazione](installazione.md#controllare-il-file-scaricato)).

### Serve una scheda video NVIDIA?

No. Con una NVIDIA il lavoro pesante è molto più veloce; senza, il programma
usa il processore ed è più lento. Qualche funzione però chiede proprio una
NVIDIA: per esempio leggere le scritte dentro le foto. Il programma riconosce
la scheda da solo.

### Funziona senza internet?

Sì, dopo il primo avvio e dopo aver scaricato i modelli che vuoi. Senza
connessione, semplicemente non cerca gli aggiornamenti.

### Riconosce gli oggetti da solo, subito?

Impara le **tue** categorie dai **tuoi** esempi. Decidi tu l'albero (per
esempio *Vacanze → Mare*), etichetti qualche scatto, e il programma comincia
a proporre. Più confermi, più migliora, e la pagella ti dice esattamente
quanto ci prende sulle tue foto.

### A cosa serve la chiave di Hugging Face?

Alcuni modelli (DINOv3, SAM 3, SAM 3.1, SAM 3D Body e VGGT-Omega) si possono
scaricare solo dopo aver accettato le condizioni dei loro autori su
huggingface.co, e la chiave dimostra che l'hai fatto. Puoi andare avanti anche
senza, ma quei modelli non arrivano. Sta nel Gestore credenziali di Windows e
serve solo per scaricare i modelli.

### Posso usarlo su due computer?

Sì, in due modi. Da **Dispositivi › Altro computer** prepari una cartella con
solo quello che l'altro PC non ha ancora visto, la copi su una chiavetta e la
applichi dall'altra parte: in rete non passa niente. Oppure un portatile fa
da schermo al fisso, con un collegamento cifrato nella rete di casa.

### C'è un'app per il telefono?

Sì, per iPhone: si chiama **LocBox** anche lei e mostra l'archivio anche senza
connessione. Si installa con [AltStore](https://altstore.io) e un ID Apple
gratuito; la firma dura sette giorni e va rinnovata. In **Dispositivi** il
computer prepara il pacchetto cifrato e lo copia sul telefono col cavo. Per
Android non c'è ancora un'app.

### Ho trovato un errore. Come lo segnalo?

[Apri una segnalazione](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/issues/new/choose) e scrivi il numero di
versione (lo trovi in **Impostazioni**), cosa hai fatto e cosa è successo.
**Non allegare mai le tue foto**, e non scrivere i nomi delle persone o
delle categorie del tuo archivio.
