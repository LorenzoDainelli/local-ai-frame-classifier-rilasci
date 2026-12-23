# Da riga di comando

Per chi sviluppa o preferisce il terminale. Chi usa il programma installato
non ne ha bisogno: tutto quello che c'è qui si fa anche dalle schermate.

## Dal codice sorgente

```bash
pip install -r requirements.txt
python -m officina scorciatoia
```

Due righe, e sono le ultime. `scorciatoia` mette l'icona sul desktop e nel menu
Start: da lì in poi si apre con un doppio clic, in una finestra sua senza barra
degli indirizzi.

La prima volta dentro c'è una procedura guidata in sei passi: il computer, la
chiave, i modelli, la cartella delle foto, l'elaborazione e il tutorial. **Non
c'è niente da copiare in un terminale.**

Anche il forziere si accende dalle pagine. I modelli si scaricano da
**Impostazioni › Dettagli tecnici**, con scritto sulla riga da dove arrivano, quanto pesano e con che
licenza; i volti si cercano da **Intelligenza artificiale**.

## Se preferisci il terminale

C'è tutto, e fa le stesse cose:

```bash
# un archivio finto: nessuna foto vera, tutti i casi difficili
python -m officina finto ~/archivio-finto --quanti 120
python -m officina importa --finto ~/archivio-finto
python -m officina avvia --finto

# il passo pesante, una volta sola
python -m officina impronte --finto

# i volti, se hai scaricato i loro modelli
python -m officina volti --finto
```

Per le proprie foto si tolgono i `--finto`. I due archivi hanno database
separati e non si toccano mai (regola 341).

## La misura (tappa 2)

```bash
# 4. le impronte numeriche: il passo pesante, una volta sola
python -m officina impronte --finto

# 5. il confronto delle scelte, su etichette che il generatore conosce già
python -m officina misura --finto --scene ~/archivio-finto
```

Ne esce un rapporto fatto solo di numeri. Sulle proprie foto le etichette le dà
l'utente, dalla parte della misura nel programma — un centinaio di scatti, un
pomeriggio.

I modelli si scaricano a parte (regola 74). Le librerie da riga di comando, i
pesi dal tasto in **Impostazioni › Dettagli tecnici** — che dice, sulla riga, da dove arrivano,
quanto pesano e con che licenza:

```bash
pip install -r requirements-modelli.txt
```

Da terminale, se si preferisce:

```bash
python -m officina modelli --scarica tutti
python -m officina modelli --scarica volti
```

Senza, tutto funziona lo stesso con il descrittore disegnato a mano — che non è
intelligenza artificiale, è un conto sui colori, e serve anche come metro di
paragone.

## Il pacchetto per il telefono

```bash
# il telefono si dichiara una volta, col suo nome
python -m officina pacchetto --nuovo iPhone --sistema ios

# cosa succederebbe, senza farlo (regola 274)
python -m officina pacchetto --telefono iPhone --solo-conta

# il travaso vero: scrive una cartella, non tocca il telefono
python -m officina pacchetto --telefono iPhone --dove D:\Visore-iPhone

# il telefono finto lo riapre e verifica ogni impronta (regola 383)
python -m officina leggi-pacchetto D:\Visore-iPhone --verifica
```

Da terminale si scrive solo la cartella. Per l'iPhone la copia col cavo si fa
dal programma, in **Dispositivi** (regola 602). La password è quella del
forziere; se il forziere è spento, il pacchetto ne chiede una lo stesso, perché
il telefono esce di casa.

Le stesse cose si fanno da **Dispositivi**, sul telefono, che è dove conviene farle:
lì la selezione si compone vedendo il conto scendere mentre si toglie, e il
travaso va avanti da solo mentre si continua a lavorare (regole 369, 384).

## I due computer

```bash
# come si chiama questo computer (una volta sola)
python -m officina sincronizza --chiamami "il fisso"

# fanne uno da portare di là: dentro solo quello che l'altro non ha visto
python -m officina sincronizza --dove D:\Scambio

# cosa c'è in un pacchetto, senza password e senza aprirlo
python -m officina sincronizza --guarda D:\Scambio\da-il-portatile

# applicalo
python -m officina sincronizza --applica D:\Scambio\da-il-portatile
```

Il pacchetto lo copi tu, sulla chiavetta: in rete non passa (regole 403, 1). Chi arriva secondo non cancella il lavoro di chi era già lì —
si tiene la decisione più recente, e a parità decide il codice della macchina,
che è una moneta che cade dalla stessa parte su tutti e due i computer.

Le stesse cose si fanno da **Dispositivi › Altro computer**, che è dove conviene
farle: lì l'elenco dei pacchetti arrivati si legge senza password (regola 106) e
un pacchetto di un altro archivio non ha nemmeno il tasto per applicarlo.

