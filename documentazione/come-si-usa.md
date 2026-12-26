# Come si usa

## Il giro completo, la prima volta

Doppio clic sull'icona del programma. Non serve altro: si apre una finestra, e
la prima volta dentro c'è una procedura guidata in sei passi (regole 86, 136,
488).

| | |
|---|---|
| **1 · il computer** | cosa fa e cosa non fa; i controlli che la macchina regga; la password del forziere, se la vuoi |
| **2 · la chiave** | come si fa la chiave di Hugging Face e dove incollarla. Si può saltare |
| **3 · i modelli** | quali ci sono e quanto pesano, «Scarica quello che manca» |
| **4 · la cartella** | dove sono le foto; il programma conta e dice cosa ha trovato. Il tasto che comincia compare **dopo** il conto (regola 274) |
| **5 · l'elaborazione** | importa, le miniature compaiono mentre lavora, e calcola le impronte. Si può chiudere a metà |
| **6 · il tutorial** | il giro sulle foto finte, poi il primo scatto da etichettare. Si esce quando si vuole |

**Il tutorial.** Una piccola foto con due occhi porta in sette tappe per le
schermate vere: le foto, i filtri, l'etichettatura, la pagella, il
miglioramento, le impostazioni e i tasti da ricordare. Gira su un archivio
finto a parte: il tuo non si tocca.

Per la chiave di Hugging Face: su `huggingface.co/settings/tokens` si crea una
chiave di tipo **Read** (se si sceglie «Fine-grained», va spuntato *Read access
to contents of all public gated repos you can access*). Poi, per i modelli che
lo chiedono, si accettano le condizioni sulla loro pagina. Non c'è niente da
copiare in un terminale.

La guida si riapre da **Impostazioni** («Rivedi la guida»).

### 1. Prova sul finto

Prima di dare al programma le proprie foto, chi lavora sul codice può fargli
fare tutto il giro su un archivio che non esiste (regole 158, 341):

```bash
python -m officina finto ~/archivio-finto --quanti 120
python -m officina importa --finto ~/archivio-finto
python -m officina avvia --finto
```

L'archivio finto contiene apposta i casi difficili: live photo, video lunghi,
schermate, foto senza data, doppioni e file rotti.

### 2. Poi sul vero

Si apre il programma dall'icona (da codice: `python -m officina avvia`). In
**Lavoro › Aggiungi scatti** si aggiunge la cartella delle foto, si preme
*Conta i file*, si guarda cosa ha trovato, e solo allora si preme *Comincia*
(regola 274).

Da quel momento la griglia si riempie sotto gli occhi (regola 275): è il modo
più rapido di accorgersi di aver dato la cartella sbagliata.

Si può chiudere tutto a metà. Alla riapertura riprende dal file dopo
(regole 48, 277).

## Le schermate

Il menu a sinistra ha quattro gruppi e le Impostazioni:

| Voce | Cosa c'è |
|---|---|
| **Foto** | Galleria, Persone, Luoghi, Tempo e mappa |
| **Lavoro** | Aggiungi scatti, Intelligenza artificiale, Da sistemare, Etichetta, Miglioramento, Ritocco |
| **Archivio** | Albero dei nodi (e Banco prove, solo nelle beta) |
| **Collegamenti** | Dispositivi |

In cima c'è la casella **Cerca a parole** (`/`).

### Galleria

Ogni scatto ha le sue etichette: quelle confermate da te e quelle proposte dal
programma si distinguono (regola 18).

- **clic** apre lo scatto;
- **Maiusc+clic** seleziona un intervallo, **Ctrl+clic** aggiunge o toglie,
  **Ctrl+A** prende quelli caricati, **Esc** lascia (regola 121);
- **barra spaziatrice** ingrandisce senza perdere il posto (regola 161).

Ogni filtro porta accanto **quanti scatti darebbe** (regole 302, 330). I filtri
attivi sono sempre scritti sopra la griglia (regola 299).

Con degli scatti selezionati compare una barra: aggiungere, togliere, copiare e
incollare nodi; mettere il cuore; **Metti da parte**; dare una data o un luogo;
**Migliora**; **Metti fuori archivio**. «Togli» riporta a *non ancora deciso*,
non a «no» (regola 55).

### Da sistemare

Un riquadro per ogni domanda, con le foto, cosa succede e i tasti per
rispondere. Il numero nel menu è il numero dei riquadri. Le domande: doppioni, file
non importati, messi da parte, senza data, date indovinate, sembrano
schermate, lo stesso file in più cartelle, coppie foto e video incerte, file
non trovati sul disco, file rovinati, nessuna copia di riserva, modelli da
scaricare e disco quasi pieno.

Una data indovinata dice sempre da dove viene (regola 11). Il programma non
cancella niente da solo.

### Etichetta

È la schermata dove si passa il tempo: guardo uno scatto, decido, passo al
successivo (regola 337). La pagina non si ricarica fra uno scatto e l'altro.

- ogni proposta ha il suo **perché**: scatti già confermati che si possono
  aprire (regola 56);
- la barra **cerca e crea** insieme (regole 118, 133, 159).

I tasti di partenza: `1-9` mette o toglie il nodo con quel numero, `← →` cambia
scatto, `↑ ↓` e `Invio` scelgono un nodo, `/` cerca, `Ctrl+Z` annulla, `F`
live photo, `spazio` fa partire il video, `C` cuore, `M` da parte, `A` apre
l'albero. Si cambiano uno per uno da **Impostazioni › Tasti**.

### Albero

La disposizione la decide il programma; trascinare significa *cambia posto
nell'albero* (regola 204). Prima di spostare chiede conferma, e le foto già
etichettate non si toccano (regole 218-220). `Ctrl+Z` annulla un passo alla
volta. Dalle impostazioni si può rimettere l'albero com'era (regola 227).

Il pannello di un nodo dice **come sta**: esempi, quanto ci prende, con quali
altri nodi si confonde (regola 229).

### Dettagli tecnici (in fondo alle Impostazioni)

È una voce chiusa: si apre quando serve. Se c'è qualcosa da fare, il programma
lo chiede in **Da sistemare**.

In alto la **pagella**: cosa etichettare adesso perché il programma migliori il
più possibile (regola 49). Un nodo con pochi esempi non riceve un voto ma la
scritta «troppo pochi esempi per dirlo» (regole 244, 245).

Più in basso ci sono i modelli (con il tasto per scaricarli), le
impronte, le copie del database, la macchina e **Libera il disco**.

### Intelligenza artificiale

Da qui si fanno partire i lavori dei modelli: **le impronte**, **i volti**, **i
corpi**, **scritte e descrizioni**. Si possono fermare e riprendono da dove
erano (regola 48).

### Persone

I volti raggruppati. Poi il **mazzo dei nomi**: un gruppo alla volta, dal più
grande al più piccolo (regole 284, 285).

- **Saltare** vuol dire «non adesso» (regole 82, 287);
- un **nome già esistente** fa una domanda, non un'unione (regola 290);
- un volto che non è suo si toglie e diventa un gruppo nuovo (regola 291);
- una persona si può mettere **a mano** su uno scatto dove la faccia non si
  vede (regola 294).

Quando il volto non si vede, il programma guarda anche il corpo e i vestiti.

### Luoghi e Tempo e mappa

I luoghi sono un albero; il programma li propone dal GPS e dagli scatti
vicini. Una mappa del mondo mostra dove e quando hai scattato.

### Cerca a parole

Un campo solo e **due sorgenti**: quello che hai etichettato tu, che è
certezza, e quello che il modello crede di riconoscere, che è un'ipotesi
(regola 58). Capisce anche le scritte dentro le foto, il nome del file, i
luoghi e filtri come «video», «senza data» o «preferite».

Sotto una certa soglia il programma **dice di no** invece di riempire lo
schermo.

### I video

Sotto un video c'è la **striscia dei fotogrammi** (regola 124): i momenti in
cui la scena cambia davvero. Compare dopo aver calcolato le impronte.

Per i video che il browser non sa aprire c'è **«Preparane una copia che si
vede»** (regola 89). L'originale non viene toccato. La copia serve solo a
guardare, sta nella cache e si butta quando vuoi.

Nella pagina di un video c'è **Taglia**: scegli uno o più pezzi, che si
uniscono senza perdere qualità.

### La foto aperta

Da qui si va a **Chi gli somiglia** (la galleria con gli scatti più simili,
regola 16), e si possono vedere le persone **in 3D**; se un luogo ha abbastanza
foto, anche la stanza intorno.

### Ritocco

Per pixelare volti e zone, anche nei video, e per togliere quello che non vuoi.
**Niente cambia** finché non dici di sì.

### Dispositivi: il telefono

Si aggiunge un iPhone, si sceglie cosa ci va, e con **«Prepara e copia col
cavo»** il pacchetto cifrato finisce nell'app LocBox. Tutti i passi sono in
[LocBox su iPhone](il-visore.md).

### Dispositivi: l'altro computer

Due archivi uguali, con una chiavetta (regole 403-411). Si sceglie **una volta
sola** la cartella dove scrivere e cercare i pacchetti. Poi:

- **Fai il pacchetto**: dentro finisce solo quello che l'altra macchina non ha
  già visto;
- quelli arrivati si elencano con da quale computer vengono e di quando sono, e
  si applicano con **Applicalo**.

Un pacchetto di un altro archivio non si applica. Se dalla fusione escono due
gruppi di volti che potrebbero essere la stessa persona, il programma lo dice e
non li unisce (regola 69).

Le stesse cose da terminale:

```bash
python -m officina sincronizza --chiamami "il fisso"
python -m officina sincronizza --dove D:\Scambio
python -m officina sincronizza --guarda D:\Scambio\da-il-fisso
python -m officina sincronizza --applica D:\Scambio\da-il-fisso
```

## Lavorare dal portatile

Il portatile entra solo col collegamento del programma: sul fisso, in
**Dispositivi**, si apre la porta; sul portatile il programma trova il fisso
nella rete di casa e chiede il codice di sei cifre che il fisso mostra. Le foto
passano a piena risoluzione e cifrate, solo nella rete di casa.

Ogni altro dispositivo, anche dentro casa, riceve un no («Questo programma non
risponde da qui.»).

Sul fisso stesso il programma si apre solo dalla sua finestra: un browser
aperto a mano, o un altro utente dello stesso computer, non entra.

## I comandi

```bash
python -m officina avvia [--porta 8080] [--non-aprire] [--finto]
python -m officina scorciatoia
python -m officina importa CARTELLA... [--solo-conta] [--finto]
python -m officina impronte [--descrittore NOME] [--tutti] [--quanti N]
                            [--intensita 50] [--fotogrammi] [--rifai] [--finto]
python -m officina misura [--scrivi FILE] [--scene CARTELLA] [--finto]
python -m officina modelli [--scarica NOME] [--verifica] [--togli NOME]
                           [--rifai] [--chiave GETTONE] [--repo NOME]
                           [--repo-rilevatore NOME] [--repo-riconoscitore NOME]
                           [--file-rilevatore NOME] [--file-riconoscitore NOME]
                           [--finto]
python -m officina volti [--quanti 50] [--intensita 50] [--raggruppa-e-basta]
                         [--finto]
python -m officina doppioni [--quante N] [--solo-gruppi] [--finto]
python -m officina forziere [--accendi] [--spegni] [--stato] [--finto]
python -m officina finto DOVE [--quanti 120] [--leggero] [--seme N]
python -m officina dottore
python -m officina copie [--adesso] [--ripristina NOME] [--finto]
python -m officina pacchetto [--telefono NOME] [--dove CARTELLA] [--nuovo]
                             [--solo-conta] [--spazio] [--sistema] [--finto]
python -m officina leggi-pacchetto CARTELLA [--verifica] [--quanti N]
                                   [--scatto N] [--tira-fuori FILE]
python -m officina sincronizza [--dove CARTELLA] [--per NOME] [--chiamami NOME]
                              [--finto]
python -m officina sincronizza --guarda CARTELLA
python -m officina sincronizza --applica CARTELLA
```

Quasi tutti prendono `--finto` per lavorare sull'archivio finto invece che sul
proprio (regola 341). Quattro no, perché non aprono un archivio: `finto` lo
**costruisce**, `dottore` guarda la macchina, `scorciatoia` mette un'icona sul
desktop, e `leggi-pacchetto` legge una cartella che gli si indica.

**Per usare il programma non serve nessuno di questi.** Sono per chi lo
sviluppa o lo ripara: quello che serve ogni giorno si fa dalle pagine.

## Il forziere

L'archivio può stare dentro un contenitore cifrato (regole 331, 340). Si accende
dalla procedura del primo avvio, da **Impostazioni**, o da terminale:

```bash
python -m officina forziere --stato      # com'è messo
python -m officina forziere --accendi    # da qui in poi il programma chiede la password
python -m officina forziere --spegni     # torna una cartella in chiaro
```

L'archivio è cifrato sul disco, **anche mentre il programma è aperto**. Se lo lasci fermo si blocca, e dopo un'ora che
è bloccato richiude il forziere (i tempi si cambiano nelle impostazioni).

**Non esiste un «password dimenticata»**: una via di recupero sarebbe anche la
via di chi non deve entrare (regola 106). Le foto nelle tue cartelle restano
fuori dal forziere. Perdere la password vuol dire perdere il lavoro di
catalogazione e le foto arrivate dal portatile, che stanno dentro. Tutti i dettagli in
[Come funziona dentro](come-funziona-dentro.md#il-forziere).

## Le copie di sicurezza

Il database viene copiato **a ogni chiusura** e la copia viene subito riaperta e
controllata (regole 42, 131). Si tengono le tre più recenti e una per
ciascuna delle ultime quattro settimane: la prima di ogni settimana.

Per tornare indietro si sceglie una copia da **Impostazioni › Dettagli tecnici** (viene rimessa
alla prossima apertura), oppure:

```bash
python -m officina copie                       # elenca, con la data
python -m officina copie --ripristina NOME     # riporta tutto a quel momento
```

Prima di ripristinare, il programma mette da parte lo stato attuale: anche il
ripristino si annulla (regola 168).

## Quello che il programma non fa mai

- **non modifica gli originali importandoli o guardandoli** (regola 2). Un
  originale cambia posto solo se approvi un miglioramento o un ritocco;
- **non manda su internet** foto, video, etichette o nomi (regole 1, 106). Si
  collega solo per scaricare motori, modelli e versioni nuove: l'elenco è nella
  [pagina sulla privacy](../vetrina/docs/it/privacy.md);
- **non cancella niente da solo**: segnala e lascia decidere (regole 2, 280).

## Migliorare foto e video

Nella galleria seleziona le foto o i video e premi **Migliora** (oppure
**Migliora** nella pagina di una foto). Vanno in **Lavoro › Miglioramento**: lì
premi **Avvia**. Se invece li scegli dalla pagina Miglioramento, **Migliora** parte da solo. In **Impostazioni** si sceglie fino a dove arrivare: 4K (di
partenza), 2K o FHD, per le foto e per i video.

Le foto le fa Kandinsky, o SeedVR2 se Kandinsky non c'è; i video SeedVR2. Se
mancano, la pagina stessa propone di scaricarli.

Quando sono pronti, **Rivedi** mostra l'originale e la migliorata, che si
muovono insieme. Scegli **Approva** (A), **Rifiuta** (R) o **Dopo**. La scelta
si applica quando premi «Ho finito» o esci. Con il sì, la migliorata prende il
posto dell'originale, che va nella cartella `Originali` lì accanto.
