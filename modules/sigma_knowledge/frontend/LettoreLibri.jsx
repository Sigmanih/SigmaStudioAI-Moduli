// LettoreLibri — legge libri e PDF a blocchi: appunti con le pagine, riassunti, mappa, domande.
import React, { useCallback, useEffect, useRef, useState } from 'react';
import mermaid from 'mermaid';
import { BookOpen, Upload, Trash2, RotateCcw, Square, Send, FileText } from 'lucide-react';

mermaid.initialize({ startOnLoad: false, theme: 'neutral', securityLevel: 'strict' });

const FASI_ATTIVE = ['in coda', 'estrazione del testo', 'appunti', 'riassunti dei capitoli', 'riassunto del libro'];
// La fase dell'OCR porta con se' quante pagine aspettano il modello di visione.
const attiva = fase => FASI_ATTIVE.includes(fase) || String(fase || '').startsWith('OCR');

function descriviOcr(ocr) {
  if (!ocr?.pagine) return '';
  if (ocr.mancante) return ` · ${ocr.pagine} pagine scansionate non lette: manca Tesseract`;
  const parti = [];
  if (ocr.visione) parti.push(`${ocr.visione} lette dal modello di visione`);
  if (ocr.incerte) parti.push(`${ocr.incerte} incerte`);
  return ` · ${ocr.pagine} pagine da OCR${parti.length ? ` (${parti.join(', ')})` : ''}`;
}

function durata(secondi) {
  if (!secondi) return '';
  if (secondi < 90) return `~${Math.round(secondi)} s`;
  return `~${Math.round(secondi / 60)} min`;
}

function leggiComeBase64(file) {
  return new Promise((risolvi, rifiuta) => {
    const lettore = new FileReader();
    lettore.onload = () => risolvi(String(lettore.result));
    lettore.onerror = () => rifiuta(lettore.error);
    lettore.readAsDataURL(file);
  });
}

function Pag({ n }) {
  return n ? <span className="lt-pag">p. {n}</span> : null;
}

function Mappa({ codice }) {
  const contenitore = useRef(null);
  useEffect(() => {
    let annullato = false;
    if (!codice || !contenitore.current) return undefined;
    mermaid.render(`lt-mappa-${Date.now()}`, codice)
      .then(({ svg }) => { if (!annullato && contenitore.current) contenitore.current.innerHTML = svg; })
      .catch(() => { if (!annullato && contenitore.current) contenitore.current.textContent = 'Mappa non disegnabile.'; });
    return () => { annullato = true; };
  }, [codice]);
  return <div className="lt-mappa" ref={contenitore} />;
}

export default function LettoreLibri() {
  const [libri, setLibri] = useState([]);
  const [scelto, setScelto] = useState(null);
  const [dettaglio, setDettaglio] = useState(null);
  const [scheda, setScheda] = useState('riassunto');
  const [percorso, setPercorso] = useState('');
  const [errore, setErrore] = useState('');
  const [invio, setInvio] = useState(false);
  const [domanda, setDomanda] = useState('');
  const [risposte, setRisposte] = useState([]);
  const [pensa, setPensa] = useState(false);
  const fileRef = useRef(null);

  const aggiorna = useCallback(async () => {
    try {
      const r = await fetch('/api/lettore/libri');
      if (r.ok) setLibri((await r.json()).libri || []);
    } catch { /* lo Studio si sta riavviando: si riprova al giro dopo */ }
  }, []);

  const caricaDettaglio = useCallback(async (id) => {
    if (!id) return;
    try {
      const r = await fetch(`/api/lettore/libri/${id}`);
      if (r.ok) setDettaglio(await r.json());
    } catch { /* idem */ }
  }, []);

  useEffect(() => { aggiorna(); }, [aggiorna]);

  // Mentre un libro si legge, l'elenco e il dettaglio si aggiornano da soli.
  const inCorso = libri.some(l => attiva(l.fase));
  useEffect(() => {
    if (!inCorso) return undefined;
    const timer = setInterval(() => { aggiorna(); if (scelto) caricaDettaglio(scelto); }, 3000);
    return () => clearInterval(timer);
  }, [inCorso, scelto, aggiorna, caricaDettaglio]);

  useEffect(() => { setRisposte([]); caricaDettaglio(scelto); }, [scelto, caricaDettaglio]);

  const invia = async (corpo) => {
    setInvio(true); setErrore('');
    try {
      const r = await fetch('/api/lettore/libri', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(corpo),
      });
      const dati = await r.json();
      if (!r.ok) throw new Error(dati.detail || 'Caricamento non riuscito');
      setScelto(dati.id); setPercorso('');
      await aggiorna();
    } catch (e) {
      setErrore(e.message);
    } finally {
      setInvio(false);
    }
  };

  const daFile = async (evento) => {
    const file = evento.target.files?.[0];
    evento.target.value = '';
    if (!file) return;
    // Il limite delle richieste e' 64 MB: oltre, si passa il percorso del file.
    if (file.size > 45 * 1024 * 1024) {
      setErrore('File oltre 45 MB: copialo in data/ o works/ e indica il percorso.');
      return;
    }
    invia({ nome_file: file.name, dati: await leggiComeBase64(file) });
  };

  const azione = async (metodo, url) => {
    await fetch(url, { method: metodo });
    await aggiorna();
    caricaDettaglio(scelto);
  };

  const elimina = async (libro) => {
    if (!window.confirm(`Eliminare «${libro.titolo || libro.nome_file}» con i suoi appunti? Non si puo' annullare.`)) return;
    await fetch(`/api/lettore/libri/${libro.id}`, { method: 'DELETE' });
    if (scelto === libro.id) { setScelto(null); setDettaglio(null); }
    aggiorna();
  };

  const chiedi = async () => {
    const testo = domanda.trim();
    if (!testo || !scelto) return;
    setPensa(true);
    try {
      const r = await fetch(`/api/lettore/libri/${scelto}/domanda`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ domanda: testo }),
      });
      const dati = await r.json();
      setRisposte(prev => [{ domanda: testo, ...(r.ok ? dati : { risposta: dati.detail || 'Errore', fonti: [] }) }, ...prev]);
      setDomanda('');
    } finally {
      setPensa(false);
    }
  };

  const stato = dettaglio?.stato;
  const ris = dettaglio?.risultato;
  const capitoliRiassunti = Object.fromEntries((ris?.capitoli || []).map(c => [c.capitolo, c]));
  const appuntiPerCapitolo = {};
  (ris?.appunti || []).forEach(a => { (appuntiPerCapitolo[a.capitoli[0]] ||= []).push(a); });

  return (
    <div className="lt-root">
      <aside className="lt-side">
        <div className="lt-carica">
          <button onClick={() => fileRef.current?.click()} disabled={invio}>
            <Upload size={14} /> Carica PDF, EPUB, TXT o MD
          </button>
          <input ref={fileRef} type="file" accept=".pdf,.epub,.txt,.md" hidden onChange={daFile} />
          <input type="text" placeholder="…oppure percorso in data/ o works/" value={percorso}
                 onChange={e => setPercorso(e.target.value)}
                 onKeyDown={e => { if (e.key === 'Enter' && percorso.trim()) invia({ nome_file: percorso.split(/[\\/]/).pop(), percorso: percorso.trim() }); }} />
          {errore && <div className="lt-errore">{errore}</div>}
        </div>
        {libri.length === 0 && <div className="lt-vuoto">Nessun libro ancora.</div>}
        {libri.map(l => {
          const quota = l.totale ? Math.min(100, Math.round((l.fatti || 0) / l.totale * 100)) : 0;
          return (
            <div key={l.id} className={`lt-libro${scelto === l.id ? ' attivo' : ''}`} onClick={() => setScelto(l.id)}>
              <div className="lt-libro-titolo"><BookOpen size={12} /> {l.titolo || l.nome_file}</div>
              <div className="lt-libro-fase">
                {l.fase}{l.pagine ? ` · ${l.pagine} pagine` : ''}{attiva(l.fase) && l.secondi_restanti ? ` · ${durata(l.secondi_restanti)}` : ''}
              </div>
              {attiva(l.fase) && <div className="lt-barra"><div style={{ width: `${quota}%` }} /></div>}
            </div>
          );
        })}
      </aside>

      <main className="lt-main">
        {!stato && <div className="lt-vuoto">Carica un libro o sceglilo dall'elenco: sigma lo legge a blocchi e ne ricava appunti con le pagine, riassunti e una mappa dei concetti.</div>}
        {stato && (
          <>
            <h2 style={{ margin: '0 0 4px' }}>{stato.titolo || stato.nome_file}</h2>
            <div className="lt-avviso">
              {stato.fase}{stato.pagine ? ` · ${stato.pagine} pagine, ${stato.capitoli} capitoli` : ''}
              {descriviOcr(stato.ocr)}
              {ris ? ` · ${ris.citazioni_scartate} citazioni scartate perche' non trovate nella pagina indicata` : ''}
              {ris?.blocchi_senza_appunti ? ` · ${ris.blocchi_senza_appunti} blocchi senza appunti` : ''}
            </div>
            {stato.errore && <div className="lt-errore">{stato.errore}</div>}
            <div className="lt-schede">
              {['riassunto', 'capitoli', 'mappa', 'glossario', 'domande'].map(s => (
                <button key={s} className={scheda === s ? 'attiva' : ''} onClick={() => setScheda(s)} disabled={!ris && s !== 'domande'}>{s}</button>
              ))}
              {attiva(stato.fase) && <button onClick={() => azione('POST', `/api/lettore/libri/${stato.id}/annulla`)}><Square size={13} /> Ferma</button>}
              {['interrotto', 'annullato', 'errore'].includes(stato.fase) && <button onClick={() => azione('POST', `/api/lettore/libri/${stato.id}/riprendi`)}><RotateCcw size={13} /> Riprendi</button>}
              {dettaglio?.appunti_md && <button onClick={() => window.open(`/api/lettore/libri/${stato.id}/appunti.md`, '_blank')}><FileText size={13} /> Appunti .md</button>}
              <button onClick={() => elimina(stato)}><Trash2 size={13} /> Elimina</button>
            </div>

            {scheda === 'riassunto' && ris && <div className="lt-testo">{ris.riassunto}</div>}

            {scheda === 'capitoli' && ris && Object.keys(appuntiPerCapitolo).map(indice => {
              const lista = appuntiPerCapitolo[indice];
              const riass = capitoliRiassunti[indice];
              return (
                <div key={indice} className="lt-capitolo">
                  <h3>{riass?.titolo || `Capitolo ${Number(indice) + 1}`}<span className="lt-pagine">{riass ? `pp. ${riass.da}-${riass.a}` : ''}</span></h3>
                  {riass && <div className="lt-testo" style={{ marginBottom: 10 }}>{riass.riassunto}</div>}
                  {lista.flatMap(a => a.punti).map((p, i) => <div key={`p${i}`} className="lt-voce">• {p.testo}<Pag n={p.pagina} /></div>)}
                  {lista.flatMap(a => a.citazioni).map((c, i) => <div key={`c${i}`} className="lt-voce lt-citazione">«{c.testo}»<Pag n={c.pagina} /></div>)}
                  {lista.flatMap(a => a.domande).map((d, i) => <div key={`d${i}`} className="lt-voce">? {d}</div>)}
                </div>
              );
            })}

            {scheda === 'mappa' && ris?.mappa?.mermaid && <Mappa codice={ris.mappa.mermaid} />}

            {scheda === 'glossario' && ris && (
              <dl className="lt-glossario">
                {[...(ris.mappa?.nodi || [])].sort((a, b) => a.nome.localeCompare(b.nome)).map(n => (
                  <React.Fragment key={n.id}>
                    <dt>{n.nome}{n.pagine.slice(0, 6).map(p => <Pag key={p} n={p} />)}</dt>
                    <dd>{n.definizione}</dd>
                  </React.Fragment>
                ))}
              </dl>
            )}

            {scheda === 'domande' && (
              <>
                <div className="lt-domanda">
                  <textarea placeholder="Chiedi qualcosa sul libro: la risposta cita le pagine" value={domanda}
                            onChange={e => setDomanda(e.target.value)}
                            onKeyDown={e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) chiedi(); }} />
                  <button onClick={chiedi} disabled={pensa || !domanda.trim()}><Send size={14} /> {pensa ? '…' : 'Chiedi'}</button>
                </div>
                {risposte.map((r, i) => (
                  <div key={i} className="lt-risposta">
                    <div style={{ fontWeight: 700, marginBottom: 6 }}>{r.domanda}</div>
                    <div className="lt-testo">{r.risposta}</div>
                    {r.fonti?.length > 0 && <div className="lt-avviso">Pagine consultate: {r.fonti.join(', ')}</div>}
                  </div>
                ))}
              </>
            )}
          </>
        )}
      </main>
    </div>
  );
}
