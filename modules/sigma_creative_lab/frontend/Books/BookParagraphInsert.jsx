import { useEffect, useRef, useState } from 'react';
import { Plus, Sparkles, X, LoaderCircle, PenLine, MapPin, AlertCircle, ArrowRight } from 'lucide-react';
import { bookRequest } from './bookApi';
import { insertAtBoundary } from './paragraphInsertion';
import BookTextInput from './BookTextInput';

export default function BookParagraphInsert({ bookId, book, chapter, source, offset, end = offset, operation = 'insert', initialText = '', initialMethod = 'manual', stale, disabled, onInsert, onCancel }) {
  const rewriting = operation === 'rewrite';
  const [method, setMethod] = useState(initialMethod);
  const [description, setDescription] = useState('');
  const [value, setValue] = useState(initialMethod === 'manual' ? initialText : '');
  const [model, setModel] = useState(() => {
    try { return localStorage.getItem('sigma_last_selected_model') || localStorage.getItem('sigma_selected_model') || ''; }
    catch { return ''; }
  });
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState('');
  const controllerRef = useRef(null);
  const panelRef = useRef(null);
  const [version] = useState({ sha: chapter.sha256, revision: book.revision });
  useEffect(() => () => controllerRef.current?.abort(), []);
  useEffect(() => { panelRef.current?.focus({ preventScroll: true }); panelRef.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }); }, []);
  const outdated = stale || version.sha !== chapter.sha256 || version.revision !== book.revision;
  const compose = paragraph => rewriting ? source.slice(0, offset) + paragraph.trim() + source.slice(end) : insertAtBoundary(source, offset, paragraph);
  const tooLong = value.trim() && compose(value).length > 200000;
  const previous = source.slice(0, offset).trim().split(/\n\s*\n/).pop() || '';
  const showText = method === 'manual' || !!value;

  const generate = async () => {
    if (generating || disabled || outdated || !description.trim() || initialText.length > 12000) return;
    const controller = new AbortController();
    controllerRef.current = controller;
    setGenerating(true); setError('');
    try {
      const result = await bookRequest('/paragraph', {
        book_id: bookId, chapter: chapter.number, description: description.trim(), model: model.trim(),
        before: source.slice(0, offset).slice(-6000), after: source.slice(end, end + 4000),
        operation, selected_text: initialText,
        expected_sha256: version.sha, expected_revision: version.revision,
      }, AbortSignal.any([controller.signal, AbortSignal.timeout(105000)]));
      if (!controller.signal.aborted) setValue(result.text);
    } catch (exc) {
      if (!controller.signal.aborted) setError(exc.name === 'TimeoutError' ? 'Sigma non ha risposto in tempo. La bozza resta disponibile: puoi riprovare.' : exc.message);
    } finally { if (!controller.signal.aborted) setGenerating(false); }
  };

  return <section ref={panelRef} tabIndex={-1} className="bk-paragraph-insert" aria-label={rewriting ? 'Modifica paragrafo' : 'Nuovo paragrafo'} data-agent-component="BookParagraphInsert"
    onKeyDown={event => { if (event.key === 'Enter' && event.target.tagName === 'INPUT') event.preventDefault(); }}>
    <header><span className="bk-insert-heading-icon"><PenLine size={21} /></span><div><span className="bk-insert-eyebrow">{rewriting ? 'RIVEDI QUESTO PASSAGGIO' : 'CONTINUA LA TUA STORIA'}</span><h2>{rewriting ? 'Modifica il paragrafo' : 'Aggiungi un paragrafo'}</h2><p>Le tue parole, o una mano da Sigma.</p></div>
      <button type="button" className="bk-insert-close" aria-label={rewriting ? 'Chiudi modifica paragrafo' : 'Chiudi nuovo paragrafo'} onClick={onCancel}><X size={17} /></button></header>
    <div className="bk-insert-location"><MapPin size={14} aria-hidden="true" /><div><span>{rewriting ? 'Stai lavorando su questo passaggio' : offset ? 'Lo inseriremo dopo questo passaggio' : 'Lo inseriremo all’inizio del capitolo'}</span>
      {(rewriting ? initialText : previous) && <q>{rewriting ? initialText.slice(0, 180) + (initialText.length > 180 ? '…' : '') : (previous.length > 140 ? '…' : '') + previous.slice(-140)}</q>}</div></div>
    <div className="bk-insert-method" role="group" aria-label="Come scrivere il paragrafo">
      <button type="button" aria-label="Scrivi tu" aria-pressed={method === 'manual'} disabled={generating} onClick={() => { setMethod('manual'); if (!value && initialText) setValue(initialText); }}><PenLine size={18} /><span><strong>{rewriting ? 'Modifica tu' : 'Scrivi tu'}</strong><small>Usa le tue parole</small></span></button>
      <button type="button" aria-label="Chiedi a Sigma" aria-pressed={method === 'sigma'} disabled={generating} onClick={() => setMethod('sigma')}><Sparkles size={18} /><span><strong>Chiedi a Sigma</strong><small>Parti da un’idea</small></span></button>
    </div>
    {outdated && <p role="alert">Il testo o il contesto è cambiato. Conserva la proposta e scegli di nuovo il punto di inserimento.</p>}
    {method === 'sigma' && <div className="bk-insert-request">
      <label>Che cosa vuoi raccontare?<textarea autoFocus value={description} maxLength={1500} rows={3}
        disabled={generating || disabled} onChange={event => setDescription(event.target.value)} placeholder="Es. Aggiungi un breve dialogo che faccia emergere la tensione tra i personaggi…" /></label>
      {!description && <div className="bk-insert-prompts" aria-label="Spunti per il paragrafo">
        {['Un dialogo', 'Un dettaglio dell’ambiente', 'Una reazione'].map(idea => <button key={idea} type="button" disabled={generating || disabled} onClick={() => setDescription(`Aggiungi ${idea.toLocaleLowerCase('it')} coerente con questo punto della storia, mantenendo stile e personaggi.`)}>{idea}</button>)}
      </div>}
      <p className="bk-insert-help">Sigma terrà conto dei passaggi vicini, dei personaggi e dello stile. Potrai rivedere ogni parola.</p>
      {initialText.length > 12000 && <p role="alert">Questo paragrafo è molto lungo. Puoi modificarlo manualmente o dividerlo in passaggi più brevi prima di chiedere a Sigma.</p>}
      <div className="bk-insert-buttons"><button type="button" className="cs-secondary-button bk-insert-generate" disabled={generating || disabled || outdated || !description.trim() || initialText.length > 12000} onClick={generate}>
        {generating ? <LoaderCircle size={14} className="spin" /> : <Sparkles size={14} />}{generating ? 'Sigma sta scrivendo…' : value ? 'Genera un’altra proposta' : 'Genera proposta'}
      </button>{generating && <button type="button" className="cs-secondary-button" onClick={() => { controllerRef.current?.abort(); setGenerating(false); }}>Annulla richiesta</button>}</div>
    </div>}
    {error && <div className="bk-insert-error" role="alert"><AlertCircle size={16} /><span>{error}</span></div>}
    {generating && <div className="bk-insert-progress" role="status"><LoaderCircle size={19} className="spin" /><div><strong>Sigma sta preparando una proposta</strong><span>Il testo del libro resta al suo posto.</span></div></div>}
    {showText && <label>{method === 'sigma' ? 'Rileggi e modifica la proposta' : rewriting ? 'Il testo del paragrafo' : 'Il tuo nuovo paragrafo'}<BookTextInput autoFocus={method === 'manual'}
      className="bk-insert-prose" value={value} maxLength={200000} rows={4} disabled={generating || disabled}
      onChange={event => setValue(event.target.value)} placeholder="Scrivi il testo che vuoi aggiungere alla storia…" /></label>}
    {tooLong && <p role="alert">L’inserimento supererebbe il limite di 200.000 caratteri del capitolo.</p>}
    <div className="bk-insert-buttons bk-insert-footer">{showText && <button type="button" className="cs-secondary-button bk-insert-primary" disabled={generating || disabled || outdated || !value.trim() || !!tooLong}
      onClick={() => onInsert(compose(value), rewriting ? 'Revisione di un paragrafo durante la lettura' : method === 'sigma' ? 'Inserimento di un paragrafo proposto da Sigma e rivisto dall’autore' : 'Inserimento manuale di un paragrafo')}>{rewriting ? <PenLine size={14} /> : <Plus size={14} />}{rewriting ? 'Applica al paragrafo' : 'Aggiungi al capitolo'}<ArrowRight size={14} /></button>}
      <button type="button" className="cs-secondary-button" onClick={onCancel}>Annulla</button></div>
    <p className="bk-insert-footnote">Sei tu a decidere. Per conservare le modifiche, premi «Salva capitolo».</p>
    {method === 'sigma' && <details className="bk-insert-advanced"><summary>Opzioni avanzate</summary><label>Modello di scrittura<input value={model} maxLength={300} disabled={generating || disabled} onChange={event => setModel(event.target.value)} placeholder="Usa il modello configurato in Sigma" /></label></details>}
  </section>;
}
