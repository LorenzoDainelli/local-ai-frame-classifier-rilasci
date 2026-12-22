# Local AI Frame Classifier

**Le tue foto e i tuoi video, ordinati dall'intelligenza artificiale, tutto
sul tuo computer.**

Beta · Windows 10 e 11 (64 bit) · interfaccia in italiano ·
[licenza](LICENSE.md): tutti i diritti riservati

Questo è il deposito del **codice**, privato. Chi usa il programma non passa
di qui: la pagina pubblica, con le guide in italiano e in inglese e il file da
scaricare, è
[**local-ai-frame-classifier-rilasci**](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci).
Il suo contenuto si scrive qui, nella cartella [`vetrina/`](vetrina/), e la
costruzione lo pubblica da sola a ogni versione (regola 471).

---

## Scarica

L'ultima versione è sempre nella pagina dei
[**rilasci**](https://github.com/LorenzoDainelli/local-ai-frame-classifier-rilasci/releases):
un solo file `.exe`. Il suo peso è scritto nelle note di ogni rilascio.
Doppio clic, e non serve altro: né Python, né il prompt dei comandi, né la
password dell'amministratore, perché il programma si installa solo per il tuo
utente.

Windows la prima volta dice «PC protetto», perché il file non è ancora
firmato: si passa con **Ulteriori informazioni → Esegui comunque**. La guida
completa è in [Come si installa](documentazione/come-si-installa.md).

Al primo avvio il programma esamina il computer e scarica i motori adatti: circa
0,5 GB, circa 2,7 GB con una scheda NVIDIA. Succede una volta sola. I modelli
dell'intelligenza artificiale si scaricano a parte, quando premi il tasto.

## Cosa serve

| | |
|---|---|
| Sistema | Windows 10 (1809 o più recente) o Windows 11, a 64 bit |
| Scheda video | consigliata NVIDIA: se c'è, il programma la usa da solo. Senza, lavora sul processore ed è più lento |
| Spazio su disco | circa 2 GB, circa 6 GB con una NVIDIA, più i modelli che scegli e l'archivio |
| Internet | al primo avvio, per i modelli e per gli aggiornamenti. Dopo si lavora anche a rete spenta |

La finestra del programma usa Microsoft Edge WebView2: se manca, l'installatore
la mette.

## Cosa fa

- **Importa foto e video** (HEIC, JPEG, PNG, TIFF, MOV, MP4 e altri) senza mai
  toccare gli originali. Riconosce i doppioni, unisce le live photo e legge la
  data vera di ogni scatto. Se la data manca la cerca nel nome del file o in
  Windows, e lo dice: la lista «Data indovinata» è da controllare.
- **Impara le tue categorie.** L'albero lo decidi tu. Il programma guarda gli
  scatti che hai confermato e propone le etichette per gli altri, dicendo
  sempre *perché*.
- **Etichetta in fretta**, con la tastiera, senza che la pagina si ricarichi.
  Per ogni scatto ci sono tre cose: tipologia, persone e luogo.
- **Trova le persone**: raggruppa i volti simili, e quando il volto non si
  vede guarda il corpo e i vestiti. I nomi li dai tu, un gruppo alla volta.
- **Luoghi, tempo e mappa**: i luoghi sono un albero, il programma li propone
  dal GPS e dagli scatti vicini, e una mappa del mondo mostra dove e quando hai
  scattato.
- **Cerca a parole**, con modelli che girano sul computer. Capisce anche le
  scritte dentro le foto, il nome del file, i luoghi e i filtri («video»,
  «senza data»).
- **Ti dice a che punto sei** (pagina Stato) e cosa conviene fare adesso.
  «Da sistemare» raccoglie doppioni, scatti senza data, schermate e file
  rovinati.
- **Migliora foto e video**, fino a 4K e, per i video, a 120 FPS. L'originale
  resta com'è finché non approvi tu, guardando prima e dopo. Con la sfida alla
  cieca scegli la versione migliore senza sapere quale modello l'ha fatta.
- **Ritocca**: pixela volti e zone, anche nei video, e toglie quello che non
  vuoi. Taglia i video e ne unisce due o più senza perdite. «Stampa veloce»
  prepara le foto per la stampa.
- **Le persone e le stanze in 3D**: dalla foto aperta vedi le persone in 3D e,
  se un luogo ha abbastanza foto, anche la stanza intorno a loro.
- **Archivio sicuro e forziere**, se li vuoi. L'Archivio sicuro tiene dentro il
  programma una copia cifrata di tutte le cartelle, e «Recupera foto.exe», sulla
  chiavetta, le tira fuori anche senza il programma. Il forziere cifra
  l'archivio con la tua password: senza, sul disco c'è solo rumore.
- **Dispositivi**: il portatile può fare da schermo al fisso, con un codice di
  sei cifre e un collegamento cifrato nella rete di casa. L'archivio passa
  anche su un altro computer con una chiavetta. Il pacchetto cifrato per il
  Visore dell'iPhone si prepara e si copia col cavo.
- **Si fa a modo tuo**: tema chiaro o scuro, accento arancio o bianco, il
  modo in cui si muove ogni pagina (e la fotina che ti accompagna), e i tasti
  da cambiare uno per uno.
- **Usa la scheda video NVIDIA** se c'è, e funziona anche senza.
- **Si aggiorna da solo.** Mentre si aggiorna una finestra mostra i passi e una
  barra da 0 a 100%. Quando riparte, le novità si aprono da sole.

La descrizione lunga, tappa per tappa, è in
[Cosa fa e a che punto è](documentazione/cosa-fa.md). Cosa è cambiato versione
per versione sta nelle novità dentro il programma, scritte in
[`officina/programma/novita.json`](officina/programma/novita.json).

## Il Visore iPhone

Il Visore è l'app che mostra l'archivio sull'iPhone, anche senza connessione.
Non etichetta e non fa girare nessun modello: legge il pacchetto cifrato fatto
dal computer, con la password del forziere, e si apre con Face ID. Il codice
è nella cartella [`iphone/`](iphone/), dove ci sono anche le sue regole di
stile ([`STILE.md`](iphone/STILE.md)) e le istruzioni
([`LEGGIMI.md`](iphone/LEGGIMI.md)). Ha un deposito pubblico tutto suo: la
cartella si copia così com'è, e la costruzione gira su un Mac di GitHub.

La cartella [`visore/`](visore/) è un primo tentativo per Android, in Kotlin,
rimasto a metà: vedi [`visore/LEGGIMI.md`](visore/LEGGIMI.md).

## La privacy

Le foto, i video, le etichette, le categorie e i nomi **non escono mai dal
computer** (regole 1 e 106). Il programma si collega a internet solo per
scaricare qualcosa, e nessuna richiesta contiene i tuoi dati:

| Quando | Dove | Perché |
|---|---|---|
| al primo avvio | `pypi.org`, `files.pythonhosted.org`, `download.pytorch.org` | scarica i motori |
| quando premi il tasto | `huggingface.co`, e per due modelli del corpo anche `drive.google.com` e `download.openmmlab.com` | scarica i modelli |
| quando prepari il miglioramento | `raw.githubusercontent.com` | scarica il codice del modello che migliora foto e video, controllato con la sua impronta |
| all'avvio e poi ogni cinque minuti | `api.github.com` | controlla se c'è una versione nuova |
| quando aggiorni | `github.com` | scarica la versione nuova |
| quando avvii una gara | siti di foto e video pubblici, per esempio `upload.wikimedia.org` e `storage.googleapis.com` | scarica gli scatti pubblici di prova: i tuoi non entrano mai |

Dopo il primo avvio, e una volta scaricati i modelli, funziona anche a rete
spenta. Il testo per chi usa il programma è in
[`vetrina/docs/it/privacy.md`](vetrina/docs/it/privacy.md).

## La documentazione

Alcune guide sono più vecchie del codice, soprattutto quelle sul Visore: per
sapere com'è il programma oggi valgono questo file e le novità.

**Per chi lo usa**

- [Come si installa](documentazione/come-si-installa.md)
- [Come si usa](documentazione/come-si-usa.md)
- [Cosa fa e a che punto è](documentazione/cosa-fa.md)
- [I modelli](documentazione/i-modelli.md): quali sono, perché e con che
  licenza
- [La protezione](documentazione/la-protezione.md): da cosa si difende il
  programma
- [La misura](documentazione/la-misura.md)
- [I due computer](documentazione/la-sincronizzazione.md)
- [Il Visore](documentazione/il-visore.md), cioè il telefono

**Per chi ci lavora**

- [Da riga di comando](documentazione/da-terminale.md)
- [Come funziona dentro](documentazione/come-funziona-dentro.md)
- [Come si costruisce l'app](documentazione/come-si-costruisce-l-app.md) per
  Android
- [Il prossimo aggiornamento](documentazione/il-prossimo-aggiornamento.md)
- [Come si dismette](documentazione/dismissione.md) il programma

## Com'è fatto il deposito

```
officina/          il programma: Python, FastAPI e le pagine della finestra
installatore/      come si costruisce il .exe (Inno Setup) e «Recupera foto.exe»
iphone/            il Visore per iPhone (Swift)
visore/            il primo tentativo del Visore per Android (Kotlin)
prove/             le prove automatiche, tutte su dati finti
strumenti/         attrezzi per chi sviluppa: gare, collaudi, blocco prima del commit
documentazione/    le guide
vetrina/           la pagina pubblica, in italiano e in inglese
sviluppo/          le regole, le bozze grafiche e la storia del progetto
appunti/           appunti di lavoro e registro degli aiutanti
.github/workflows/ la costruzione dell'installatore, la vetrina, le gare e i collaudi
```

Nella radice ci sono anche i file `requirements*.txt`, uno per ogni scopo:

| File | Cosa contiene |
|---|---|
| `requirements.txt` | quello che serve a usare il programma |
| `requirements-sviluppo.txt` | in più, quello che servono le prove |
| `requirements-programma.txt` | quello che viaggia dentro l'installatore |
| `requirements-modelli.txt` | i modelli grandi e il decodificatore dei video |
| `requirements-miglioria.txt` | le librerie del miglioramento, che il programma installa da solo |

`Officina.cmd` è l'avvio della versione 1, con la finestra nera. Resta nella
radice finché non si smantella (vedi
[Come si dismette](documentazione/dismissione.md)).

### Dentro `officina/`

«Officina» è il nome del codice: chi usa il programma vede sempre **Local AI
Frame Classifier** (regola 470).

| Cartella | Cosa fa |
|---|---|
| `programma/` | la versione installabile: finestra, primo avvio, aggiornamenti, novità |
| `web/` | il server locale e le pagine: `strade/` risponde, `templates/` disegna, `statici/` ha stili e script |
| `archivio/` | il database SQLite, le migrazioni e le copie di sicurezza |
| `modello/` | le domande ai dati: scatti, nodi, persone, luoghi, etichette |
| `importazione/` | guarda nelle cartelle, abbina le live photo, legge le date, fa le miniature |
| `immagini/` | apre foto e video senza toccarli e prepara le copie da mostrare |
| `doppioni/` | trova i doppioni e decide quale tenere |
| `descrittori/` | le impronte numeriche di ogni scatto |
| `impronte/` | calcola, rifà e controlla le impronte |
| `apprendimento/` | impara dalle tue conferme e propone le etichette, con il perché |
| `volti/` | trova, confronta e raggruppa i volti |
| `corpi/` | persone dal corpo, sagome, oggetti, vestiti e figure in 3D |
| `stanza/` | ricostruisce in 3D la stanza da più foto dello stesso luogo |
| `parole/` | legge le scritte e descrive le foto per la ricerca |
| `lingua/` | riscrive la frase che cerchi, per trovare di più |
| `miglioria/` | migliora foto e video, stampa veloce, gare dei motori |
| `ritocco/` | pixela, toglie, taglia e unisce |
| `sicuro/` | l'Archivio sicuro: copia cifrata, chiavetta e recupero |
| `schermo/` | il portatile come schermo del fisso: abbinamento e collegamento cifrato |
| `sincronia/` | porta il lavoro su un altro computer |
| `telefono/` | il pacchetto cifrato per il Visore e la copia col cavo |
| `misura/` | il banco di misura e il suo rapporto |
| `finto/` | l'archivio finto per le prove: foto generate, mai vere |

Nella cartella ci sono anche file singoli, come `forziere.py` (il forziere),
`ricerca.py` (la ricerca) e `riga_di_comando.py` (la riga di comando).

## Per chi sviluppa

Serve Python 3.13.

```bash
pip install -r requirements-sviluppo.txt
python -m pytest prove -q -p no:cacheprovider
```

Per provare il programma senza una sola foto vera, con l'archivio finto:

```bash
python -m officina finto ~/archivio-finto --quanti 120
python -m officina importa --finto ~/archivio-finto
python -m officina avvia --finto
```

Le prove girano tutte su foto finte generate al momento, mai su foto vere
(regola 73). Su GitHub si dividono in pezzi: quanti, lo decide
[`strumenti/quanti_pezzi.py`](strumenti/quanti_pezzi.py) guardando quanti
posti sono liberi in quel momento. Per far girare un pezzo solo si scrive
`OFFICINA_PEZZO=2/8` prima del comando. Se un pezzo fallisce, si rifà solo
quello.

Per non lasciare per sbaglio foto, database o chiavi nei commit si installa il
blocco con `python strumenti/blocco_commit.py --installa` (regola 110).

## Come nasce una versione

Il programma si scrive qui, ma la costruzione gira nel deposito dei rilasci,
sul ramo `prove`.

1. [`strumenti/manda_alle_prove.sh`](strumenti/manda_alle_prove.sh) copia il
   codice nel ramo `prove` del deposito dei rilasci. Lascia fuori `sviluppo/`,
   `iphone/` e le cartelle di lavoro, e si ferma se trova un'email o una chiave.
2. Il ramo `prove` fa partire
   [`.github/workflows/versione-2.yml`](.github/workflows/versione-2.yml). Si
   può far partire anche a mano, scegliendo il canale: beta o finale.
3. Prima si controlla che le novità abbiano la voce della versione nuova.
   Poi le prove su Linux, a pezzi, e il controllo delle librerie con falle note.
4. Su Windows si costruisce il pacchetto, con la sua Python incorporata, e lo
   si collauda: prima senza finestra, poi con la finestra vera, poi con il
   forziere. Si costruisce anche «Recupera foto.exe» e si prova su una chiavetta
   finta.
5. Si costruisce l'installatore e lo si prova su Windows: si installa in
   silenzio, si ricollauda, si disinstalla, e si guarda la finestra
   dell'aggiornamento in chiaro e in scuro.
6. Il rilascio si pubblica solo se tutto è passato, e solo dopo l'approvazione
   (l'ambiente `rilascio`). L'installatore ha la sua impronta e la sua firma,
   e il programma controlla tutte e due prima di installare un aggiornamento.
   Le beta si chiamano `2.0.0-beta.N`, le versioni finali `2.0.N`.

La pagina pubblica dei rilasci si aggiorna con
[`.github/workflows/vetrina.yml`](.github/workflows/vetrina.yml). Gli altri
flussi in [`.github/workflows/`](.github/workflows/) sono le gare dei modelli e
i collaudi.

## Appunti e regole

- [`CLAUDE.md`](CLAUDE.md): come si lavora qui e cosa non si fa mai.
- [`AIUTANTI.md`](AIUTANTI.md): come si dividono i compiti fra gli aiutanti.
- [`appunti/`](appunti/): appunti di lavoro e il registro degli aiutanti.
- [`sviluppo/REGOLE.md`](sviluppo/REGOLE.md): la memoria delle decisioni:
  610 regole numerate. Non descrive come è fatto il programma, perché quello lo
  dice il codice: spiega **perché** è fatto così. Nel codice le regole sono
  citate per numero, e quando una scelta sembra strana la spiegazione è lì. I
  numeri non si riusano e le regole superate non si cancellano (regole 164
  e 343).
- [`documentazione/`](documentazione/): le guide elencate sopra.
- [`sviluppo/LEGGIMI.md`](sviluppo/LEGGIMI.md): cosa c'è in `sviluppo/` e
  cosa no.

## Licenza

Copyright © 2026. Tutti i diritti riservati: il testo è in
[LICENSE.md](LICENSE.md).
