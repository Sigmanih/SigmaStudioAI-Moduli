"""Dagli appunti ai riassunti, alla mappa dei concetti e alle risposte con le pagine."""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any, Dict, List

from .appunti import Generatore, _normale

PROMPT_CAPITOLO = """Dagli appunti qui sotto, presi sul capitolo «{capitolo}» del libro «{titolo}», scrivi il
riassunto del capitolo in italiano: un paragrafo di 120-200 parole, poi l'elenco delle 3-6 idee
principali con la pagina tra parentesi, nella forma "- idea (p. N)". Usa solo cio' che e' negli appunti.

APPUNTI:
{appunti}"""

PROMPT_LIBRO = """Questi sono i riassunti dei capitoli del libro «{titolo}». Scrivi in italiano:
1. un riassunto dell'intero libro, 250-400 parole;
2. la tesi o il filo conduttore, in due frasi;
3. i 5-8 concetti chiave, uno per riga.
Usa solo cio' che e' nei riassunti.

RIASSUNTI:
{riassunti}"""

PROMPT_DOMANDA = """Rispondi alla domanda usando SOLO i passaggi del libro «{titolo}» qui sotto. Dopo ogni
affermazione metti la pagina tra parentesi, come (p. 12). Se i passaggi non bastano, dillo.
Rispondi in italiano.

PASSAGGI:
{passaggi}

DOMANDA: {domanda}"""


def _righe_appunti(lista: List[Dict[str, Any]]) -> str:
    righe = []
    for a in lista:
        for p in a.get("punti", []):
            righe.append(f"- {p['testo']}" + (f" (p. {p['pagina']})" if p.get("pagina") else ""))
        for c in a.get("concetti", []):
            righe.append(f"- {c['nome']}: {c['definizione']}" + (f" (p. {c['pagina']})" if c.get("pagina") else ""))
        for c in a.get("citazioni", []):
            righe.append(f"- «{c['testo']}» (p. {c['pagina']})")
    return "\n".join(righe)


def riassunti_capitoli(libro: Dict[str, Any], appunti: List[Dict[str, Any]], genera: Generatore,
                       avanza=None) -> List[Dict[str, Any]]:
    per_capitolo: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for a in appunti:
        per_capitolo[a["capitoli"][0]].append(a)
    uscita = []
    for indice in sorted(per_capitolo):
        cap = libro["capitoli"][indice]
        testo = _righe_appunti(per_capitolo[indice])
        if not testo.strip():
            continue
        riassunto = genera(PROMPT_CAPITOLO.format(capitolo=cap["titolo"], titolo=libro["titolo"],
                                                  appunti=testo[:20000]), 900).strip()
        uscita.append({"capitolo": indice, "titolo": cap["titolo"], "da": cap["da"], "a": cap["a"],
                       "riassunto": riassunto})
        if avanza:
            avanza()
    return uscita


def riassunto_libro(libro: Dict[str, Any], capitoli: List[Dict[str, Any]], genera: Generatore) -> str:
    testo = "\n\n".join(f"## {c['titolo']} (pp. {c['da']}-{c['a']})\n{c['riassunto']}" for c in capitoli)
    return genera(PROMPT_LIBRO.format(titolo=libro["titolo"], riassunti=testo[:40000]), 1500).strip()


def mappa(libro: Dict[str, Any], appunti: List[Dict[str, Any]], massimo: int = 40) -> Dict[str, Any]:
    """I concetti piu' ricorrenti, con definizione, pagine e relazioni: grafo e mindmap Mermaid."""
    conteggio: Counter = Counter()
    schede: Dict[str, Dict[str, Any]] = {}
    capitoli_di: Dict[str, Counter] = defaultdict(Counter)
    for a in appunti:
        for c in a.get("concetti", []):
            chiave = _normale(c["nome"])
            if not chiave:
                continue
            conteggio[chiave] += 1
            scheda = schede.setdefault(chiave, {"nome": c["nome"], "definizione": c["definizione"], "pagine": []})
            if c.get("pagina") and c["pagina"] not in scheda["pagine"]:
                scheda["pagine"].append(c["pagina"])
            capitoli_di[chiave][a["capitoli"][0]] += 1
    scelti = [k for k, _ in conteggio.most_common(massimo)]
    nodi = [{"id": k, **schede[k], "peso": conteggio[k],
             "capitolo": capitoli_di[k].most_common(1)[0][0]} for k in scelti]
    archi, visti = [], set()
    for a in appunti:
        for r in a.get("relazioni", []):
            da, verso = _normale(r["da"]), _normale(r["a"])
            if da in schede and verso in schede and da in scelti and verso in scelti and (da, verso) not in visti:
                visti.add((da, verso))
                archi.append({"da": da, "a": verso, "tipo": r.get("tipo", "")})

    def etichetta(testo: str) -> str:
        # Mermaid non accetta parentesi e due punti nelle etichette di una mindmap.
        return re.sub(r"[()\[\]{}:;\"]", " ", testo).strip()[:60] or "?"

    righe = ["mindmap", f"  root(({etichetta(libro['titolo'])}))"]
    for indice, cap in enumerate(libro["capitoli"]):
        figli = [n for n in nodi if n["capitolo"] == indice]
        if not figli:
            continue
        righe.append(f"    {etichetta(cap['titolo'])}")
        for n in figli[:6]:
            righe.append(f"      {etichetta(n['nome'])}")
    return {"nodi": nodi, "archi": archi, "mermaid": "\n".join(righe)}


def _parole(testo: str) -> List[str]:
    return [p for p in re.findall(r"\w+", _normale(testo)) if len(p) > 2]


def passaggi_per(domanda: str, libro: Dict[str, Any], quanti: int = 6) -> List[Dict[str, Any]]:
    """Le pagine piu' pertinenti alla domanda, con un BM25 semplice: niente indice esterno."""
    pagine = [p for p in libro["pagine"] if p["testo"].strip()]
    documenti = [_parole(p["testo"]) for p in pagine]
    if not documenti:
        return []
    media = sum(len(d) for d in documenti) / len(documenti)
    df: Counter = Counter()
    for d in documenti:
        df.update(set(d))
    termini = set(_parole(domanda))
    punteggi = []
    for p, d in zip(pagine, documenti):
        tf = Counter(d)
        s = 0.0
        for t in termini:
            if not tf[t]:
                continue
            idf = math.log(1 + (len(documenti) - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * len(d) / max(media, 1)))
        if s > 0:
            punteggi.append((s, p))
    punteggi.sort(key=lambda x: -x[0])
    return [{"pagina": p["n"], "testo": p["testo"]} for _, p in punteggi[:quanti]]


def rispondi(domanda: str, libro: Dict[str, Any], genera: Generatore) -> Dict[str, Any]:
    fonti = passaggi_per(domanda, libro)
    if not fonti:
        return {"risposta": "Nel libro non ho trovato pagine che parlino di questo.", "fonti": []}
    passaggi = "\n\n".join(f"[p. {f['pagina']}]\n{f['testo'][:3500]}" for f in fonti)
    risposta = genera(PROMPT_DOMANDA.format(titolo=libro["titolo"], passaggi=passaggi, domanda=domanda), 1200)
    return {"risposta": risposta.strip(), "fonti": [f["pagina"] for f in fonti]}


def appunti_markdown(libro: Dict[str, Any], risultato: Dict[str, Any]) -> str:
    """Tutto in un file: si apre nel Developer Studio o in qualunque editor."""
    parti = [f"# {libro['titolo']}", "", "## Il libro in breve", risultato.get("riassunto", ""), ""]
    if risultato.get("mappa", {}).get("mermaid"):
        parti += ["## Mappa dei concetti", "```mermaid", risultato["mappa"]["mermaid"], "```", ""]
    per_capitolo = defaultdict(list)
    for a in risultato.get("appunti", []):
        per_capitolo[a["capitoli"][0]].append(a)
    riassunti = {c["capitolo"]: c for c in risultato.get("capitoli", [])}
    for indice, cap in enumerate(libro["capitoli"]):
        if indice not in per_capitolo:
            continue
        parti += [f"## {cap['titolo']} (pp. {cap['da']}-{cap['a']})", ""]
        if indice in riassunti:
            parti += [riassunti[indice]["riassunto"], ""]
        parti += ["### Appunti", _righe_appunti(per_capitolo[indice]), ""]
        domande = [d for a in per_capitolo[indice] for d in a.get("domande", [])]
        if domande:
            parti += ["### Domande aperte"] + [f"- {d}" for d in domande] + [""]
    if risultato.get("mappa", {}).get("nodi"):
        parti += ["## Glossario"]
        for n in sorted(risultato["mappa"]["nodi"], key=lambda n: n["nome"].lower()):
            pagine = ", ".join(str(p) for p in sorted(n["pagine"])[:8])
            parti.append(f"- **{n['nome']}**: {n['definizione']}" + (f" (pp. {pagine})" if pagine else ""))
    return "\n".join(parti) + "\n"
