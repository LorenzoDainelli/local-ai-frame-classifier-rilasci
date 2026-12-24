# LocBox su iPhone

Il secondo programma del progetto: quello che sta sul telefono e serve a
guardare (regole 6, 250). Non etichetta, non addestra niente, non fa girare
nessun modello. Riceve dal PC un pacchetto cifrato, col cavo, e da lì in poi
funziona da solo, senza rete (regole 7, 358).

## A che punto è

L'app LocBox **per iPhone esiste** ed è alla versione 3. Sta in
[`iphone/`](../iphone/LEGGIMI.md), è scritto in Swift e chiede almeno iOS 18.

| Pezzo | Stato |
|---|---|
| Il pacchetto: formato, cifratura, costruzione, sul PC | **fatto** |
| La pagina **Dispositivi** del programma, con la copia col cavo | **fatta** |
| L'app per iPhone | **fatta**, si installa con AltStore |
| Quello che il telefono scrive: cuori, raccolte, diario | **fatto** |
| L'app per Android | **non finita**: in [`visore/`](../visore/LEGGIMI.md) c'è un primo tentativo in Kotlin, che non si usa ancora |

Si installa con [AltStore](https://altstore.io) e un ID Apple gratuito (regole
588, 589). L'app si costruisce sui Mac di GitHub: non serve un Mac in casa.

Il pacchetto si può costruire anche da riga di comando, e si riapre col
telefono finto:

    python -m officina pacchetto --nuovo iPhone --sistema ios
    python -m officina pacchetto --telefono iPhone --dove D:\Visore-iPhone
    python -m officina leggi-pacchetto D:\Visore-iPhone --verifica

## Il giro completo

### 1. Si prepara il pacchetto, sul PC

Nel programma, in **Dispositivi**. Si aggiunge un telefono con il nome che si
vuole, e ognuno ha la sua cartella, la sua selezione e il suo diario. La
cartella si sceglie con «Sfoglia…»: deve stare in un posto con tanto spazio.

Di partenza entra **tutto l'archivio**, e si toglie (regola 360). Si sceglie
per periodo, per ramo dell'albero e per persona, anche al contrario: *tutto
tranne le foto in cui c'è X*. Due interruttori dicono se mandare anche le foto
non ancora etichettate e quelle senza data. Le schermate restano sempre fuori.

Il conto si aggiorna mentre scegli: quanti scatti, quanti video, quanto pesano.
Con **«Mostra gli scatti»** si vedono uno per uno, dal più pesante, e si toglie
la spunta a quelli che non servono (regola 609). Se un video ha dei tagli, il
programma chiede se mandare i tagli, l'originale o tutti e due.

La prima volta ci vuole tempo. Si può cambiare pagina o chiudere la finestra: il
lavoro va avanti. Si può fermare, e riprende da dove era.

### 2. Si copia col cavo

Per l'iPhone il tasto è **«Prepara e copia col cavo»** (regola 602). Il
programma prende dal telefono preferiti, raccolte e diario, prepara il
pacchetto e copia sull'iPhone **solo i file che mancano o sono cambiati**. Ogni
file viene riletto dal telefono e confrontato. Finché la copia non è finita,
l'app LocBox resta chiusa: non apre mai un pacchetto a metà.

Funziona anche con l'iPhone attaccato al portatile collegato (regola 605).

Su Windows serve l'app «Dispositivi Apple» o iTunes. L'iPhone va tenuto
sbloccato fino alla fine.

C'è anche il tasto **«Solo prepara»**: scrive il pacchetto nella cartella e non
tocca il telefono.

### 3. Si apre l'app

La prima volta si scrive la password. È quella del forziere; se il forziere è
spento, è la password che hai scelto per il pacchetto. Poi basta **Face ID**.
La password torna ogni sette giorni, dopo un riavvio dell'iPhone e dopo cinque
Face ID falliti (regola 594).

Alla prima apertura c'è un giro di benvenuto di sette schermate. Si rivede dalle
impostazioni.

### 4. Le volte dopo

Si manda solo il nuovo (regola 371). Le foto che non rientrano più nella
selezione si tolgono. All'inizio di ogni copia il PC riprende dal telefono i
preferiti, le raccolte e il diario.

## Cosa c'è dentro il pacchetto

Una cartella, non un file (regola 358). Si vede com'è fatta, ma non cosa
contiene:

```
Visore-iPhone/
    visore.json         la carta d'identita', in chiaro
    dati.db             tutto quello che si sa degli scatti          (cifrato)
    foto/3f/3f9a...     gli originali, con un nome a caso            (cifrati)
    mini/c2/c2e1...     le miniature, lato 640 px                    (cifrate)
    volti/8b04...       un ritaglio di 320 px per persona            (cifrato)
    ritorno.db          cuori, raccolte e diario, scritti dal telefono
```

**Cosa dice la carta in chiaro.** Il codice dell'archivio, i numeri che servono
a ricavare la chiave dalla password, se la copia è completa e, se qualche file
non è entrato, una frase che lo dice. **Il nome del telefono, i conteggi e le
date non ci sono**: nella carta quei campi restano vuoti, e i valori veri stanno
dentro `dati.db`, cifrati. Il telefono si riconosce da un segno che non si può
leggere al contrario.

Anche i nomi veri delle foto stanno solo dentro `dati.db`: chi trova la
cartella non sa come si chiamava una foto né quando è stata scattata. Un nome a
caso resta lo stesso da un travaso all'altro, così non si riscrive quello che è
già lì.

| Entra | Non entra |
|---|---|
| Gli originali interi, video compresi, senza perdere qualità | Le schermate |
| Il `.MOV` delle live photo | Gli scatti messi «fuori archivio» o da parte |
| Le etichette confermate, con la loro origine | Le proposte ancora da decidere |
| Le persone con un nome | Le persone senza nome (regola 157) |
| Le note, i luoghi, le coordinate GPS (regola 365) | **Le impronte dei volti** (regola 364) |
| Gli oggetti confermati | |

Le miniature le fa il PC, una volta sola (regola 362).

## La cifratura

**Tutto** il pacchetto è cifrato, tranne la carta qui sopra (regola 366). La
chiave viene dalla password con `scrypt` (N = 262 144, r = 8, p = 1), e i file
sono cifrati con AES-256-GCM a blocchi da un mega.

Ogni file è **legato al suo posto** nel pacchetto: un file spostato o scambiato
con un altro non si apre più. Il programma e l'app accettano solo i conti che
conoscono: una carta ritoccata per far girare il telefono a vuoto si ferma
subito.

Si cifra **file per file**: il telefono deve poter aprire una foto senza toccare
le altre, e saltare a metà di un video senza decifrare tutto quello che viene
prima.

**Sul telefono.** Appena esci dall'app, o cambi app, l'app LocBox si richiude
(regola 596). La prima volta la password si mette nel Portachiavi dell'iPhone,
aperta solo da Face ID, per sette giorni. Una password sbagliata non cancella
niente: fa aspettare due secondi, poi quattro, poi otto, fino a un'ora.

Se sul PC il forziere è spento (regola 351), il pacchetto **chiede comunque una
password**: il telefono esce di casa (regola 28).

### Se il telefono si perde

Il PC non può fare niente a distanza, e non è una mancanza: una cancellazione da
remoto vorrebbe dire un'app che ascolta internet. La protezione è che **senza la
password, o la faccia di chi lo usa, quel pacchetto non si apre**.

Cambiare la password del forziere non cambia i pacchetti già copiati: si aprono
ancora con quella di prima, finché non li rifai.

Il pacchetto e il file dei preferiti sono **esclusi dal backup di iCloud**:
altrimenti l'archivio finirebbe su un server altrui. Se il telefono si perde, si
rifà dal PC.

Se lo schermo viene registrato o duplicato, l'app LocBox si copre. Negli screenshot
esce nero. È una difesa parziale: una seconda fotocamera la supera. Se su una
versione di iOS questo blocco non funziona, l'app LocBox lo scrive.

Se il file che il telefono scrive (`ritorno.db`) un giorno non si legge più,
l'app non lo cancella: lo sposta accanto e riparte dalla copia di scorta.

## I sette giorni di iOS

Con un ID Apple gratuito, un'app installata così **smette di aprirsi dopo sette
giorni** se non si rinnova la firma. È un limite di Apple. AltStore la rinnova
da solo quando l'iPhone è sulla rete di casa e il computer con AltServer è
acceso. L'app LocBox scrive quanti giorni mancano (regole 357, 589).

| | Cosa succede |
|---|---|
| **Rinnovare** la firma | l'app non viene tolta: dentro resta tutto |
| **Cancellare e reinstallare** | iOS butta via la cartella dell'app, cioè il pacchetto: va ricopiato tutto |

Per questo i preferiti hanno una **copia di scorta dentro il pacchetto**
(regola 380).

## Le sezioni

In basso: **Foto**, **Nodi**, **Persone**. Toccare la sezione in cui sei già
riporta indietro e in cima. In alto ci sono la lente per cercare,
l'ingranaggio delle impostazioni e il tasto **«A caso»**, che mostra foto, live
e video mescolati.

**Foto** è la griglia dei giorni, dalle più recenti. Pizzicando si va da 1, 3,
5, 15 o 31 foto per riga: a 15 si vedono i mesi, a 31 gli anni. Nelle
impostazioni c'è «Proporzioni vere». Il bordo destro è la barra degli anni. In
cima ci sono «Scegli» e i preferiti con le raccolte.

**Nodi** è l'albero del PC, un piano per volta, senza i rami vuoti. Dentro un
nodo ci sono i rami figli e le foto di tutto il ramo, con l'interruttore «Solo
qui».

**Persone** sono i volti con un nome, da chi compare più spesso. Dentro una
persona c'è anche chi compare spesso insieme a lei.

## I gesti sulla foto aperta

| Gesto | Cosa fa |
|---|---|
| **Tocco** | nasconde e rimostra i comandi |
| **Due tocchi** | mette il cuore |
| **Dito fermo** su una live photo | si muove finché tieni |
| **Giù di scatto** | chiude e torna alla griglia |
| **Su** | mostra le informazioni |
| **Pizzico** | ingrandisce |

In basso ci sono le miniature delle foto di prima e di dopo. I video partono da
soli, muti; l'audio si accende con un tasto. La foto aperta è sempre
l'originale: finché lo si decifra si vede la miniatura.

L'app LocBox è scura sempre, e foto e video HDR si vedono pieni (regola 595).

## Preferiti e raccolte

Sono quello che il telefono scrive (regola 68). Il cuore si mette col tasto o
con due tocchi. Con «Scegli» nella griglia si prendono più foto e si fa una
raccolta.

Un pacchetto nuovo **non li tocca**: stanno in un file a parte. Tornano al PC
all'inizio della copia seguente. Nel programma la ricerca a parole trova
«preferite».

Il PC può anche **togliere** un cuore, e il pacchetto porta l'elenco di quelli
tolti.

## La ricerca sul telefono

Sul telefono non gira nessun modello, quindi la ricerca a parole del PC («mare,
cappello di paglia») lì non c'è. Si cerca fra i **nomi dei nodi e delle persone,
le tue note, i luoghi e gli anni**. I filtri (periodo, luogo, persona, nodo,
tipo) si sommano. Sotto il campo una riga dice dove si sta cercando.

Il pacchetto ha già il posto per delle parole calcolate dal PC (regola 378), ma
oggi il PC non le calcola.

## Il diario dell'uso

L'app chiede **un solo permesso**: la posizione, mentre è aperta. Serve a un
diario di quando, per quanto, dove e quante foto guardi (regola 381). Resta
cifrato, torna solo al PC insieme ai preferiti e si guarda in **Dispositivi**.

- **Si può rifiutare il permesso**, e l'app funziona lo stesso: il diario segna
  quando e quanto, senza il dove.
- L'app LocBox non ha un tasto per svuotarla. Sul PC, togliere il telefono dal
  programma fa dimenticare anche il suo diario; vedi
  [Come si dismette](dismissione.md).

## Quando qualcosa non torna

| Cosa succede | Cosa fa l'app |
|---|---|
| Una foto o un video non si apre | resta la miniatura e lo dice |
| Il pacchetto non si apre, o la copia è a metà | «va ricopiato dal computer» |
| Il pacchetto è fatto da una versione più nuova | chiede di aggiornare l'app |
| Password del forziere cambiata sul PC | il pacchetto di prima vuole ancora quella di prima |

## Quello che l'app LocBox non fa mai

- **non modifica l'archivio**: le foto si guardano soltanto (regole 68, 250,
  373);
- **non usa internet** (regole 1, 381);
- **non fa uscire una foto**: niente condivisione e niente salvataggio nella
  galleria (regole 50, 367);
- **non chiede permessi** oltre alla posizione, e quella si può rifiutare;
- **non manda notifiche** e non accetta le tastiere di altre app;
- **non propone niente da sé**: nessun «un anno fa oggi», nessuna raccolta
  automatica.

## Dove sono le decisioni

Le scelte di questa guida hanno un numero in
[`REGOLE.md`](../sviluppo/REGOLE.md#25-il-visore-le-decisioni): la sezione 25
(regole 356-383) e la sezione 36, sulla versione per iPhone (da 588 in poi).
Quando due regole si contraddicono, vale quello che fa il codice.
