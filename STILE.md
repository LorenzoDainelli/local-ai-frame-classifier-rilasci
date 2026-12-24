# Guida di stile del programma

Vale per ogni pagina del programma. Chi aggiunge o rifà qualcosa sceglie da qui e non inventa
altre misure. I valori stanno in `officina/web/statici/css/fondamenta.css`; i tasti e i menu in
`componenti.css`. La prima pagina fatta così è Miglioramento: le altre si rifanno una alla volta.
Il Visore iPhone ha la sua guida, `iphone/STILE.md`.

## Quanto colore: 90, 8, 2

- 90% grigi neutri: pagina, menu, testi. Non cambiano i colori delle foto.
- 8% pastello: distingue le cose fra loro (`--pastello-1` … `--pastello-4`), come le quattro qualità.
- 2% neon pesca (`--accento`): il tasto principale, le foto scelte, quello che sta lavorando.

Le foto non si contano. Il neon non si usa mai per scrivere sul tema chiaro: per le scritte c'è
`--accento-scritto`, che sul chiaro è più scuro.

| Gettone | Scuro | Chiaro | A cosa serve |
|---|---|---|---|
| `--fondo` | #1B1C1D | #F5F6F6 | la pagina |
| `--laterale` | #161718 | #ECEEEE | il menu a sinistra |
| `--superficie` | #262829 | #FFFFFF | menu aperti, barre che stanno sopra |
| `--linea` | #34373A | #DADDDE | divide due cose |
| `--altre` | #8C9194 | #868C8F | bordo dei tasti |
| `--ink` | #F1F2F2 | #17191A | testo |
| `--tenue` | #A9ADAF | #5B6164 | testo leggero |
| `--accento` | #FF8A66 | #FF8A66 | fondo del tasto principale, con scritta #17191A |
| `--accento-scritto` | #FF8A66 | #A83A12 | scritte e icone in accento |
| `--bene` | #7CCB94 | #2C7343 | riuscito |
| `--male` | #FF8A8A | #B3261E | errore |

Ogni scritta ha almeno 4,5 di contrasto col suo fondo (`prove/test_colori.py`).

## Testi

Un carattere solo, Figtree, dentro il programma (funziona senza internet).

| Cosa | Misura | Peso |
|---|---|---|
| Titolo di pagina | 44 px | 650 |
| Titolo di sezione | 24 px | 650 |
| Titolo piccolo | 17 px | 650 |
| Testo e tasti | 15 px | 400, tasti 600 |
| Note e misure | 13 px | 400 |

I numeri che cambiano usano la classe `numeri`, così non ballano.

## Tasti

- `tasto-forte`: uno solo per pagina, la cosa più importante. Alto 46 px.
- `tasto-linea`: le altre azioni. Alto 40 px.
- `tasto-linea quieto`: rinunciare o togliere.

I comandi sulla stessa riga hanno la stessa altezza. I menu a scelta sono sempre i nostri, mai
quelli di Windows.

## Spazi e angoli

Spazi: 4, 8, 16, 24, 40 px. Angoli: 8 px foto piccole e tasti, 14 px foto grandi, tondo per i segni.

## Movimento

| Quanto | Gettone | Quando |
|---|---|---|
| 180 ms | `--gesto` | un tasto risponde al mouse |
| 320 ms | `--scelta` | una scelta cambia, una scheda si sposta |
| 560 ms | `--ampia` | una parte di pagina appare o sparisce |
| 28 ms | | fra una foto e la successiva, quando entrano insieme |
| 1,6 s | | il respiro della luce, solo su quello che sta lavorando |

Con «meno movimento» acceso non si muove niente. Un'animazione non fa mai aspettare.

## Regole

- Una pagina è un foglio unico: le parti si separano con lo spazio, non con i riquadri.
- Quello che è vuoto non si mostra.
- L'accento va solo dove c'è da agire.
- Le foto prima di tutto: grandi, senza cornice.
- Si dice «scatti» quando si parla di foto, video e live insieme.
- Un numero, una scheda o un avviso compare solo quando c'è qualcosa da dire («Non riuscite» solo
  se ce n'è almeno una).
- La barra di scorrimento della pagina non si vede. Resta sottile dentro elenchi e menu.

## Pezzi pronti

Prima di scrivere un pezzo nuovo si guarda qui. «Dove copiarlo» è l'esempio buono da riprendere.
Un pezzo che ha il nome di una pagina (`mg-`, `ds-`, `tg-`) e serve in una seconda pagina si
sposta in `componenti.css` con un nome senza prefisso: non si riscrive e non si ricopia.

### Copiare i dettagli tecnici

Deciso dall'utente. È l'unico modo giusto di fare un tasto che copia, qualunque cosa copi.

- Un `tasto-linea` solo, in alto a destra, sulla riga del titolo. C'è scritto «Dettagli tecnici»:
  niente «Copia i…», niente riquadro col testo, niente spiegazione accanto.
- Al clic la scritta diventa «Copiati!» con la spunta, in `--bene`, per 3 secondi. Poi torna
  «Dettagli tecnici».
- Due passaggi morbidi, andata e ritorno: la scritta vecchia sale, sfoca e svanisce, quella
  nuova arriva da sotto. La larghezza del tasto cambia insieme, in `--ampia`.
- Se la copia non riesce, sotto compare «Non sono riuscito a copiare. Il testo è selezionato:
  premi Ctrl+C.» col testo già selezionato. Il tasto non dice mai «Copiati!» se non è vero.
- Un `solo-lettori` con `role="status"` ripete «Copiati!» a chi usa la voce.
- I dettagli tecnici non contengono mai nomi di file, di persone, di nodi o di luoghi: ogni valore
  passa dai filtri di `officina/miglioria/gara_motori_resoconto.py`, e una prova lo controlla
  come in `test_miglioria_resoconto.py`.
- Per copiare si usa `copiaNegliAppunti` di `appunti.js`, che funziona anche nella finestra del
  programma. Mai `navigator.clipboard` da solo.
- La parola segue la cosa copiata: «Copiati!» per i dettagli, «Copiata!» per una chiave.

Dove copiarlo: `miglioramento.html` (`data-mg-copia`), `miglioramento.js` (`COPIATI_MS`),
`miglioramento.css` (`.mg-tecnici`).

### Gli altri pezzi

| Serve… | Si usa | Dove copiarlo |
|---|---|---|
| Azione principale | `tasto-forte`, uno per pagina, con icona | `componenti.css` |
| Altre azioni | `tasto-linea`; `tasto-linea quieto` per togliere o rinunciare | `componenti.css` |
| Scegliere fra 2 o 3 cose corte | `segmenti` con `aria-pressed` | `componenti.css` |
| Scegliere da un elenco | il menu nostro: bottone, lista, frecce ed Esc | `_ambito.html`, `ambito.js` |
| Acceso o spento | `interruttore` | `componenti.css` |
| Schede | linguette con la riga che scorre sotto quella aperta | `miglioramento.html`, `.mg-linguette` |
| Spiegare una cosa | il `?` accanto al titolo, si apre al clic | macro `spiega` in `_spiega.html` |
| Quanto manca | `barretta`, con il numero in classe `numeri` | `componenti.css` |
| Un tasto che sta lavorando | la classe `sta-partendo` mette la rotella | `componenti.css` |
| Stato di una cosa | `bollino` (`bene`, `attenzione`) | `componenti.css` |
| Finestra sopra la pagina | `<dialog class="finestra">` con titolo e × in alto a destra | `sistemare.html` |
| Uscire senza salvare | `chiediPrimaDiUscire`: «Resta» forte, «Esci senza salvare» leggero | `esci_senza_salvare.js`, `taglio.html` |
| Riga con miniatura | `righe-coda` e `miniatura-coda`, tasto a destra | `miglioramento.html` |
| Domanda con le foto | foto sopra, domanda, tasti per rispondere lì | `sistemare.html`, `.ds-carta` |
| Raccolta di foto | tessera con copertina, nome e quanti scatti | `luoghi.html`, `.lu-tessere` |
| Togliere foto scelte | si toccano, compare la barra coi tasti, dopo si può annullare | `luogo.html`, `.lg-barra` |
| Icone | solo quelle di `_icone.html`, con `icona('nome', 16)`; mai emoji | `_icone.html` |

I comandi `tasto-comando` e le parti a riquadri (`riquadro`, `carta`) sono della forma vecchia:
restano dove ci sono finché la loro pagina non si rifà, e non si mettono in pagine nuove.
Fanno eccezione le domande di Da sistemare, che l'utente ha voluto in riquadri colorati.

### Quando qualcosa si cancella, si perde o va storto

- Se si può annullare, si fa subito e si offre «Annulla». Se non si può, si chiede prima.
- La conferma dice quanti sono e cosa resta: «Escono dalla coda tutti i 12 file in attesa. Le
  foto e i video restano come sono.» Il tasto ripete l'azione: «Sì, toglili tutti», mai «OK».
- Mai le finestre del browser (`alert`, `confirm`, `prompt`): sempre le nostre.
- Un errore dice cosa è successo e cosa fare, accanto alla cosa che non è riuscita, con «Riprova»
  se serve. Mai un codice da solo.

## Parole

- Un tasto dice cosa succede, con un verbo: «Migliora», «Togli da qui», «Confronta e scegli».
- Frasi corte, italiano semplice, nessuna parola tecnica. I dati tecnici stanno solo nel testo
  copiato e in Impostazioni, sotto «Dettagli tecnici».
- Niente sottotitoli che ripetono il titolo.
- Pagina senza niente da fare: una frase breve, come «Tutto a posto». Niente disegni di scuse.
- Un'attesa dice cosa sta facendo e, se si sa, quanto manca. Una pausa dice perché.

## Prima di mettere una pagina o un pezzo nuovo

1. Se cambia la forma di una pagina: prima una bozza cliccabile, poi il sì dell'utente, poi il
   codice. La pagina da cui partire la dice l'utente.
2. Si guarda in «Pezzi pronti». Se il pezzo non c'è e potrà servire altrove, si aggiunge qui.
3. Solo gettoni di `fondamenta.css`: nessun colore scritto a mano, e tutto nei due temi.
4. Il testo e i comandi compaiono insieme alla pagina, non un attimo dopo.
5. Tutto si usa anche da tastiera, col fuoco visibile, e si ferma con «meno movimento».
6. Si guarda la pagina vera in scuro e in chiaro, vuota, piena e con un errore.
7. Si lanciano `test_colori`, `test_moto`, `test_regole`, `test_lingua`,
   `test_fogli_delle_schermate`, `test_larghezza_pagine` e `test_id_unici`.

## Ancora da portare a questa guida

- Prova sul video, Gara oggetti, Gara motori, Oggetti imparati e Perché mancano hanno ancora
  «Copia i dettagli tecnici» col tasto vecchio.
- Il menu è ancora quello di Windows in: Modifica e Ritocco («Volto / Persona / Parte»), Parti del
  corpo, Galleria, Luoghi, Impostazioni, Chiavi, Fuori, Oggetti da ripassare e Cartella nuova.
- Ritocco usa ancora le quattro colonne.
