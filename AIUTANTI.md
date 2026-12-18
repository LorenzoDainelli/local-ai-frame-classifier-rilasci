# Aiutanti: regole di lavoro

Scopo: consumare meno del piano dell'utente senza perdere qualità.
Chi orchestra (Opus) legge questo file prima di creare un gruppo di aiutanti.

## 1. Livelli permessi

Solo questi otto, dal più bravo al più economico. I punti e i costi sono quelli di
Artificial Analysis, Intelligence Index v5.0.2 (18/12/2026): valgono su compiti
generici, non misurati sul nostro codice.

| Livello | Punti | $ a compito | Per cosa |
|---|---|---|---|
| Opus medio | 48 | 2,45 | difficile, delicato, intrecciato; scheda video; Visore |
| Sonnet alto | 41 | 1,64 | normale con più pezzi da tenere insieme |
| Opus basso | 35 | 0,98 | normale e ben spiegato |
| Sonnet medio | 31 | 0,78 | semplice: togliere cose non usate, rinominare |
| Haiku alto | 30 | 0,66 | semplice e molto preciso |
| Sonnet basso | 26 | 0,51 | ritocchi piccolissimi |
| Haiku medio | 25 | 0,34 | cercare nel codice, misurare |
| Haiku basso | 19 | 0,12 | contare, elencare |

Mai Haiku max né Haiku xhigh: Sonnet alto e Opus basso rendono di più e costano meno.
Fable non è nel piano dell'utente.

## 2. Come si sceglie il livello

- Si sceglie dopo aver guardato quali file il compito tocca, non dal titolo.
- Nel dubbio fra due livelli, quello sopra: rifare un lavoro costa due volte.
- Sempre Opus medio, qualunque sia la dimensione:
  cancellazioni, Archivio sicuro, Forziere, privacy e cifratura, migrazioni del database,
  scheda video (SAM, Kandinsky, SeedVR2), collegamento fisso‑portatile, Visore (Swift),
  bug che tornano dopo una cura.
- Se un aiutante fallisce, si rifà una volta sola al livello sopra; se fallisce ancora,
  Opus medio.
- Correzioni piccole (circa 20 righe, file già noti) le fa direttamente chi orchestra:
  un aiutante nuovo parte da zero e rilegge tutto.
- Due compiti sullo stesso pezzo di programma vanno allo stesso aiutante o uno dopo l'altro.

## 3. Cosa contiene sempre il messaggio all'aiutante

Breve per i livelli bassi: seguono peggio le istruzioni lunghe.

1. Il compito e cosa vuol dire «finito», in poche righe.
2. Le decisioni dell'utente che lo riguardano, con le sue parole.
3. La zona: i file che può cambiare. Fuori zona solo dopo averlo scritto in bacheca.
4. Il punto di partenza: il commit da cui creare il proprio ramo.
5. Le regole fisse:
   - mai aprire foto, video, database, registri o nomi di nodi, persone e oggetti
     dell'utente; mai chiedere chiavi o token;
   - niente commenti nel codice; testi per l'utente in italiano semplice;
   - nessun push, nessuna beta, nessun merge;
   - commit nella propria copia ogni 3 minuti (ai minuti multipli di 3);
   - non cambiare né togliere prove esistenti senza dirlo nel resoconto;
   - prove nuove per ciò che si fa; far girare le prove toccate e le prove di guardia;
   - `rm` vietato: si sposta nella cartella indicata.
6. Il resoconto finale: corto, con commit, file toccati, prove fatte ed esito,
   cose non finite, dubbi.

## 4. Zone e bacheca

- Ogni aiutante ha la sua zona di file, decisa prima di partire.
- File comuni, mai di un aiutante solo: chi orchestra decide chi li tocca e quando.
  - numero della migrazione nuova (lo assegna chi orchestra, uno per aiutante);
  - `officina/web/server.py` (zone e strade), menu e stile comune;
  - prove di guardia: `prove/test_lingua.py`, `prove/test_letture_larghe.py`,
    `prove/test_niente_commenti.py`, `prove/test_conteggi.py`;
  - `strumenti/` e i file delle beta.
- Bacheca: un file di testo con percorso assoluto, dato nel messaggio.
  Una riga aggiunta in fondo, mai cancellare righe:
  `ora · aiutante · file · cosa cambio`.
  Prima di toccare un file fuori zona si legge la bacheca: se un altro lo sta già
  toccando, ci si ferma e si avvisa chi orchestra.
- Quando un aiutante cambia qualcosa che serve ad altri (nome di funzione, tabella),
  chi orchestra lo dice agli altri.

## 5. Controllo del lavoro

Non ci si fida del resoconto: l'esito delle prove si guarda da sé.

| Lavoro | Controllo |
|---|---|
| Zone del punto 2 «sempre Opus medio» | ogni riga cambiata, con qualsiasi modello |
| Prove esistenti cambiate o tolte | ogni riga: una prova piegata nasconde un errore |
| Opus medio, zona normale | scontri con altri aiutanti, decisioni dell'utente, prove |
| Sonnet e Opus basso | come sopra più le parti importanti del codice |
| Haiku | elenco dei file, prove, e una lettura veloce di tutto il cambio |

- Ogni controllo leggero che trova qualcosa di strano diventa controllo completo.
- Prima di unire: le prove toccate e le prove di guardia; prima di una beta: tutte.
- Ciò che le prove qui non vedono (scheda video, Windows, Visore, lentezza, grafica)
  si dice all'utente come «da provare nella beta», con cosa guardare.
- Migrazioni: si stima quanto dura la prima apertura su un database grande.

## 6. Costi nascosti

- Uscite dei comandi corte (`tail`, `--stat`): tutto ciò che chi orchestra legge
  resta nella conversazione e rende più caro ogni passo dopo.
- Niente aiutanti in parallelo sullo stesso pezzo: doppio lavoro.
- Niente ricerche ripetute: i risultati si salvano in un file e si riusano.

## 7. Registro

Dopo ogni aiutante, una riga in `appunti/registro_aiutanti.md`:
`data · compito (senza nomi privati) · livello · finito al primo colpo sì/no · rifatto a`.
Ogni circa 20 righe si rivede la scala del punto 1 con i dati veri.

## 8. Condizione di ritorno

Le due cose che non si toccano: la qualità non scende e il consumo non sale.
- Mai sotto Opus medio (il livello di prima) quando c'è anche un solo dubbio.
- Le regole nuove (bacheca, registro, controlli) devono restare piccole: righe brevi,
  niente letture in più del necessario.
- Alla revisione del registro: se un livello ha dovuto rifare più di un lavoro su cinque,
  quel tipo di compito sale di livello. Se nel complesso i lavori rifatti mangiano il
  risparmio, si torna a tutti gli aiutanti su Opus medio e lo si dice all'utente.
