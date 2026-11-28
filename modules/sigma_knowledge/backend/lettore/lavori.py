"""La lettura di un libro come lavoro in background: riprendibile, annullabile, salvato in works/lettore.

Ogni libro ha la sua cartella con l'originale, le pagine estratte, gli appunti blocco per
blocco (uno per riga: un'interruzione non butta via quelli gia' letti) e il risultato.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.logger import get_logger

from . import appunti as A
from . import estrazione as E
from . import ocr as O
from . import sintesi as S

log = get_logger(__name__)

_lavori: Dict[str, Dict[str, Any]] = {}
_lock = threading.Lock()
#: Il motore serve una generazione per volta: due libri insieme si alternerebbero blocco
#: per blocco senza finire prima. Si leggono in fila.
_fila = threading.Lock()


def cartella_radice() -> Path:
    from core import paths
    radice = paths.works_area("lettore")
    radice.mkdir(parents=True, exist_ok=True)
    return radice


def _cartella(libro_id: str) -> Path:
    if not re.fullmatch(r"[a-z0-9]{12}", libro_id or ""):
        raise ValueError("Identificativo di libro non valido")
    return cartella_radice() / libro_id


def genera_con_motore(prompt: str, max_tokens: int) -> str:
    from core.harness.providers import stream_dev_generation
    pezzi: List[str] = []
    for chunk in stream_dev_generation(
        messages=[{"role": "user", "content": prompt}], prompt=prompt, temperature=0.2,
        max_tokens=max_tokens, thinking=False,
        # Uno slot suo: un libro in lettura non deve sfrattare la conversazione in corso.
        cache_slot="lettore",
    ):
        if chunk.get("error"):
            raise RuntimeError(chunk.get("message") or "errore di generazione")
        if chunk.get("token"):
            pezzi.append(chunk["token"])
    return "".join(pezzi)


def _scrivi(percorso: Path, dati: Any) -> None:
    temporaneo = percorso.with_suffix(percorso.suffix + ".tmp")
    temporaneo.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding="utf-8")
    temporaneo.replace(percorso)


def _stato(libro_id: str, **campi) -> None:
    with _lock:
        if libro_id not in _lavori:
            # Dopo un riavvio dello Studio la memoria e' vuota: si riparte dallo stato salvato,
            # altrimenti la prima scrittura cancellava il nome del file e la data di creazione.
            try:
                salvato = json.loads((_cartella(libro_id) / "stato.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                salvato = {}
            _lavori[libro_id] = {**salvato, "id": libro_id}
        stato = _lavori[libro_id]
        stato.update(campi, aggiornato=time.time())
        copia = dict(stato)
    try:
        _scrivi(_cartella(libro_id) / "stato.json", {k: v for k, v in copia.items() if k != "_annulla"})
    except OSError as exc:
        log.warning("[Lettore] stato non salvato: %s", exc)


def nuovo_libro(nome_file: str, sorgente: Optional[Path] = None, dati: Optional[bytes] = None) -> str:
    """Copia il file nella cartella del libro e ne avvia la lettura."""
    estensione = Path(nome_file).suffix.lower()
    if estensione not in E.FORMATI:
        raise ValueError(f"Formato non supportato: {estensione}. Formati letti: {', '.join(E.FORMATI)}")
    libro_id = uuid.uuid4().hex[:12]
    cartella = _cartella(libro_id)
    cartella.mkdir(parents=True)
    originale = cartella / f"originale{estensione}"
    if sorgente is not None:
        shutil.copyfile(sorgente, originale)
    else:
        originale.write_bytes(dati or b"")
    _stato(libro_id, nome_file=Path(nome_file).name, fase="in coda", fatti=0, totale=0, creato=time.time())
    avvia(libro_id)
    return libro_id


def avvia(libro_id: str) -> None:
    annulla = threading.Event()
    with _lock:
        _lavori.setdefault(libro_id, {"id": libro_id})["_annulla"] = annulla
    threading.Thread(target=_leggi, args=(libro_id, annulla, genera_con_motore),
                     name=f"lettore-{libro_id}", daemon=True).start()


def annulla(libro_id: str) -> bool:
    with _lock:
        evento = (_lavori.get(libro_id) or {}).get("_annulla")
    if evento is None:
        return False
    evento.set()
    return True


def _leggi(libro_id: str, annulla_evento: threading.Event, genera) -> None:
    with _fila:
        try:
            esegui_lettura(libro_id, genera, annulla_evento)
        except Exception as exc:  # il lavoro fallito resta nella lista con il motivo
            log.exception("[Lettore] lettura di %s fallita", libro_id)
            _stato(libro_id, fase="errore", errore=str(exc))


def esegui_lettura(libro_id: str, genera, annulla_evento: Optional[threading.Event] = None) -> Dict[str, Any]:
    """Tutta la lettura, sincrona: estrazione, appunti per blocco, riassunti, mappa, markdown."""
    cartella = _cartella(libro_id)
    fermo = lambda: annulla_evento is not None and annulla_evento.is_set()  # noqa: E731
    originale = next(cartella.glob("originale.*"))
    _stato(libro_id, fase="estrazione del testo")
    if (cartella / "pagine.json").exists():
        # Ripresa: le pagine (e il loro OCR, che su un libro scansionato costa minuti) ci sono gia'.
        libro = json.loads((cartella / "pagine.json").read_text(encoding="utf-8"))
    else:
        t_ocr = time.time()

        def avanza_ocr(fatte: int, totale_pagine: int, in_visione: int) -> None:
            restanti = (time.time() - t_ocr) / max(fatte, 1) * (totale_pagine - fatte)
            _stato(libro_id, fase="OCR delle pagine scansionate" + (
                f" ({in_visione} al modello di visione)" if in_visione else ""),
                fatti=fatte, totale=totale_pagine, secondi_restanti=round(restanti))
        try:
            libro = E.estrai(originale, cartella / "ocr.jsonl", avanza_ocr, fermo)
        except O.Annullato:
            _stato(libro_id, fase="annullato")
            return {}
    if not libro["titolo"] or libro["titolo"] == originale.stem:
        # Senza titolo nei metadati vale il nome del file caricato, non quello della copia.
        try:
            nome = json.loads((cartella / "stato.json").read_text(encoding="utf-8")).get("nome_file") or ""
        except (OSError, ValueError):
            nome = ""
        libro["titolo"] = Path(nome).stem or libro["titolo"]
    _scrivi(cartella / "pagine.json", libro)
    pezzi = E.blocchi(libro)
    totale = len(pezzi) + len({b["capitoli"][0] for b in pezzi}) + 1
    _stato(libro_id, titolo=libro["titolo"], pagine=len(libro["pagine"]), capitoli=len(libro["capitoli"]),
           ocr=libro.get("ocr"), fase="appunti", fatti=0, totale=totale)

    percorso_appunti = cartella / "appunti.jsonl"
    letti: Dict[int, Dict[str, Any]] = {}
    if percorso_appunti.exists():
        for riga in percorso_appunti.read_text(encoding="utf-8").splitlines():
            if riga.strip():
                a = json.loads(riga)
                letti[a["blocco"]] = a
    t0 = time.time()
    with percorso_appunti.open("a", encoding="utf-8") as uscita:
        for b in pezzi:
            if fermo():
                _stato(libro_id, fase="annullato")
                return {}
            if b["id"] not in letti:
                a = A.appunti_del_blocco(b, libro, genera)
                letti[b["id"]] = a
                uscita.write(json.dumps(a, ensure_ascii=False) + "\n")
                uscita.flush()
            fatti = len(letti)
            restanti = (time.time() - t0) / max(fatti, 1) * (len(pezzi) - fatti)
            _stato(libro_id, fatti=fatti, secondi_restanti=round(restanti))
    lista = [letti[b["id"]] for b in pezzi]

    _stato(libro_id, fase="riassunti dei capitoli")
    conta = {"n": len(lista)}

    def avanza():
        conta["n"] += 1
        _stato(libro_id, fatti=conta["n"])
    capitoli = S.riassunti_capitoli(libro, lista, genera, avanza)
    if fermo():
        _stato(libro_id, fase="annullato")
        return {}
    _stato(libro_id, fase="riassunto del libro")
    risultato = {
        "titolo": libro["titolo"], "appunti": lista, "capitoli": capitoli,
        "riassunto": S.riassunto_libro(libro, capitoli, genera),
        "mappa": S.mappa(libro, lista),
        "citazioni_scartate": sum(a.get("citazioni_scartate", 0) for a in lista),
        "blocchi_senza_appunti": sum(1 for a in lista if a.get("errore")),
    }
    _scrivi(cartella / "risultato.json", risultato)
    (cartella / "appunti.md").write_text(S.appunti_markdown(libro, risultato), encoding="utf-8")
    _stato(libro_id, fase="finito", fatti=totale, secondi_restanti=0)
    return risultato


def elenco() -> List[Dict[str, Any]]:
    uscita = []
    for c in sorted(cartella_radice().iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            stato = json.loads((c / "stato.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        with _lock:
            vivo = _lavori.get(c.name)
        if vivo:
            stato.update({k: v for k, v in vivo.items() if k != "_annulla"})
        elif stato.get("fase") not in ("finito", "errore", "annullato"):
            # Lo Studio si e' chiuso a meta': la lettura riparte dagli appunti gia' salvati.
            stato["fase"] = "interrotto"
        uscita.append(stato)
    return uscita


def dettaglio(libro_id: str) -> Dict[str, Any]:
    cartella = _cartella(libro_id)
    stato = next((s for s in elenco() if s["id"] == libro_id), None)
    if stato is None:
        raise FileNotFoundError(libro_id)
    risultato = None
    if (cartella / "risultato.json").exists():
        risultato = json.loads((cartella / "risultato.json").read_text(encoding="utf-8"))
    return {"stato": stato, "risultato": risultato,
            "appunti_md": str(cartella / "appunti.md") if (cartella / "appunti.md").exists() else None}


def domanda(libro_id: str, testo: str, genera=None) -> Dict[str, Any]:
    cartella = _cartella(libro_id)
    libro = json.loads((cartella / "pagine.json").read_text(encoding="utf-8"))
    return S.rispondi(testo, libro, genera or genera_con_motore)


def riprendi(libro_id: str) -> None:
    """Riparte da dove si era fermato: gli appunti gia' scritti non si rileggono."""
    _cartella(libro_id)
    _stato(libro_id, fase="in coda", errore=None)
    avvia(libro_id)


def elimina(libro_id: str) -> None:
    annulla(libro_id)
    shutil.rmtree(_cartella(libro_id), ignore_errors=True)
    with _lock:
        _lavori.pop(libro_id, None)
