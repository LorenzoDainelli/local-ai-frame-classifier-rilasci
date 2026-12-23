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
