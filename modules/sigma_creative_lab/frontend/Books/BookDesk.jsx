import React, { useState, useEffect, useCallback } from 'react';
import { Users, Clock3, Clapperboard, Sparkles, Network, Search, GitCompare, ListChecks, Plus, Save, Play, Square, History } from 'lucide-react';
import { bookRequest as request } from './bookApi';

const TABS = [
  ['characters', 'Personaggi', Users], ['timeline', 'Cronologia', Clock3], ['scenes', 'Scene', Clapperboard],
  ['promises', 'Promesse', Sparkles], ['relationships', 'Relazioni', Network],
  ['search', 'Ricerca', Search], ['versions', 'Revisioni', GitCompare], ['checks', 'Libro intero', ListChecks],
];
const FIELDS = {
  characters: [['name', 'Nome'], ['introduced_chapter', 'Introduzione nel capitolo', 'number'], ['desire', 'Desiderio', 'long'], ['fear', 'Timore', 'long'], ['contradiction', 'Contraddizione', 'long'], ['voice', 'Voce e linguaggio', 'long'], ['appearance', 'Fisicità', 'long'], ['history', 'Storia personale', 'long'], ['arc', 'Arco del personaggio', 'long']],
  timeline: [['title', 'Evento'], ['chapter', 'Compare nel capitolo', 'number'], ['order', 'Ordine nel capitolo', 'number'], ['time_label', 'Quando avviene'], ['location', 'Luogo'], ['start_day', 'Giorno relativo, se noto', 'number'], ['duration_days', 'Durata in giorni, se nota', 'number'], ['characters', 'Personaggi presenti', 'people'], ['causes', 'Eventi da cui dipende · identificativi, uno per riga', 'lines'], ['consequences', 'Conseguenze · una per riga', 'lines']],
  scenes: [['title', 'Scena'], ['chapter', 'Capitolo', 'number'], ['order', 'Ordine', 'number'], ['pov', 'Punto di vista', 'person'], ['location', 'Luogo'], ['time_label', 'Quando'], ['characters', 'Presenti', 'people'], ['goal', 'Desiderio in azione', 'long'], ['obstacle', 'Ostacolo', 'long'], ['turn', 'Svolta', 'long'], ['consequence', 'Conseguenza', 'long'], ['emotional_function', 'Funzione emotiva', 'long'], ['relationship_change', 'Cambiamento della relazione', 'long'], ['explains', 'Cosa deve capire il lettore · una voce per riga', 'lines']],
  promises: [['title', 'Promessa o indizio'], ['chapter', 'Introdotta nel capitolo', 'number'], ['setup', 'Come viene introdotta', 'long'], ['state', 'Stato', 'promise'], ['payoff_chapter', 'Risoluzione prevista nel capitolo', 'number'], ['reader_knows', 'Cosa sa il lettore', 'long'], ['resolution', 'Risoluzione o motivo dell’abbandono', 'long']],
  relationships: [['source', 'Da', 'person'], ['target', 'A', 'person'], ['chapter', 'Introduzione nel capitolo', 'number'], ['description', 'Relazione e tensione', 'long']],
};
const FULL = { structure: 'Struttura e raccordi', arcs: 'Archi dei personaggi', rhythm: 'Ritmo e varietà', payoffs: 'Promesse e risoluzioni', ending: 'Finale e conseguenze' };
const lines = value => String(value || '').split('\n');
function tidy(value) {
  if (Array.isArray(value)) return value.every(item => typeof item === 'string') ? value.map(item => item.trim()).filter(Boolean) : value.map(tidy);
  if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, tidy(item)]));
  return value;
}

function Field({ field, data, change, people }) {
  const [key, label, type] = field;
  const value = data[key];
  let input;
  if (type === 'person' || type === 'people') input = <select multiple={type === 'people'} value={value || (type === 'people' ? [] : '')} onChange={event => change(key, type === 'people' ? Array.from(event.target.selectedOptions, option => option.value) : event.target.value)}>
    {type === 'person' && <option value="">Scegli un personaggio</option>}{people.map(person => <option key={person.id} value={person.id}>{person.data.name}</option>)}
  </select>;
  else if (type === 'promise') input = <select value={value || 'open'} onChange={event => change(key, event.target.value)}><option value="open">Aperta</option><option value="developing">In sviluppo</option><option value="resolved">Risolta nel testo</option><option value="abandoned">Abbandonata consapevolmente</option></select>;
  else if (type === 'long' || type === 'lines') input = <textarea rows={3} value={type === 'lines' ? (value || []).join('\n') : value || ''} onChange={event => change(key, type === 'lines' ? lines(event.target.value) : event.target.value)} />;
  else input = <input type={type === 'number' ? 'number' : 'text'} min={0} value={value ?? ''} onChange={event => change(key, type === 'number' ? event.target.value === '' ? undefined : Number(event.target.value) : event.target.value)} />;
  return <label className="bk-desk-field"><span>{label}</span>{input}</label>;
}

export default function BookDesk({ bookId, book, chapterNumber, refreshToken, onChanged, onRead, onChapterChange }) {
  const [tab, setTab] = useState('characters');
  const [records, setRecords] = useState([]);
  const [people, setPeople] = useState([]);
  const [revision, setRevision] = useState(0);
  const [more, setMore] = useState(null);
  const [reload, setReload] = useState(0);
  const [selected, setSelected] = useState(null);
  const [draft, setDraft] = useState(null);
  const [recordStatus, setRecordStatus] = useState('proposed');
  const [editRevision, setEditRevision] = useState(0);
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState([]);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState([]);
  const [searchMore, setSearchMore] = useState(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [versions, setVersions] = useState([]);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('0');
  const [comparison, setComparison] = useState(null);
  const [audit, setAudit] = useState(null);
  const [whole, setWhole] = useState(null);
  const [runJobs, setRunJobs] = useState([]);
  const [runRefresh, setRunRefresh] = useState(0);
  const [steps, setSteps] = useState(12);
  const [seconds, setSeconds] = useState(1800);
  const [model, setModel] = useState('');
  const [ordering, setOrdering] = useState('narrative');

  useEffect(() => { setSelected(null); setDraft(null); setHistory([]); setError(''); }, [bookId, tab]);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      const allPeople = [];
      let offset = 0;
      let data;
      do {
        data = await request(`/dossier?book_id=${bookId}&kind=characters&offset=${offset}`, undefined, controller.signal);
        allPeople.push(...data.records);
        offset = data.next_offset;
      } while (data.has_more);
      if (!controller.signal.aborted) setPeople(allPeople.filter(item => item.status !== 'archived'));
      if (FIELDS[tab]) {
        const cards = await request(`/dossier?book_id=${bookId}&kind=${tab}&ordering=${ordering}`, undefined, controller.signal);
        if (!controller.signal.aborted) { setRecords(cards.records); setRevision(cards.revision); setMore(cards.next_offset); }
      } else if (tab === 'versions') {
        const data = await request(`/versions?book_id=${bookId}&chapter=${chapterNumber}`, undefined, controller.signal);
        if (!controller.signal.aborted) { setVersions(data.versions); setFrom(String(data.versions[1]?.id || data.versions[0]?.id || '')); setTo('0'); setComparison(null); }
      } else if (tab === 'checks') {
        const [checked, status] = await Promise.all([request(`/audit?book_id=${bookId}`, undefined, controller.signal), request(`/whole-status?book_id=${bookId}`, undefined, controller.signal)]);
        if (!controller.signal.aborted) { setAudit(checked); setWhole(status); }
      }
    }
    load().catch(e => { if (e.name !== 'AbortError') setError(e.message); });
    return () => controller.abort();
  }, [bookId, tab, chapterNumber, refreshToken, reload, ordering]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    let polling = false;
    let previous = '';
    async function poll() {
      if (polling) return;
      polling = true;
      try {
        const data = await request(`/jobs?book_id=${bookId}`, undefined, controller.signal);
        if (!active) return;
        setRunJobs(data.jobs);
        const state = data.jobs[0]?.status || '';
        if (previous && state !== previous && ['done', 'error', 'cancelled', 'interrupted'].includes(state)) onChanged();
        previous = state;
      } catch (e) { if (e.name !== 'AbortError') setError(e.message); }
      finally { polling = false; }
    }
    poll();
    const timer = setInterval(poll, 1800);
    return () => { active = false; clearInterval(timer); controller.abort(); };
  }, [bookId, runRefresh, onChanged]);

  const change = (key, value) => setDraft(previous => ({ ...previous, [key]: value }));
  const open = record => {
    setSelected(record); setDraft(record.data); setRecordStatus(record.status);
    setEditRevision(revision); setReason(''); setHistory([]); setError('');
  };
  const newCard = () => {
    setSelected(null); setDraft(tab === 'characters' ? { states: [] } : { chapter: chapterNumber, order: 1 });
    setRecordStatus('proposed'); setEditRevision(revision); setReason(''); setHistory([]);
  };
  const mutate = useCallback(async (path, body) => {
    setBusy(true); setError('');
    try { return await request(path, body); }
    catch (e) { setError(e.message); return null; }
    finally { setBusy(false); }
  }, []);
  const save = async event => {
    event.preventDefault();
    const result = await mutate('/card', { book_id: bookId, kind: tab, record_id: selected?.id || '', data: tidy(draft),
      status: recordStatus, expected_revision: editRevision, expected_sha256: selected?.sha256 || '', reason });
    if (result) { setDraft(null); setSelected(null); setReload(value => value + 1); onChanged(); }
  };
  const loadMore = async () => {
    setBusy(true);
    try {
      const data = await request(`/dossier?book_id=${bookId}&kind=${tab}&offset=${more}&ordering=${ordering}`);
      if (data.revision !== revision) throw new Error('Il dossier è cambiato. Aggiorna prima di continuare.');
      setRecords(previous => [...previous, ...data.records]); setMore(data.next_offset);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  const search = async (offset = 0) => {
    setBusy(true); setError('');
    const term = offset ? searchTerm : query;
    try {
      const data = await request(`/search?book_id=${bookId}&query=${encodeURIComponent(term)}&offset=${offset}`);
      setResults(previous => offset ? [...previous, ...data.results] : data.results);
      setSearchTerm(term); setSearchMore(data.next_offset);
      if (data.partial) setError('Ricerca parziale per limite di tempo: restringi il termine.');
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  const compare = async (offset = 0) => {
    setBusy(true); setError('');
    try {
      const data = await request(`/diff?book_id=${bookId}&chapter=${chapterNumber}&from_version=${from}&to_version=${to}&offset=${offset}&limit=100`);
      setComparison(previous => offset ? { ...data, changes: [...previous.changes, ...data.changes] } : data);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  const currentJob = runJobs.find(job => ['queued', 'running'].includes(job.status));
  const updateArray = (field, index, key, value) => change(field, (draft[field] || []).map((item, i) => i === index ? { ...item, [key]: value } : item));

  return <section className="bk-desk" aria-label="Strumenti dello scrittore">
    <div className="bk-run-controls">
      <label>Capitolo di riferimento<select value={chapterNumber} onChange={event => onChapterChange(Number(event.target.value))}>{(book.outline.length ? book.outline : book.chapters).map(item => <option key={item.number} value={item.number}>{item.number} · {item.title}</option>)}</select></label>
      <label>Passaggi<select value={steps} onChange={event => setSteps(Number(event.target.value))}><option value={12}>12</option><option value={48}>48</option><option value={256}>Fino a 256</option></select></label>
      <label>Tempo massimo<select value={seconds} onChange={event => setSeconds(Number(event.target.value))}><option value={600}>10 minuti</option><option value={1800}>30 minuti</option><option value={7200}>2 ore</option></select></label>
      <label>Modello<input value={model} onChange={event => setModel(event.target.value)} placeholder="Scelta dei ruoli" maxLength={300} /></label>
      <button className="cs-secondary-button" disabled={busy || !!currentJob} onClick={async () => { const result = await mutate('/run', { book_id: bookId, max_steps: steps, max_seconds: seconds, model }); if (result) { setRunJobs(previous => [result.job, ...previous]); setRunRefresh(value => value + 1); } }}><Play size={15} />Avvia o riprendi ciclo</button>
      {currentJob && <button className="cs-secondary-button" disabled={busy || currentJob.cancel_requested} onClick={async () => { await mutate('/stop', { book_id: bookId, job_id: currentJob.id }); setRunRefresh(value => value + 1); }}><Square size={15} />Interrompi</button>}
      {runJobs[0] && <p className="bk-meta" role="status">{runJobs[0].message} {runJobs[0].status === 'done' && (runJobs[0].result?.book_complete ? 'Libro completato e revisionato.' : 'Sessione conclusa; restano passaggi nel libro.')}{runJobs[0].error && ` · ${runJobs[0].error}`}</p>}
    </div>
    <nav className="bk-desk-tabs" aria-label="Dossier e consultazione">{TABS.map(([id, label, Icon]) => <button key={id} className="cs-choice" aria-pressed={tab === id} onClick={() => setTab(id)}><Icon size={15} />{label}</button>)}</nav>
    {error && <div className="bk-notice" role="alert">{error}</div>}
    {FIELDS[tab] && <div className="bk-dossier-grid"><aside className="bk-card-list">
      {tab === 'timeline' && <label className="bk-desk-field">Ordine degli eventi<select value={ordering} onChange={event => setOrdering(event.target.value)}><option value="narrative">Ordine di lettura</option><option value="chronological">Giorni noti, poi eventi senza data</option></select></label>}
      <button className="cs-secondary-button" disabled={busy} onClick={newCard}><Plus size={15} />Nuova scheda</button>
      {records.map(record => <button key={record.id} className="bk-card-link" aria-pressed={selected?.id === record.id} onClick={() => open(record)}><strong>{record.data.name || record.data.title || record.data.description}</strong><span>{record.data.chapter ? `Capitolo ${record.data.chapter} · ` : ''}{record.status === 'confirmed' ? 'Stabilita' : record.status === 'archived' ? 'Archiviata' : 'Proposta'}</span><small>{record.id}</small></button>)}
      {!records.length && <p className="bk-meta">Nessuna scheda di questo tipo.</p>}{more !== null && <button className="cs-secondary-button" disabled={busy} onClick={loadMore}>Altre schede</button>}
    </aside><div className="bk-card-editor">
      {!draft && <p className="bk-empty">Apri una scheda per consultarla o modificarla. Le versioni precedenti vengono conservate.</p>}
      {draft && <form onSubmit={save}>
        <div className="bk-form-grid">{FIELDS[tab].map(field => <Field key={field[0]} field={field} data={draft} change={change} people={people} />)}
          <label className="bk-desk-field">Stato<select value={recordStatus} onChange={event => setRecordStatus(event.target.value)}><option value="proposed">Proposta</option><option value="confirmed">Stabilita</option><option value="archived">Archiviata</option></select></label>
          <Field field={['basis', 'Fondamento nel testo o decisione autoriale', 'long']} data={draft} change={change} people={people} />
        </div>
        {['characters', 'relationships'].includes(tab) && <section className="bk-form-section"><h3>Evoluzione nel tempo</h3><p className="bk-meta">Lo stato vale dopo il capitolo e la scena indicati. Capitolo 0 significa prima dell’inizio.</p>
          {(draft.states || []).map((state, index) => <fieldset key={index}><legend>Stato {index + 1}</legend><div className="bk-form-grid">
            {[['chapter', 'Dopo capitolo', 'number'], ['scene_order', 'Dopo scena · 0 per fine capitolo', 'number'], ['knowledge', 'Nuove conoscenze · una per riga', 'lines'], ['forgotten', 'Conoscenze superate o dimenticate · una per riga', 'lines'], ['emotional_state', 'Stato emotivo', 'long'], ['goal', 'Obiettivo attuale', 'long'], ['changes', 'Cosa è cambiato', 'long']].map(field => <Field key={field[0]} field={field} data={state} change={(key, value) => updateArray('states', index, key, value)} people={people} />)}
          </div><button type="button" className="cs-text-button" onClick={() => change('states', draft.states.filter((_, i) => i !== index))}>Rimuovi questo stato dalla scheda</button></fieldset>)}
          <button type="button" className="cs-secondary-button" onClick={() => change('states', [...(draft.states || []), { chapter: chapterNumber, scene_order: 0, knowledge: [] }])}>Aggiungi stato</button>
        </section>}
        <section className="bk-form-section"><h3>Riferimenti al manoscritto</h3>{(draft.evidence || []).map((source, index) => <fieldset key={index}><div className="bk-form-grid"><Field field={['chapter', 'Capitolo', 'number']} data={source} change={(key, value) => updateArray('evidence', index, key, value)} people={people} /><Field field={['quote', 'Citazione esatta', 'long']} data={source} change={(key, value) => updateArray('evidence', index, key, value)} people={people} /></div><button type="button" className="cs-text-button" onClick={() => change('evidence', draft.evidence.filter((_, i) => i !== index))}>Rimuovi riferimento</button></fieldset>)}
          <button type="button" className="cs-secondary-button" onClick={() => change('evidence', [...(draft.evidence || []), { chapter: chapterNumber, quote: '' }])}>Aggiungi citazione</button>
        </section>
        <label className="bk-desk-field">Motivo della modifica<textarea value={reason} onChange={event => setReason(event.target.value)} required rows={2} maxLength={1500} /></label>
        <div className="bk-import-actions"><button className="cs-secondary-button" disabled={busy || !reason.trim()}><Save size={15} />Salva nuova revisione</button>{selected && <button type="button" className="cs-secondary-button" disabled={busy} onClick={async () => { try { const data = await request(`/card-versions?book_id=${bookId}&kind=${tab}&record_id=${selected.id}`); setHistory(data.versions); } catch (e) { setError(e.message); } }}><History size={15} />Storico</button>}</div>
        {history.map(version => <button type="button" className="bk-card-link" key={version.version} onClick={async () => { try { const data = await request(`/card-versions?book_id=${bookId}&kind=${tab}&record_id=${selected.id}&version=${version.version}`); setDraft(data.record.data); setRecordStatus(data.record.status); setReason(`Ripresa della versione ${version.version}`); } catch (e) { setError(e.message); } }}>Versione {version.version} · {version.reason}<small>Carica come proposta di nuova revisione</small></button>)}
      </form>}
    </div></div>}
    {tab === 'search' && <div className="bk-desk-content"><form className="bk-search-form" onSubmit={event => { event.preventDefault(); search(); }}><label className="bk-desk-field">Cerca nel manoscritto e nel dossier<input value={query} onChange={event => setQuery(event.target.value)} maxLength={200} required /></label><button className="cs-secondary-button" disabled={busy || !query.trim()}><Search size={15} />Cerca</button></form>
      {results.map((result, index) => <button className="bk-search-result" key={index} onClick={() => result.kind === 'chapter' ? onRead(result.chapter, result.quote) : setTab(result.kind)}><small>{result.kind === 'chapter' ? `Capitolo ${result.chapter}` : `${TABS.find(([id]) => id === result.kind)?.[1]} · ${result.source_id}`}</small><p>{result.excerpt}</p></button>)}{searchMore !== null && <button className="cs-secondary-button" disabled={busy} onClick={() => search(searchMore)}>Altri risultati</button>}
    </div>}
    {tab === 'versions' && <div className="bk-desk-content"><h2>Confronto · capitolo {chapterNumber}</h2><div className="bk-run-controls"><label>Prima<select value={from} onChange={event => { setFrom(event.target.value); setComparison(null); }}>{versions.map(version => <option key={version.id} value={version.id}>v{version.id} · {version.reason}</option>)}</select></label><label>Dopo<select value={to} onChange={event => { setTo(event.target.value); setComparison(null); }}><option value="0">Testo corrente</option>{versions.map(version => <option key={version.id} value={version.id}>v{version.id} · {version.reason}</option>)}</select></label><button className="cs-secondary-button" disabled={busy || !from} onClick={() => compare()}>Confronta</button>
      {comparison && to === '0' && <button className="cs-secondary-button" disabled={busy || comparison.before_sha256 === comparison.after_sha256} onClick={async () => { const result = await mutate('/restore', { book_id: bookId, chapter: chapterNumber, version: Number(from), expected_sha256: comparison.after_sha256, expected_revision: book.revision }); if (result) { setReload(value => value + 1); onChanged(); } }}>Ripristina come nuova versione</button>}</div>
      {comparison && <><div className="bk-diff-head"><span>Prima</span><span>Dopo</span></div>{comparison.changes.map((row, i) => <div key={i} className={`bk-diff-row is-${row.kind}`}><pre><small>{row.before_line}</small>{row.before}</pre><pre><small>{row.after_line}</small>{row.after}</pre>{row.line_truncated && <p>Riga abbreviata: leggere la versione per il testo completo.</p>}</div>)}{!comparison.changes.length && <p>Nessuna differenza nella prosa.</p>}{Object.entries(comparison.metadata_changes).map(([field, value]) => <section key={field}><h3>{field === 'title' ? 'Titolo' : 'Riepilogo'}</h3><div className="bk-diff-row"><pre>{value.before}</pre><pre>{value.after}</pre></div></section>)}{comparison.has_more && <button className="cs-secondary-button" disabled={busy} onClick={() => compare(comparison.next_offset)}>Altre differenze</button>}</>}
    </div>}
    {tab === 'checks' && <div className="bk-desk-content"><h2>Revisione del libro intero</h2><p className="bk-meta">Struttura, personaggi, ritmo, promesse e finale richiedono una lettura complessiva della stessa versione.</p>{Object.entries(FULL).map(([key, label]) => <section className="bk-review" key={key}><h3>{label}</h3><span>{whole?.reviews[key] ? whole.reviews[key].verdict === 'pass' ? 'Revisione registrata' : 'Da correggere' : 'Da leggere e valutare'}</span>{whole?.reviews[key] && <p>{whole.reviews[key].reason}</p>}</section>)}
      <h2>Coerenza del dossier</h2>{audit && <p>{audit.records_checked} schede · {audit.errors} problemi · {audit.warnings} avvisi{audit.partial ? ' · controllo parziale' : ''}</p>}{audit?.issues.map((issue, i) => <button className="bk-search-result" key={i} onClick={() => setTab(issue.kind)}><small>{issue.record_id} · {issue.severity === 'error' ? 'Da correggere' : 'Da ricontrollare'}</small><p>{issue.message}</p></button>)}{audit?.omitted_issues > 0 && <p>Altri {audit.omitted_issues} problemi non visualizzati.</p>}
    </div>}
  </section>;
}
