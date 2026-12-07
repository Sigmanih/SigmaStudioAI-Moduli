import React, { useEffect, useRef, useState } from 'react';
import { Save, BookOpen, Plus, PenLine, Sparkles, Trash2, Undo2, X } from 'lucide-react';
import { bookRequest as request } from './bookApi';
import BookParagraphInsert from './BookParagraphInsert';
import { removeParagraph } from './paragraphInsertion';
import BookTextInput from './BookTextInput';

function ParagraphDelete({ source, start, end, disabled, stale, onDelete, onCancel }) {
  const panelRef = useRef(null);
  useEffect(() => { panelRef.current?.focus({ preventScroll: true }); panelRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }); }, []);
  const result = removeParagraph(source, start, end);
  return <section ref={panelRef} tabIndex={-1} className="bk-paragraph-insert bk-paragraph-delete" aria-label="Elimina paragrafo" data-agent-component="BookParagraphDelete">
    <header><span className="bk-insert-heading-icon"><Trash2 size={20} /></span><div><h2>Vuoi togliere questo paragrafo?</h2><p>Il resto del capitolo rimarrà al suo posto.</p></div>
      <button type="button" className="bk-insert-close" aria-label="Chiudi eliminazione" onClick={onCancel}><X size={17} /></button></header>
    <blockquote>{source.slice(start, end)}</blockquote>
    {!result.trim() && <p role="alert">Il capitolo deve contenere almeno un paragrafo.</p>}
    {stale && <p role="alert">Il testo è cambiato. Seleziona di nuovo il paragrafo da eliminare.</p>}
    <div className="bk-insert-buttons bk-insert-footer"><button type="button" className="cs-secondary-button bk-delete-confirm" disabled={disabled || stale || !result.trim()}
      onClick={() => onDelete(result, 'Eliminazione di un paragrafo durante la lettura')}><Trash2 size={14} />Elimina dalla bozza</button>
      <button type="button" className="cs-secondary-button" onClick={onCancel}>Mantieni il paragrafo</button></div>
    <p className="bk-insert-footnote">Puoi annullare la modifica. Il libro verrà aggiornato solo quando premi «Salva capitolo».</p>
  </section>;
}

function InlineManuscript({ text, onChange, renderText, editing, onEditingChange, disabled, bookId, book, chapter }) {
  const [active, setActive] = useState(null);
  const [insertion, setInsertion] = useState(null);
  const [action, setAction] = useState(null);
  useEffect(() => { if (!editing) { setActive(null); setInsertion(null); setAction(null); } }, [editing]);
  const begin = (parts, index) => {
    if (disabled || insertion || action) return;
    onEditingChange(true);
    setActive({ parts, index });
  };
  const parts = active?.parts || text.split(/(\n\s*\n)/);
  const slot = (offset, number) => insertion?.offset === offset ? <BookParagraphInsert bookId={bookId} book={book} chapter={chapter}
    source={insertion.source} offset={offset} stale={text !== insertion.source} disabled={disabled}
    onCancel={() => setInsertion(null)} onInsert={(value, reason) => { onChange(value, reason); setInsertion(null); }} />
    : <div className={`bk-insert-slot${number ? '' : ' is-start'}`}><button type="button" disabled={disabled || !!insertion || !!action}
      aria-label={number ? `Aggiungi paragrafo dopo il paragrafo ${number}` : 'Aggiungi paragrafo all’inizio del capitolo'}
      title="Aggiungi un paragrafo qui" onClick={() => { onEditingChange(true); setActive(null); setInsertion({ source: text, offset }); }}><Plus size={15} /></button></div>;
  let end = 0;
  return <div className="bk-inline-prose">{(editing || insertion?.offset === 0) && slot(0, 0)}{parts.map((part, index) => {
    end += part.length;
    if (index % 2 || !part.trim()) return null;
    const offset = end;
    const selected = action?.start === offset - part.length && action?.end === offset;
    const openAction = kind => { onEditingChange(true); setActive(null); setAction({ kind, source: text, start: offset - part.length, end: offset, original: part }); };
    const choices = <div className="bk-paragraph-actions" role="group" aria-label={`Azioni sul paragrafo ${index / 2 + 1}`}>
      <button type="button" disabled={disabled || !!insertion || !!action} aria-label={`Modifica paragrafo ${index / 2 + 1}`} title="Modifica paragrafo" onClick={() => openAction('edit')}><PenLine size={12} /><span>Modifica</span></button>
      <button type="button" disabled={disabled || !!insertion || !!action} aria-label={`Fai modificare a Sigma il paragrafo ${index / 2 + 1}`} title="Chiedi a Sigma" onClick={() => openAction('sigma')}><Sparkles size={12} /><span>Sigma</span></button>
      <button type="button" disabled={disabled || !!insertion || !!action} aria-label={`Elimina paragrafo ${index / 2 + 1}`} title="Elimina paragrafo" onClick={() => openAction('delete')}><Trash2 size={12} /><span>Elimina</span></button>
    </div>;
    const panel = selected && (action.kind === 'delete'
      ? <ParagraphDelete source={action.source} start={action.start} end={action.end} disabled={disabled} stale={text !== action.source}
        onCancel={() => setAction(null)} onDelete={(value, reason) => { onChange(value, reason); setAction(null); }} />
      : <BookParagraphInsert key={action.kind} bookId={bookId} book={book} chapter={chapter} source={action.source} offset={action.start} end={action.end}
        operation="rewrite" initialText={action.original} initialMethod={action.kind === 'sigma' ? 'sigma' : 'manual'}
        stale={text !== action.source} disabled={disabled} onCancel={() => setAction(null)} onInsert={(value, reason) => { onChange(value, reason); setAction(null); }} />);
    if (index !== active?.index) return <div className={`bk-paragraph-block${selected ? ' has-panel' : ''}`} key={index}>{renderText(part, index / 2, () => begin(parts, index), !insertion && !action && editing)}{choices}{panel}{slot(offset, index / 2 + 1)}</div>;
    return <div className="bk-paragraph-block" key={index}><BookTextInput className="bk-inline-paragraph" aria-label={`Modifica paragrafo ${index / 2 + 1}`}
      autoFocus value={part} disabled={disabled} rows={Math.max(1, part.split('\n').length)}
      onBlur={event => { if (!event.currentTarget.closest('.bk-formatted-input')?.contains(event.relatedTarget)) setActive(null); }} onKeyDown={event => {
        if (event.key === 'Escape') { event.preventDefault(); setActive(null); }
      }} onChange={event => {
        const parts = [...active.parts];
        parts[index] = event.target.value;
        setActive({ ...active, parts });
        onChange(parts.join(''));
      }} />{slot(offset, index / 2 + 1)}</div>;
  })}</div>;
}

export default function BookEditor({ bookId, book, chapter, onSaved, onRead, inline = false, editing = false, onEditingChange, renderText }) {
  const storageKey = `sigma-book-draft:${bookId}:${chapter.number}`;
  const [draft, setDraft] = useState(() => {
    try {
      const saved = JSON.parse(window.localStorage.getItem(storageKey));
      if (saved && typeof saved.text === 'string' && typeof saved.summary === 'string' &&
          typeof saved.reason === 'string' && typeof saved.expected_sha256 === 'string' &&
          Number.isInteger(saved.expected_revision)) return saved;
    } catch { /* Il manoscritto rimane modificabile anche senza storage locale. */ }
    return { text: chapter.text, summary: chapter.summary || '', reason: '',
      expected_sha256: chapter.sha256, expected_revision: book.revision };
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [storageError, setStorageError] = useState(false);
  const [savedVersion, setSavedVersion] = useState(null);
  const [undo, setUndo] = useState(null);
  const saveControllerRef = useRef(null);
  useEffect(() => () => saveControllerRef.current?.abort(), []);
  const dirty = draft.text !== chapter.text || draft.summary !== (chapter.summary || '') || !!draft.reason;
  const stale = draft.expected_sha256 !== chapter.sha256 || draft.expected_revision !== book.revision;

  useEffect(() => {
    try {
      if (dirty) window.localStorage.setItem(storageKey, JSON.stringify(draft));
      else window.localStorage.removeItem(storageKey);
      setStorageError(false);
    } catch { setStorageError(true); }
  }, [storageKey, draft, dirty]);

  useEffect(() => {
    if (!dirty) return;
    const warn = event => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const change = (key, value) => setDraft(previous => ({ ...previous, [key]: value }));
  const save = async event => {
    event.preventDefault();
    if (busy || stale || !dirty || !draft.text.trim() || draft.text.length > 200000 || !draft.summary.trim() || (!inline && !draft.reason.trim())) return;
    const saveController = new AbortController();
    saveControllerRef.current = saveController;
    setBusy(true); setError('');
    try {
      const result = await request('/chapter', { book_id: bookId, chapter: chapter.number, title: chapter.title, ...draft,
        reason: draft.reason.trim() || (inline ? 'Modifica manuale durante la lettura' : '') }, saveController.signal);
      if (saveController.signal.aborted) return;
      try { window.localStorage.removeItem(storageKey); } catch { /* Il salvataggio sul server è già completato. */ }
      setDraft(previous => ({ ...previous, expected_sha256: result.sha256, reason: '' }));
      setSavedVersion(result.version);
      setUndo(null);
      onSaved(result, draft);
    } catch (e) { if (e.name !== 'AbortError') setError(e.message); }
    finally { setBusy(false); }
  };

  if (inline) return <form className="bk-inline-editor" aria-label="Modifica nella pagina del libro" onSubmit={save}
    data-agent-component="BookInlineEditor">
    {(editing || dirty) && <div className="bk-inline-actions">
      <span role="status">{busy ? 'Salvataggio…' : dirty ? 'Hai modifiche da salvare' : savedVersion ? `Capitolo salvato · versione ${savedVersion}` : 'Clicca per correggere. Usa + per aggiungere testo.'}</span>
      {(dirty || busy) && <button className="cs-secondary-button bk-save-button" type="submit" disabled={busy || stale || !dirty || !draft.text.trim() || draft.text.length > 200000 || !draft.summary.trim()}><Save size={14} />Salva capitolo</button>}
      {undo && <button className="cs-secondary-button" type="button" disabled={busy} onClick={() => { setDraft(previous => ({ ...previous, ...undo })); setUndo(null); }}><Undo2 size={14} />Annulla modifica</button>}
      <button className="cs-secondary-button bk-finish-editing" type="button" disabled={busy} onClick={onRead}><BookOpen size={14} />Fine</button>
    </div>}
    {error && <p className="bk-notice" role="alert">{error}</p>}
    {stale && <p className="bk-notice" role="alert">È disponibile una versione più recente. La tua bozza è conservata su questo dispositivo; il salvataggio è bloccato per non sovrascrivere il libro.</p>}
    {storageError && <p className="bk-notice" role="alert">La copia locale non è disponibile. Salva prima di lasciare questa pagina.</p>}
    {draft.text.length > 200000 && <p className="bk-notice" role="alert">Il capitolo supera il limite di 200.000 caratteri. Riduci il testo prima di salvare.</p>}
    <InlineManuscript text={draft.text} onChange={(value, reason) => { setUndo(reason ? { text: draft.text, reason: draft.reason } : null); setDraft(previous => ({ ...previous, text: value, reason: previous.reason || reason || '' })); }} renderText={renderText}
      editing={editing} onEditingChange={onEditingChange} disabled={busy || stale} bookId={bookId} book={book} chapter={chapter} />
    {(editing || dirty) && <details className="bk-inline-save-options" open={!draft.summary.trim() || undefined}>
      <summary>Riepilogo e dettagli del salvataggio{!draft.summary.trim() && ' · completa il riepilogo per salvare'}</summary>
      <label>Riepilogo di continuità<textarea value={draft.summary} maxLength={4000} rows={3} required disabled={busy} onChange={event => change('summary', event.target.value)} /></label>
      <label>Motivo della modifica<input value={draft.reason} maxLength={1500} disabled={busy} onChange={event => change('reason', event.target.value)} placeholder="Modifica manuale durante la lettura" /></label>
      <p>Il salvataggio conserva lo storico. Le revisioni interessate andranno ripetute; stampa ed esportazione usano il testo salvato.</p>
      {dirty && <button className="cs-secondary-button" type="button" disabled={busy} onClick={() => {
        setDraft({ text: chapter.text, summary: chapter.summary || '', reason: '', expected_sha256: chapter.sha256, expected_revision: book.revision });
        setUndo(null);
        onEditingChange(false);
      }}>Scarta bozza locale</button>}
    </details>}
  </form>;

  return <form className="bk-manuscript-editor" aria-label="Modifica capitolo" onSubmit={save}>
    <header><h2>Capitolo {chapter.number} · {chapter.title}</h2>
      <p>Il salvataggio crea una nuova versione del manoscritto. Le revisioni editoriali interessate andranno ripetute. Esportazione e stampa usano l’ultima versione salvata.</p></header>
    {error && <p className="bk-notice" role="alert">{error}</p>}
    {stale && <p className="bk-notice" role="alert">Il capitolo o il contesto è cambiato dopo l’inizio di questa bozza. Copia le tue modifiche prima di ricaricare il contesto; il testo sul server non verrà sovrascritto.</p>}
    {storageError && <p className="bk-notice" role="alert">La copia locale non è disponibile. Salva prima di lasciare questa pagina.</p>}
    <label>Testo del capitolo<BookTextInput className="bk-manuscript-text" value={draft.text} maxLength={200000} required disabled={busy} onChange={event => change('text', event.target.value)} /></label>
    <p className="bk-meta">{draft.text.length.toLocaleString('it-IT')} caratteri · Seleziona il testo e usa la barra. L’allineamento si applica ai paragrafi selezionati.</p>
    <label>Riepilogo di continuità<textarea value={draft.summary} maxLength={4000} rows={3} required disabled={busy} onChange={event => change('summary', event.target.value)} /></label>
    <label>Motivo della modifica<input value={draft.reason} maxLength={1500} required disabled={busy} onChange={event => change('reason', event.target.value)} placeholder="Es. Chiarita la reazione di Sigma" /></label>
    <div className="bk-import-actions">
      <button className="cs-secondary-button" type="submit" disabled={busy || stale || !dirty || !draft.text.trim() || !draft.summary.trim() || !draft.reason.trim()}><Save size={15} />{busy ? 'Salvataggio…' : 'Salva capitolo'}</button>
      <button className="cs-secondary-button" type="button" disabled={busy} onClick={onRead}><BookOpen size={15} />Torna alla lettura</button>
      {dirty && <button className="cs-secondary-button" type="button" disabled={busy} onClick={() => setDraft({ text: chapter.text, summary: chapter.summary || '', reason: '', expected_sha256: chapter.sha256, expected_revision: book.revision })}>Scarta bozza locale</button>}
      <span role="status">{dirty ? (storageError ? 'Modifiche da salvare' : 'Bozza conservata su questo dispositivo · da salvare nel libro') : 'Nessuna modifica'}</span>
    </div>
  </form>;
}
