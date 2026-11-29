# Per un ente pubblico

`effis-client` porta con sé una pagina pronta per il sito di un Comune: le
aree bruciate che EFFIS ha mappato nel territorio, anno per anno, e la classe
di pericolo incendi ufficiale di oggi e dei due giorni seguenti.

![La pagina del Comune di Matera](images/demo-comune.png)

## Che cosa mostra, e che cosa no

Mostra quello che il Sistema europeo di informazione sugli incendi boschivi
(EFFIS, Copernicus) pubblica su un Comune:

- la classe di pericolo ufficiale del meteo, in sei livelli da «basso» a
  «molto estremo», per tre giorni;
- gli ettari bruciati anno per anno, la mappa dei perimetri, e per ogni
  incendio che cosa è bruciato (bosco, macchia, aree agricole);
- per ogni incendio, il pericolo ufficiale degli otto giorni che lo hanno
  preceduto;
- fin dove arriva l'elenco: da che anno, fino a che dimensione, quanto dopo
  l'incendio una riga viene ancora rivista.

Non mostra, per scelta: i punti caldi dei satelliti, un rischio per il
territorio, un'allerta. Non è un sistema di monitoraggio e non lo sostituisce.
L'allerta resta quella della protezione civile regionale; per gli incendi
piccoli il riferimento resta il catasto regionale delle aree percorse dal
fuoco (L. 353/2000), perché sotto i 30 ettari EFFIS mappa solo una parte
degli incendi.

## Metterla in funzione

Serve solo Docker.

```bash
git clone https://github.com/agent-engineering-studio/effis-client
cd effis-client
cp .env.example .env      # e scrivere il proprio Comune
docker compose up         # http://localhost:3006
```

Le variabili, tutte facoltative:

- `EFFIS_CLIENT_PLACE`: il nome del Comune, scritto esattamente come lo scrive
  EFFIS, maiuscole comprese («Matera», «Gioia del Colle»).
- `EFFIS_CLIENT_PROVINCE`: per distinguere due Comuni con lo stesso nome.
- `EFFIS_CLIENT_LAT`, `EFFIS_CLIENT_LON`: il punto dove leggere il pericolo.
- `EFFIS_CLIENT_TITLE`: il nome in testata.
- `EFFIS_CLIENT_PORT`: la porta (3006).

Se il Comune non ha incendi nell'elenco la pagina lo dice, e dice anche che
non è la prova che non ce ne siano stati.

## Che cosa resta a chi la pubblica

- HTTPS e un limite alle richieste davanti alla pagina: ogni scheda «i giorni
  prima» fa fino a 22 richieste a EFFIS.
- Le mappe di sfondo vengono da OpenStreetMap, i fogli di stile da una CDN:
  entrambi vedono l'indirizzo di chi visita.
- La citazione della fonte, già nel piè di pagina: EFFIS, Copernicus
  Emergency Management Service, CC BY 4.0.
- Tenere aggiornata l'immagine.

La pagina non usa dati personali, non ha accessi e non salva niente.

## Intelligenza artificiale

Nessun modello viene chiamato, né dalla pagina né dalla libreria. La regola è
una: i numeri vengono dai dati. La libreria offre i numeri come «fatti» con
la loro fonte (funzioni Python che un assistente può chiamare, con le
regole per scrivere la risposta) e un controllo,
`effis-client check`, che dice se i numeri di un testo sono quelli dei dati.
Un assistente può spiegare un numero; non può inventarlo, e il controllo lo
dice. Il limite è misurato: il controllo vede un numero inventato, non un
numero vero attribuito alla cosa sbagliata (vedi [Benchmark](benchmark.md)).

## Catalogo del riuso

Il file `publiccode.yml` descrive il software per il catalogo di Developers
Italia. Licenza Apache-2.0.
