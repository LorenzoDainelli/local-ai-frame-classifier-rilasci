# Disinstallazione

[← Indietro](../../README.it.md) · [English](../en/uninstalling.md)

## Togliere il programma

1. Chiudi Local AI Frame Classifier.
2. Apri **Impostazioni di Windows → App → App installate**.
3. Cerca **Local AI Frame Classifier**, premi **⋯** e scegli **Disinstalla**.

Se ne vanno il programma, il suo Python e le sue librerie.

## Cosa resta, e perché

Resta **l'archivio**: etichette, categorie, miniature, facce, i motori e i
modelli scaricati. È voluto, perché così una reinstallazione ritrova tutto
com'era e non riscarica gigabyte.

Le **foto** restano dove sono. Se hai approvato dei miglioramenti, nelle loro
cartelle trovi la versione nuova e la cartella `Originali`: non vengono
toccate.

Resta anche la **chiave di Hugging Face**, se l'hai data, nel Gestore
credenziali di Windows. Prima di disinstallare puoi toglierla con il tasto
**Togli la chiave**, in **Impostazioni → Il programma**.

## Togliere tutto

Per cancellare anche l'archivio, dopo la disinstallazione cancella questa
cartella:

```
%LOCALAPPDATA%\Local AI Frame Classifier
```

Puoi incollare la riga nella barra degli indirizzi di Esplora file. Se usavi
già la versione 1, l'archivio può stare anche in `%LOCALAPPDATA%\Officina`; se
hai scelto tu un'altra cartella per l'archivio, è quella.
**Non si torna indietro**: etichette e categorie si perdono per sempre. Le foto
non sono in quella cartella e non vengono toccate.
