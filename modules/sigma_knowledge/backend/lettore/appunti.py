"""Gli appunti di un blocco, e il controllo che le citazioni stiano davvero dove dicono."""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional

from core.logger import get_logger

log = get_logger(__name__)

#: genera(prompt, max_tokens) -> testo. Il motore vero lo da' lavori.genera_con_motore;
#: i test ne passano uno finto, cosi' tutto il percorso si prova senza modello.
Generatore = Callable[[str, int], str]

PROMPT_APPUNTI = """Stai leggendo il libro «{titolo}», capitolo «{capitolo}». Il testo e' diviso in pagine,
ognuna preceduta da [p. N].

Prendi appunti come uno studente attento. Rispondi SOLO con un oggetto JSON, in italiano:
{{
  "punti": [{{"testo": "idea o fatto importante, in una frase", "pagina": N}}],
  "concetti": [{{"nome": "termine o personaggio", "definizione": "cos'e' secondo il testo", "pagina": N}}],
  "relazioni": [{{"da": "concetto", "a": "concetto", "tipo": "causa, parte di, si oppone a, ..."}}],
  "citazioni": [{{"testo": "frase copiata ESATTAMENTE dal testo, max 30 parole", "pagina": N}}],
  "domande": ["questione che il testo lascia aperta"]
}}
Da 5 a 12 punti, fino a 8 concetti, fino a 3 citazioni. La pagina e' quella del [p. N] in cui
l'informazione si trova. Non aggiungere nulla che non sia nel testo.

TESTO:
{testo}"""


def _normale(testo: str) -> str:
    """Forma confrontabile: senza accenti tipografici, spazi e maiuscole."""
    testo = unicodedata.normalize("NFKC", testo or "")
    testo = testo.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    testo = re.sub(r"-\s*\n\s*", "", testo)
    return re.sub(r"\s+", " ", testo).strip().lower()


def estrai_json(testo: str) -> Optional[Dict[str, Any]]:
    """Il primo oggetto JSON della risposta, anche dentro un blocco ``` o dopo del testo."""
    blocco = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", testo or "", re.S)
    candidato = blocco.group(1) if blocco else None
    if candidato is None:
        inizio = (testo or "").find("{")
        fine = (testo or "").rfind("}")
        candidato = testo[inizio:fine + 1] if 0 <= inizio < fine else None
    if not candidato:
        return None
    try:
        dati = json.loads(candidato)
    except ValueError:
        # Le virgole finali sono l'errore piu' comune dei modelli: si tolgono e si riprova.
        try:
            dati = json.loads(re.sub(r",\s*([}\]])", r"\1", candidato))
        except ValueError:
            return None
    return dati if isinstance(dati, dict) else None


def _pagina(valore: Any, ammesse: List[int]) -> Optional[int]:
    try:
        n = int(str(valore).strip().lstrip("p. ").split()[0])
    except (ValueError, IndexError):
        return None
    return n if n in ammesse else None


def verifica(appunti: Dict[str, Any], pagine: Dict[int, str], ammesse: List[int]) -> Dict[str, Any]:
    """Tiene cio' che e' ancorato al testo, e dice quanto ha scartato.

    Una citazione vale solo se compare, a meno di spazi e accenti tipografici, nella
    pagina indicata o in quelle accanto (le frasi a cavallo di pagina). Un punto con
    una pagina fuori dal blocco perde la pagina ma resta: l'idea puo' essere giusta.
    """
    scartate = 0
    citazioni = []
    for c in appunti.get("citazioni") or []:
        if not isinstance(c, dict):
            continue
        frase, n = _normale(str(c.get("testo", ""))), _pagina(c.get("pagina"), ammesse)
        if len(frase) < 12 or n is None:
            scartate += 1
            continue
        vicine = _normale(" ".join(pagine.get(x, "") for x in (n - 1, n, n + 1)))
        if frase.strip('"«» ') in vicine:
            citazioni.append({"testo": str(c["testo"]).strip(), "pagina": n})
        else:
            scartate += 1

    def ancorati(voci, campi):
        tenuti = []
        for v in voci or []:
            if not isinstance(v, dict) or not str(v.get(campi[0], "")).strip():
                continue
            tenuti.append({**{k: str(v.get(k, "")).strip() for k in campi}, "pagina": _pagina(v.get("pagina"), ammesse)})
        return tenuti

    relazioni = [{"da": str(r.get("da", "")).strip(), "a": str(r.get("a", "")).strip(),
                  "tipo": str(r.get("tipo", "")).strip()}
                 for r in appunti.get("relazioni") or [] if isinstance(r, dict) and r.get("da") and r.get("a")]
    return {
        "punti": ancorati(appunti.get("punti"), ("testo",)),
        "concetti": ancorati(appunti.get("concetti"), ("nome", "definizione")),
        "relazioni": relazioni,
        "citazioni": citazioni,
        "domande": [str(d).strip() for d in appunti.get("domande") or [] if str(d).strip()],
        "citazioni_scartate": scartate,
    }


def appunti_del_blocco(blocco: Dict[str, Any], libro: Dict[str, Any], genera: Generatore) -> Dict[str, Any]:
    """Legge un blocco e restituisce gli appunti verificati. Un secondo tentativo se il JSON non c'e'."""
    capitolo = " / ".join(libro["capitoli"][i]["titolo"] for i in blocco["capitoli"])
    prompt = PROMPT_APPUNTI.format(titolo=libro["titolo"], capitolo=capitolo, testo=blocco["testo"])
    dati = None
    for tentativo in range(2):
        risposta = genera(prompt if tentativo == 0 else
                          prompt + "\n\nIMPORTANTE: rispondi soltanto con l'oggetto JSON, senza altro testo.", 2500)
        dati = estrai_json(risposta)
        if dati:
            break
    if not dati:
        log.warning("[Lettore] blocco %s: nessun JSON negli appunti", blocco["id"])
        return {"blocco": blocco["id"], "capitoli": blocco["capitoli"], "pagine": [blocco["pagine"][0], blocco["pagine"][-1]],
                "errore": "appunti non leggibili", "punti": [], "concetti": [], "relazioni": [], "citazioni": [],
                "domande": [], "citazioni_scartate": 0}
    pagine = {p["n"]: p["testo"] for p in libro["pagine"]}
    verificati = verifica(dati, pagine, blocco["pagine"])
    return {"blocco": blocco["id"], "capitoli": blocco["capitoli"],
            "pagine": [blocco["pagine"][0], blocco["pagine"][-1]], **verificati}
