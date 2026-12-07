import React, { useState, useEffect, useCallback } from 'react';
import { BookOpen, ChevronLeft, ChevronRight, RefreshCw, Download, Printer, Maximize2, Minimize2, Upload, MessageSquare, NotebookPen, Plus, SlidersHorizontal, ChevronDown } from 'lucide-react';
import BookDesk from './BookDesk';
import BookEditor from './BookEditor';
import { bookRequest as request } from './bookApi';
import { inlineTokens, paragraphFormat } from './bookFormatting';
import '../../../styles/03-modules/creative-books.css';

const PASSES = { continuity: 'Continuità', clarity: 'Chiarezza', dramaturgy: 'Personaggi ed emozioni', style: 'Lingua e ritmo' };

function inline(text) {
  const render = tokens => tokens.map((token, index) => {
    if (typeof token === 'string') return token;
    const children = render(token.children);
    return React.createElement(token.tag, { key: index }, children);
  });
  return render(inlineTokens(text));
}

function Prose({ text, quote, prefix, startIndex = 0, onEditParagraph, editing }) {
  const parts = text.split(/(\n\s*\n)/);
  return parts.map((paragraph, i) => {
    if (i % 2) return null;
    const raw = paragraph.trim();
    if (!raw) return null;
    if (/^(\*\*\*|---)$/.test(raw)) return <div key={i} className="bk-scene-break" aria-label="Cambio di scena">⁂</div>;
    const { text: value, alignment, quote: quotation } = paragraphFormat(raw);
    const position = quote ? value.indexOf(quote) : -1;
    return <p key={i} id={`${prefix}-${startIndex + i / 2}`} className={`bk-align-${alignment}${quotation ? ' bk-quotation' : ''}${onEditParagraph ? ' bk-editable-paragraph' : ''}`}
      tabIndex={onEditParagraph && editing ? 0 : undefined} role={onEditParagraph && editing ? 'button' : undefined}
      title={onEditParagraph ? (editing ? 'Clicca per modificare questo paragrafo' : 'Doppio clic per modificare questo paragrafo') : undefined}
      onClick={onEditParagraph && editing ? () => onEditParagraph(parts, i) : undefined}
      onDoubleClick={onEditParagraph ? () => onEditParagraph(parts, i) : undefined}
      onKeyDown={event => { if (onEditParagraph && editing && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); onEditParagraph(parts, i); } }}
    >{position < 0 ? inline(value) : <>{inline(value.slice(0, position))}<mark>{inline(quote)}</mark>{inline(value.slice(position + quote.length))}</>}</p>;
  });
}

export default function BookStudio() {
  const [books, setBooks] = useState([]);
  const [bookId, setBookId] = useState('');
  const [book, setBook] = useState(null);
  const [chapterNumber, setChapterNumber] = useState(1);
  const [chapter, setChapter] = useState(null);
  const [nextWork, setNextWork] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [working, setWorking] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [focused, setFocused] = useState(false);
  const [size, setSize] = useState('standard');
  const [notesOpen, setNotesOpen] = useState(true);
  const [quote, setQuote] = useState('');
  const [title, setTitle] = useState('');
  const [download, setDownload] = useState(null);
  const [exportFormat, setExportFormat] = useState('pdf');
  const [mode, setMode] = useState('read');
  const changed = useCallback(() => setRefresh(value => value + 1), []);
  const chapterAvailable = !!book?.chapters?.some(item => item.number === chapterNumber);

  useEffect(() => {
    const controller = new AbortController();
    request('', undefined, controller.signal).then(result => {
      setBooks(result.books || []);
      setBookId(previous => previous || result.books?.find(item => !item.error)?.book_id || '');
      if (result.truncated) setError('La libreria contiene più di 500 elementi: l’elenco è parziale.');
    }).catch(e => { if (e.name !== 'AbortError') setError(e.message); });
    return () => controller.abort();
  }, [refresh]);

  useEffect(() => {
    const controller = new AbortController();
    setBook(previous => previous?.book_id === bookId ? previous : null);
    setNextWork(null);
    setDownload(null);
    if (!bookId) return () => controller.abort();
    async function load() {
      let offset = 0;
      let metadata;
      const chapters = [];
      const outline = [];
      do {
        metadata = await request(`/get?book_id=${bookId}&offset=${offset}`, undefined, controller.signal);
        chapters.push(...metadata.chapters);
        outline.push(...metadata.outline);
        offset = metadata.next_offset;
      } while (metadata.has_more);
      const next = await request(`/next?book_id=${bookId}`, undefined, controller.signal);
      if (controller.signal.aborted) return;
      setBook({ ...metadata, chapters, outline });
      setNextWork(next);
    }
    load().catch(e => { if (e.name !== 'AbortError') setError(e.message); });
    return () => controller.abort();
  }, [bookId, refresh]);

  useEffect(() => {
    const controller = new AbortController();
    setChapter(null);
    if (!bookId || !chapterAvailable) {
      setLoading(false);
      return () => controller.abort();
    }
    setLoading(true);
    async function load() {
      let offset = 0;
      let part;
      let sha;
      let text = '';
      do {
        part = await request(`/get?book_id=${bookId}&chapter=${chapterNumber}&offset=${offset}&limit=24000`, undefined, controller.signal);
        if (sha && sha !== part.sha256) throw new Error('Il capitolo è cambiato durante la lettura. Premi Aggiorna.');
        sha = part.sha256;
        text += part.text;
        offset = part.next_offset;
      } while (part.has_more);
      const characters = [];
      let characterOffset = 0;
      let cards;
      do {
        cards = await request(`/dossier?book_id=${bookId}&kind=characters&as_of_chapter=${chapterNumber}&offset=${characterOffset}`, undefined, controller.signal);
        characters.push(...cards.records.filter(item => item.status !== 'archived' && text.includes(item.data.name.split(' ')[0])));
        characterOffset = cards.next_offset;
      } while (cards.has_more);
      if (!controller.signal.aborted) setChapter({ ...part, text, characters });
    }
    load().catch(e => { if (e.name !== 'AbortError') setError(e.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [bookId, chapterAvailable, chapterNumber, refresh]);

  useEffect(() => {
    if (!chapter || !quote || mode === 'desk') return;
    const index = chapter.text.split(/\n\s*\n/).findIndex(paragraph => paragraph.trim().includes(quote));
    if (index >= 0) document.getElementById(`bk-${bookId}-${chapterNumber}-${index}`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, [chapter, quote, bookId, chapterNumber, mode]);

  const createBook = useCallback(async (file) => {
    setWorking(true);
    setError('');
    try {
      if (file && (!/\.(md|txt)$/i.test(file.name) || file.size > 4_000_000)) throw new Error('Scegli un Markdown o testo fino a 4 MB con capitoli numerati.');
      const manuscript = file ? await file.text() : '';
      const bookTitle = title.trim() || (file ? file.name.replace(/\.[^.]+$/, '') : '');
      if (!bookTitle) throw new Error('Inserisci il titolo del libro.');
      const result = await request('/create', { title: bookTitle, manuscript });
      setBookId(result.book_id);
      setChapterNumber(1);
      setTitle('');
      setRefresh(value => value + 1);
    } catch (e) { setError(e.message); }
    finally { setWorking(false); }
  }, [title]);

  const exportBook = useCallback(async () => {
    setWorking(true);
    setError('');
    try { setDownload(await request('/export', { book_id: bookId, format: exportFormat })); }
    catch (e) { setError(e.message); }
    finally { setWorking(false); }
  }, [bookId, exportFormat]);

  const printBook = useCallback(async () => {
    setWorking(true);
    setError('');
    try {
      const result = await request('/export', { book_id: bookId, format: 'html' });
      if (!result.url) throw new Error('Anteprima di stampa non disponibile.');
      const frame = document.createElement('iframe');
      frame.title = 'Stampa del libro';
      frame.hidden = true;
      let timer;
      const cleanup = () => { window.clearTimeout(timer); frame.remove(); };
      frame.onload = () => {
        window.clearTimeout(timer);
        try {
          frame.contentWindow.addEventListener('afterprint', cleanup, { once: true });
          timer = window.setTimeout(cleanup, 120000);
          frame.contentWindow.focus();
          frame.contentWindow.print();
        } catch {
          cleanup();
          setError('Il browser non ha aperto la stampa. Apri la preview HTML e usa Ctrl+P.');
        }
        setWorking(false);
      };
      frame.onerror = () => { cleanup(); setWorking(false); setError('Impossibile caricare il libro da stampare.'); };
      frame.src = result.url;
      timer = window.setTimeout(() => {
        cleanup(); setWorking(false); setError('Caricamento della stampa scaduto. Riprova.');
      }, 20000);
      setDownload(result);
      document.body.appendChild(frame);
    } catch (e) { setError(e.message); setWorking(false); }
  }, [bookId]);

  const tasks = { plan: 'Bibbia e scaletta da preparare', prepare_chapter: 'Scene da preparare', summarize: 'Riepilogo da completare', review: 'Revisione editoriale', revise: 'Correzione richiesta', draft: 'Prossimo capitolo da scrivere', review_book: 'Lettura del libro intero', revise_book: 'Revisione degli archi del libro', complete: 'Libro e revisioni completati' };
  return <section className={`bk-studio ${focused ? 'is-focused' : ''}`} aria-label="Libri">
    <div className="bk-toolbar">
      <label className="bk-book-picker"><BookOpen size={17} /><span className="bk-sr-only">Libro</span>
        <select value={bookId} onChange={event => { setBookId(event.target.value); setChapterNumber(1); }}>
          <option value="">Scegli un libro</option>
          {books.filter(item => !item.error).map(item => <option key={item.book_id} value={item.book_id}>{item.title}</option>)}
        </select>
      </label>
      <div className="bk-reader-controls">
        <div className="bk-reader-mode-switch" role="group" aria-label="Come vuoi lavorare sul libro">
        <button className="cs-secondary-button" aria-pressed={mode === 'read'} onClick={() => setMode('read')}><BookOpen size={15} />Leggi</button>
        <button className="cs-secondary-button" disabled={!chapter || loading} aria-pressed={mode === 'edit'} onClick={() => setMode('edit')}><NotebookPen size={15} />Modifica</button>
        <button className="cs-secondary-button" aria-label="Dossier e strumenti" disabled={!bookId || !book} aria-pressed={mode === 'desk'} onClick={() => setMode('desk')}><NotebookPen size={15} />Dossier</button>
        </div>
        <details className="bk-reading-tools" onKeyDown={event => { if (event.key === 'Escape') event.currentTarget.open = false; }}>
        <summary aria-label="Vista e strumenti"><SlidersHorizontal size={15} /><span>Vista e strumenti</span><ChevronDown size={12} /></summary>
        <div className="bk-reading-tools-panel"><span className="bk-tool-group-label">LETTURA</span>
        <label>Dimensione del testo<select value={size} onChange={event => setSize(event.target.value)}>
          <option value="small">Testo piccolo</option><option value="standard">Testo standard</option><option value="large">Testo grande</option>
        </select></label>
        <div className="bk-reading-tool-actions">
        <button className="cs-secondary-button" aria-label={focused ? 'Mostra indice' : 'Solo lettura'} aria-pressed={focused} onClick={() => { setMode('read'); setFocused(value => !value); }}>{focused ? <Minimize2 size={15} /> : <Maximize2 size={15} />}{focused ? 'Mostra indice' : 'Nascondi indice'}</button>
        <button className="cs-secondary-button" aria-label="Mostra note editoriali" aria-pressed={notesOpen} onClick={() => setNotesOpen(value => !value)}><MessageSquare size={15} />Note editoriali</button>
        </div><span className="bk-tool-group-label">ESPORTA E STAMPA</span>
        <label>Formato di esportazione<select value={exportFormat} onChange={event => setExportFormat(event.target.value)}><option value="pdf">PDF</option><option value="html">Preview HTML</option><option value="md">Markdown</option></select></label>
        <div className="bk-reading-tool-actions">
        <button className="cs-secondary-button" disabled={!bookId || working || !book?.chapters.length} onClick={exportBook}><Download size={15} />Esporta</button>
        <button className="cs-secondary-button" disabled={!bookId || working || !book?.chapters.length} onClick={printBook}><Printer size={15} />Stampa</button>
        </div><button className="cs-secondary-button" aria-label="Aggiorna libro" disabled={working} onClick={() => { setError(''); setRefresh(value => value + 1); }}><RefreshCw size={15} />Aggiorna libro</button>
        </div></details>
      </div>
    </div>
    {error && <div className="bk-notice" role="alert">{error}</div>}
    {download && <div className="bk-notice">{download.editorial_passes_complete ? 'Versione revisionata' : 'Bozza esportata'} · {download.url ? <><a href={download.url} download>{download.format === 'pdf' ? 'Scarica PDF' : download.format === 'html' ? 'Scarica preview HTML' : 'Scarica Markdown'}</a>{download.format === 'html' && <> · <a href={download.url} target="_blank" rel="noopener noreferrer">Apri anteprima di stampa</a></>}</> : <span>{download.path}</span>}</div>}
    {mode === 'desk' && book && <BookDesk bookId={bookId} book={book} chapterNumber={chapterNumber} refreshToken={refresh} onChanged={changed} onChapterChange={setChapterNumber} onRead={(number, selectedQuote) => { setChapterNumber(number); setQuote(selectedQuote); setMode('read'); }} />}
    {mode !== 'desk' && <div className="bk-layout">
      {!focused && <aside className="bk-index" aria-label="Indice e importazione">
        <details className="bk-library-import"><summary><Plus size={14} />Nuovo libro o importa</summary>
        <div className="bk-import">
          <label>Titolo<input value={title} onChange={event => setTitle(event.target.value)} placeholder="Il tuo prossimo libro" maxLength={200} disabled={working} /></label>
          <div className="bk-import-actions"><button className="cs-secondary-button" disabled={working || !title.trim()} onClick={() => createBook(null)}>Crea</button>
            <label className={`cs-secondary-button bk-file-label ${working ? 'is-disabled' : ''}`}><Upload size={14} />Importa
              <input type="file" accept=".md,.txt" disabled={working} onChange={event => { const file = event.target.files?.[0]; event.target.value = ''; if (file) createBook(file); }} />
            </label></div>
        </div></details>
        {book && <><h2>{book.title}</h2><p className="bk-meta">{book.total_chapters} capitoli scritti{book.total_planned ? ` su ${book.total_planned}` : ''}</p>
          <nav aria-label="Capitoli">{book.chapters.map(item => <button key={item.number} aria-current={item.number === chapterNumber ? 'page' : undefined} onClick={() => setChapterNumber(item.number)}>
            <span>{String(item.number).padStart(2, '0')}</span><span>{item.title}<small>{item.reviewed ? 'Passaggi editoriali completati' : 'In lavorazione'}</small></span>
          </button>)}</nav>
        </>}
      </aside>}
      <div className="bk-reading" key={`${bookId}-${chapterNumber}`}>
        {loading && <p className="bk-empty" role="status">Caricamento del capitolo completo…</p>}
        {!loading && !chapter && <div className="bk-empty"><BookOpen size={34} /><h2>Una pagina alla volta.</h2><p>Scegli un capitolo o importa il manoscritto per leggerlo senza le note di lavorazione.</p></div>}
        {!loading && chapter && <article className={`bk-page bk-size-${size}`} aria-label={`Capitolo ${chapterNumber}: ${chapter.title}`}>
          <header>{chapter.part_title && <p className="bk-meta">{chapter.part_title}</p>}<span>CAPITOLO {chapterNumber}</span><h1>{chapter.title}</h1></header>
          <BookEditor key={`${bookId}-${chapterNumber}`} bookId={bookId} book={book} chapter={chapter} inline
            editing={mode === 'edit'} onEditingChange={value => setMode(value ? 'edit' : 'read')} onRead={() => setMode('read')}
            renderText={(text, startIndex = 0, onEditParagraph, editing) => <Prose text={text} quote={quote}
              prefix={`bk-${bookId}-${chapterNumber}`} startIndex={startIndex} onEditParagraph={onEditParagraph} editing={editing} />}
            onSaved={(result, saved) => {
              // Aggiornare in sede evita di smontare la pagina e perdere il punto di lettura.
              setChapter(previous => ({ ...previous, text: saved.text, summary: saved.summary, sha256: result.sha256, reviews: {} }));
              setBook(previous => ({ ...previous, chapters: previous.chapters.map(item => item.number >= chapterNumber ? { ...item, reviewed: false } : item) }));
              setDownload(null); setQuote(''); setNextWork(null);
              request(`/next?book_id=${bookId}`).then(setNextWork).catch(e => setError(e.message));
            }} />
          <footer className="bk-page-nav">
            <button className="cs-secondary-button" disabled={chapterNumber <= 1} onClick={() => setChapterNumber(value => value - 1)}><ChevronLeft size={16} />Precedente</button>
            <span>{chapterNumber} / {book?.total_chapters}</span>
            <button className="cs-secondary-button" disabled={chapterNumber >= (book?.total_chapters || 0)} onClick={() => setChapterNumber(value => value + 1)}>Successivo<ChevronRight size={16} /></button>
          </footer>
        </article>}
      </div>
      {notesOpen && book && <aside className="bk-notes" aria-label="Note editoriali">
        <h2>Dietro la pagina</h2>
        {book.outline.find(item => item.number === chapterNumber) && <details className="bk-review"><summary>Funzione del capitolo</summary><p>{book.outline.find(item => item.number === chapterNumber).objective}</p></details>}
        {chapter?.characters?.length > 0 ? <details className="bk-review"><summary>Personaggi a questo punto della storia</summary>{chapter.characters.map(person => <section key={person.id}><h3>{person.data.name}</h3><p>{person.data.voice}</p>{person.current_state && <><p>{person.current_state.emotional_state}</p><p>{person.current_state.goal}</p>{person.current_state.knowledge?.map((knowledge, i) => <p key={i}>{knowledge}</p>)}</>}</section>)}</details> : book.brief?.characters && <details className="bk-review"><summary>Profili iniziali dei personaggi</summary>{Object.entries(book.brief.characters).filter(([name]) => chapter?.text.includes(name)).map(([name, person]) => <section key={name}><h3>{name}</h3><p>{person.voice || person.facts}</p></section>)}</details>}
        {nextWork && <div className="bk-next"><strong>{tasks[nextWork.action] || nextWork.action}</strong>{nextWork.chapter && <span>Capitolo {nextWork.chapter}</span>}{nextWork.pass_name && <span>{PASSES[nextWork.pass_name]}</span>}</div>}
        {chapter && Object.entries(PASSES).map(([key, label]) => {
          const review = chapter.reviews?.[key];
          return <section className="bk-review" key={key}><h3>{label}</h3><span className="bk-meta">{!review ? 'Da leggere e valutare' : review.verdict === 'pass' ? 'Revisione registrata' : 'Da correggere'}</span>
            {review && <p>{review.reason}</p>}
            {review?.findings?.map((finding, i) => <button className="bk-finding" key={i} onClick={() => setQuote(finding.quote)}><q>{finding.quote}</q><strong>{finding.issue}</strong><span>{finding.suggestion}</span></button>)}
          </section>;
        })}
        <p className="bk-meta">Le note restano separate dalla lettura. Le revisioni sono valutazioni editoriali sul testo, non un voto automatico.</p>
      </aside>}
    </div>}
  </section>;
}
