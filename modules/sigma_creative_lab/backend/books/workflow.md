# Libri nel Creative Lab

Questi strumenti lavorano in `works/creative/libri/`. Nessuna dipendenza da GPU,
nessun download e nessuna generazione implicita. Il kernel resta ignaro dei libri.
Ogni libro è un archivio SQLite locale con testo, bibbia, scaletta, versioni e revisioni.
Il database appartiene al lavoro dell'utente e deve essere incluso nei backup di works/.

## Preparazione

1. `book_create` importa una copia del Markdown, lasciando intatta la sorgente.
   Le intestazioni sono `### Capitolo 1 — Titolo`, consecutive. Le parti `## Parte I`
   rimangono separate dalla prosa e vengono conservate nell'esportazione. In alternativa
   creare un libro vuoto e aggiungere i capitoli in ordine.
2. `book_set_brief` conserva `canon`, `style`, `scope`, `characters`, `narrative` e la scaletta completa.
   Distinguere fatti confermati, idee proposte e questioni aperte. Stabilire dove
   termina il primo libro: non confonderlo con la fine del primo arco o della saga.
3. I capitoli importati non sono automaticamente approvati. Leggerli, riassumerli
   e revisionarli prima di proseguire. Il riepilogo deve essere fedele al testo.

## Ciclo riprendibile

`book_next` restituisce un solo compito. L'harness esistente esegue il ruolo indicato:
`book_author` per stesura/correzione e `book_editor` per piano/revisione. I due ruoli
possono usare lo stesso modello: non richiedono processi o agenti paralleli.
`book_run` avvia esplicitamente il ciclo tramite `PersistentJobWorker` e `RoleEngine`
del kernel. Ogni incarico si conclude quando il salvataggio produce un avanzamento
verificabile, senza richiedere test software per approvare una scelta narrativa.
`book_jobs` legge lo stato e `book_stop` richiede un arresto cooperativo. I passaggi
conclusi restano salvati. Il limite di passaggi o tempo conclude la sessione, non il libro.
Il timeout è cooperativo: una chiamata al provider già in corso segue i suoi timeout.
I lavori interrotti non vengono rieseguiti automaticamente; Avvia o riprendi riparte
dal risultato attuale di book_next. Nessuna generazione viene avviata aprendo la preview.

Prima di scrivere leggere `book_context`, poi il capitolo intero con `book_get`.
Le finestre espongono `has_more`, `next_offset` e `total_characters`. Gli indici e
i riepiloghi non sono letture integrali del manoscritto. Recuperare i riferimenti
lontani quando servono alla continuità.

Salvare un capitolo alla volta con l'hash appena letto. Le scritture conservano
una versione immutabile e invalidano le revisioni del capitolo e dei successivi.
La modifica della bibbia rende obsolete tutte le revisioni precedenti. Le schede del
dossier invalidano dal primo capitolo interessato: preparare una scena futura non
riapre automaticamente capitoli precedenti il cui contesto resta invariato.
Gli hash impediscono di sovrascrivere un testo cambiato dopo la lettura.

L'editor legge separatamente continuità, chiarezza, drammaturgia e stile. Ogni problema contiene
una citazione esatta, una spiegazione e una proposta. La chiarezza riguarda anche
le motivazioni e le informazioni necessarie al lettore; le spiegazioni vanno
inserite nelle scene, senza trasformare il romanzo in un manuale.
Una revisione non è un voto numerico, un conteggio di parole o un hash corretto.
Non registrare `pass` se il testo non è stato letto o conserva problemi aperti.

Terminata la scaletta, book_next richiede cinque revisioni dell'intero libro:
structure, arcs, rhythm, payoffs, ending. `book_whole_status` restituisce l'impronta
corrente e i rapporti; `book_review_whole` lega la lettura a quell'impronta e richiede
citazioni per le correzioni. Un cambiamento successivo rende obsolete le approvazioni.
Soltanto dopo questi passaggi book_next restituisce complete e l'export è revisionato.
In caso di ripetuti insuccessi cambiare diagnosi e intervento; non ripetere la stessa
riscrittura senza limite. I vincoli narrativi irrisolti restano segnalati.

## Revisioni ed esportazione

`book_versions` legge lo storico. Il ripristino passa da una nuova scrittura,
lasciando conservate anche le versioni successive a quella scelta.
`book_diff` confronta le righe prima/dopo e i metadati; `book_restore` ripristina
una versione come nuova revisione. `book_search` cerca testo letterale e restituisce
posizioni e citazioni; segnala risultati parziali o paginati.
`book_export` produce un nuovo PDF A4 impaginato, Markdown oppure HTML autonomo in exports/, mai sopra la sorgente.
Il PDF usa PyMuPDF su CPU, conserva corsivi e grassetti e numera le pagine del testo.
La barra dell'editor salva grassetto `**testo**`, corsivo `*testo*`, sottolineato `<u>testo</u>`, barrato `~~testo~~`, citazioni `> testo` e separatori `***`.
L'allineamento è memorizzato per singolo paragrafo con `<p align="center|right|justify">testo</p>`; la sinistra è il valore predefinito.
Anteprima, PDF e HTML stampabile riconoscono soltanto questi marcatori; ogni altro HTML rimane testo letterale.
Se PyMuPDF non è disponibile viene restituito un errore esplicito, con il percorso alternativo Stampa / Salva come PDF; non viene installato nulla automaticamente.
La stampa manuale esporta tutto il libro in HTML e apre il dialogo del browser, senza stampare la sidebar o le note editoriali.
La preview HTML ha indice, tipografia di lettura e testo escapato: non esegue script
e non dipende da risorse remote. È leggibile anche senza avviare SigmaStudio.
Il file è una bozza finché scaletta e passaggi editoriali non sono completi.
Il completamento registrato non certifica la qualità: serve ancora una lettura finale.
La sezione Libri offre la lettura del capitolo con pensieri in corsivo, stacchi di
scena e note editoriali separate. Il lettore mostra il capitolo completo, raccogliendo
le finestre paginabili; non presenta un frammento come se fosse tutto il capitolo.
Non aggiunge esportazione DOCX/PDF e non modifica il ruolo Copywriter o le impostazioni
personali esistenti.

## Dossier evolutivo

`book_dossier` consulta cinque tipi di scheda. `book_save_card` conserva ogni modifica
con hash, versione e motivazione; `book_card_versions` permette di rileggere lo storico.
I profili iniziali di brief.characters restano un ripiego: il dossier normalizzato è
il riferimento aggiornato.

- characters: name, desire, voice, introduced_chapter; inoltre timori, contraddizioni,
  storia, fisicità, arco e states.
- timeline: title, chapter, order, time_label, location; start_day e duration_days
  solo se noti. causes contiene identificativi di altri eventi, non un ordine generico.
  ordering=narrative segue capitolo e scena; chronological mostra prima i giorni noti
  e poi gli eventi senza data, senza inventare date per completarli.
- scenes: title, chapter, order, pov, location, goal, obstacle, turn, consequence,
  emotional_function; inoltre spiegazioni necessarie e cambiamento della relazione.
- promises: title, chapter, setup, state, payoff_chapter, reader_knows, resolution.
  Una promessa resolved richiede una citazione dal capitolo di risoluzione.
- relationships: source, target, chapter, description e states; source e target
  sono identificativi delle schede personaggio.

Ogni stato contiene chapter, scene_order, knowledge, forgotten e campi sullo stato
emotivo o l'obiettivo. knowledge aggiunge conoscenze; forgotten rimuove quelle superate.
chapter=0 è l'inizio; scene_order=0 è la fine del capitolo. Una consultazione
as_of_chapter/scene_order ricostruisce solo gli stati già maturati. book_context
prepara il capitolo usando le conoscenze alla fine del precedente, senza includere
gli stati futuri. Archi, scene proposte e risoluzioni previste sono informazioni
autoriali e non vanno confuse con ciò che il personaggio sa.

Usare status confirmed, proposed o archived senza trasformare le ipotesi in fatti.
evidence contiene chapter e quote esatta: al salvataggio si registra l'hash del testo.
`book_audit` segnala riferimenti assenti, citazioni modificate, scene duplicate,
dipendenze causali circolari e promesse oltre la risoluzione prevista. È un controllo
strutturale, non una valutazione automatica del valore letterario.
